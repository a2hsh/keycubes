# -*- coding: UTF-8 -*-
# Keycubes - what a workflow starts with: the selected or copied text, files or folders.
#
# Only where the user is, and the selected text, are read on the main thread. The file manager
# and the clipboard are asked on the thread of the workflow, before its first action: they can be
# slow, and NVDA must not wait for them. The selection still belongs to the window that the user
# started the workflow in, because it is asked from that window and not from the current focus.

from __future__ import annotations

from typing import Callable, Optional

from logHandler import log

from ..model import (
	ACCEPT_FILES,
	ACCEPT_FOLDERS,
	ACCEPT_TEXT,
	INPUT_CLIPBOARD,
	INPUT_SELECTION,
	Workflow,
)
from ..translation import _, join_list

# How long Windows may take to say what kind of thing the copied paths are, for example in a network.
_TIMEOUT_S = 30.0


class NoInput(Exception):
	"""There is nothing that the workflow accepts, and it does not run without. The message is for the
	user."""


def reads_selected_text(workflow: Workflow) -> bool:
	return INPUT_SELECTION in workflow.inputChain and ACCEPT_TEXT in workflow.inputAccepts


def _accepts_paths(workflow: Workflow) -> bool:
	return not {ACCEPT_FILES, ACCEPT_FOLDERS}.isdisjoint(workflow.inputAccepts)


def place_of_selection(workflow: Workflow):
	"""Where to ask for selected files or folders: a Place, or None if the user is not in a file manager or
	``workflow`` has no use for them. Main thread only; never raises."""
	if INPUT_SELECTION not in workflow.inputChain or not _accepts_paths(workflow):
		return None
	try:
		from .builtins._file_manager import current_place

		return current_place()
	except Exception:
		log.error("Keycubes: could not find out whether the focus is in a file manager", exc_info=True)
		return None


def read_input(ctx, workflow: Workflow, selected_text: str, place, copied_text: Optional[str] = None) -> str:
	"""What the first source gives that has something ``workflow`` accepts: a text, or paths, one per
	line. "" if there is nothing. ``selected_text`` and ``place`` are from the moment the user
	started the workflow. ``copied_text`` is the text whose copying has started it, or None. Not for the main thread.

	Raises NoInput if the workflow does not run without input, and RuntimeError with a message for the
	user if a source does not answer: going on with the next one could mean the wrong files.
	"""
	for source in workflow.inputChain:
		if source == INPUT_SELECTION:
			found = _selection(ctx, workflow, selected_text, place)
		else:
			found = _clipboard(ctx, workflow, copied_text)
		if found:
			return found
	if workflow.inputChain and workflow.inputRequired:
		raise NoInput(_missing(workflow))
	return ""


def _selection(ctx, workflow: Workflow, selected_text: str, place) -> str:
	"""Text comes first. In a file manager it is only selected in a field, such as the address or a name
	that is being changed, and there it is what the user is working on."""
	if ACCEPT_TEXT in workflow.inputAccepts and selected_text:
		return selected_text
	if place is None:
		return ""
	from .builtins._file_manager import paths_at

	folders = ACCEPT_FOLDERS in workflow.inputAccepts
	return "\n".join(paths_at(ctx, place, is_wanted=_file_test(workflow), folders=folders))


def _clipboard(ctx, workflow: Workflow, copied_text: Optional[str]) -> str:
	"""Files come first, because a text next to them can only be their names. A picture comes last: some
	programs, such as Excel, add one to every copied text. If a text has started the workflow, that is it."""
	if copied_text and ACCEPT_TEXT in workflow.inputAccepts:
		return copied_text
	if _accepts_paths(workflow):
		paths = _copied_paths(ctx, workflow)
		if paths:
			return "\n".join(paths)
	if ACCEPT_TEXT in workflow.inputAccepts:
		text = ctx.get_clipboard()
		if text:
			return text
	if _file_test(workflow)("picture.png"):
		from .builtins.get_image import save_copied_picture

		return save_copied_picture(ctx)
	return ""


def _copied_paths(ctx, workflow: Workflow) -> list:
	from .builtins._clipboard_files import copied_files
	from .builtins._file_list import existing
	from .builtins._util import call_in_thread

	copied = copied_files(ctx)
	if not copied:
		return []
	folders = ACCEPT_FOLDERS in workflow.inputAccepts
	try:
		return call_in_thread(ctx, lambda _abandoned: existing(copied, _file_test(workflow), folders), _TIMEOUT_S)
	except TimeoutError:
		# Translators: error when the files that the user has copied cannot be reached, for example in a network.
		raise RuntimeError(_("The copied files could not be reached. Try again.")) from None


def _file_test(workflow: Workflow) -> Callable[[str], bool]:
	"""Whether the workflow accepts a file, by its name. The content of many or remote files would take
	too long."""
	if ACCEPT_FILES not in workflow.inputAccepts:
		return lambda path: False
	endings = tuple("." + extension for extension in workflow.inputExtensions)
	return lambda path: not endings or path.lower().endswith(endings)


def _missing(workflow: Workflow) -> str:
	"""Says what the workflow needs, and that there is none. Whole sentences, because languages differ in
	how they say "no" and "or"."""
	text, files, folders = (kind in workflow.inputAccepts for kind in (ACCEPT_TEXT, ACCEPT_FILES, ACCEPT_FOLDERS))
	sentences = {
		(True, False, False): (
			# Translators: spoken when a workflow does not run, because it works on selected text and there is none.
			_("No text is selected."),
			# Translators: spoken when a workflow does not run, because it works on copied text and there is none.
			_("There is no text on the clipboard."),
			# Translators: spoken when a workflow does not run, because it works on selected or copied text and there is
			# none.
			_("No text is selected or copied."),
		),
		(False, True, False): (
			# Translators: error when the selection in a file manager has no files, or only folders.
			_("No file is selected."),
			# Translators: spoken when a workflow does not run, because it works on copied files and there are none.
			_("There is no file on the clipboard."),
			# Translators: spoken when a workflow does not run, because it works on selected or copied files and there
			# are none.
			_("No file is selected or copied."),
		),
		(False, False, True): (
			# Translators: spoken when a workflow does not run, because it works on selected folders and there are none.
			_("No folder is selected."),
			# Translators: spoken when a workflow does not run, because it works on copied folders and there are none.
			_("There is no folder on the clipboard."),
			# Translators: spoken when a workflow does not run, because it works on selected or copied folders and there
			# are none.
			_("No folder is selected or copied."),
		),
		(False, True, True): (
			# Translators: spoken when a workflow does not run, because it works on selected files and folders and there
			# is neither.
			_("No file or folder is selected."),
			# Translators: spoken when a workflow does not run, because it works on copied files and folders and there is
			# neither.
			_("There is no file or folder on the clipboard."),
			# Translators: spoken when a workflow does not run, because it works on selected or copied files and folders
			# and there is neither.
			_("No file or folder is selected or copied."),
		),
		(True, True, False): (
			# Translators: spoken when a workflow does not run, because it works on selected text or files and there is
			# neither.
			_("No text or file is selected."),
			# Translators: spoken when a workflow does not run, because it works on copied text or files and there is
			# neither.
			_("There is no text or file on the clipboard."),
			# Translators: spoken when a workflow does not run, because it works on selected or copied text or files and
			# there is neither.
			_("No text or file is selected or copied."),
		),
		(True, False, True): (
			# Translators: spoken when a workflow does not run, because it works on selected text or folders and there is
			# neither.
			_("No text or folder is selected."),
			# Translators: spoken when a workflow does not run, because it works on copied text or folders and there is
			# neither.
			_("There is no text or folder on the clipboard."),
			# Translators: spoken when a workflow does not run, because it works on selected or copied text or folders
			# and there is neither.
			_("No text or folder is selected or copied."),
		),
		(True, True, True): (
			# Translators: spoken when a workflow does not run, because it works on selected text, files or folders and
			# there is none of them.
			_("No text, file or folder is selected."),
			# Translators: spoken when a workflow does not run, because it works on copied text, files or folders and
			# there is none of them.
			_("There is no text, file or folder on the clipboard."),
			# Translators: spoken when a workflow does not run, because it works on selected or copied text, files or
			# folders and there is none of them.
			_("No text, file or folder is selected or copied."),
		),
	}
	selected, copied, either = sentences[text, files, folders]
	if len(workflow.inputChain) > 1:
		sentence = either
	else:
		sentence = copied if workflow.inputChain == [INPUT_CLIPBOARD] else selected
	if not files or not workflow.inputExtensions:
		return sentence
	# Translators: spoken when a workflow does not run, because there is no suitable file. {sentence} says so, such as
	# "No file is selected or copied." {extensions} is a list such as "pdf, jpg, png".
	return _("{sentence} Allowed: {extensions}.").format(
		sentence=sentence, extensions=join_list(workflow.inputExtensions)
	)
