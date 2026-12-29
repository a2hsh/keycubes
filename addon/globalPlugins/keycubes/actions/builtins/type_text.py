# -*- coding: UTF-8 -*-
# Keycubes - built-in action: insert a text where the user is, by pasting or by typing it.
#
# Typing goes wrong where there is no text field: in browse mode every letter is a command. Pasting does
# nothing there, but then the text would be lost. So the action looks where the user is, right before.
#
# SECURITY: every program can read the clipboard. A text with a secret in it is never put there, neither to paste it
# nor instead of typing it. The editor offers only typing if it can see the secret in the text. If it comes from an
# earlier action, only its value tells, when the workflow runs.

from __future__ import annotations

from typing import Union

from ..base import Field, FormState, KeycubesAction
from ..registry import register
from ...translation import _
from ._keystrokes import gesture_from_name
from ._pasting import Paste, paste
from ._screen import Interrupted, is_terminal, takes_text, window_in_front

_PASTE, _TYPE = "paste", "type"
_HOW = [
	# Translators: how the Type text action inserts the text: all at once, through the clipboard.
	(_PASTE, _("Paste it")),
	# Translators: how the Type text action inserts the text: as if the user typed it.
	(_TYPE, _("Type it letter by letter")),
]
_ENTER, _SPACE = "enter", "space"
_LINE_BREAKS = [
	# Translators: how the Type text action types a line break: by pressing Enter.
	(_ENTER, _("Enter")),
	# Translators: how the Type text action types a line break: as a space, so the text becomes one line.
	(_SPACE, _("Space")),
]
_INSERT, _TYPE_THERE, _COPY = "insert", "type", "copy"
# Translators: what the Type text action does if the user is not in a text field, or in another window than at the
# start: the text goes to the clipboard.
_COPY_INSTEAD = (_COPY, _("Copy the text instead"))
_NO_FIELD = [
	_COPY_INSTEAD,
	# Translators: what the Type text action does if the user is not in a text field.
	(_INSERT, _("Insert it anyway")),
]
_OTHER_WINDOW = [
	# Translators: what the Type text action does if the user is in another window than at the start.
	(_TYPE_THERE, _("Insert it there")),
	_COPY_INSTEAD,
]


class TypeTextAction(KeycubesAction):
	id = "typeText"
	# Translators: display name of the action that types text.
	displayName = _("Type text")
	# Translators: the action-picker category for text actions.
	category = _("Text")
	# Translators: other words by which the search finds the action "Type text". Users never see them.
	searchWords = _("paste, insert, write, enter text")
	mainField = "text"
	fields = [
		# Translators: the text field of the Type text action.
		Field("text", _("&Text"), "multiline", optional=False),
		# Translators: a field of the Type text action: whether the text is pasted or typed.
		Field("how", _("&How"), "choice", choices=_HOW, default=_PASTE),
		# Translators: a field of the Type text action: what is typed for a line break.
		Field("lineBreaks", _("T&ype a line break as"), "choice", choices=_LINE_BREAKS, default=_ENTER, more=True),
		# Translators: a field of the Type text action: what to do if the user is in a list, on a button or in browse mode.
		Field("noField", _("If you are &not in a text field"), "choice", choices=_NO_FIELD, default=_COPY, more=True),
		Field(
			"otherWindow",
			# Translators: a field of the Type text action: what to do if the user has gone to another window since
			# the workflow started.
			_("If you are in &another window than at the start"),
			"choice",
			choices=_OTHER_WINDOW,
			default=_TYPE_THERE,
			more=True,
		),
	]
	consumesInput = True
	summaryTemplate = "{text}"

	def form_state(self, values):
		if _has_secret(values):
			return FormState(choices={"how": [_TYPE]})
		return FormState(disabled=set() if values.get("how") == _TYPE else {"lineBreaks"})

	def run(self, ctx, params, input):
		from ..engine import ClipboardInUse

		text = input if input else ctx.interpolate(params.get("text", ""))
		is_expected = not input and _has_secret(params)
		has_secret = is_expected or ctx.contains_secret(text)
		types = has_secret or params.get("how") == _TYPE
		# The user who has chosen to paste does not expect that a line break presses Enter.
		is_changed = types and params.get("how") != _TYPE and not is_expected and len(text.strip().splitlines()) > 1
		if is_changed or types and params.get("lineBreaks") == _SPACE:
			text = _in_one_line(text)
		elif not types and input:
			text = input.rstrip("\r\n")  # what programs and AI models leave at the end
		if not (text if types else text.strip()):
			return None
		window = ctx._first_window if params.get("otherWindow") == _COPY else 0
		needs_field = params.get("noField", _COPY) == _COPY

		def problem() -> str:
			return _problem(window, needs_field)

		def what() -> Union[Paste, str]:
			if reason := problem():
				return reason
			if is_terminal():
				# A line break would run what is in front of it. Not every terminal knows Control+V.
				return Paste(_in_one_line(text), gesture_from_name("shift+insert"))
			return Paste(text, gesture_from_name("control+v"))

		def type_(typed: str = text) -> str:
			reason = problem()
			if not reason:
				_type(typed)
			return reason

		try:
			window_in_front(ctx)  # until NVDA knows where the user is
			try:
				reason = ctx.call_on_main(type_) if types else paste(ctx, what)
			except ClipboardInUse:
				# The text may be something that the user has just dictated, so it must not get lost. Without line
				# breaks, because typing one is pressing Enter, which pasting never does.
				reason = ctx.call_on_main(type_, _in_one_line(text))
		except Interrupted as e:  # such as an app that does not respond
			reason = str(e)
		if not reason:
			# Nobody can tell whether the secret is there by chance, as a PIN in a longer number. So the text is not
			# pasted, but the user learns why it looks different.
			if is_changed:
				# Translators: spoken after the Type text action has typed a text that it should have pasted.
				ctx.speak(_("The text contains a secret, so it was typed, with spaces instead of line breaks."))
			return None
		ctx.check_cancelled()  # before the clipboard changes
		if has_secret:
			raise RuntimeError(
				# Translators: an error of the Type text action. It comes after a sentence that says where the user is, such as
				# "You are not in a text field."
				reason + " " + _("The text contains a secret, so it was not copied.")
			)
		ctx.set_clipboard(text)
		# Translators: spoken after a sentence that says why the Type text action did not insert the text, such as "You
		# are not in a text field."
		ctx.speak(reason + " " + _("The text was copied instead."))
		return None


def _has_secret(values: dict) -> bool:
	from ...outline import SECRET_RE

	if values.get("inputFrom", "none") != "none":
		return False
	return any(found["secret"] for found in SECRET_RE.finditer(values.get("text") or ""))


def _in_one_line(text: str) -> str:
	return " ".join(filter(None, map(str.strip, text.splitlines())))


def _problem(window: int, needs_field: bool) -> str:
	"""Why the text cannot be inserted where the user is, or "". Main thread, right before it is, so that this cannot
	change in between. ``window`` is the only one that is right, or 0."""
	import winUser

	if window and winUser.getForegroundWindow() != window:
		# Translators: why the Type text action did not insert the text.
		return _("You are in another window.")
	if needs_field and not takes_text():
		# Translators: why the Type text action did not insert the text. In browse mode, a field on a page is not a text
		# field yet.
		return _("You are not in a text field.")
	return ""


def _type(text: str) -> None:
	"""Main thread."""
	try:
		from braille.input import handler
	except ImportError:  # NVDA 2026.1 and 2026.2
		from brailleInput import handler
	# Copied text ends its lines with two characters, and each would be typed as a line break. A carriage
	# return alone is what the Enter key types.
	handler.sendChars(text.replace("\r\n", "\r").replace("\n", "\r"))


register(TypeTextAction)
