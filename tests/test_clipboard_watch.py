"""The clipboard trigger's change detection. The real clipboard is never touched."""

import pytest


@pytest.fixture
def clipboard(nvda, monkeypatch):
	import types

	from keycubes import clipboard_watch

	nvda.clipboard = "copied"
	state = types.SimpleNamespace(number=1, text=True, now=1000.0)
	monkeypatch.setattr(clipboard_watch, "time", types.SimpleNamespace(monotonic=lambda: state.now))
	monkeypatch.setattr(clipboard_watch, "sequence_number", lambda: state.number)
	monkeypatch.setattr(clipboard_watch, "has_text", lambda: state.text)
	state.watch = clipboard_watch.ClipboardWatch()
	return state


def test_reports_each_change_once(clipboard):
	assert not clipboard.watch.poll(False)
	clipboard.number = 2
	assert clipboard.watch.poll(False)
	assert not clipboard.watch.poll(False)


def test_ignores_private_and_non_text_content(clipboard, nvda):
	clipboard.number, clipboard.text = 2, False
	assert clipboard.watch.poll(False) is None
	clipboard.text = True  # still the same clipboard change
	assert clipboard.watch.poll(False) is None
	clipboard.number, nvda.clipboard_is_private = 3, True
	assert clipboard.watch.poll(False) is None
	nvda.clipboard_is_private = False
	assert clipboard.watch.poll(False) is None
	clipboard.number = 4
	assert clipboard.watch.poll(False) == "copied"


@pytest.mark.parametrize(("is_private", "found"), [(True, None), (False, "next")])
def test_something_else_is_copied_right_before_the_clipboard_is_opened(clipboard, nvda, monkeypatch, is_private, found):
	"""Until the clipboard is open, a password can take the place of the text that the check was about."""
	import winUser

	real = winUser.openClipboard

	def open_clipboard(window):
		if clipboard.number == 2:
			clipboard.number, nvda.clipboard, nvda.clipboard_is_private = 3, "next", is_private
		return real(window)

	monkeypatch.setattr(winUser, "openClipboard", open_clipboard)
	clipboard.number = 2
	assert clipboard.watch.poll(False) == found
	assert clipboard.watch.poll(False) is None  # that change has been seen


def test_a_busy_clipboard_is_tried_again(clipboard, nvda):
	from keycubes import clipboard_watch

	clipboard.number, nvda.clipboard_busy = 2, 2
	assert [clipboard.watch.poll(False) for _i in range(4)] == [None, None, "copied", None]
	clipboard.number, nvda.clipboard_busy = 3, clipboard_watch._READ_ATTEMPTS
	assert not any(clipboard.watch.poll(False) for _i in range(20))  # it gives up at some time


def test_a_workflow_does_not_retrigger_itself(clipboard):
	clipboard.number = 2
	assert clipboard.watch.poll(False)
	clipboard.watch.started()
	clipboard.number = 3  # it copied something and ended before the next poll
	assert not clipboard.watch.poll(False)
	clipboard.number = 4
	clipboard.now += 3
	assert clipboard.watch.poll(False)


def test_a_workflow_that_copies_late_is_suspended(clipboard):
	runs = 0
	for _i in range(200):  # ten minutes in which every run copies something 3 s later
		clipboard.number += 1
		clipboard.now += 3
		if clipboard.watch.poll(False) and clipboard.watch.started():
			runs += 1
	assert runs <= 30 and clipboard.watch.suspended
	clipboard.now += 61
	assert not clipboard.watch.poll(False)
	clipboard.number += 1
	assert clipboard.watch.poll(False)


def test_changes_during_a_long_run_are_ignored(clipboard):
	for busy, number in ((True, 2), (True, 3), (False, 4)):
		clipboard.number = number
		assert not clipboard.watch.poll(busy)
	clipboard.number = 5
	clipboard.now += 3
	assert clipboard.watch.poll(False)


def test_windows_functions_answer(nvda):
	from keycubes import clipboard_watch

	assert isinstance(clipboard_watch.sequence_number(), int)
