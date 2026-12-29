# -*- coding: UTF-8 -*-
# Keycubes - capturing one key press for a workflow's shortcut or global gesture.
#
# Uses the same single capture slot as the leader menu (inputCore.manager._captureFunc;
# see layer.py). The capture function runs on NVDA's winInputHook thread, so it only
# decides what the key press means; the result is delivered on the main thread.
#
# SAFETY: a capture function that stays installed swallows the keyboard. A KeyCapture
# removes itself on the first real key press, on any error, and when cancel() is called.
# The dialog that starts one must cancel it when it closes or loses the foreground.

from __future__ import annotations

import threading
from dataclasses import dataclass
from typing import Callable, Optional

import globalPluginHandler
import inputCore
import keyboardHandler
import scriptHandler
import wx
from logHandler import log

from .keys import display_gesture, display_shortcut, shortcut_from_gesture
from .translation import _

_PACKAGE = __name__.rpartition(".")[0]

# The script the plugin binds workflow gestures to. The manager detects clashes between
# workflows itself, by name, from the data being edited.
_WORKFLOW_SCRIPT = "runBoundWorkflow"

# Virtual-key codes the leader menu acts on before it looks at shortcuts, whether or not
# Shift is held: Enter, Escape, Space, Page Up, Page Down, End, Home, the arrows and F1.
_LEADER_KEYS = frozenset((0x0D, 0x1B, *range(0x20, 0x29), 0x70))
_LEADER_HELP = "shift+/"

_COMMAND_MODIFIERS = {"control", "alt", "windows", "nvda"}
# Keys that type nothing and move nothing, so they are safe to take over on their own.
_STANDALONE_PREFIXES = ("media", "volume", "browser", "launch")


@dataclass(frozen=True)
class Captured:
	"""The outcome of a capture. Exactly one of these holds:

	- ``value`` is set: the shortcut id or gesture id to store. ``command`` then names
	  the NVDA command the gesture already runs, if any.
	- ``refusal`` is set: why this key cannot be used, as a message for the user.
	- neither is set: the user cancelled.
	"""

	value: Optional[str] = None
	command: str = ""
	refusal: str = ""


CANCELLED = Captured()


# ---------------------------------------------------------------------------
# What a key press means
# ---------------------------------------------------------------------------
def _modifiers(gesture) -> set:
	return {name.lower() for name in gesture.modifierNames or []}


def read_shortcut(gesture) -> Captured:
	"""Interpret a key press as a leader-menu shortcut: a key with or without Shift."""
	if gesture.mainKeyName == "escape" or _modifiers(gesture) & _COMMAND_MODIFIERS:
		return CANCELLED
	shortcut = shortcut_from_gesture(gesture)
	if not shortcut:
		# Translators: spoken when the key pressed for a shortcut has no usable name.
		return Captured(refusal=_("This key cannot be used as a shortcut."))
	if gesture.vkCode in _LEADER_KEYS or shortcut == _LEADER_HELP:
		return Captured(
			# Translators: spoken when the key pressed for a shortcut has a fixed role in the menu.
			refusal=_("The Keycubes menu uses {key} itself. Choose another key.").format(
				key=display_shortcut(shortcut),
			),
		)
	return Captured(shortcut)


def _is_own(script) -> bool:
	return getattr(script, "__module__", None) == _PACKAGE


def _description(script) -> str:
	return (getattr(script, "__doc__", None) or "").strip() or scriptHandler.getScriptName(script)


def _own_command(gesture) -> str:
	"""The Keycubes command (such as opening the menu) ``gesture`` belongs to, or ""."""
	scripts = [gesture.script]
	# A default gesture the user has moved elsewhere runs nothing, but the plugin still
	# holds it, so a workflow bound to it would not run either.
	for plugin in globalPluginHandler.runningPlugins:
		if type(plugin).__module__ == _PACKAGE:
			scripts.extend(plugin._gestureMap.get(ident) for ident in gesture.normalizedIdentifiers)
	for script in scripts:
		if _is_own(script) and scriptHandler.getScriptName(script) != _WORKFLOW_SCRIPT:
			return _description(script)
	return ""


def read_gesture(gesture) -> Captured:
	"""Interpret a key press as a global gesture that runs a workflow from anywhere."""
	key = gesture.mainKeyName
	modifiers = _modifiers(gesture)
	if key == "escape" and not modifiers:
		return CANCELLED
	is_function_key = key[:1] == "f" and key[1:].isdigit()
	if not (modifiers & _COMMAND_MODIFIERS or is_function_key or key.startswith(_STANDALONE_PREFIXES)):
		return Captured(
			# Translators: spoken when the keys pressed for a global gesture would block typing.
			refusal=_("A global gesture needs Control, Alt, Windows or NVDA, or must be a function key."),
		)
	# The "kb:" form works in both keyboard layouts; "kb(laptop):" only in one.
	value = next(ident for ident in gesture.normalizedIdentifiers if ident.startswith("kb:"))
	own = _own_command(gesture)
	if own:
		return Captured(
			# Translators: spoken when a gesture is already used by this add-on. {command} describes its use.
			refusal=_("{gesture} is already used by Keycubes itself: {command}").format(
				gesture=display_gesture(value),
				command=own,
			),
		)
	script = gesture.script
	return Captured(value, "" if script is None or _is_own(script) else _description(script))


# ---------------------------------------------------------------------------
# The capture itself
# ---------------------------------------------------------------------------
class KeyCapture:
	"""Captures the next key press and passes ``interpret(gesture)`` to ``on_result``.

	``on_result`` runs on the main thread, once, and only while ``owner`` still exists.
	Command keys pressed while capturing a shortcut cancel it and still do their job, so
	NVDA+Control+F3 and the like always work; when capturing a gesture they are the point.
	"""

	def __init__(self, owner: wx.Window, interpret: Callable, on_result: Callable, *, takes_commands: bool):
		self._owner = owner
		self._interpret = interpret
		self._on_result = on_result
		self._takes_commands = takes_commands
		self._previous = None
		self._active = False
		# Both the input thread (a key press) and the main thread (cancel) can end it.
		self._lock = threading.Lock()
		# One bound method object: a new one is created on every access, and removal
		# below compares identity.
		self._captor = self._capture

	def start(self) -> None:
		self._previous = inputCore.manager._captureFunc
		self._active = True
		inputCore.manager._captureFunc = self._captor

	def _stop(self) -> bool:
		"""Release the keyboard. Returns False if that had already happened."""
		with self._lock:
			was_active, self._active = self._active, False
			if inputCore.manager._captureFunc is self._captor:
				inputCore.manager._captureFunc = self._previous
			return was_active

	def cancel(self) -> None:
		"""Release the keyboard without a result. Safe to call at any time."""
		self._stop()

	def _deliver(self, result: Captured) -> None:
		if self._owner:  # False once wx has destroyed the window
			self._on_result(result)

	def _capture(self, gesture):
		"""Runs on the input thread. False swallows the key; None lets it through."""
		try:
			if not self._active:  # exposed again by another captor that had replaced it
				self._stop()
				return None
			if not isinstance(gesture, keyboardHandler.KeyboardInputGesture):
				return None  # for example, reading the prompt with a braille display
			if gesture.isModifier:
				# A bare Windows or Alt would open a menu before the full combination.
				return False if self._takes_commands else None
			is_command = bool(_modifiers(gesture) & _COMMAND_MODIFIERS)
			result = self._interpret(gesture)
			if self._stop():
				wx.CallAfter(self._deliver, result)
			return None if is_command and not self._takes_commands else False
		except Exception:
			log.error("Keycubes: key capture failed", exc_info=True)
			if self._stop():
				wx.CallAfter(self._deliver, CANCELLED)
			return False
