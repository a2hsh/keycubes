# -*- coding: UTF-8 -*-
# Keycubes - shared helper: files and pictures on the clipboard (not an action).
#
# Files are copied as in File Explorer. A picture is added in two more formats, because a document
# or a chat takes pixels rather than a file. CF_DIB is understood by nearly every program, and
# Windows makes the other formats of Windows from it. Only PNG keeps transparent parts.

from __future__ import annotations

import ctypes
import io
import os
import struct
from ctypes import wintypes

from ... import clipboard_watch
from ...translation import _
from . import _images

_CF_DIB, _CF_HDROP = 8, 15
_GMEM_MOVEABLE = 2
_DROPEFFECT_COPY = 1
# A larger picture is only copied as a file. It takes three bytes per pixel, and Windows copies
# them while NVDA waits.
_MAX_PIXELS = 50_000_000
# What a BMP file has in front of a DIB.
_BMP_FILE_HEADER_BYTES = 14

# Private instances, so these signatures do not affect NVDA or other add-ons.
_user32 = ctypes.WinDLL("user32")
_user32.IsClipboardFormatAvailable.argtypes = [wintypes.UINT]
_user32.IsClipboardFormatAvailable.restype = wintypes.BOOL
_user32.RegisterClipboardFormatW.argtypes = [wintypes.LPCWSTR]
_user32.RegisterClipboardFormatW.restype = wintypes.UINT
_user32.GetClipboardData.argtypes = [wintypes.UINT]
_user32.GetClipboardData.restype = wintypes.HANDLE
_user32.EnumClipboardFormats.argtypes = [wintypes.UINT]
_user32.EnumClipboardFormats.restype = wintypes.UINT
_user32.SetClipboardData.argtypes = [wintypes.UINT, wintypes.HANDLE]
_user32.SetClipboardData.restype = wintypes.HANDLE
_kernel32 = ctypes.WinDLL("kernel32")
_kernel32.GlobalAlloc.argtypes = [wintypes.UINT, ctypes.c_size_t]
_kernel32.GlobalAlloc.restype = wintypes.HGLOBAL
_kernel32.GlobalSize.argtypes = [wintypes.HGLOBAL]
_kernel32.GlobalSize.restype = ctypes.c_size_t
_kernel32.GlobalLock.argtypes = [wintypes.HGLOBAL]
_kernel32.GlobalLock.restype = wintypes.LPVOID
_kernel32.GlobalUnlock.argtypes = [wintypes.HGLOBAL]
_kernel32.GlobalUnlock.restype = wintypes.BOOL
_kernel32.GlobalFree.argtypes = [wintypes.HGLOBAL]
_kernel32.GlobalFree.restype = wintypes.HGLOBAL
_shell32 = ctypes.WinDLL("shell32")
_shell32.DragQueryFileW.argtypes = [wintypes.HANDLE, wintypes.UINT, wintypes.LPWSTR, wintypes.UINT]
_shell32.DragQueryFileW.restype = wintypes.UINT


# ---------------------------------------------------------------------------
# Copying
# ---------------------------------------------------------------------------
def copy_files(paths: list) -> None:
	"""Put files on the clipboard, and also the picture if it is a single image file. Not for the
	main thread. Raises RuntimeError with a message for the user."""
	from ..engine import with_clipboard

	blocks = [
		(_CF_HDROP, _dropped_files(paths)),
		# Without this, some programs move the files.
		(_registered("Preferred DropEffect"), struct.pack("<L", _DROPEFFECT_COPY)),
	]
	if len(paths) == 1:
		blocks += _picture(paths[0])
	with_clipboard(lambda: _put(blocks))


def _registered(name: str) -> int:
	return _user32.RegisterClipboardFormatW(name)


def _dropped_files(paths: list) -> bytes:
	"""A DROPFILES structure: where the names begin, an unused point, and that they are Unicode."""
	names = "".join(os.path.normpath(path) + "\0" for path in paths) + "\0"
	return struct.pack("<LllLL", 20, 0, 0, 0, 1) + names.encode("utf-16-le", "surrogatepass")


def _picture(path: str) -> list:
	"""The picture in an image file as (format, data) pairs. Empty if the file is something else, or
	a picture that is too large or that wx cannot read: it is still copied as a file."""
	import wx

	try:
		kind, data = _images._read(path, _images._MAX_READ_BYTES + 1)
	except RuntimeError:
		return []
	if kind in _images._UNREADABLE or len(data) > _images._MAX_READ_BYTES:
		return []
	# Before wx reads the pixels: a file of a few kilobytes can have billions of them.
	width, height = _images._dimensions(data, kind)
	if not (width and height) and kind != "image/x-icon" or width * height > _MAX_PIXELS:
		return []
	with wx.LogNull():  # wx would report a damaged picture in a window of its own
		image = wx.Image()
		# An icon does not always say how large it is.
		if not image.LoadFile(io.BytesIO(data)) or image.GetWidth() * image.GetHeight() > _MAX_PIXELS:
			return []
		image = _images.on_white(image)  # a DIB has no transparency
		if kind == "image/jpeg":
			image = _images.upright(image, data)
		stream = io.BytesIO()
		if not image.SaveFile(stream, wx.BITMAP_TYPE_BMP):
			return []
	blocks = [(_CF_DIB, stream.getvalue()[_BMP_FILE_HEADER_BYTES:])]
	if kind == "image/png":
		# First, because programs take the first format that they understand.
		blocks.insert(0, (_registered("PNG"), data))
	return blocks


def _put(blocks: list) -> None:
	"""Replace what is on the clipboard with all of ``blocks``. Main thread. Raises OSError if another
	program has the clipboard open; nothing has changed then."""
	import gui
	import winUser

	handles = []
	with winUser.openClipboard(gui.mainFrame.Handle):
		try:
			# Everything that can fail for lack of memory comes before anything is deleted.
			for format_, data in blocks:
				handles.append((format_, _global_memory(data)))
			winUser.emptyClipboard()
			while handles:
				if not _user32.SetClipboardData(*handles[0]):
					winUser.emptyClipboard()  # a part would be mistaken for the whole
					# Translators: error when a text, files or a picture could not be put on the clipboard.
					raise RuntimeError(_("Windows could not copy this to the clipboard."))
				del handles[0]  # it belongs to Windows from here on
		finally:
			for _format, handle in handles:
				_kernel32.GlobalFree(handle)


def _global_memory(data: bytes) -> int:
	handle = _kernel32.GlobalAlloc(_GMEM_MOVEABLE, len(data))
	address = handle and _kernel32.GlobalLock(handle)
	if not address:
		# Translators: error when a picture is too large to be copied.
		raise RuntimeError(_("There is not enough memory to copy this."))
	ctypes.memmove(address, data, len(data))
	_kernel32.GlobalUnlock(handle)
	return handle


# ---------------------------------------------------------------------------
# Reading
# ---------------------------------------------------------------------------
def copied_files(ctx) -> list:
	"""The paths of the files and folders on the clipboard. Not for the main thread. Raises
	RuntimeError if another program keeps the clipboard in use, or if they are private and a trigger has
	started the workflow."""
	from ..engine import with_clipboard

	if not _user32.IsClipboardFormatAvailable(_CF_HDROP):
		return []
	return with_clipboard(lambda: _read_files(ctx._automatic), stop=ctx._run.cancelled)


def _read_files(public_only: bool) -> list:
	import gui
	import winUser

	with winUser.openClipboard(gui.mainFrame.Handle):
		if not _user32.IsClipboardFormatAvailable(_CF_HDROP):
			return []  # something else was copied meanwhile
		if public_only:
			clipboard_watch.refuse_private()
		drop = _user32.GetClipboardData(_CF_HDROP)
		if not drop:
			raise OSError
		return [_dropped_file(drop, number) for number in range(_shell32.DragQueryFileW(drop, 0xFFFFFFFF, None, 0))]


def _dropped_file(drop: int, number: int) -> str:
	size = _shell32.DragQueryFileW(drop, number, None, 0) + 1
	name = ctypes.create_unicode_buffer(size)
	_shell32.DragQueryFileW(drop, number, name, size)
	return name.value
