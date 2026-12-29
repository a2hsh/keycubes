"""What the user hears about running workflows, and stopping them. The window is in dialogs/check_running.py."""

import gc
import re
import threading
import weakref
from fractions import Fraction

import pytest
from keycubes_helpers import action


@pytest.fixture
def running(engine, monkeypatch):
	from keycubes import running, sounds

	monkeypatch.setattr(sounds, "stop", lambda: False)
	yield running
	engine.cancel_all()


@pytest.fixture
def start(nvda, engine, running):
	"""Start a workflow with these actions, and wait until an action in it waits. Returns the workflow."""
	from keycubes.model import Workflow

	def _start(name, *actions):
		workflow = Workflow(name=name, actions=list(actions), onStart=[], onFinish=[])
		before = len(engine.running())
		engine.run_workflow(workflow)
		nvda.pump_until(lambda: len(engine.running()) > before and _is_waiting(engine.running()[-1]))
		return workflow

	return _start


def _is_waiting(run):
	return bool(run.steps) and run.steps[-1].name == "Wait" and run.steps[-1].status[2] is not None


@pytest.fixture
def pass_time(running, monkeypatch):
	"""Move the clock on which the texts are based."""
	now = running.time.monotonic
	ahead = [0.0]
	monkeypatch.setattr(running, "time", type("Clock", (), {"monotonic": staticmethod(lambda: now() + ahead[0])}))
	return lambda seconds: ahead.__setitem__(0, seconds)


def _wait(minutes=5):
	return action("wait", length=minutes, unit="minutes")


def _loop(*steps, **params):
	loop = action("repeat", **params)
	loop.children = {"body": list(steps)}
	return loop


def _ended(engine, nvda, workflow):
	nvda.pump_until(lambda: not engine.is_running(workflow.id))


# -- what is running ----------------------------------------------------------------
def test_nothing(running):
	assert running.report() == "No workflows are running"
	assert running.stop_all() == "No workflows are running"
	assert not len(running.Rows())


def test_the_time_that_is_left(running, start, pass_time):
	start("Timer", _wait())
	assert running.report() == "Timer: Wait, 5 minutes left"
	pass_time(60.5)
	assert running.report() == "Timer: Wait, 4 minutes left"
	pass_time(299.5)
	assert running.report() == "Timer: Wait, 1 second left"
	pass_time(301)  # the computer is slow
	assert running.report() == "Timer: Wait"


def test_long_times_are_whole_minutes(running, start, pass_time):
	start("Timer", _wait(90))
	pass_time(100)
	assert running.report() == "Timer: Wait, 1 hour, 28 minutes left"


def test_several(running, start):
	start("Timer", _wait(10))
	start("Timer", _wait(5))
	start("", _wait(20))
	assert running.report().splitlines() == [
		"3 workflows are running", "Timer: Wait, 10 minutes left", "Timer: Wait, 5 minutes left",
		"(unnamed): Wait, 20 minutes left",
	]  # fmt: skip


def test_the_round_of_a_loop(running, start):
	inner = _loop(action("conditional", op="isEmpty", subject="custom", expr=""), count=2)
	inner.children["body"][0].children = {"then": [_wait()]}
	start("Sort", _loop(inner, mode="items", items="a\nb\nc"))
	assert running.report() == "Sort: round 1 of 3, round 1 of 2, Wait, 5 minutes left"
	loop = action("while", subject="custom", expr="", op="isEmpty")
	loop.children = {"body": [_wait()]}
	start("Ask", loop)
	assert running.report().splitlines()[-1] == "Ask: round 1, Wait, 5 minutes left"


def test_a_workflow_in_a_workflow(running, start):
	from keycubes import config
	from keycubes.model import Category, Store, Workflow

	inner = Workflow(name="Weather", actions=[_wait()])
	config._store = Store(categories=[Category(name="C", workflows=[inner])])
	start("Morning", action("runSubWorkflow", workflowId=inner.id))
	assert running.report() == "Morning: Weather, Wait, 5 minutes left"


def test_while_the_failure_workflow_runs(running, engine, nvda):
	from keycubes import config
	from keycubes.model import Category, Store, Workflow

	handler = Workflow(name="Tell me", actions=[_wait()], onStart=[])
	failing = Workflow(name="Backup", actions=[action("repeat", count="x")], onStart=[], onFailure=handler.id)
	config._store = Store(categories=[Category(name="C", workflows=[handler, failing])])
	engine.run_workflow(failing)
	nvda.pump_until(lambda: _is_waiting(engine.running()[0]))
	assert running.report() == "Backup: Tell me, Wait, 5 minutes left"


@pytest.fixture
def register(engine):
	"""Registers an action whose ``run`` is the given function, for one test."""
	from keycubes.actions import registry
	from keycubes.actions.base import KeycubesAction

	classes = []

	def _register(run):
		cls = type("Test", (KeycubesAction,), {"id": "test.status", "displayName": "Test", "run": lambda self, ctx, *_: run(ctx)})
		registry.register(cls)
		classes.append(cls)

	yield _register
	for cls in classes:
		registry.unregister(cls)


def test_what_an_action_says(running, engine, nvda, register, pass_time):
	from keycubes.model import Workflow

	go_on, said = threading.Event(), threading.Event()

	def run(ctx):
		for status in (None, ("Copying\nfiles",), ("Copying", 90), ("x" * 200, 5), ()):
			if status is not None:
				ctx.set_status(*status)
			said.set()
			ctx.wait_for(go_on)
			go_on.clear()

	register(run)
	engine.run_workflow(Workflow(name="W", actions=[action("test.status")], onStart=[], onFinish=[]))
	found = []
	for _ in range(5):
		assert said.wait(5)
		pass_time(3)
		found.append(running.report())
		pass_time(0)
		said.clear()
		go_on.set()
	assert found[:3] == ["W: Test, 3 seconds", "W: Copying…, 3 seconds", "W: Copying, 1 minute, 27 seconds left"]
	assert found[3].endswith("x…, 2 seconds left") and len(found[3]) < 110
	assert found[4] == "W: Test, 3 seconds"
	assert not nvda.spoken


def test_what_it_waits_for_is_not_told(running, engine, nvda, monkeypatch):
	from keycubes.model import Workflow

	until = action("wait", until="title", what="a private title", longest=30)
	engine.run_workflow(Workflow(name="W", actions=[until], onStart=[]))
	nvda.pump_until(lambda: "left" in running.report())
	assert re.fullmatch(r"W: Wait until: The window title contains the text, \d+ seconds left", running.report())


# -- the list in the window -----------------------------------------------------------
def _labels(rows):
	return [rows.label(index) for index in range(len(rows))]


def test_the_selected_row_keeps_its_place(running, engine, nvda, start):
	first, second, third = (start(name, _wait()) for name in "ABC")
	rows = running.Rows()
	run = weakref.ref(engine.running()[0])
	engine.cancel(run())
	_ended(engine, nvda, first)
	rows.update(1)
	assert [label[:4] for label in _labels(rows)] == ["A: e", "B: W", "C: W"]
	gc.collect()
	assert run() is None  # only its name is kept
	start("D", _wait())
	engine.cancel(engine.running()[1])
	_ended(engine, nvda, third)
	assert _labels(rows)[2] == "C: ended"  # also before the update
	rows.update(1)
	assert [label[0] for label in _labels(rows)] == ["A", "B", "D"]
	engine.cancel(engine.running()[0])
	_ended(engine, nvda, second)
	rows.update(1)
	assert _labels(rows)[:2] == ["A: ended", "B: ended"]
	rows.update(-1)
	assert [label[0] for label in _labels(rows)] == ["D"]


def test_only_the_selected_one_is_stopped(running, engine, nvda, start):
	for minutes in (1, 2, 3):
		start("Timer", _wait(minutes))
	rows = running.Rows()
	assert rows.stop(1) == ("Timer stopped", 1)
	nvda.pump_until(lambda: len(engine.running()) == 2)
	assert _labels(rows) == ["Timer: Wait, 1 minute left", "Timer: Wait, 3 minutes left"]
	assert rows.stop(1) == ("Timer stopped", 0)
	assert _labels(rows) == ["Timer: Wait, 1 minute left"]
	assert rows.stop(0) == ("Timer stopped", 0) and not len(rows)
	nvda.pump_until(lambda: not engine.running())


def test_stopping_what_has_ended(running, engine, nvda, start):
	"""It does not hit another workflow."""
	first = start("A", _wait())
	start("B", _wait())
	rows = running.Rows()
	engine.cancel(engine.running()[0])
	_ended(engine, nvda, first)
	assert rows.stop(0) == ("A had already ended", 0)
	assert _labels(rows) == ["B: Wait, 5 minutes left"] and not engine.running()[0].cancelled.is_set()


def test_a_run_that_takes_long_to_stop(running, engine, nvda, register):
	from keycubes.model import Workflow

	go_on = threading.Event()
	register(lambda ctx: go_on.wait(5))
	engine.run_workflow(Workflow(name="Slow", actions=[action("test.status")], onStart=[]))
	rows = running.Rows()
	assert rows.stop(0) == ("Slow stopped", 0) and not len(rows)
	rows.update(0)
	assert _labels(rows) == ["Slow: stopping"] == [running.report()]
	go_on.set()
	nvda.pump_until(lambda: not engine.running())


def test_stop_all(running, engine, nvda, start, monkeypatch):
	start("A", _wait())
	assert running.stop_all() == "Workflows stopped"
	nvda.pump_until(lambda: not engine.running())
	monkeypatch.setattr(running.sounds, "stop", lambda: True)
	assert running.stop_all() == ""


# -- what another add-on may pass by mistake ----------------------------------------------------------------
@pytest.mark.parametrize("status", [
	{"percent": "40"}, {"percent": float("nan")}, {"percent": float("inf")}, {"percent": 10**400}, {"percent": [40]},
	{"seconds": "5"}, {"seconds": float("nan")}, {"seconds": float("-inf")}, {"seconds": 10**400},
	{"text": 5}, {"text": None}, {"text": b"Copying"},
])  # fmt: skip
def test_a_wrong_status_is_an_error_of_the_action(running, nvda, run, register, status):
	reports = []

	def act(ctx):
		ctx.set_status("Copying", percent=10)
		try:
			ctx.set_status(**status)
		finally:  # the last good one is still there, and Running workflows works
			reports.append(ctx.call_on_main(running.report))
			reports.append(ctx.call_on_main(lambda: running.Rows().label(0)))

	register(act)
	spoken = run([action("test.status")], onStart=[], onFinish=[])
	assert reports == ["Test: Copying, 10 percent"] * 2
	assert len(spoken) == 1 and "Test" in spoken[0] and "must be a" in spoken[0]


@pytest.mark.parametrize(("status", "expected"), [
	({"percent": 40.9}, "40 percent"),
	({"percent": -3}, "0 percent"),
	({"percent": 250}, "100 percent"),
	({"percent": 1e308}, "100 percent"),
	({"percent": Fraction(1, 2)}, "0 percent"),
	({"seconds": 90}, "1 minute, 30 seconds left"),
	({"seconds": -5}, ""),
	({"seconds": 1e308}, "…"),
])  # fmt: skip
def test_any_number_is_a_possible_status(running, nvda, run, register, status, expected):
	reports = []

	def act(ctx):
		ctx.set_status("Copying", **status)
		reports.append(ctx.call_on_main(running.report))

	register(act)
	assert not run([action("test.status")], onStart=[], onFinish=[])
	assert reports[0].startswith("Test: Copying") and reports[0].endswith(expected or "Copying")
