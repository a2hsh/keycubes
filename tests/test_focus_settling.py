"""Messages after a window has closed: they wait until NVDA has noticed the focus."""

import sys
import types

import pytest


@pytest.fixture
def clock(nvda, monkeypatch):
	"""wx.CallLater and time.monotonic on a clock that only runs in ``run``."""
	from keycubes import focus_settling

	state = types.SimpleNamespace(now=0.0, calls=[], said=[])
	sys.modules["wx"].CallLater = lambda ms, fn: state.calls.append((state.now + ms / 1000, fn))
	monkeypatch.setattr(focus_settling.time, "monotonic", lambda: state.now)

	def run(until):
		while state.calls and state.calls[0][0] <= until:
			state.now, fn = state.calls.pop(0)
			fn()
		state.now = until

	state.run = run
	state.say = lambda **options: focus_settling.when_settled(lambda: state.said.append(state.now), **options)
	yield state
	del sys.modules["wx"].CallLater


def test_waits_until_nvda_has_the_window_in_front(clock, nvda):
	nvda.foreground, nvda.focus_window = 200, 100  # Windows has moved the focus, NVDA does not know yet
	clock.say()
	clock.run(0.5)
	assert not clock.said
	nvda.focus_window = 200
	clock.run(0.55)
	assert not clock.said  # it may change once more
	clock.run(1)
	assert len(clock.said) == 1 and clock.said[0] < 0.75


def test_waits_for_the_window_that_is_closing(clock):
	class Window:
		open = True

		def __bool__(self):  # as wx does for a window that has been destroyed
			return self.open

	window = Window()
	clock.say(closing=window)
	clock.run(0.5)
	assert not clock.said
	window.open = False
	clock.run(1)
	assert clock.said


def test_does_not_wait_forever(clock, nvda):
	nvda.focus_window = 1
	clock.say()
	clock.run(3)
	assert len(clock.said) == 1 and clock.said[0] <= 1.1 and not clock.calls


def test_a_program_that_closes_meanwhile(clock, monkeypatch):
	def gone():
		raise RuntimeError

	monkeypatch.setattr(sys.modules["api"], "getFocusObject", gone)
	clock.say()
	clock.run(3)
	assert len(clock.said) == 1
