# -*- coding: UTF-8 -*-
# Keycubes - built-in action: read or replace what is on the clipboard: text, files or a picture.

from __future__ import annotations

from ..base import FormState, KeycubesAction, Field
from ..registry import register
from ...translation import _
from ._util import empty_field, unknown_choice
from ._clipboard_files import copied_files, copy_files
from ._file_list import files_in_text

CLIPBOARD_MODES = [
	# Translators: clipboard mode: the content of the clipboard becomes the result of the action.
	("get", _("Get the content")),
	# Translators: clipboard mode: put a text on the clipboard.
	("set", _("Copy a text")),
	# Translators: clipboard mode: put a text on the clipboard after the one that is there, on a line of its own.
	("append", _("Add a text at the end")),
	# Translators: clipboard mode: put files on the clipboard, as the command Copy in File Explorer does.
	("setFiles", _("Copy a file or picture")),
	# Translators: clipboard mode: read the clipboard aloud.
	("read", _("Read clipboard aloud")),
	# Translators: clipboard mode: remove everything from the clipboard.
	("clear", _("Clear")),
]


class ClipboardAction(KeycubesAction):
	id = "clipboard"
	# Translators: display name of the clipboard action.
	displayName = _("Clipboard")
	# Translators: the action-picker category for data actions.
	category = _("Data")
	fields = [
		# Translators: the mode field of the Clipboard action.
		Field("mode", _("&Mode"), "choice", choices=CLIPBOARD_MODES, default="get", optional=False),
		# Translators: the main field of the Clipboard action: the text to put on the clipboard, or the
		# full paths of the files to copy, one per line.
		Field("text", _("&Text, or paths of files"), "multiline", optional=False),
	]
	consumesInput = True
	mainField = "text"
	producesOutput = True
	summaryTemplate = "{mode}"

	def form_state(self, values):
		mode = (values.get("mode") or "get").strip()
		disabled = set()
		# Only the modes that change the clipboard take a value, from the field or the input.
		if mode not in ("set", "append", "setFiles"):
			disabled.update({"text", "inputFrom"})
		# Only "get" produces output.
		if mode != "get":
			disabled.add("outputTo")
		return FormState(disabled=disabled)

	def run(self, ctx, params, input):
		mode = (params.get("mode") or "get").strip()
		if mode == "get":
			return "\n".join(copied_files(ctx)) or ctx.get_clipboard()
		if mode == "set":
			ctx.set_clipboard(_text(ctx, params, input))
			return None
		if mode == "append":
			text = _text(ctx, params, input)
			there = ctx.get_clipboard()
			ctx.set_clipboard(there + ("\n" if there and not there.endswith("\n") else "") + text)
			return None
		if mode == "setFiles":
			copy_files(_files(ctx, input if input else ctx.interpolate(params.get("text", ""))))
			return None
		if mode == "clear":
			ctx.set_clipboard("")
			return None
		if mode == "read":
			# Translators: spoken when reading the clipboard and it holds no text.
			ctx.speak(ctx.get_clipboard() or _("There is no text on the clipboard"))
			return None
		raise unknown_choice(mode)


def _text(ctx, params, input) -> str:
	"""The text to copy. An empty one would delete what is on the clipboard, which can also be files or a picture.
	That is what the mode "Clear" is for."""
	text = input if input else ctx.interpolate(params.get("text", ""))
	if not text:
		# Translators: error when a text should be copied, but it is empty.
		raise RuntimeError(_("There is no text to copy. The clipboard stays as it is."))
	return text


def _files(ctx, text: str) -> list:
	"""The files to copy, from their paths in ``text``."""
	try:
		files = files_in_text(text, ctx._run.cancelled)
	except ValueError:
		if "\n" in text.strip():
			raise  # it says which line is wrong
		# Translators: error when the file to copy does not exist, or its path is not complete.
		raise ValueError(_("There is no such file. Give its full path.")) from None
	ctx.check_cancelled()
	if not files:
		raise empty_field(ClipboardAction, "text")
	return files


register(ClipboardAction)
