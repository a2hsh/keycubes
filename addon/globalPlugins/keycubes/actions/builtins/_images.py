# -*- coding: UTF-8 -*-
# Keycubes - shared helper: recognizes, converts and saves pictures (not an action).
#
# Everything here is slow and belongs on the thread of a workflow. wx.Image only holds pixels, so
# unlike the rest of wx it works on any thread, and it lets other threads run meanwhile. wx would
# report a damaged picture in a window of its own, which wx.LogNull prevents.

from __future__ import annotations

import base64
import contextlib
import io
import re
import struct
from typing import Iterator

from ...translation import _
from ._util import os_error_text

# A request to an AI service may have 15 megabytes. Base64 makes a picture larger by a third, which
# leaves more than one megabyte for the texts.
_MAX_SENT_BYTES = 10_000_000
# A larger file is not even read.
_MAX_READ_BYTES = 100_000_000
# The size of a picture that has to be converted: enough for small text, and even the most detailed
# JPEG of this size stays far below _MAX_SENT_BYTES.
_LONGEST_SIDE = 2560
# A tiny file can have billions of pixels, and each of them needs 3 or 4 bytes of memory.
_MAX_PIXELS = 100_000_000
# The same for a JPEG, of which wx can skip a part while it reads. Some phones take photos with 200 million.
_MAX_PHOTO_PIXELS = 250_000_000
_JPEG_QUALITY = 92

# How the files begin.
_SIGNATURES = (
	(b"\x89PNG\r\n\x1a\n", "image/png"),
	(b"\xff\xd8\xff", "image/jpeg"),
	(b"GIF8", "image/gif"),
	(b"BM", "image/bmp"),
	(b"II*\0", "image/tiff"),
	(b"MM\0*", "image/tiff"),
	(b"\0\0\1\0", "image/x-icon"),
)
# What follows "ftyp" in a file of this family.
_HEIF_BRANDS = {
	**dict.fromkeys((b"heic", b"heix", b"heim", b"heis", b"hevc", b"hevx"), "image/heic"),
	**dict.fromkeys((b"mif1", b"msf1"), "image/heif"),
	**dict.fromkeys((b"avif", b"avis"), "image/avif"),
}
# Types that are sent as they are if they are small enough. wx cannot read the last ones, so they
# cannot be made smaller.
_ACCEPTED = {"image/png", "image/jpeg", "image/webp", "image/heic", "image/heif", "image/avif"}
_UNREADABLE = {"image/webp", "image/heic", "image/heif", "image/avif"}
# Tags of a TIFF file, and of the notes that a camera adds to a photo, which have the same format.
_WIDTH, _HEIGHT, _ORIENTATION, _TILE_WIDTH, _TILE_HEIGHT = 0x0100, 0x0101, 0x0112, 0x0142, 0x0143


# ---------------------------------------------------------------------------
# Files
# ---------------------------------------------------------------------------
def image_type(path: str) -> str:
	"""The MIME type of an image file, from its content. Raises RuntimeError with a message for
	the user if there is no such file, or if it is something else."""
	return _read(path, 32)[0]


def _read(path: str, limit: int) -> tuple[str, bytes]:
	try:
		with open(path, "rb") as f:
			data = f.read(limit)
	except (FileNotFoundError, ValueError):  # ValueError: characters that no path can have
		# Translators: error when the image file that an action should use does not exist.
		raise RuntimeError(_("The image file does not exist.")) from None
	except OSError as e:  # also if it is a folder
		raise RuntimeError(
			# Translators: error when an image file cannot be opened. {reason} comes from Windows.
			_("The image file could not be opened: {reason}.").format(reason=os_error_text(e))
		) from None
	kind = type_of(data)
	if not kind:
		# Translators: error when a file that should be a picture is something else.
		raise RuntimeError(_("The file is not an image, or its type is not supported."))
	return kind, data


def type_of(start: bytes) -> str:
	"""The MIME type of the image that a file with this beginning holds, or ""."""
	if start[:4] == b"RIFF" and start[8:12] == b"WEBP":
		return "image/webp"
	if start[4:8] == b"ftyp":
		return _HEIF_BRANDS.get(start[8:12], "")
	return next((kind for mark, kind in _SIGNATURES if start.startswith(mark)), "")


def data_address(path: str) -> str:
	"""An image file as a ``data:`` address for a request to an AI service. It is converted if it
	is too large, or of a type that services do not accept. Raises like image_type()."""
	kind, data = _read(path, _MAX_READ_BYTES + 1)
	if len(data) > (_MAX_SENT_BYTES if kind in _UNREADABLE else _MAX_READ_BYTES):
		raise _too_large()
	if len(data) > _MAX_SENT_BYTES or kind not in _ACCEPTED:
		data = converted(data, kind, _LONGEST_SIDE)
		kind = "image/jpeg"
	return "data:%s;base64,%s" % (kind, base64.b64encode(data).decode("ascii"))


# ---------------------------------------------------------------------------
# Pixels
# ---------------------------------------------------------------------------
def changed(path: str, longest_side: int, as_png: bool) -> bytes:
	"""The content of a new PNG or JPEG file with the picture in ``path``, which stays as it is. Raises
	RuntimeError with a message for the user."""
	kind, data = _read(path, _MAX_READ_BYTES + 1)
	if kind in _UNREADABLE:
		# Translators: error when a picture is of a type that cannot be converted.
		raise RuntimeError(_("This type of image cannot be changed. Use PNG, JPEG, GIF, BMP, TIFF or ICO."))
	if len(data) > _MAX_READ_BYTES:
		raise _too_large()
	return converted(data, kind, longest_side, as_png)


def _too_large() -> RuntimeError:
	# Translators: error when an image file is too large to send to an AI service or to convert.
	return RuntimeError(_("The image is too large. Use a smaller one, or save it as a JPEG file."))


def _damaged() -> RuntimeError:
	# Translators: error when a picture cannot be converted.
	return RuntimeError(_("The image could not be read. The file may be damaged."))


def not_saved() -> RuntimeError:
	# Translators: error when a picture could not be written to the disk.
	return RuntimeError(_("The image could not be saved. The disk may be full."))


def converted(data: bytes, kind: str, longest_side: int, as_png: bool = False) -> bytes:
	"""A picture as a PNG or JPEG file, upright, and made smaller if one of its sides is longer than
	``longest_side``. ``kind`` is its type now. Only the pixels are kept, not what a camera or a
	program has noted, such as the place."""
	import wx

	is_photo = kind == "image/jpeg"
	width, height = _dimensions(data, kind)
	if not (width and height) and kind != "image/x-icon":
		raise _damaged()  # wx could still find a size in it, and need gigabytes for the pixels
	skipped = 1  # wx reads only every second, fourth or eighth pixel, as long as twice the size is left
	while is_photo and skipped < 8 and max(width, height) / skipped > 2 * longest_side:
		skipped *= 2
	pixels = width * height
	if pixels > (_MAX_PHOTO_PIXELS if is_photo else _MAX_PIXELS) or pixels / skipped**2 > _MAX_PIXELS:
		raise _too_large()
	with wx.LogNull():
		image = wx.Image()
		if is_photo:
			# This saves nothing with other types, and fails for a very long, thin image.
			image.SetOption(wx.IMAGE_OPTION_MAX_WIDTH, 2 * longest_side)
			image.SetOption(wx.IMAGE_OPTION_MAX_HEIGHT, 2 * longest_side)
		if not image.LoadFile(io.BytesIO(data)):
			raise _damaged()
		if image.HasMask():
			image.InitAlpha()
		width, height = image.GetWidth(), image.GetHeight()
		scale = longest_side / max(width, height)
		if scale < 1:
			width, height = max(1, round(width * scale)), max(1, round(height * scale))
			image = image.Scale(width, height, wx.IMAGE_QUALITY_HIGH)
		if is_photo:
			image = upright(image, data)
		if not as_png:
			image = on_white(image)  # JPEG has no transparency
			image.SetOption(wx.IMAGE_OPTION_QUALITY, _JPEG_QUALITY)
		stream = io.BytesIO()
		if not image.SaveFile(stream, wx.BITMAP_TYPE_PNG if as_png else wx.BITMAP_TYPE_JPEG):
			raise _too_large()  # a JPEG has at most 65500 pixels on a side
		return stream.getvalue()


def on_white(image):
	"""A wx.Image without transparent parts. Black text must not end up on black."""
	import wx

	if image.HasMask():
		image.InitAlpha()
	if not image.HasAlpha():
		return image
	paper = wx.Image(image.GetWidth(), image.GetHeight())
	paper.Clear(255)
	paper.Paste(image, 0, 0, wx.IMAGE_ALPHA_BLEND_COMPOSE)
	return paper


def upright(image, jpeg: bytes):
	"""A wx.Image that was read from the photo ``jpeg``, turned as its camera noted."""
	orientation = _orientation(jpeg)
	if orientation in (3, 4):
		image = image.Rotate180()
	elif orientation in (5, 6, 7, 8):
		image = image.Rotate90(orientation in (5, 6))
	return image.Mirror() if orientation in (2, 4, 5, 7) else image


# There can be any number of bytes 0xFF in front of a mark, and others are ignored.
_MARK_RE = re.compile(rb"\xff++([^\0])")
_MARKS_WITHOUT_CONTENT = (0xFF01, *range(0xFFD0, 0xFFD8))


def _segments(jpeg: bytes) -> Iterator[tuple[int, bytes]]:
	"""The marks and the contents of the segments before the pixels of a JPEG file, found as libjpeg does it."""
	position = 2
	while mark := _MARK_RE.search(jpeg, position):
		code, position = 0xFF00 | mark[1][0], mark.end()
		if code in _MARKS_WITHOUT_CONTENT:
			continue
		if code in (0xFFD8, 0xFFD9, 0xFFDA) or position + 2 > len(jpeg):
			return
		(length,) = struct.unpack_from(">H", jpeg, position)
		if length < 2:
			return
		yield code, jpeg[position + 2 : position + length]
		position += length


def _tiff_tags(tiff: bytes) -> dict[int, int]:
	"""The tags of the first picture of a TIFF file that have a single whole number. Any other content is 0. If a tag is
	there twice, the first one counts."""
	tags = {}
	with contextlib.suppress(struct.error):  # cut off or damaged
		order = "<" if tiff[:2] == b"II" else ">"
		start = struct.unpack_from(order + "L", tiff, 4)[0]
		for index in range(struct.unpack_from(order + "H", tiff, start)[0]):
			place = start + 2 + 12 * index
			tag, size = struct.unpack_from(order + "HH", tiff, place)
			number = 0
			if size in (3, 4):  # 2 or 4 bytes
				(number,) = struct.unpack_from(order + ("H" if size == 3 else "L"), tiff, place + 8)
			tags.setdefault(tag, number)
	return tags


def _orientation(jpeg: bytes) -> int:
	"""How a photo has to be turned, as its camera noted it: 3, 6 or 8 for 180, 90 or 270 degrees
	clockwise, and 2, 4, 5 or 7 if it is also mirrored. wx ignores this and does not keep it."""
	notes = next((content for _mark, content in _segments(jpeg) if content.startswith(b"Exif\0\0")), b"")
	return _tiff_tags(notes[6:]).get(_ORIENTATION, 1)


def _gif_dimensions(gif: bytes) -> tuple[int, int]:
	"""The size of a picture that needs as much memory as wx does for this GIF: it keeps all pictures of an animation,
	with one byte for each pixel instead of three or four. None of them has to fit in the size that the file claims."""
	width, height, flags = struct.unpack_from("<HHB", gif, 6)
	position = 13 + (3 * 2 ** (flags % 8 + 1) if flags & 0x80 else 0)
	total = 0
	while position < len(gif):
		mark = gif[position]
		if mark == 0x2C:  # a picture
			columns, rows, flags = struct.unpack_from("<HHB", gif, position + 5)
			width, height = max(width, columns), max(height, rows)
			total += columns * rows
			position += 11 + (3 * 2 ** (flags % 8 + 1) if flags & 0x80 else 0)
		elif mark == 0x21:  # a note about it
			position += 2
		else:
			break
		while position < len(gif) and gif[position]:  # the pieces of its content
			position += 1 + gif[position]
		position += 1
	return width, max(height, total // 4 // max(width, 1))


def _icon_dimensions(icon: bytes) -> Iterator[tuple[int, int]]:
	"""The sizes of the pictures in an icon file. What its list says about them does not have to be true."""
	for number in range(struct.unpack_from("<H", icon, 4)[0]):
		with contextlib.suppress(struct.error):  # one of them is damaged
			(place,) = struct.unpack_from("<L", icon, 6 + 16 * number + 12)
			if icon.startswith(b"\x89PNG", place):
				yield struct.unpack_from(">LL", icon, place + 16)
			else:
				width, height = struct.unpack_from("<ll", icon, place + 4)
				yield abs(width), abs(height) // 2  # the picture, and which parts of it are transparent


def _dimensions(data: bytes, kind: str) -> tuple[int, int]:
	"""The width and height of a picture, without reading its pixels. A zero if it does not say so; then it
	is damaged, or an icon."""
	with contextlib.suppress(struct.error):
		if kind == "image/png":
			return struct.unpack_from(">LL", data, 16)
		if kind == "image/gif":
			return _gif_dimensions(data)
		if kind == "image/x-icon":
			return max(_icon_dimensions(data), key=lambda size: size[0] * size[1], default=(0, 0))
		if kind == "image/bmp":
			width, height = struct.unpack_from("<ll", data, 18)
			return abs(width), abs(height)
		if kind == "image/tiff":
			tags = _tiff_tags(data)
			width, height = tags.get(_WIDTH, 0), tags.get(_HEIGHT, 0)
			if width and height:  # the tiles that it is made of can be larger, and each is read as a whole
				return max(width, tags.get(_TILE_WIDTH, 0)), max(height, tags.get(_TILE_HEIGHT, 0))
		if kind == "image/jpeg":
			for mark, content in _segments(data):
				if 0xFFC0 <= mark <= 0xFFCF and mark not in (0xFFC4, 0xFFC8, 0xFFCC):
					height, width = struct.unpack_from(">HH", content, 1)
					return width, height
	return 0, 0


def from_pixels(pixels, width: int, height: int):
	"""A wx.Image from the pixels of a picture that NVDA took: blue, green, red and an unused byte
	for each."""
	import wx

	source = bytes(pixels)
	colours = bytearray(width * height * 3)
	colours[0::3], colours[1::3], colours[2::3] = source[2::4], source[1::4], source[0::4]
	return wx.Image(width, height, colours)


def save_png(image, path: str) -> None:
	"""Save a wx.Image. Raises OSError if that fails."""
	import wx

	with wx.LogNull():
		if not image.SaveFile(path, wx.BITMAP_TYPE_PNG):
			raise OSError
