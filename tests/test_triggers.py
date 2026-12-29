"""Automatic triggers: when they fire and, more importantly, when they do not."""

import time
import types

import pytest


@pytest.fixture
def manager(nvda, monkeypatch):
	from keycubes import config, triggers
	from keycubes.model import Category, Store, Workflow

	fired, starts = [], []

	def _make(trigger, enabled=True, **params):
		workflow = Workflow(name="W", enabled=enabled, triggerType=trigger, triggerParams=params)
		config._store = Store(categories=[Category(name="C", workflows=[workflow])])
		instance = triggers.TriggerManager(lambda wf, **start: (fired.append(wf.name), starts.append(start)))
		instance.start()
		# Nobody can be idle for longer than the computer has been on, which may be only minutes.
		instance._awakeSince = -86400.0
		instance.fired, instance.starts = fired, starts
		return instance

	return _make


def _switch_profile(*names):
	import config

	config.conf.profiles = [types.SimpleNamespace(name=n) for n in (None, *names)]
	config.post_configProfileSwitch.notify(prevConf={})


@pytest.mark.parametrize(("minutes", "idle_minutes", "fires"), [(10, 11, 1), (10, 9, 0), (45, 31, 0)])
def test_idle_threshold_is_honoured(manager, monkeypatch, minutes, idle_minutes, fires):
	from keycubes import triggers

	instance = manager("idle", minutes=minutes)
	monkeypatch.setattr(triggers, "_idle_seconds", lambda: idle_minutes * 60)
	instance._onIdlePoll()
	instance._onIdlePoll()  # still the same idle stretch
	assert len(instance.fired) == fires


def test_idle_rearms_after_activity(manager, monkeypatch):
	from keycubes import triggers

	instance = manager("idle", minutes=5)
	for idle in (600, 0, 600):
		monkeypatch.setattr(triggers, "_idle_seconds", lambda idle=idle: idle)
		instance._onIdlePoll()
	assert len(instance.fired) == 2


def test_profile_fires_on_activation_only(manager):
	instance = manager("profileActivation", profile="Word")
	_switch_profile("Word")
	_switch_profile("Word")  # some other change to the profile stack
	assert len(instance.fired) == 1
	_switch_profile()
	_switch_profile("Word")
	assert len(instance.fired) == 2


def test_any_profile_ignores_the_normal_configuration(manager):
	instance = manager("profileActivation", profile="")
	_switch_profile("Word")
	_switch_profile()
	assert len(instance.fired) == 1


def test_interval_timer(manager):
	instance = manager("interval", minutes=5)
	((minutes, timer),) = instance._timers.values()
	assert (minutes, timer.interval) == (5, 300000)
	timer.Notify()
	assert len(instance.fired) == 1


def test_trigger_skips_a_workflow_that_is_still_running(manager, monkeypatch):
	from keycubes import actions

	instance = manager("interval", minutes=5)
	monkeypatch.setattr(actions, "is_running", lambda _id: True)
	next(iter(instance._timers.values()))[1].Notify()
	assert instance.fired == []


def test_disabled_workflow_has_no_timer(manager):
	assert manager("interval", enabled=False, minutes=5)._timers == {}


def test_stop_unregisters_everything(manager):
	import config
	import core

	manager("startup").stop()
	assert config.post_configProfileSwitch.handlers == []
	assert core.postNvdaStartup.handlers == []


@pytest.mark.parametrize(
	("start", "end", "now", "inside"),
	[
		("", "", 12 * 60, True),
		("09:00", "17:00", 17 * 60, False),
		("22:00", "06:00", 23 * 60, True),
		("22:00", "06:00", 12 * 60, False),
		("99:99", "", 0, True),
	],
)
def test_time_window(nvda, monkeypatch, start, end, now, inside):
	from keycubes import triggers

	clock = types.SimpleNamespace(tm_hour=now // 60, tm_min=now % 60)
	monkeypatch.setattr(triggers, "time", types.SimpleNamespace(localtime=lambda: clock, time=time.time))
	assert triggers._in_time_window(start, end) is inside


@pytest.mark.parametrize(
	("text", "days"),
	[("Sun-Thu", {6, 0, 1, 2, 3}), ("mon, Wed", {0, 2}), ("", None), ("nonsense", None)],
)
def test_days(nvda, text, days):
	from keycubes import triggers

	assert triggers._parse_days(text) == days


@pytest.mark.parametrize(
	("since", "now", "days", "due"),
	[
		("08:59:50", "09:00:05", "", True),
		("09:00:05", "09:00:20", "", False),  # already fired
		("03:00:00", "09:08:00", "", True),  # just woken up
		("03:00:00", "11:00:00", "", False),  # hours late
		("08:59:50", "09:00:05", "Sun", False),
		("08:59:50", "09:00:05", "Mon", True),
	],
)
def test_time_of_day(nvda, since, now, days, due):
	import datetime

	from keycubes import triggers

	since, now = (datetime.datetime.fromisoformat("2026-12-28 " + t) for t in (since, now))  # a Monday
	assert bool(triggers._time_due({"time": "09:00", "days": days}, since, now)) is due


def test_time_just_before_midnight(nvda):
	import datetime

	from keycubes import triggers

	since = datetime.datetime(2026, 12, 28, 23, 58, 55)
	now = datetime.datetime(2026, 12, 29, 0, 0, 5)
	assert triggers._time_due({"time": "23:59", "days": "Mon"}, since, now)


def test_clipboard_trigger(manager, nvda, monkeypatch):
	from keycubes import clipboard_watch

	number = [1]
	monkeypatch.setattr(clipboard_watch, "sequence_number", lambda: number[0])
	instance = manager("clipboard")
	timer = instance._pollTimers["clipboard"]
	timer.Notify()
	number[0], nvda.clipboard = 2, "copied"
	timer.Notify()
	timer.Notify()
	assert instance.starts == [{"automatic": True, "copied_text": "copied"}]  # exactly the text that was checked


def test_poll_timers_exist_only_while_needed(manager):
	from keycubes import config

	instance = manager("timeOfDay", time="09:00")
	assert list(instance._pollTimers) == ["timeOfDay"]
	next(config.get_store().iter_workflows())[1].enabled = False
	instance.reconfigure()
	assert instance._pollTimers == {}


def test_a_clock_set_back_does_not_repeat_a_run(manager, monkeypatch):
	import datetime

	from keycubes import triggers

	instance = manager("timeOfDay", time="09:00")
	instance._lastTimePoll = datetime.datetime(2026, 12, 28, 8, 59, 50)
	for clock in ("09:00:05", "08:59:58", "09:00:13"):
		now = datetime.datetime.fromisoformat("2026-12-28 " + clock)
		monkeypatch.setattr(
			triggers.datetime, "datetime", type("Clock", (datetime.datetime,), {"now": classmethod(lambda c, n=now: n)})
		)
		instance._onTimePoll()
	assert len(instance.fired) == 1


def test_adding_another_trigger_does_not_skip_a_due_time(manager):
	import datetime

	from keycubes import config
	from keycubes.model import Workflow

	instance = manager("timeOfDay", time="09:00")
	before = instance._lastTimePoll = datetime.datetime(2026, 12, 28, 8, 59, 50)
	config.get_store().categories[0].workflows.append(Workflow(enabled=True, triggerType="idle"))
	instance.reconfigure()
	assert instance._lastTimePoll == before


def test_idle_ignores_the_workflows_own_input(manager, monkeypatch):
	from keycubes import actions, triggers

	instance = manager("idle", minutes=10)
	clock = [10000.0]
	monkeypatch.setattr(triggers.time, "monotonic", lambda: clock[0])
	instance._lastIdlePoll = clock[0]
	finished = [0.0]
	monkeypatch.setattr(actions, "last_finished", lambda _id: finished[0])
	idle = [660.0]
	monkeypatch.setattr(triggers, "_idle_seconds", lambda: idle[0])
	instance._onIdlePoll()
	assert len(instance.fired) == 1
	finished[0] = clock[0] + 1  # the run pressed a media key, which reset the idle time
	for minute in range(1, 15):
		clock[0] += 60
		idle[0] = minute * 60 - 1.0
		instance._onIdlePoll()
	assert len(instance.fired) == 1


def test_waking_up_does_not_count_as_idle(manager, monkeypatch):
	from keycubes import triggers

	instance = manager("idle", minutes=10)
	clock = [10000.0]
	monkeypatch.setattr(triggers.time, "monotonic", lambda: clock[0])
	instance._lastIdlePoll = clock[0]
	monkeypatch.setattr(triggers, "_idle_seconds", lambda: 8 * 3600)
	clock[0] += 8 * 3600
	instance._onIdlePoll()
	assert instance.fired == []
