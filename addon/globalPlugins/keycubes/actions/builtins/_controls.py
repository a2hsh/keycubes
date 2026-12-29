# -*- coding: UTF-8 -*-
# Keycubes - shared helper: finds a control by its name and presses it (not an action).
#
# There are three ways to look, from ``find_control``:
# - In a web page, or a document in browse mode, NVDA's quick navigation finds the controls. It
#   is fast and goes in reading order.
# - In a window that NVDA reads through UI Automation, ``_uia.py`` searches in a helper thread.
# - Everywhere else, NVDA's objects are visited one by one, in time slices (see ``_screen.py``).

from __future__ import annotations

import time
import unicodedata
from contextlib import closing
from dataclasses import dataclass
from typing import Any, Callable, Iterator, Optional

from ..base import Field
from ...translation import _, pgettext
from ._screen import (
	LONGEST_LOOK_S,
	NotResponding,
	ask,
	check_window,
	has_state,
	in_slices,
	is_content,
	page_or_browse_document,
	role_name,
	uia_windows,
	walk,
	window_in_front,
	window_objects,
)
from ._uia import nvda_automation
from ._util import call_in_thread

CONTAINS = "contains"
EXACT = "exact"
STARTS = "starts"
ANY = "any"
HEADING = "heading"
EDIT = "edit"

#: Names of NVDA's roles for each kind of control. The keys are stored in workflows, except
#: "other", which only "any" includes. Most are also names of NVDA's quick navigation.
KINDS = {
	"button": "BUTTON TOGGLEBUTTON MENUBUTTON DROPDOWNBUTTON SPLITBUTTON DROPDOWNBUTTONGRID TREEVIEWBUTTON",
	"link": "LINK",
	"checkBox": "CHECKBOX SWITCH",
	"radioButton": "RADIOBUTTON",
	"menuItem": "MENUITEM CHECKMENUITEM RADIOMENUITEM",
	"tab": "TAB",
	EDIT: "EDITABLETEXT PASSWORDEDIT RICHEDIT",
	"comboBox": "COMBOBOX DROPLIST",
	"listItem": "LISTITEM TREEVIEWITEM DATAITEM",
	HEADING: "HEADING HEADING1 HEADING2 HEADING3 HEADING4 HEADING5 HEADING6",
	"other": "SLIDER SPINBUTTON",
}
_KIND_OF_ROLE = {role: kind for kind, roles in KINDS.items() for role in roles.split()}
# A heading is not something to press, but often has the same text as a button near it.
_ANY_KINDS = tuple(kind for kind in KINDS if kind != HEADING)
# In a document, a list item contains the links and buttons, so it would always come first.
_ANY_IN_DOCUMENT = tuple(kind for kind in _ANY_KINDS if kind not in ("listItem", "other"))

# In a document, these show their value, so the name has to come from the object.
_VALUE_KINDS = ("checkBox", "radioButton", EDIT, "comboBox")
# The keys that press a control that has no default action. The others only take the focus.
_KEYS = {
	"button": "space",
	"checkBox": "space",
	"radioButton": "space",
	"tab": "space",
	"link": "enter",
	"menuItem": "enter",
	"listItem": "enter",
	HEADING: "enter",
}

_FOCUS_TIMEOUT_S = 1.0
_ACT_TIMEOUT_S = 5.0
# After this long, a press through UI Automation is taken to have opened a dialog: some programs
# only answer when it is closed.
_PRESS_ANSWER_S = 2.0


# ---------------------------------------------------------------------------
# What to look for
# ---------------------------------------------------------------------------
def match_field() -> Field:
	return Field(
		"match",
		# Translators: how the name of a control is compared with the text the user typed.
		_("&Match"),
		"choice",
		choices=[
			# Translators: a way to compare a name: the text is somewhere in the name.
			(CONTAINS, _("Name contains the text")),
			# Translators: a way to compare a name: the whole name is the same as the text.
			(EXACT, _("Name is exactly the text")),
			# Translators: a way to compare a name: it begins with the text.
			(STARTS, _("Name starts with the text")),
		],
		default=CONTAINS,
		more=True,
	)


def kind_field() -> Field:
	return Field(
		"type",
		# Translators: the type of control to find, such as a button.
		_("&Type"),
		"choice",
		choices=[
			# Translators: a type of control to find: every type.
			(ANY, pgettext("type of control", "Any")),
			# Translators: a type of control to find.
			("button", pgettext("type of control", "Button")),
			# Translators: a type of control to find.
			("link", pgettext("type of control", "Link")),
			# Translators: a type of control to find.
			("checkBox", pgettext("type of control", "Check box")),
			# Translators: a type of control to find.
			("radioButton", pgettext("type of control", "Radio button")),
			# Translators: a type of control to find.
			("menuItem", pgettext("type of control", "Menu item")),
			# Translators: a type of control to find: a tab, as in a dialog with several pages.
			("tab", pgettext("type of control", "Tab")),
			# Translators: a type of control to find.
			(EDIT, pgettext("type of control", "Edit field")),
			# Translators: a type of control to find.
			("comboBox", pgettext("type of control", "Combo box")),
			# Translators: a type of control to find: an item of a list or tree.
			("listItem", pgettext("type of control", "List or tree item")),
			# Translators: a type of control to find.
			(HEADING, pgettext("type of control", "Heading")),
		],
		default=ANY,
	)


def comparable(text: str) -> str:
	"""``text`` without what makes no difference when names are compared: case, accents, vowel
	marks, repeated spaces and invisible characters such as direction marks."""
	# Here, because outline imports the actions: at the top it would be a circle.
	from ...outline import search_key

	visible = "".join(ch for ch in text if unicodedata.category(ch) != "Cf")
	return " ".join(search_key(visible).split())


def matcher(wanted: str, how: str = CONTAINS) -> Callable[[str], bool]:
	"""A function that tells whether a text matches."""
	wanted = comparable(wanted)
	if how == EXACT:
		return lambda text: comparable(text) == wanted
	if how == STARTS:
		return lambda text: comparable(text).startswith(wanted)
	return lambda text: wanted in comparable(text)


@dataclass
class Search:
	"""What to look for in one look at the screen, and how far it has got."""

	matches: Callable[[str], bool]
	kind: str = ANY
	number: int = 1
	#: Whether a control that is unavailable (greyed out) counts.
	unavailable_too: bool = False
	#: Whether an unavailable one was passed over.
	saw_unavailable: bool = False

	def kinds(self, everything: tuple = _ANY_KINDS) -> tuple:
		return everything if self.kind == ANY else (self.kind,)

	def accepts(self, enabled: bool) -> bool:
		"""Count a control that matches. Returns whether it is the wanted one."""
		if not enabled and not self.unavailable_too:
			self.saw_unavailable = True
			return False
		self.number -= 1
		return self.number <= 0


# ---------------------------------------------------------------------------
# What was found
# ---------------------------------------------------------------------------
class ObjectControl:
	"""A control known by its NVDA object, or by its place in a document. Only the main thread
	touches the object, and ``release`` has to be called in the end."""

	def __init__(self, name: str, kind: str, window: int, obj, item=None) -> None:
		self.name = name
		self._kind = kind
		self._window = window
		self._held = {"obj": obj, "item": item}

	def press(self, ctx) -> None:
		if self._kind == EDIT:
			self.focus(ctx)
		else:
			self._run(ctx, self._press())

	def focus(self, ctx) -> None:
		self._run(ctx, self._focus())
		ctx.focus_moved()

	def release(self, ctx) -> None:
		ctx.run_on_main(self._held.clear)

	def _run(self, ctx, steps: Iterator) -> None:
		for _nothing in in_slices(ctx, steps, _ACT_TIMEOUT_S, self._window):
			pass

	def _press(self) -> Iterator:
		obj = self._held["obj"]
		if self._kind == HEADING and self._held["item"]:
			# What NVDA activates there: usually the link in the heading.
			obj = self._held["item"].textInfo.NVDAObjectAtStart or obj
		if _do_default_action(obj, self._window):
			return
		if not has_state(obj, "FOCUSABLE"):
			raise _cannot_be_pressed()
		yield from self._focus(obj)
		key = _KEYS.get(self._kind)
		if key:
			if not _has_focus(obj):
				raise _cannot_be_pressed()
			_send_key(key)

	def _focus(self, obj=None) -> Iterator:
		"""Move the focus, and in a document also the browse cursor, to the control."""
		import api

		obj, item = obj or self._held["obj"], self._held["item"]
		if item:
			item.moveTo()
		if not has_state(obj, "FOCUSABLE"):
			if item:
				return
			raise _cannot_take_focus()
		before = api.getFocusObject()
		if _has_focus(obj):
			return
		obj.setFocus()
		deadline = time.monotonic() + _FOCUS_TIMEOUT_S
		# Some controls hand the focus on, such as a list to its selected item.
		while not _has_focus(obj) and api.getFocusObject() is before:
			if time.monotonic() >= deadline:
				raise _cannot_take_focus()
			yield None


class _UiaResult:
	"""A control that was found through UI Automation."""

	def __init__(self, automation, control, window: int) -> None:
		self.name = one_line(control.name)
		self._automation = automation
		self._control = control
		self._window = window

	def press(self, ctx) -> None:
		ctx.call_on_main(check_window, self._window)
		ctx.check_cancelled()
		if self._control.kind != EDIT:
			try:
				if self._call(ctx, lambda abandoned: self._automation.press(self._control), _PRESS_ANSWER_S):
					return
			except TimeoutError:
				return
		self.focus(ctx)
		key = _KEYS.get(self._control.kind)
		if key:
			if not self._call(
				ctx, lambda abandoned: self._automation.has_focus(self._control), _ACT_TIMEOUT_S
			):
				raise _cannot_be_pressed()
			ctx.call_on_main(check_window, self._window)
			ctx.check_cancelled()
			ctx.call_on_main(_send_key, key)

	def focus(self, ctx) -> None:
		def _move(abandoned) -> bool:
			return self._automation.focus(self._control, abandoned)

		try:
			moved = self._call(ctx, _move, _ACT_TIMEOUT_S)
		except TimeoutError:
			raise NotResponding() from None
		if not moved:
			raise _cannot_take_focus()
		ctx.focus_moved()

	def release(self, ctx) -> None:
		pass

	def _call(self, ctx, fn: Callable, timeout: float) -> Any:
		from comtypes import COMError

		try:
			return call_in_thread(ctx, fn, timeout)
		except COMError:
			raise _cannot_be_pressed() from None


# These do not repeat the full name, because it comes from the screen.
def _cannot_be_pressed() -> RuntimeError:
	# Translators: error when a control was found but does not react.
	return RuntimeError(_("The control was found, but it cannot be pressed."))


def _cannot_take_focus() -> RuntimeError:
	# Translators: error when a control was found but the focus could not be moved to it.
	return RuntimeError(_("The control was found, but the focus cannot be moved to it."))


def _do_default_action(obj, window: int) -> bool:
	"""Returns False if the control has no default action. Main thread."""
	import winUser

	try:
		has_action = bool(obj.getActionName())
	except Exception:
		has_action = False
	try:
		obj.doAction()
		return True
	except Exception as e:
		# NVDA reports a call that was cut off in the same way as a missing action. If the press
		# has opened a dialog, some programs only answer when it is closed.
		if winUser.getForegroundWindow() != window:
			return True
		if has_action or not isinstance(e, NotImplementedError):
			# It may have had an effect, so do not press again with a key.
			raise _cannot_be_pressed() from None
		return False


def _has_focus(obj) -> bool:
	import api

	return api.getFocusObject() == obj or has_state(obj, "FOCUSED")


def _send_key(name: str) -> None:
	from ._keystrokes import gesture_from_name

	gesture_from_name(name).send()


# ---------------------------------------------------------------------------
# Looking
# ---------------------------------------------------------------------------
def find_control(ctx, search: Search) -> Optional[Any]:
	"""Look once at the window or page the user is in. Returns the control, which has ``name``,
	``press(ctx)``, ``focus(ctx)`` and ``release(ctx)``, or None. Raises Interrupted if it could
	not look everywhere."""
	window = window_in_front(ctx)
	windows = ctx.call_on_main(_uia_windows, window)
	if windows:
		found, control = _find_with_uia(ctx, search, windows)
		if found:
			return control
	with closing(in_slices(ctx, _look(search, window), LONGEST_LOOK_S, window)) as controls:
		return next(controls, None)


def _uia_windows(window: int) -> list[int]:
	"""The windows to search through UI Automation, or none. Main thread."""
	return uia_windows(window) if page_or_browse_document() is None else []


def _find_with_uia(ctx, search: Search, windows: list[int]) -> tuple[bool, Any]:
	"""(whether the search could be carried out, the control or None)."""
	automation = nvda_automation()
	if automation is None:
		return False, None
	from comtypes import COMError

	# A search that fails half way must not count what the next one finds again.
	number = search.number

	def _find(abandoned):
		return automation.find(
			windows, search.kinds(), search.matches, lambda c: search.accepts(c.enabled), abandoned
		)

	try:
		control = call_in_thread(ctx, _find, LONGEST_LOOK_S)
	except TimeoutError:
		raise NotResponding() from None
	except COMError:
		search.number = number
		return False, None
	return True, control and _UiaResult(automation, control, windows[-1])


def _look(search: Search, window: int) -> Iterator:
	"""Yields the wanted control, or only None. Main thread."""
	document = page_or_browse_document()
	if document is None:
		yield from _among_objects(search, window, window_objects(window, is_content))
		return
	try:
		yield from _in_document(search, window, document)
	except NotImplementedError:
		# Quick navigation does not know this type of control here.
		yield from _among_objects(search, window, walk(document.rootNVDAObject, is_content))


def _among_objects(search: Search, window: int, objects: Iterator) -> Iterator:
	kinds = search.kinds()
	for obj in objects:
		yield None
		kind = _KIND_OF_ROLE.get(role_name(obj))
		if kind not in kinds or not search.matches(name := _text(ask(obj, "name"))):
			continue
		if has_state(obj, "INVISIBLE") or (has_state(obj, "OFFSCREEN") and not _can_scroll_to(obj)):
			continue
		if search.accepts(not has_state(obj, "UNAVAILABLE")):
			yield ObjectControl(one_line(name), kind, window, obj)
			return


def _in_document(search: Search, window: int, document) -> Iterator:
	for found in _quick_nav_items(document, search.kinds(_ANY_IN_DOCUMENT)):
		yield None
		if found is None:
			continue
		kind, item = found
		name = "" if kind in _VALUE_KINDS else _text(item.textInfo.text).strip()
		obj = None
		if not name:
			obj = item.obj
			name = _text(ask(obj, "name"))
		if not search.matches(name):
			continue
		obj = obj or item.obj
		if not obj or has_state(obj, "INVISIBLE"):
			continue
		if search.accepts(not has_state(obj, "UNAVAILABLE")):
			yield ObjectControl(one_line(name), kind, window, obj, item)
			return


def _quick_nav_items(document, kinds: tuple) -> Iterator:
	"""``(kind, item)`` of the controls in a document in reading order, with None in between.
	Raises NotImplementedError if the document supports none of ``kinds``."""
	upcoming = []  # [kind, iterator, its next item]
	supported = False
	for kind in kinds:
		try:
			items = iter(document._iterNodesByType(kind))
			item = next(items, None)
		except NotImplementedError:
			continue
		supported = True
		if item:
			upcoming.append([kind, items, item])
		yield None  # going through a long page for one type takes a moment
	if not supported:
		raise NotImplementedError
	previous = None
	while upcoming:
		first = upcoming[0]
		for other in upcoming[1:]:
			if other[2] < first[2]:
				first = other
		kind, items, item = first
		# Some controls belong to two types, such as a button that opens a menu.
		if previous is None or not _same_place(previous, item):
			yield kind, item
		previous = item
		first[2] = next(items, None)
		if not first[2]:
			upcoming.remove(first)
		yield None


def _same_place(one, other) -> bool:
	return all(
		one.textInfo.compareEndPoints(other.textInfo, which) == 0 for which in ("startToStart", "endToEnd")
	)


def _can_scroll_to(obj) -> bool:
	"""Whether an object that is off the screen comes into view when it gets the focus. If not, it
	is usually on a page or in a panel that is not shown."""
	from ._uia import can_scroll_to

	# Only objects of web content have attributes of IAccessible2.
	return bool(ask(obj, "IA2Attributes")) or can_scroll_to(ask(obj, "UIAElement"))


def _text(value: Any) -> str:
	return value if isinstance(value, str) else ""


def one_line(name: str) -> str:
	return " ".join(name.split())
