# -*- coding: UTF-8 -*-
# Keycubes - built-in action: get a picture as a file, from the screen, the clipboard or a file.

from __future__ import annotations

from typing import Any

from ... import clipboard_watch, temp_files
from ...translation import _
from ._util import clean_path, empty_field, unknown_choice
from ..base import Field, FormState, KeycubesAction
from ..registry import register
from ._capture import PICTURES, area_of, capture, image_info
from ._file_manager import focused_file
from ._images import from_pixels, image_type, not_saved, save_png
from ._screen import OBJECTS, WHOLE_SCREEN, WINDOW, window_in_front

SOURCES = [
	*OBJECTS,
	WINDOW,
	WHOLE_SCREEN,
	# Translators: where to get an image from: a copied picture or image file.
	("clipboard", _("Clipboard")),
	# Translators: where to get an image from. xplorer2 is the name of a program.
	("focusedFile", _("Focused file (File Explorer, desktop or xplorer2)")),
	# Translators: where to get an image from: a file whose path the user types.
	("path", _("File path")),
]


class GetImageAction(KeycubesAction):
	id = "getImage"
	# Translators: the action-picker category for actions that read or use what is on the screen.
	category = _("Screen")
	# Translators: display name of the action that gives the path of an image file.
	displayName = _("Get image")
	consumesInput = True
	producesOutput = True
	mainField = "path"
	fields = [
		# Translators: where the Get image action gets the image from.
		Field("source", _("&From"), "choice", choices=SOURCES, default="item", optional=False),
		# Translators: the path field of the Get image action.
		Field("path", _("&Path of the image file"), "path", optional=False),
	]
	summaryTemplate = "{source}"

	def form_state(self, values):
		return FormState(disabled=set() if values.get("source") == "path" else {"path", "inputFrom"})

	def run(self, ctx, params, input):
		source = params.get("source", "item")
		if source in PICTURES:
			window_in_front(ctx)  # an earlier action may just have opened it
			return _save(from_pixels(*ctx.call_on_main(_take_picture, source)))
		if source == "clipboard":
			return _from_clipboard(ctx)
		if source == "focusedFile":
			path = focused_file(ctx)
			if not path:
				# Translators: error when an action needs the focused file, but the focus is not on a file.
				raise RuntimeError(_("Go to an image file first."))
		elif source == "path":
			# File Explorer's "Copy as path" adds quotes.
			path = clean_path(input if input else ctx.interpolate(params.get("path", "")))
			if not path:
				raise empty_field(self, "path")
		else:
			raise unknown_choice(source)
		image_type(path)
		return path


def _save(image) -> str:
	try:
		path = temp_files.new_path(".png")
		save_png(image, path)
	except OSError:
		raise not_saved() from None
	return path


# ---------------------------------------------------------------------------
# The screen
# ---------------------------------------------------------------------------
def _take_picture(source: str) -> tuple[Any, int, int]:
	"""The pixels, the width and the height. Main thread."""
	area = area_of(source)
	return capture(image_info(area)), area[2], area[3]


# ---------------------------------------------------------------------------
# The clipboard
# ---------------------------------------------------------------------------
def _from_clipboard(ctx) -> str:
	files, image = _copied(ctx)
	if len(files) > 1:
		# Translators: error when an action needs one image from the clipboard.
		raise RuntimeError(_("There are several files on the clipboard. Copy only one image."))
	if files:
		image_type(files[0])
		return files[0]
	if image is None:
		# Translators: error when an action needs an image from the clipboard.
		raise RuntimeError(_("There is no image on the clipboard."))
	return _save(image)


def save_copied_picture(ctx) -> str:
	"""The path of the picture on the clipboard, which is saved for that, or "" if there is none. Not for
	the main thread. Raises RuntimeError with a message for the user."""
	_files, image = _copied(ctx)
	return "" if image is None else _save(image)


def _copied(ctx) -> tuple[list, Any]:
	from ..engine import with_clipboard

	return with_clipboard(lambda: _read_clipboard(ctx._automatic), stop=ctx._run.cancelled)


def _read_clipboard(public_only: bool) -> tuple[list, Any]:
	"""The copied files, and the copied picture if there are none. Main thread. Raises OSError if
	another program has the clipboard open, and PrivateClipboard if ``public_only`` and it is private."""
	import wx

	clipboard = wx.TheClipboard
	with wx.LogNull():  # wx would report a failure in a window of its own
		if not clipboard.Open():
			raise OSError
		try:
			if public_only:
				clipboard_watch.refuse_private()
			files = wx.FileDataObject()
			if clipboard.IsSupported(wx.DataFormat(wx.DF_FILENAME)) and clipboard.GetData(files):
				return list(files.GetFilenames()), None
			picture = wx.BitmapDataObject()
			if clipboard.IsSupported(wx.DataFormat(wx.DF_BITMAP)) and clipboard.GetData(picture):
				bitmap = picture.GetBitmap()
				if bitmap.IsOk():
					return [], bitmap.ConvertToImage()
			return [], None
		finally:
			clipboard.Close()


register(GetImageAction)
