# -*- coding: UTF-8 -*-
# Keycubes - shared helper for actions that ask the user something (not an action).
#
# The dialog runs on NVDA's main thread while the workflow's own thread waits, so NVDA
# itself is never blocked.

from __future__ import annotations

import contextlib
import threading
import time
from typing import Any, Callable, Iterator, Optional

from ...focus_settling import LONGEST_WAIT_S, SETTLED_S, has_nvda_focus
from ...translation import _
from ._questions import LIST, NO, YES, YES_NO, Form, Question

# Translators: what an action is doing, in the list of running workflows, as in "My workflow: waiting until the window is
# closed, 5 seconds".
WAITING = _("waiting until the window is closed")

# A longer question does not fit in a title bar.
_MAX_TITLE_LENGTH = 100


def dialog_title(ctx) -> str:
	"""The title of a dialog whose text is in its body: the workflow it belongs to."""
	# Translators: title of a dialog of a workflow that has no name.
	return ctx.workflow_name or _("Keycubes")


def question_texts(ctx, question: str) -> tuple[str, str]:
	"""The body text and the title of a dialog that asks a question.

	The question is the title, so it is the first thing NVDA says. It is not repeated in the
	body, or NVDA would say it twice. A long one goes in the body instead.
	"""
	question = question.strip()
	if len(question) <= _MAX_TITLE_LENGTH and len(question.splitlines()) == 1:
		return "", question
	return question, dialog_title(ctx)


def ask(ctx, question: Question) -> str:
	"""Ask one question in a dialog of its own, and return the answer. Cancelling ends the workflow,
	whatever the type of the question is: going on would give the next action an earlier result instead
	of an answer, or take Escape for a No that nobody meant."""
	answer = (_ask_yes_or_no if question.kind == YES_NO else _ask_in_a_field)(ctx, question)
	if answer is None:
		ctx.cancel()
	return answer


def choose(ctx, question: str, items: list[str]) -> int:
	"""Ask the user to choose one of ``items``, and return its index. Cancelling ends the workflow."""
	indexes = [str(index) for index in range(len(items))]
	return int(ask(ctx, Question({"question": question, "kind": LIST}, str, items, indexes)))


def _ask_yes_or_no(ctx, question: Question) -> Optional[str]:
	from gui.message import DefaultButtonSet, MessageDialog, ReturnCode

	return show_modal(
		ctx,
		lambda parent: MessageDialog(parent, question.text, dialog_title(ctx), buttons=DefaultButtonSet.YES_NO_CANCEL),
		lambda dialog, answer: {ReturnCode.YES: YES, ReturnCode.NO: NO}.get(answer),
	)


def _ask_in_a_field(ctx, question: Question) -> Optional[str]:
	import wx

	text, title = question_texts(ctx, question.text)

	def create(parent):
		from ...questions_dialog import QuestionsDialog

		return QuestionsDialog(parent, title, Form(ctx, [question]), text)

	return show_modal(ctx, create, lambda dialog, answer: dialog.answers()[0] if answer == wx.ID_OK else None)


def show_modal(ctx, create: Callable[[Any], Any], read: Callable[[Any, int], Any]) -> Any:
	"""Show a dialog and return ``read(dialog, result_id)``.

	``create(parent)`` builds the wx dialog. Both callables run on the main thread; an
	exception in either is raised here. If the user stops the workflow while the dialog
	is open, the dialog is closed as if cancelled.
	"""
	shown: list = []

	def _show() -> Any:
		import gui

		dialog = create(gui.mainFrame)
		shown.append(dialog)
		try:
			with nvda_in_front():
				try:
					return read(dialog, dialog.ShowModal())
				finally:
					shown.clear()
		finally:
			if dialog:  # NVDA's message dialogs destroy themselves
				dialog.Destroy()

	def _close() -> None:
		if shown and shown[0] and shown[0].IsModal():
			# Not EndModal: NVDA's message dialogs would stay in NVDA's list of open
			# dialogs, which keeps it from exiting.
			shown[0].Close(True)

	result, window = run_on_screen(ctx, _show, _close)
	wait_for_window(ctx, window)
	return result


@contextlib.contextmanager
def nvda_in_front() -> Iterator[Any]:
	"""For opening modal windows; gives their parent. Without this they can open behind the
	application the user is working in. Main thread only."""
	import gui

	gui.mainFrame.prePopup()  # lets NVDA's hidden main window take the foreground
	try:
		yield gui.mainFrame
	finally:
		gui.mainFrame.postPopup()


def run_on_screen(ctx, show: Callable[[], Any], close: Callable[[], None]) -> tuple[Any, Any]:
	"""Call ``show()``, which opens modal windows, on the main thread, and wait for it. Returns its
	result, and the window that was in front before. An exception in it is raised here.

	If the user stops the workflow meanwhile, ``close()`` is called on the main thread to end the
	windows, and nobody waits for the result any more.
	"""
	import winUser
	import wx

	done = threading.Event()
	box: dict = {}

	def _run() -> None:
		try:
			box["window"] = winUser.getForegroundWindow()
			box["result"] = show()
		except BaseException as e:  # also the end of the workflow, if show() cancels it
			box["error"] = e
		finally:
			done.set()

	# CallAfter rather than the event queue: a modal dialog started from inside the
	# queue would keep every later queued function (speech included) waiting.
	wx.CallAfter(_run)
	try:
		ctx.wait_for(done)
	except BaseException:
		wx.CallAfter(close)
		raise
	if "error" in box:
		raise box["error"]
	return box["result"], box["window"]


def wait_for_window(ctx, window, timeout: float = LONGEST_WAIT_S) -> None:
	"""Wait briefly until ``window`` is in front again and NVDA knows it.

	The next action often types into it. And when NVDA learns about the focus, it stops
	speaking, so a message spoken before that would be cut off. Gives up quietly: the window
	may be gone.
	"""
	if not window:
		return
	deadline = time.monotonic() + timeout
	settled_since = None
	while (now := time.monotonic()) < deadline:
		try:
			settled = ctx.call_on_main(has_nvda_focus, window)
		except OSError:  # NVDA is too busy, or a window has just closed
			settled = False
		if not settled:
			settled_since = None
		elif settled_since is None:
			settled_since = now
		elif now - settled_since >= SETTLED_S:
			break
		ctx.sleep(0.02)
	ctx.focus_moved()
