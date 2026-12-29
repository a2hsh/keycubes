# -*- coding: UTF-8 -*-
# Keycubes - shared keystroke parsing for the keyboard actions (not an action).

from __future__ import annotations

import time

from ...translation import _

# How long the user may hold down the keys that started a workflow.
_RELEASE_S = 2.0


def gesture_from_name(name: str):
	"""Build an NVDA keyboard gesture from a name such as ``control+shift+s``.

	NVDA's own ``fromName`` looks single characters up in the active keyboard layout, so
	"control+s" cannot be parsed while an Arabic layout is active. Letters and digits
	have fixed key codes on every layout, so they are resolved here instead.
	"""
	from keyboardHandler import KeyboardInputGesture

	keys: list = []
	try:
		for part in (p.strip() for p in name.split("+")):
			if len(part) == 1 and part.isascii() and part.isalnum():
				keys.append((ord(part.upper()), False))
			else:
				key = KeyboardInputGesture.fromName(part)
				keys.extend(key.modifiers)
				keys.append((key.vkCode, key.isExtended))
	except Exception:
		# Translators: error when the keys that a workflow should press could not be understood. The examples are
		# to be typed like this in every language.
		raise ValueError(_("NVDA does not know these keys. Type them as in control+s or alt+f4.")) from None
	return KeyboardInputGesture(keys[:-1], keys[-1][0], 0, keys[-1][1])


def wait_for_release(ctx) -> None:
	"""Wait until Control, Alt, Shift and Windows are up. A workflow can press keys while the user still holds down
	the gesture that started it, and the app would take them together. Goes on after a moment in any case."""
	import winUser

	keys = (winUser.VK_CONTROL, winUser.VK_MENU, winUser.VK_SHIFT, winUser.VK_LWIN, winUser.VK_RWIN)
	until = time.monotonic() + _RELEASE_S
	while any(winUser.getAsyncKeyState(key) & 0x8000 for key in keys) and time.monotonic() < until:
		ctx.sleep(0.02)
