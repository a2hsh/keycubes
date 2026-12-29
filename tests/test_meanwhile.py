"""Do something meanwhile: two blocks at the same time, and what is left of the second one. The editor is in
dialogs/check_meanwhile.py.

The actions of a test wait for each other with events, and not for a time. So a test only takes long if it fails."""

import sys
import threading
import time
import types

import pytest
from keycubes_helpers import action, at_most

# Much longer than any test takes: whoever waits for that has not been stopped.
_LONG_MINUTES = 60


def _meanwhile(main, beside):
	result = action("doMeanwhile")
	result.children = {"do": list(main), "meanwhile": list(beside)}
	return result


def _repeat(count, *steps):
	loop = action("repeat", count=count)
	loop.children = {"body": list(steps)}
	return loop


def _say(text):
	return action("announce", message=text)


def _set(name, value):
	return action("setVariable", name=name, value=value)


def _go(operation, **params):
	return action("stopWorkflow", operation=operation, **params)


def _wait():
	return action("wait", length=_LONG_MINUTES, unit="minutes")


@pytest.fixture
def signals(step):
	"""``signals.set("x")`` and ``signals.wait("x")`` are actions that wait for each other. ``set`` comes after what has
	been spoken before it, and ``set_now`` does not wait for the main thread."""
	events = {}

	def event(name):
		return events.setdefault(name, threading.Event())

	def wait(ctx, name):
		assert ctx.wait_for(event(name), 5), "%s was never set" % name

	return types.SimpleNamespace(
		event=event,
		set=lambda name: step(lambda ctx: ctx.call_on_main(event(name).set)),
		set_now=lambda name: step(lambda ctx: event(name).set()),
		wait=lambda name: step(lambda ctx: wait(ctx, name)),
		meanwhile_is_over=lambda: step(_wait_for_meanwhile),
	)


def _wait_for_meanwhile(ctx):
	"""In Do: until the other block has ended by itself."""
	while any(thread.name == "Keycubes-meanwhile" for thread in threading.enumerate()):
		ctx.sleep(0.005)
	ctx.call_on_main(lambda: None)  # what it has said is spoken before this


@pytest.fixture
def spoken(run, nvda, engine):
	"""Run actions to their end. Returns what was spoken, and makes sure that nothing is left behind."""

	def _spoken(*actions, **fields):
		del nvda.spoken[:]
		started = time.monotonic()
		run(list(actions), **{"onStart": [], "onFinish": ["speak"], **fields})
		assert time.monotonic() - started < at_most(60)  # and not an hour, see _LONG_MINUTES
		assert not engine.running() and not engine._at_end
		assert not [thread for thread in threading.enumerate() if thread.name == "Keycubes-meanwhile"]
		return list(nvda.spoken)

	return _spoken


# -- how the two blocks begin and end ---------------------------------------------------
def test_both_blocks_run_at_the_same_time(signals, spoken):
	main = [signals.set("main"), signals.wait("beside"), _say("main")]
	beside = [signals.wait("main"), signals.set("beside"), _wait()]
	assert spoken(_meanwhile(main, beside), _say("after")) == ["main", "after", "Test done"]


def test_the_end_of_do_ends_a_wait_in_meanwhile(signals, spoken):
	beside = [signals.set("waiting"), _wait(), _say("never")]
	assert spoken(_meanwhile([signals.wait("waiting")], beside), _say("after")) == ["after", "Test done"]


def test_meanwhile_does_not_start_again(signals, spoken):
	assert spoken(_meanwhile([signals.meanwhile_is_over(), _say("main")], [_say("once")])) == ["once", "main", "Test done"]


def test_do_is_done_at_once(spoken, engine):
	"""The other block is anywhere between its start and its end then."""
	beside = [_set("a", "beside"), _repeat(1000, _set("b", "{number}")), _wait()]
	result = spoken(_set("a", "0"), _repeat(50, _meanwhile([action("setVariable", operation="add", name="a")], beside)), _say("{a}{b}"))
	assert result == ["50", "Test done"]


@pytest.mark.parametrize(("main", "beside", "expected"), [
	(["main"], [], ["main"]), ([], ["beside"], []), ([], [], []),
])  # fmt: skip
def test_an_empty_block(spoken, main, beside, expected):
	assert spoken(_meanwhile(map(_say, main), map(_say, beside)), _say("after")) == [*expected, "after", "Test done"]


def test_messages_of_meanwhile_that_nvda_has_not_got_yet_are_dropped(nvda, signals, spoken, step):
	"""The main thread is busy until the other block has ended."""
	busy = threading.Event()

	def block_main_thread(ctx):
		ctx.run_on_main(busy.wait, 5)

	main = [step(block_main_thread), signals.set_now("busy"), signals.wait("said")]
	beside = [signals.wait("busy"), _say("too late"), signals.set_now("said"), _wait()]
	after = step(lambda ctx: busy.set())
	assert spoken(_meanwhile(main, beside), after, _say("after")) == ["after", "Test done"]


# -- the result and the variables ---------------------------------------------------------
def test_what_meanwhile_sees_and_what_stays(signals, spoken, step):
	seen = []
	look = step(lambda ctx: seen.append((ctx.get_var("a"), ctx.previous, ctx.get_var("new"))))
	main = [_set("a", "main"), signals.set("changed"), signals.wait("over"), action("calculate", expression="1+1")]
	beside = [signals.wait("changed"), look, _set("a", "beside"), _set("new", "x"), look, signals.set("over"), _wait()]
	result = spoken(_set("a", "before"), _meanwhile(main, beside), _say("{a}, {previous}, [{new}]"))
	assert result == ["main, 2, []", "Test done"]
	assert seen == [("before", "before", ""), ("beside", "x", "x")]


def test_without_a_result_of_do_the_earlier_one_stays(signals, spoken):
	beside = [_set("x", "beside"), signals.set("over")]
	assert spoken(_set("a", "earlier"), _meanwhile([signals.wait("over")], beside), _say("{previous}")) == ["earlier", "Test done"]


def test_a_loop_around_goes_on_with_its_own_item(signals, spoken):
	"""The variables of a Repeat in Meanwhile are those of that one only."""
	beside = [_repeat(3, _say("{number}")), signals.set("over")]
	assert spoken(_repeat(1, _meanwhile([signals.wait("over"), _say("round {number}")], beside))) == [
		"1", "2", "3", "round 1", "Test done",
	]  # fmt: skip


# -- errors ---------------------------------------------------------------------------------
def _failing(step, **attributes):
	def fail(ctx):
		raise ValueError("no luck")

	return step(fail, **attributes)


def test_an_error_in_meanwhile_ends_only_that(engine, signals, spoken, step):
	from keycubes import history

	beside = [_failing(step), _say("never")]
	assert spoken(_meanwhile([signals.meanwhile_is_over(), _say("main")], beside)) == [
		"Error in test.step: no luck", "main", "Test done",
	]  # fmt: skip
	assert history.entries()[0].result == history.DONE


def test_an_error_in_meanwhile_is_heard_if_do_is_done_right_after_it(nvda, signals, spoken, step):
	busy = threading.Event()
	main = [step(lambda ctx: ctx.run_on_main(busy.wait, 5)), signals.set_now("busy"), signals.wait("failing")]
	fail = step(lambda ctx: (signals.event("failing").set(), 1 / 0))
	result = spoken(_meanwhile(main, [signals.wait("busy"), fail]), step(lambda ctx: busy.set()))
	# If Do was faster, the error is part of what has been stopped.
	assert result in (["Error in test.step: division by zero", "Test done"], ["Test done"])


def test_meanwhile_goes_on_after_an_error_if_the_action_says_so(signals, spoken, step):
	beside = [_failing(step, onError="continue"), _say("on"), signals.set("over")]
	assert spoken(_meanwhile([signals.wait("over")], beside)) == ["Error in test.step: no luck", "on", "Test done"]


def test_an_error_in_do_fails_the_workflow(engine, nvda, signals, spoken, step):
	from keycubes import history

	stopped = threading.Event()

	def notice(ctx):
		signals.event("running").set()
		try:
			ctx.sleep(60)
		finally:
			stopped.set()

	main = [signals.wait("running"), _failing(step)]
	assert spoken(_meanwhile(main, [step(notice)]), _say("never")) == ["Error in test.step: no luck"]
	assert stopped.is_set() and history.entries()[0].result == history.FAILED


def test_the_workflow_goes_on_after_an_error_in_do(signals, spoken, step):
	main = [_failing(step, onError="continue"), _say("main")]
	assert spoken(_meanwhile(main, [_wait()])) == ["Error in test.step: no luck", "main", "Test done"]


def test_no_thread_can_be_started(spoken, monkeypatch, engine):
	class Thread(threading.Thread):
		def start(self):
			if self.name == "Keycubes-meanwhile":
				raise RuntimeError("can't start new thread")
			super().start()

	monkeypatch.setattr(engine.threading, "Thread", Thread)
	(message,) = spoken(_meanwhile([_say("main")], [_say("beside")]))
	assert message == "Error in Do something meanwhile: can't start new thread"


# -- stopping -------------------------------------------------------------------------------
def test_the_stop_command_ends_both(engine, nvda, signals, step):
	from keycubes.model import Workflow

	stopped = []

	def wait(ctx):
		try:
			ctx.sleep(60)
		finally:
			stopped.append(ctx.cancelled)

	actions = [_meanwhile([signals.set("main"), step(wait)], [signals.set("beside"), step(wait)]), _say("never")]
	workflow = Workflow(name="Test", actions=actions, onStart=[])
	engine.run_workflow(workflow)
	nvda.pump_until(lambda: signals.event("main").is_set() and signals.event("beside").is_set())
	assert engine.cancel_all() == 1
	nvda.pump_until(lambda: not engine.running())
	assert stopped == [True, True] and not nvda.spoken


def test_a_run_that_is_stopped_already_stops_its_new_parts(engine):
	run = engine._Run("x")
	part = run.begin_part()
	inner = part.begin_part()
	assert not inner.cancelled.is_set()
	engine.cancel(run)
	assert part.cancelled.is_set() and inner.cancelled.is_set()
	assert run.begin_part().cancelled.is_set() and part.begin_part().whole is run


@pytest.mark.parametrize("stop", ["cancel", "cancel_dialog"])
def test_meanwhile_ends_itself(signals, spoken, step, stop):
	def give_up(ctx):
		signals.event("over").set()
		ctx.cancel()

	end = step(give_up) if stop == "cancel" else _repeat(1, step(give_up))
	assert spoken(_meanwhile([signals.wait("over"), _say("main")], [end, _say("never")])) == ["main", "Test done"]


def test_an_action_that_does_not_notice_the_end(engine, nvda, signals, spoken, step, monkeypatch):
	"""The workflow goes on without it, and what it still does has no effect any more."""
	monkeypatch.setattr(engine, "_PART_END_S", 0.02)
	free, result = threading.Event(), []

	def stubborn(ctx):
		signals.event("busy").set()
		free.wait(5)
		ctx.speak("late")
		try:
			ctx.at_end(result.append, "never")
		except engine.WorkflowCancelled:
			result.append("refused")
			raise

	assert engine._runs == set()
	from keycubes.model import Workflow

	actions = [_meanwhile([signals.wait("busy")], [step(stubborn), _say("never")]), _say("after")]
	workflow = Workflow(name="Test", actions=actions, onStart=[])
	engine.run_workflow(workflow)
	nvda.pump_until(lambda: not engine.running())
	assert nvda.spoken == ["after", "Test done"]
	free.set()
	nvda.pump_until(lambda: result)
	assert result == ["refused"] and nvda.spoken == ["after", "Test done"] and not engine._at_end


def test_what_meanwhile_puts_back_waits_for_the_end_of_the_workflow(nvda, signals, spoken, step):
	log = []
	change = step(lambda ctx: ctx.call_on_main(ctx.at_end, log.append, "back"))
	main = [signals.wait("changed")]
	beside = [change, signals.set("changed")]
	assert spoken(_meanwhile(main, beside), step(lambda ctx: log.append("after"))) == ["Test done"]
	assert log == ["after", "back"]


# -- Stop or go back --------------------------------------------------------------------------
@pytest.mark.parametrize(("operation", "expected"), [
	("stop", ["1", "Test done"]),
	("endLoop", ["1", "after", "Test done"]),
	("nextRound", ["1", "2", "after", "Test done"]),
])  # fmt: skip
def test_a_jump_in_do_leaves_both_blocks(spoken, operation, expected):
	main = [_say("{number}"), _go(operation), _say("never")]
	assert spoken(_repeat(2, _meanwhile(main, [_wait()])), _say("after")) == expected


def test_nothing_leads_out_of_meanwhile(signals, spoken):
	leave = _go("endLoop")
	leave.onError = "continue"
	beside = [leave, signals.set("next")]
	assert spoken(_repeat(1, _meanwhile([signals.wait("next"), _say("main")], beside))) == [
		"Error in Stop or go back: This action is not inside a repetition.", "main", "Test done",
	]  # fmt: skip


def test_jumps_inside_of_meanwhile(signals, spoken):
	beside = [_repeat(5, _say("{number}"), _go("endLoop")), _say("on"), signals.set("over")]
	assert spoken(_meanwhile([signals.wait("over")], beside)) == ["1", "on", "Test done"]


# -- Stop the workflow in Meanwhile ---------------------------------------------------------------------------
@pytest.fixture
def busy(signals, step):
	"""An action that has begun when ``signals.wait(name)`` is over, and goes on until it is stopped."""

	def _busy(name, stopped):
		def work(ctx):
			ctx.call_on_main(ctx.at_end, stopped.append, "put back")
			signals.event(name).set()
			try:
				ctx.sleep(3600)
			finally:
				stopped.append(name)

		return step(work)

	return _busy


def test_stop_in_meanwhile_stops_the_workflow(signals, spoken, busy):
	from keycubes import history

	stopped = []
	beside = [signals.wait("main"), _go("stop", message="enough"), _say("never")]
	assert spoken(_say("before"), _repeat(3, _meanwhile([busy("main", stopped), _say("never")], beside)), _say("never")) == [
		"before", "enough", "Test done",
	]  # fmt: skip
	assert stopped == ["main", "put back"]
	assert [(entry.result, entry.error) for entry in history.entries()] == [(history.DONE, "")]


def test_a_time_limit(spoken):
	"""As in the user guide."""
	beside = [action("wait", length=0.05, unit="seconds"), _go("stop", message="too slow")]
	assert spoken(_meanwhile([_wait()], beside), _say("never")) == ["too slow", "Test done"]


def test_stop_in_meanwhile_closes_a_window_of_do(nvda, signals, spoken, step, dialogs):
	dialogs.answer = None  # the user does not answer

	def wait_for_the_window(ctx):
		while dialogs.open is None:
			ctx.sleep(0.005)

	question = action("askQuestion", question="Well?")
	assert spoken(_meanwhile([question, _say("never")], [step(wait_for_the_window), _go("stop")])) == ["Test done"]
	assert dialogs.open.closed


def test_the_failure_workflow_does_not_run_after_a_stop_in_meanwhile(engine, nvda, signals, step):
	"""Also if an action of Do takes the stop for an error."""
	from keycubes import history
	from keycubes.config import get_store
	from keycubes.model import Category, Workflow

	def fail(ctx):
		signals.event("main").set()
		while not ctx.cancelled:
			time.sleep(0.002)
		raise ValueError("interrupted")

	handler = Workflow(name="Handler", actions=[_say("never")])
	workflow = Workflow(name="W", onStart=[], onFinish=[], onFailure=handler.id)
	workflow.actions = [_meanwhile([step(fail)], [signals.wait("main"), _go("stop")])]
	get_store().categories.append(Category(name="C", workflows=[workflow, handler]))
	engine.run_workflow(workflow)
	nvda.pump_until(lambda: not engine.running())
	assert not nvda.spoken and history.entries()[0].result == history.DONE


@pytest.mark.parametrize("place", ["do", "meanwhile"])
def test_stop_in_a_meanwhile_that_is_in_another(signals, spoken, busy, place):
	stopped = []
	inner = _meanwhile([busy("inner", stopped)], [signals.wait("inner"), signals.wait("outer"), _go("stop", message="enough")])
	blocks = {"do": busy("outer", stopped), "meanwhile": busy("outer", stopped), place: inner}
	assert spoken(_meanwhile([blocks["do"], _say("never")], [blocks["meanwhile"], _say("never")]), _say("never")) == [
		"enough", "Test done",
	]  # fmt: skip
	assert sorted(stopped) == ["inner", "outer", "put back", "put back"]


def test_the_outer_meanwhile_stops_what_the_inner_one_is_doing(signals, spoken, busy):
	stopped = []
	inner = _meanwhile([busy("main", stopped)], [busy("beside", stopped)])
	beside = [signals.wait("main"), signals.wait("beside"), _go("stop")]
	assert spoken(_meanwhile([inner, _say("never")], beside), _say("never")) == ["Test done"]
	assert sorted(stopped) == ["beside", "main", "put back", "put back"]


def test_stop_in_meanwhile_ends_only_the_inner_workflow(engine, nvda, signals, step, busy):
	"""The one that was started by Run another workflow, as with Stop in any other place of it."""
	from keycubes.config import get_store
	from keycubes.model import Category, Workflow

	stopped = []
	limited = _meanwhile([busy("main", stopped)], [signals.wait("main"), _go("stop", message="enough")])
	other = Workflow(name="Other", actions=[limited, _say("never")])
	main = Workflow(name="Main", onStart=[], onFinish=[])
	go_on = step(lambda ctx: (ctx.sleep(0.01), ctx.speak("goes on"), ctx.call_on_main(lambda: None)))
	main.actions = [action("runSubWorkflow", workflowId=other.id), go_on, _say("after")]
	get_store().categories.append(Category(name="C", workflows=[main, other]))
	engine.run_workflow(main)
	nvda.pump_until(lambda: not engine.running())
	assert nvda.spoken == ["enough", "goes on", "after"] and stopped == ["main", "put back"]


def test_a_workflow_that_meanwhile_runs_ends_alone(engine, nvda, signals):
	from keycubes.config import get_store
	from keycubes.model import Category, Workflow

	other = Workflow(name="Other", actions=[_go("stop", message="other"), _say("never")])
	main = Workflow(name="Main", onStart=[], onFinish=[])
	beside = [action("runSubWorkflow", workflowId=other.id), signals.set("over")]
	main.actions = [_meanwhile([signals.wait("over"), _say("main")], beside), _say("after")]
	get_store().categories.append(Category(name="C", workflows=[main, other]))
	engine.run_workflow(main)
	nvda.pump_until(lambda: not engine.running())
	assert nvda.spoken == ["other", "main", "after"]


def test_do_ends_at_the_same_moment(engine, spoken):
	"""Either Do was first, and the workflow goes on, or the stop was. Nothing in between, and nothing is left."""
	results = set()
	for _attempt in range(150):
		result = spoken(_meanwhile([_set("a", "1")], [_go("stop")]), _say("after"))
		assert result in (["after", "Test done"], ["Test done"])
		results.add(len(result))
	assert results <= {1, 2}


def test_whoever_is_first_decides(engine):
	run = engine._Run("x")
	part = run.begin_part()
	assert not run.end_part(part)
	part.stop_workflow()  # too late
	assert not run.cancelled.is_set() and part._is_over()

	part = run.begin_part()
	part.stop_workflow()
	assert run.cancelled.is_set() and not part._is_over()
	assert run.end_part(part) and not run.cancelled.is_set() and not part._is_over()
	engine.cancel(run)
	assert part._is_over()


def test_the_stop_command_at_the_same_moment(engine):
	"""It is more than a stop of the workflow by itself: all workflows end, and the history says so."""
	for command_first in (True, False):
		run = engine._Run("x")
		part = run.begin_part()
		steps = [part.stop_workflow, run.cancel]
		for do in reversed(steps) if command_first else steps:
			do()
		assert run.cancelled.is_set()
		assert run.end_part(part) is not command_first
		assert run.cancelled.is_set() and part._is_over()


def test_a_part_stops_only_what_is_inside_of_its_neighbour(engine):
	run = engine._Run("x")
	outer = run.begin_part()
	inner = run.begin_part()
	inner.stop_workflow()
	assert run.cancelled.is_set() and not outer.cancelled.is_set() and not outer._beside_cancelled.is_set()
	assert run.end_part(inner) and not run.cancelled.is_set()
	inner = run.begin_part()
	outer.stop_workflow()
	assert inner.cancelled.is_set() and run.cancelled.is_set() and run.begin_part().cancelled.is_set()


# -- inside each other ------------------------------------------------------------------------------
def test_a_meanwhile_in_do(signals, spoken):
	inner = _meanwhile([signals.wait("outer"), signals.wait("inner"), _say("inner done")], [signals.set("inner"), _wait()])
	assert spoken(_meanwhile([inner, _say("outer done")], [signals.set("outer"), _wait()])) == [
		"inner done", "outer done", "Test done",
	]  # fmt: skip


def test_a_meanwhile_in_a_menu_that_is_shown_again(monkeypatch, signals, spoken):
	from keycubes.actions.builtins import _dialogs

	answers = [0, 0, 1]
	monkeypatch.setattr(_dialogs, "choose", lambda ctx, question, items: answers.pop(0))
	again, done, menu = action("choice", name="Again"), action("choice", name="Done"), action("chooseFromMenu")
	again.children = {"body": [_meanwhile([signals.wait("beside"), _go("menu")], [signals.set("beside"), _wait()])]}
	done.children = {"body": [_say("done")]}
	menu.children = {"choices": [again, done]}
	assert spoken(menu) == ["done", "Test done"] and not answers


def test_a_meanwhile_in_a_meanwhile_ends_with_it(signals, spoken, step):
	stopped = []

	def wait(ctx):
		signals.event("deep").set()
		try:
			ctx.sleep(60)
		finally:
			stopped.append("deep")

	inner = _meanwhile([_wait()], [step(wait)])
	assert spoken(_meanwhile([signals.wait("deep")], [inner, _say("never")])) == ["Test done"]
	assert stopped == ["deep"]


def test_meanwhile_runs_another_workflow(engine, nvda, signals):
	from keycubes import running
	from keycubes.config import get_store
	from keycubes.model import Category, Workflow

	other = Workflow(name="Other", actions=[signals.set("other"), _wait()])
	main = Workflow(name="Main", onStart=[], onFinish=[])
	main.actions = [_meanwhile([signals.wait("go")], [action("runSubWorkflow", workflowId=other.id)])]
	get_store().categories.append(Category(name="C", workflows=[main, other]))
	engine.run_workflow(main)
	nvda.pump_until(signals.event("other").is_set)
	(run,) = engine.running()
	assert engine.runs_with(main.id) == [run] and engine.runs_with(other.id) == run.parts
	assert running.label(run) == "Main: test.step" and running.short_status(other.id) == "running"
	signals.event("go").set()
	nvda.pump_until(lambda: not engine.running())
	assert not engine.runs_with(other.id)


def test_finishing_by_the_next_start(engine, nvda, signals, step):
	"""As a recording in Do does."""
	from keycubes.model import Workflow

	def record(ctx):
		with ctx._finished_by_next_start() as finish:
			signals.event("recording").set()
			assert ctx.wait_for(finish, 5)

	actions = [_meanwhile([step(record)], [signals.set("beside"), _wait()]), _say("after")]
	workflow = Workflow(name="Test", actions=actions, onStart=[])
	engine.run_workflow(workflow)
	nvda.pump_until(lambda: signals.event("recording").is_set() and signals.event("beside").is_set())
	engine.run_workflow(workflow)
	assert len(engine.running()) == 1
	nvda.pump_until(lambda: not engine.running())
	assert nvda.spoken == ["after", "Test done"]


# -- actions that take the focus -----------------------------------------------------------------------
_REFUSED = "This action takes the focus, so it cannot run in Meanwhile. Put it in Do."


@pytest.mark.parametrize(("type_", "params", "refused"), [
	("askQuestion", {}, True), ("askQuestions", {}, True), ("chooseFromMenu", {}, True), ("recordAudio", {}, True),
	("showDocument", {"content": "x"}, True), ("open", {"target": "x"}, True), ("manageWindow", {}, True),
	("aiRequest", {"whenAnswered": "askMore"}, True), ("aiRequest", {"whenAnswered": "readFirst"}, True),
	("aiRequest", {}, False), ("announce", {}, False), ("typeText", {}, False),
])  # fmt: skip
def test_what_takes_the_focus(engine, type_, params, refused):
	from keycubes.actions import registry
	from keycubes.actions.base import all_params

	known = registry.get(type_)
	assert known.takes_focus(all_params(known, params)) == refused


def test_a_question_is_refused_in_meanwhile(signals, spoken, dialogs):
	ask = action("askQuestion", question="Name?")
	ask.onError = "continue"
	main = [signals.wait("next"), action("askQuestion", question="Name?"), _say("{previous}")]
	assert spoken(_meanwhile(main, [ask, signals.set("next")])) == ["Error in Ask a question: " + _REFUSED, "typed", "Test done"]


def test_also_deep_inside_and_for_an_action_that_does_not_say_so(signals, spoken, step):
	ask = step(lambda ctx: ctx.show_dialog(None, None), onError="continue")
	beside = [_repeat(1, ask), signals.set("next")]
	assert spoken(_meanwhile([signals.wait("next")], beside)) == ["Error in test.step: " + _REFUSED, "Test done"]


def test_meanwhile_does_not_ask_the_user_to_set_something_up(nvda, signals, spoken, step):
	from keycubes.setup_needed import SetupNeeded

	def lack(ctx):
		raise SetupNeeded("There is no service.", "Set it up?", lambda parent: True)

	beside = [step(lack, onError="continue"), signals.set("next")]
	assert spoken(_meanwhile([signals.wait("next")], beside)) == ["Error in test.step: There is no service.", "Test done"]
	assert not nvda.questions


# -- {progress} -----------------------------------------------------------------------------------------------
def test_progress_is_what_running_workflows_says(engine, nvda, signals, spoken, step):
	from keycubes import running

	texts = []

	def compare(ctx):
		(run,) = engine.running()
		texts.append((ctx.interpolate("{progress}"), running.label(run)))

	def report(ctx):
		ctx.set_status("copying", percent=40.9)
		signals.event("told").set()
		assert ctx.wait_for(signals.event("seen"), 5)

	main = [_repeat(2, step(report))]
	beside = [signals.wait("told"), step(compare), signals.set("seen"), _wait()]
	assert spoken(_meanwhile(main, beside)) == ["Test done"]
	assert texts == [("round 1 of 2, copying, 40 percent", "Test: round 1 of 2, copying, 40 percent")]


def test_progress_before_the_first_action_and_between_two(signals, spoken, step, engine):
	"""A first action that needs a moment to read its input is what Do is doing already."""
	states = []
	state = engine._RunState()
	owner = _meanwhile([_wait(), _say("x")], [_say("y")])
	ctx = engine.ActionContext(state, owner, "", 0)
	begun = threading.Event()

	def look(part_ctx):
		states.append(part_ctx.interpolate("{progress}"))
		begun.set()

	owner.children["meanwhile"] = [step(look)]
	run = state.run
	with run.carrying_out(engine._Step("Do something meanwhile")):
		with ctx._running_meanwhile("meanwhile", "do"):
			assert begun.wait(5)
		with run.carrying_out(engine._Step("Earlier")):
			pass
	begun.clear()
	with run.carrying_out(engine._Step("Do something meanwhile")):
		with ctx._running_meanwhile("meanwhile", "do"):
			assert begun.wait(5)
		begun.clear()
		owner.children["meanwhile"].insert(0, signals.wait("done"))
		with ctx._running_meanwhile("meanwhile", "do"):
			with run.carrying_out(engine._Step("Outer")), run.carrying_out(engine._Step("Inner", "busy")):
				pass
			signals.event("done").set()
			assert begun.wait(5)
	assert states[0] == "Wait"
	assert states[1] == "Wait"  # what came before does not count
	assert states[2] == "busy"


def test_progress_is_of_the_nearest_do(signals, spoken):
	inner = _meanwhile([signals.wait("deep")], [_say("{progress}"), signals.set("deep"), _wait()])
	main = [_set("x", "1"), signals.wait("over")]
	result = spoken(_meanwhile(main, [inner, signals.set("over")]))
	assert result == ["test.step", "Test done"]


@pytest.mark.parametrize("place", ["outside", "do", "after"])
def test_progress_elsewhere_is_like_any_unknown_name(spoken, place):
	say = _say("[{progress}{unknown}]")
	actions = {"outside": [say], "do": [_meanwhile([say], [_wait()])], "after": [_meanwhile([_set("x", "1")], [_wait()]), say]}
	assert spoken(*actions[place]) == ["[]", "Test done"]


def test_a_variable_with_this_name_wins(signals, spoken):
	beside = [_say("{progress}"), signals.set("over")]
	assert spoken(_set("progress", "mine"), _meanwhile([signals.wait("over")], beside)) == ["mine", "Test done"]


def test_a_download_says_how_much_has_arrived(engine, server, signals, spoken, step, tmp_path):
	half = threading.Event()

	def reply(handler):
		handler.send_response(200)
		handler.send_header("Content-Length", "1000")
		handler.end_headers()
		handler.wfile.write(b"x" * 400)
		handler.wfile.flush()
		assert half.wait(5)
		handler.wfile.write(b"x" * 600)

	def wait_for_a_number(ctx):
		while "percent" not in ctx.interpolate("{progress}"):
			ctx.sleep(0.005)

	server.routes["/file"] = reply
	main = [action("download", url=server.url + "/file", path=str(tmp_path / "file"))]
	beside = [step(wait_for_a_number), _say("{progress}"), step(lambda ctx: ctx.call_on_main(half.set)), _wait()]
	assert spoken(_meanwhile(main, beside)) == ["Download file, 40 percent", "Test done"]


# -- speech that is cut off ---------------------------------------------------------------------------------
class _Speech:
	"""What matters here of NVDA's speech.manager: one message is being spoken, and others wait."""

	def __init__(self):
		self.said, self.queue, self.on, self.now, self.cut = [], [], True, None, []

	def speak(self, text):
		sequence = [text]
		for handler in sys.modules["speech.extensions"].filter_speechSequence.handlers:
			sequence = handler(sequence)
		self.queue.append(sequence)
		self._next()

	def _next(self):
		while self.now is None and self.queue:
			sequence = self.queue.pop(0)
			if all(item._checkIfValid() for item in sequence[:-1]):
				self.now = sequence
				self.said.append(sequence[-1])

	def finish(self):
		self.now = None
		self._next()

	def removeCancelledSpeechCommands(self):
		if self.now and not all(item._checkIfValid() for item in self.now[:-1]):
			self.cut.append(self.now[-1])
			self.finish()


@pytest.fixture
def speech(nvda, monkeypatch):
	state = _Speech()
	monkeypatch.setattr(sys.modules["speech"], "_manager", state)
	monkeypatch.setattr(sys.modules["speech.manager"], "_shouldCancelExpiredFocusEvents", lambda: state.on)
	monkeypatch.setattr(sys.modules["ui"], "message", lambda text, speechPriority=None: state.speak(text))
	return state


def _until_spoken(step, speech, text):
	def wait(ctx):
		while text not in speech.said:
			ctx.sleep(0.005)

	return step(wait)


def test_a_message_of_meanwhile_is_cut_off_and_nothing_else(nvda, speech, spoken, step):
	main = [_until_spoken(step, speech, "long text"), _say("ready")]
	spoken(_meanwhile(main, [_say("long text"), _say("more"), _wait()]), _say("after"))
	assert speech.cut == ["long text"]
	speech.finish(), speech.finish()
	assert speech.said == ["long text", "ready", "after", "Test done"]


def test_a_message_of_do_is_never_cut_off(nvda, speech, spoken, step):
	main = [_say("long text"), _until_spoken(step, speech, "long text")]
	spoken(_meanwhile(main, [_until_spoken(step, speech, "long text"), _say("more"), _wait()]))
	speech.finish(), speech.finish()
	assert not speech.cut and speech.said == ["long text", "Test done"]


def test_the_last_messages_before_a_stop_in_meanwhile_are_not_cut_off(nvda, speech, spoken, step):
	"""They say why the workflow stops."""
	beside = [_say("too slow"), _go("stop", message="sorry")]
	spoken(_meanwhile([_wait()], beside), _say("never"))
	speech.finish(), speech.finish()
	assert not speech.cut and speech.said == ["too slow", "sorry", "Test done"]


def test_without_nvdas_help_the_message_goes_on(nvda, speech, spoken, step):
	speech.on = False
	spoken(_meanwhile([_until_spoken(step, speech, "long text")], [_say("long text"), _wait()]))
	speech.finish()
	assert not speech.cut and speech.said == ["long text", "Test done"]


def test_a_loop_cannot_fill_the_queue_of_a_busy_nvda(engine, nvda, step):
	"""NVDA puts its key commands in the same queue."""
	from keycubes.model import Workflow

	begun, done = [], threading.Event()
	ends_at_once = _meanwhile([step(lambda ctx: begun.append(1))], [_wait()])
	speaks = _meanwhile([step(_wait_for_the_thread)], [_say("said")])
	workflow = Workflow(
		name="W", actions=[_repeat(30, ends_at_once), step(lambda ctx: done.set()), _repeat(20, speaks)], onStart=[], onFinish=[]
	)
	engine.run_workflow(workflow)
	assert done.wait(20) and len(begun) == 30
	assert nvda.queue.qsize() == 1  # the main thread has done nothing so far
	deadline = time.monotonic() + 0.5
	while time.monotonic() < deadline:
		assert nvda.queue.qsize() <= engine._MAX_QUEUED + 1
		time.sleep(0.01)
	nvda.pump_until(lambda: not engine.running(), 20)
	assert set(nvda.spoken) == {"said"}  # those of blocks that had ended by then are dropped


def _wait_for_the_thread(ctx):
	while any(thread.name == "Keycubes-meanwhile" for thread in threading.enumerate()):
		ctx.sleep(0.002)


def test_no_cut_off_is_lost(engine, nvda, monkeypatch):
	from keycubes import passing_speech

	calls = []

	def cut_off():
		calls.append(len(calls))
		if len(calls) == 1:
			engine._cut_off_soon()  # another part has ended after this one began
			engine._cut_off_soon()

	monkeypatch.setattr(passing_speech, "cut_off", cut_off)
	engine._cut_off_soon()
	engine._cut_off_soon()
	nvda.pump()
	assert calls == [0, 1]
	engine._cut_off_soon()
	nvda.pump()
	assert calls == [0, 1, 2]


@pytest.mark.parametrize("missing", ["speech.extensions", "speech.commands"])
def test_a_change_in_nvda_does_not_silence_messages(nvda, spoken, signals, monkeypatch, missing):
	monkeypatch.setitem(sys.modules, missing, None)
	monkeypatch.delattr(sys.modules["speech"], "_manager")
	assert spoken(_meanwhile([signals.wait("over")], [_say("said"), signals.set("over")])) == ["said", "Test done"]


# -- the manager --------------------------------------------------------------------------------------------
def test_what_the_manager_knows(engine):
	from keycubes import outline
	from keycubes.model import Workflow

	first, main, beside, deep = _set("a", "1"), _set("b", "2"), _set("c", "3"), _say("x")
	loop = _repeat(2, deep)
	last = _say("")
	owner = _meanwhile([main, last], [beside, loop])
	after = _say("")
	workflow = Workflow(name="W", actions=[first, _repeat(2, owner), after])

	def names(target):
		return {name for step in outline.actions_before(workflow, target) for name in outline.produced_names(step)} & set("abc")

	assert names(main) == {"a"} and names(beside) == {"a"} and names(deep) == {"a", "c"} and names(after) == {"a", "b"}
	assert outline.result_before(workflow, last) is main and outline.result_before(workflow, beside) is outline.UNKNOWN
	assert [outline.runs_meanwhile(workflow, step) for step in (first, main, beside, deep, after)] == [False, False, True, True, False]
	assert not outline.runs_meanwhile(None, first)
	assert outline.jumps_at(workflow, main) == outline.jumps_at(workflow, deep) == ["stop", "endLoop", "nextRound"]
	assert outline.jumps_at(workflow, beside) == ["stop"]


def test_the_result_of_the_two_blocks(engine):
	from keycubes import outline
	from keycubes.model import Workflow

	def before(*actions):
		target = _say("")
		return outline.result_before(Workflow(name="W", actions=[*actions, target]), target)

	first, main, beside = _set("a", "1"), _set("b", "2"), _set("c", "3")
	assert before(first, _meanwhile([main], [beside])) is main
	assert before(first, _meanwhile([_say("x")], [beside])) is first
	inside = _say("")
	workflow = Workflow(name="W", actions=[first, _meanwhile([main], [inside, beside])])
	assert outline.result_before(workflow, inside) is first


# -- actions of other add-ons ---------------------------------------------------------------------------------
def test_another_add_on_can_have_such_a_block(engine, spoken, signals):
	from keycubes import api

	class Backup(api.KeycubesAction):
		id = "other.backup"
		displayName = "Backup"
		blocks = [("steps", "Steps"), ("tell", "Meanwhile")]
		meanwhileBlock = "tell"

		def run(self, ctx, params, input):
			ctx.run_children("steps", meanwhile=True)

	class Wrong(Backup):
		id = "other.wrong"
		meanwhileBlock = ""

	for type_ in (Backup, Wrong):
		api.register_action(type_)
	try:
		backup, wrong = action("other.backup"), action("other.wrong")
		backup.children = {"steps": [signals.wait("told")], "tell": [_say("{progress}"), signals.set("told"), _wait()]}
		assert spoken(backup) == ["test.step", "Test done"]
		assert spoken(wrong) == ["Error in Backup: no meanwhileBlock beside 'steps'"]
	finally:
		for type_ in (Backup, Wrong):
			api.unregister_action(type_)
