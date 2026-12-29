# -*- coding: UTF-8 -*-
# Keycubes - setting up what an action lacks, such as a service or a secret, while its workflow waits.
#
# An action raises SetupNeeded instead of an ordinary error. If the user started the workflow, the
# engine then calls ask() here, and runs the action again after the user has set it up.
#
# What makes this more than a question:
#   - The action runs on a worker thread, and the windows belong to the main thread.
#   - Only one workflow asks at a time. An answer also counts for those that waited meanwhile,
#     because several can lack the same thing.
#   - The user may switch to a browser to copy a key. Before the action goes on, the window it is to
#     work on must be in front again, and the key must be gone from the clipboard: otherwise the
#     workflow could read the wrong screen, or send the key to somebody.

from __future__ import annotations

import threading
from typing import Any, Callable

from .translation import _

# How long the user's window may take to come back. Longer than after an ordinary question, because
# the user may have been in another program.
_RETURN_TIMEOUT_S = 3.0
# How often to look for windows that are still open after the workflow was stopped.
_CLOSE_POLL_MS = 30


class SetupNeeded(Exception):
	"""An action cannot run because something is missing that the user can set up at once.

	``message`` is the error for a workflow that must not ask, because it runs by itself.
	``question`` is asked otherwise. If the answer is Yes, ``show(parent)`` is called on the main
	thread. It opens the window for it, and returns whether the action should be tried again.
	"""

	def __init__(self, message: str, question: str, show: Callable[[Any], Any]) -> None:
		super().__init__(message)
		self.question = question
		self.show = show


# Held from before the question until the last window is closed, so it is released on the main thread.
_asking = threading.Lock()
# How many answers there have been, which numbers them.
_answers = 0
# The number of the last answer after which something had been set up.
_last_setup = 0
# What the user did not want to set up: message -> number of the last such answer.
_declined: dict[str, int] = {}


def answers() -> int:
	"""How many answers there have been. Ask before an action starts, for ``since`` in ask()."""
	return _answers


def ask(ctx, error: SetupNeeded, since: int) -> bool:
	"""Let the user set up what an action lacks. Returns when it is time to run the action again:
	True if the user has set it up, False if another workflow has asked for something meanwhile,
	which may or may not be the same.

	``since`` is what answers() returned before the action started. Ends the workflow quietly if
	the user does not want to set it up. Raises RuntimeError if the workflow cannot go on.
	"""
	message = str(error)
	while not _asking.acquire(timeout=0.1):
		ctx.check_cancelled()
	question = None
	try:
		if _declined.get(message, 0) > since:
			ctx.cancel()
		if _last_setup > since:
			return False
		clipboard = _remember_clipboard(ctx)
		question = _Question(ctx.workflow_name, error)
	finally:
		if question is None:
			_asking.release()
	from .actions.builtins._dialogs import run_on_screen

	is_set_up, _front = run_on_screen(ctx, question.ask, question.close)
	if not is_set_up:
		ctx.cancel()
	_bring_back_clipboard(ctx, clipboard)
	_bring_back(ctx, question.window)
	return True


class _Question:
	"""The question and the windows after it. Main thread only, except for the constructor."""

	def __init__(self, workflow_name: str, error: SetupNeeded) -> None:
		self._title = workflow_name
		self._error = error
		self._others: list = []
		self._is_over = False
		#: The window the user was in, or None if that cannot be told.
		self.window: Any = None

	def ask(self) -> bool:
		"""Whether the user has set it up."""
		global _answers, _last_setup
		import winUser

		from .actions.builtins._dialogs import nvda_in_front

		try:
			self._others = _open_dialogs()
			front = winUser.getForegroundWindow()
			if winUser.isWindowVisible(front):  # not NVDA's own hidden one, after its menu was used
				self.window = front
			with nvda_in_front() as parent:
				# Translators: title of a question of a workflow that has no name.
				title = self._title or _("Keycubes")
				is_set_up = _offer(parent, self._error.question, title) and bool(self._error.show(parent))
			_answers += 1
			if is_set_up:
				_last_setup = _answers
			else:
				_declined[str(self._error)] = _answers
			return is_set_up
		finally:
			self._is_over = True
			_asking.release()

	def close(self) -> None:
		"""The workflow was stopped: end the open windows from the innermost out, as if the user had
		cancelled each of them. Others can still open meanwhile, for example an error message."""
		import wx

		if self._is_over:
			return
		opened = [dialog for dialog in _open_dialogs() if dialog not in self._others]
		if opened:
			# Not EndModal: NVDA's message dialogs would stay in NVDA's list of open dialogs.
			opened[-1].Close(True)
		wx.CallLater(_CLOSE_POLL_MS, self.close)


def _remember_clipboard(ctx) -> Any:
	from .actions.builtins import _pasting

	return _pasting.remember(ctx)


def _bring_back_clipboard(ctx, content: Any) -> None:
	from .actions.builtins import _pasting

	_pasting.bring_back(ctx, content)


def _open_dialogs() -> list:
	"""The open modal dialogs in the order in which they were opened."""
	import wx

	return [window for window in wx.GetTopLevelWindows() if isinstance(window, wx.Dialog) and window.IsModal()]


def _offer(parent, question: str, title: str) -> bool:
	from .dialogs import offer

	return offer(parent, question, title)


def _bring_back(ctx, window) -> None:
	"""Make sure that ``window``, which was in front before the question, is there again, and that
	NVDA knows it. Raises RuntimeError if it cannot be brought back."""
	import winUser

	from .actions.builtins._dialogs import wait_for_window

	if not window:
		return

	def activate() -> None:
		if winUser.getForegroundWindow() != window and winUser.isWindow(window):
			winUser.setForegroundWindow(window)

	ctx.call_on_main(activate)
	wait_for_window(ctx, window, _RETURN_TIMEOUT_S)
	if ctx.call_on_main(winUser.getForegroundWindow) != window:
		raise RuntimeError(
			# Translators: error after the user has set up something that a workflow needed. The workflow cannot go
			# on, because it could read or change something in the wrong window.
			_("It is set up, but the window you were in is no longer in front. Start the workflow again there.")
		)
