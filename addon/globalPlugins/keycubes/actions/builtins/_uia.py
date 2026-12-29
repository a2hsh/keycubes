# -*- coding: UTF-8 -*-
# Keycubes - shared helper: finds, presses and reads controls through UI Automation (not an action).
#
# In windows that NVDA reads through UI Automation, one call can search the whole window, which is
# much faster than visiting NVDA's objects one by one. Such a call cannot be interrupted. So it
# runs in a helper thread, and NVDA's main thread is not involved at all. UI Automation's own
# objects can be used from any thread, unlike NVDA's. The helper threads belong to the
# multithreaded COM apartment, which exists as long as NVDA's own UI Automation thread does.

from __future__ import annotations

import threading
import time
from typing import Any, Callable, Iterable, Optional

from ._screen import Transcript

# Constants of UI Automation (UIAutomationClient.h).
_SCOPE_DESCENDANTS = 4
_HAS_FOCUS, _FOCUSABLE = 30008, 30009
_CONTROL_TYPE, _NAME, _ENABLED, _PASSWORD, _OFFSCREEN = 30003, 30005, 30010, 30019, 30022
_CAN_SCROLL_TO, _VALUE, _HEADING_LEVEL = 30035, 30045, 30173
_HEADING_LEVELS = range(80051, 80060)
_TEXT_PATTERN = 10014
_BUTTON, _MENU_BAR, _THUMB = 50000, 50010, 50027
_FRAME_TYPES = (50014, 50037)  # scroll bar and title bar
_EDIT, _DOCUMENT = 50004, 50030

#: The control types of each kind of control in ``_controls.KINDS``. Headings have none.
CONTROL_TYPES = {
	"button": (_BUTTON, 50031),
	"link": (50005,),
	"checkBox": (50002,),
	"radioButton": (50013,),
	"menuItem": (50011,),
	"tab": (50019,),
	"edit": (_EDIT, _DOCUMENT),
	"comboBox": (50003,),
	"listItem": (50007, 50024, 50029),
	"other": (50015, 50016),  # slider and spinner
}
_KIND_OF_TYPE = {number: kind for kind, numbers in CONTROL_TYPES.items() for number in numbers}

# How to carry out the default action: pattern, its interface and the method, in this order.
_ACTIONS = (
	(10000, "IUIAutomationInvokePattern", "Invoke"),
	(10015, "IUIAutomationTogglePattern", "Toggle"),
	(10010, "IUIAutomationSelectionItemPattern", "Select"),
)
_EXPAND_COLLAPSE_PATTERN = 10005
_COLLAPSED = 0
_FOCUS_TIMEOUT_S = 1.0
# The most text to take from one text field.
_MAX_TEXT = 1_000_000


class UiaControl:
	"""A control that was found. ``kind`` is a key of ``CONTROL_TYPES`` or "heading"."""

	def __init__(self, element, name: str, kind: str, enabled: bool) -> None:
		self.element = element
		self.name = name
		self.kind = kind
		self.enabled = enabled


class Automation:
	"""``interfaces`` has the interfaces of UI Automation: NVDA's module ``UIAHandler``."""

	def __init__(self, interfaces, client) -> None:
		self._interfaces = interfaces
		self._client = client

	def find(
		self,
		windows: Iterable[int],
		kinds: Iterable[str],
		matches: Callable[[str], bool],
		accepts: Callable[[UiaControl], bool],
		abandoned: threading.Event,
	) -> Optional[UiaControl]:
		"""The first control of one of ``kinds``, in reading order, whose name ``matches`` and that
		``accepts`` takes."""
		kinds = tuple(kinds)
		conditions = [
			self._client.CreatePropertyCondition(_CONTROL_TYPE, number)
			for kind in kinds
			for number in CONTROL_TYPES.get(kind, ())
		]
		if "heading" in kinds:
			conditions += [self._client.CreatePropertyCondition(_HEADING_LEVEL, n) for n in _HEADING_LEVELS]
		condition = conditions[0]
		for other in conditions[1:]:
			condition = self._client.CreateOrCondition(condition, other)
		for window in windows:
			for element in self._all(window, condition, (_ENABLED, _CAN_SCROLL_TO), abandoned):
				name = element.CachedName or ""
				if not matches(name):
					continue
				if element.CachedIsOffscreen and not element.GetCachedPropertyValue(_CAN_SCROLL_TO):
					continue
				kind = (
					"heading" if kinds == ("heading",) else _KIND_OF_TYPE.get(element.CachedControlType, "")
				)
				control = UiaControl(element, name, kind, bool(element.CachedIsEnabled))
				if not self._belongs_to_frame(element) and accepts(control):
					return control
		return None

	def lines(self, windows: Iterable[int], abandoned: threading.Event) -> list[str]:
		"""Everything there is to read in the windows."""
		transcript = Transcript()
		lines: list[str] = []
		for window in windows:
			title = self._client.ElementFromHandle(window).CurrentName
			lines += transcript.new_lines([title], False)
			for element in self._all(
				window, self._client.ControlViewCondition, (_PASSWORD, _VALUE), abandoned
			):
				if element.CachedIsOffscreen or self._belongs_to_frame(element):
					continue
				texts = [element.CachedName]
				if not element.CachedIsPassword:
					texts.append(element.GetCachedPropertyValue(_VALUE) or self._field_text(element))
				is_control = _KIND_OF_TYPE.get(element.CachedControlType, "edit") != "edit"
				lines += transcript.new_lines(texts, is_control)
		return lines

	def press(self, control: UiaControl) -> bool:
		"""Carry out the default action. Returns False if the control has none."""
		for pattern_id, interface, method in _ACTIONS:
			pattern = self._pattern(control.element, pattern_id, interface)
			if pattern:
				getattr(pattern, method)()
				return True
		pattern = self._pattern(
			control.element, _EXPAND_COLLAPSE_PATTERN, "IUIAutomationExpandCollapsePattern"
		)
		if not pattern:
			return False
		if pattern.CurrentExpandCollapseState == _COLLAPSED:
			pattern.Expand()
		else:
			pattern.Collapse()
		return True

	def focus(self, control: UiaControl, abandoned: threading.Event) -> bool:
		"""Move the focus to the control. Returns whether it moved: some controls hand it on, such
		as a combo box to the field in it."""
		if not control.element.GetCurrentPropertyValue(_FOCUSABLE):
			return False
		before = self._client.GetFocusedElement()
		control.element.SetFocus()
		deadline = time.monotonic() + _FOCUS_TIMEOUT_S
		while not self.has_focus(control):
			if not self._client.CompareElements(before, self._client.GetFocusedElement()):
				return True
			if time.monotonic() >= deadline or abandoned.wait(0.03):
				return False
		return True

	def has_focus(self, control: UiaControl) -> bool:
		return bool(control.element.GetCurrentPropertyValue(_HAS_FOCUS))

	def _all(self, window: int, condition, properties: Iterable[int], abandoned: threading.Event) -> Iterable:
		request = self._client.CreateCacheRequest()
		for number in (_CONTROL_TYPE, _NAME, _OFFSCREEN, *properties):
			request.AddProperty(number)
		root = self._client.ElementFromHandle(window)
		found = root.FindAllBuildCache(_SCOPE_DESCENDANTS, condition, request)
		for index in range(found.Length if found else 0):
			if abandoned.is_set():
				return
			yield found.GetElement(index)

	def _belongs_to_frame(self, element) -> bool:
		"""Whether this is a title bar or scroll bar or a part of it. These are not content, and
		"Close" has to find the button in a dialog."""
		control_type = element.CachedControlType
		if control_type in _FRAME_TYPES:
			return True
		if control_type not in (_BUTTON, _MENU_BAR, _THUMB):
			return False
		parent = self._client.ControlViewWalker.GetParentElement(element)
		return bool(parent) and parent.CurrentControlType in _FRAME_TYPES

	def _field_text(self, element) -> str:
		if element.CachedControlType not in (_EDIT, _DOCUMENT):
			return ""
		pattern = self._pattern(element, _TEXT_PATTERN, "IUIAutomationTextPattern")
		return (pattern.DocumentRange.GetText(_MAX_TEXT) or "") if pattern else ""

	def _pattern(self, element, number: int, interface: str) -> Any:
		pattern = element.GetCurrentPattern(number)
		return pattern.QueryInterface(getattr(self._interfaces, interface)) if pattern else None


def nvda_automation() -> Optional[Automation]:
	"""NVDA's connection to UI Automation, or None if it is not running."""
	import UIAHandler

	return Automation(UIAHandler, UIAHandler.handler.clientObject) if UIAHandler.handler else None


def can_scroll_to(element) -> bool:
	"""Whether an element that is off the screen can be scrolled into view."""
	try:
		return element is not None and bool(element.GetCurrentPropertyValue(_CAN_SCROLL_TO))
	except Exception:  # it has just disappeared
		return False
