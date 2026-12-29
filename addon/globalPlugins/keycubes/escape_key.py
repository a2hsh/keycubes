# -*- coding: UTF-8 -*-
# Keycubes - the Escape key ends what an action is waiting for, whatever app has the focus.
#
# The action has no window that could get the key. NVDA asks the handlers of decide_executeGesture about each
# key press before it does anything with it, also in an app in which NVDA sleeps. "No" means that neither NVDA
# nor the app gets the key. Escape on a braille display comes this way too. Keys that go to another computer
# through remote access, and those after "Pass next key through", do not.
#
# SAFETY: this must never block the keyboard, and it cannot:
#   1. The handler refuses nothing but Escape without modifiers, and NVDA takes an error in it for "yes".
#   2. It refuses one press for each wait, even if the thread of the action hangs and the wait never ends.
#   3. It is not in the capture slot, which only one can have. If something else is there, such as the Keycubes
#      menu or input help, Escape belongs to that.
#
# THREADING: the handler runs on NVDA's keyboard hook thread for every key, so it only looks and sets an event.

from __future__ import annotations

import contextlib
import threading
from typing import Iterator

# Those who wait, the latest last. An event is set once Escape was pressed for it.
_waiting: list[threading.Event] = []
# Whether the last press of Escape was refused. While the key stays down, Windows repeats it.
_refused = False
_registered = False


@contextlib.contextmanager
def pressed(ctx) -> Iterator[threading.Event]:
	"""Gives an event that is set when the user presses Escape. The app does not get this press. For the thread of
	a workflow, and only for as long as the user knows that there is something to cancel."""
	ctx.call_on_main(_register)
	event = threading.Event()
	_waiting.append(event)
	try:
		yield event
	finally:
		_waiting.remove(event)


def _register() -> None:
	# Once, and only when it is needed. Up to NVDA 2026.2, a change of the handlers can disturb a key that is
	# pressed at the same moment.
	global _registered
	if not _registered:
		import inputCore

		inputCore.decide_executeGesture.register(_decide)
		_registered = True


def end() -> None:
	"""Leave the keyboard alone, because the plugin ends. Main thread."""
	global _registered
	if _registered:
		import inputCore

		inputCore.decide_executeGesture.unregister(_decide)
		_registered = False


def _decide(gesture) -> bool:
	"""Whether NVDA should go on with a key."""
	global _refused
	if not _waiting and not _refused:
		return True
	import inputCore
	import keyboardHandler
	import winUser

	if not isinstance(gesture, keyboardHandler.KeyboardInputGesture) or gesture.vkCode != winUser.VK_ESCAPE:
		return True
	# NVDA keeps a refused key among these until it is released.
	is_repeated = _refused and (gesture.vkCode, gesture.isExtended) in keyboardHandler.trappedKeys
	if is_repeated:
		return False
	_refused = False
	if gesture.modifierNames or inputCore.manager._captureFunc is not None:
		return True
	for event in reversed(list(_waiting)):
		if not event.is_set():
			_refused = True
			event.set()
			return False
	return True
