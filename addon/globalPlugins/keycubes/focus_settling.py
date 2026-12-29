# -*- coding: UTF-8 -*-
# Keycubes - knowing when NVDA has caught up with the focus.
#
# When a window closes, Windows moves the focus at once. NVDA notices a moment later, and then stops
# what it is saying in order to read where the focus is. A message spoken in between is cut off.
# ui.delayedMessage does not help: its delay is one millisecond.

from __future__ import annotations

import time
from typing import Any, Callable

#: How long to wait for NVDA at most. The focus may never settle, for example in a hanging program.
LONGEST_WAIT_S = 1.0
#: Some programs report the focus twice in a row, so it has to stay the same for this long.
SETTLED_S = 0.1
_POLL_MS = 30


def has_nvda_focus(window: int) -> bool:
	"""Whether NVDA's focus is in the top-level ``window`` and not about to change. Main thread only."""
	import api
	import eventHandler
	import winUser

	focus = api.getFocusObject()
	return (
		winUser.getForegroundWindow() == window
		and focus is not None
		and winUser.getAncestor(focus.windowHandle, winUser.GA_ROOT) == window
		and not eventHandler.isPendingEvents("gainFocus")
	)


def when_settled(fn: Callable[[], Any], closing: Any = None) -> None:
	"""Call ``fn`` on the main thread as soon as NVDA has read the focus, or after LONGEST_WAIT_S.
	Returns at once. ``closing`` is a wx window that has to be gone first."""
	import winUser
	import wx

	deadline = time.monotonic() + LONGEST_WAIT_S
	since: list[float] = []

	def _look() -> None:
		now = time.monotonic()
		try:
			settled = not closing and has_nvda_focus(winUser.getForegroundWindow())
		except Exception:
			settled = False  # the program with the focus has just closed
		if not settled:
			since.clear()
		elif not since:
			since.append(now)
		if now >= deadline or (since and now - since[0] >= SETTLED_S):
			fn()
		else:
			wx.CallLater(_POLL_MS, _look)

	wx.CallLater(_POLL_MS, _look)
