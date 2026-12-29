"""The workflow engine: substitution, error policy, cancellation, the pipe."""

import threading
import time

import pytest

from keycubes_helpers import action, at_most


@pytest.fixture
def state(engine):
	def _make(**variables):
		run_state = engine._RunState({"selectedText": "chosen"})
		run_state.variables.update(variables)
		run_state.previous = "before"
		return run_state

	return _make


@pytest.mark.parametrize(
	("template", "expected"),
	[
		("plain", "plain"),
		("{input} and {previous}", "piped and before"),
		("{name}", "Rawabi"),
		("{my var}", "spaced"),
		("{اسم}", "عربي"),
		("[{unknown}]", "[]"),
		("{{input}}", "{input}"),
		('{"text": "{input}"}', '{"text": "piped"}'),
		('{"a": {"b": "{name}"}}', '{"a": {"b": "Rawabi"}}'),
		("body { color: red }", "body { color: red }"),
		("{} {0:>5} {input.__class__}", "{} {0:>5} {input.__class__}"),
		("unbalanced { {input}", "unbalanced { piped"),
	],
)
def test_interpolation(engine, state, template, expected):
	variables = {"name": "Rawabi", "my var": "spaced", "اسم": "عربي"}
	assert engine._interpolate(template, state(**variables), "piped") == expected


def test_substituted_text_is_not_expanded_again(engine, state, nvda):
	nvda.clipboard = "{selectedText}"
	assert engine._interpolate("{clipboard}", state(), "") == "{selectedText}"


def test_stored_values_inside_json(engine, state):
	from keycubes import state as store

	store.set("token", "a{b}c")
	assert engine._interpolate('{"t": "{global:token}"}', state(), "") == '{"t": "a{b}c"}'


def test_numbers_stored_by_python_actions(engine, state):
	assert engine._interpolate("{n}x", state(n=5), "") == "5x"


def test_success_announces_done(run):
	assert run([action("wait", length=0, unit="milliseconds")]) == ["Running Test", "Test done"]


def test_failure_does_not_announce_done(run):
	spoken = run([action("runSubWorkflow", workflowId="missing"), action("announce", message="after")])
	assert len(spoken) == 2
	assert "The workflow to run no longer exists." in spoken[1]


def test_continue_after_error(run):
	failing = action("runSubWorkflow", workflowId="missing")
	failing.onError = "continue"
	assert run([failing, action("wait", length=0, unit="milliseconds")])[-1] == "Test done"


def test_placeholders_about_the_computer(engine, monkeypatch):
	import re

	from keycubes.actions import device_values

	run_state = engine._RunState()
	number = r"\d+\.\d"
	expected = {
		"computerName": ".+", "userName": ".+", "windowsVersion": r"Windows 1[01], 10\.0\.\d+", "timeZone": ".+",
		"uptimeHours": number, "freeDiskGB": number, "freeMemoryGB": number, "totalMemoryGB": number, "cpuCores": r"\d+",
	}  # fmt: skip
	assert set(expected) == set(device_values.DEVICE_VALUES)
	for name, form in expected.items():
		assert re.fullmatch(form, engine._interpolate("{%s}" % name, run_state, "")), name
	run_state.variables["computerName"] = "mine"
	assert engine._interpolate("{computerName}{{computerName}}", run_state, "") == "mine{computerName}"
	asked = []
	value = device_values._DeviceValue("", lambda: asked.append(1) or "1")
	monkeypatch.setitem(device_values.DEVICE_VALUES, "cpuCores", value)
	assert engine._interpolate("{date}", run_state, "") and not asked
	assert engine._interpolate("{cpuCores}{cpuCores}", run_state, "") == "11" and len(asked) == 1


def test_failed_subworkflow_fails_its_caller_once(run, nvda):
	from keycubes import config
	from keycubes.model import Category, Store, Workflow

	inner = Workflow(name="Inner", actions=[action("runSubWorkflow", workflowId="missing")])
	config._store = Store(categories=[Category(name="C", workflows=[inner])])
	spoken = run([action("runSubWorkflow", workflowId=inner.id)])
	assert sum("Error" in s for s in spoken) == 1
	assert "Test done" not in spoken


def test_stop_action_is_a_clean_finish(run):
	assert run([action("stopWorkflow"), action("runSubWorkflow", workflowId="missing")])[-1] == "Test done"


def test_cancel_interrupts_a_delay(nvda, engine):
	from keycubes.model import Workflow

	workflow = Workflow(name="Long", actions=[action("wait", length=60000, unit="milliseconds")])
	engine.run_workflow(workflow)
	assert engine.is_running(workflow.id)
	assert engine.cancel_all() == 1
	nvda.pump_until(lambda: not engine.is_running(workflow.id), timeout=2)
	assert "Long done" not in nvda.spoken


def test_cancel_interrupts_a_loop(nvda, engine):
	from keycubes.model import Workflow

	loop = action("repeat", mode="times", count=10000)
	loop.children = {"body": [action("wait", length=5, unit="milliseconds")]}
	workflow = Workflow(name="Loop", actions=[loop])
	engine.run_workflow(workflow)
	engine.cancel_all()
	nvda.pump_until(lambda: not engine.is_running(workflow.id), timeout=2)


def test_clipboard_failure_is_reported(run, nvda):
	nvda.clipboard_busy = 99
	producer = action("generate", mode="uuid")
	producer.outputTo = "clipboard"
	assert any("clipboard is in use" in s for s in run([producer]))


def test_a_briefly_busy_clipboard_is_waited_for(run, nvda):
	nvda.clipboard, nvda.clipboard_busy = "  text  ", 2
	trim = action("transformText", operation="trim")
	trim.inputFrom = trim.outputTo = "clipboard"
	assert run([trim])[-1] == "Test done"
	assert nvda.clipboard == "text"


def test_a_busy_clipboard_is_not_taken_for_an_empty_one(run, nvda):
	nvda.clipboard, nvda.clipboard_busy = "precious", 99
	trim = action("transformText", operation="trim")
	trim.inputFrom = trim.outputTo = "clipboard"
	assert "Test done" not in run([trim])
	assert nvda.clipboard == "precious"


def test_too_deep_nesting_is_an_error(run):
	outer = action("wait", length=0, unit="milliseconds")
	for _level in range(30):
		block = action("conditional", subject="custom", expr="x", op="equals", value="x")
		block.children = {"then": [outer]}
		outer = block
	spoken = run([outer])
	assert "nested too deeply" in spoken[1] and "Test done" not in spoken


def test_required_input_missing(run):
	from keycubes import history

	assert run([action("wait", length=0, unit="milliseconds")], inputChain=["selection"], inputRequired=True) == ["Test: No text is selected."]
	assert history.entries() == []  # it has not run, so nothing went wrong


def test_main_thread_call_returns_and_raises(engine, nvda):
	import threading

	results = []

	def worker():
		results.append(engine._call_on_main(lambda: threading.current_thread() is threading.main_thread()))
		try:
			engine._call_on_main(lambda: 1 / 0)
		except ZeroDivisionError:
			results.append("raised")

	thread = threading.Thread(target=worker)
	thread.start()
	nvda.pump_until(lambda: len(results) == 2)
	assert results == [True, "raised"]


def test_abandoned_main_thread_call_never_runs(engine, nvda):
	import threading

	calls, errors = [], []

	def worker():
		try:
			engine._call_on_main(calls.append, "late", timeout=0.05)
		except TimeoutError as e:
			errors.append(e)

	thread = threading.Thread(target=worker)
	thread.start()
	thread.join()
	nvda.pump()
	assert errors and not calls


def _in_worker(fn):
	"""Calls ``fn`` on a thread that plays the one of a workflow. Returns the thread, and a list for its outcome."""
	import threading

	outcome = []

	def worker():
		try:
			outcome.append(fn())
		except BaseException as e:
			outcome.append(e)

	thread = threading.Thread(target=worker, daemon=True)
	thread.start()
	return thread, outcome


def test_a_main_thread_call_that_has_begun_is_waited_for(engine, nvda):
	"""Its result is certain, so an action does not say that it has failed although it took effect."""

	def slow():
		time.sleep(0.4)
		return "done"

	thread, outcome = _in_worker(lambda: engine._call_on_main(slow, timeout=0.1))
	nvda.pump_until(lambda: outcome)
	assert outcome == ["done"]


def test_a_main_thread_call_either_runs_or_not(engine, nvda):
	"""Whenever NVDA gets to it, also right when the time is over."""
	for attempt in range(60):
		calls = []

		def slow(calls=calls):
			time.sleep(0.01)
			calls.append(1)

		thread, outcome = _in_worker(lambda slow=slow: engine._call_on_main(slow, timeout=0.01))
		time.sleep(0.005 + attempt * 0.0002)
		nvda.pump()
		thread.join()
		nvda.pump()
		assert calls == ([] if isinstance(outcome[0], TimeoutError) else [1]), outcome


def test_the_last_resort_says_that_it_does_not_know(engine, nvda, monkeypatch):
	monkeypatch.setattr(engine, "_LONGEST_CALL_S", 0.2)
	calls = []

	def endless():
		calls.append(1)
		thread.join()

	thread, outcome = _in_worker(lambda: engine.with_clipboard(endless))
	monkeypatch.setattr(engine, "_MAIN_THREAD_TIMEOUT_S", 0.1)
	nvda.pump_until(lambda: outcome)
	nvda.pump()
	assert "may still happen" in str(outcome[0]) and calls == [1]  # and is not tried again


def test_a_stop_ends_the_wait_for_the_main_thread(engine, nvda):
	import threading

	stop, calls = threading.Event(), []

	def nested():  # such as a function of an add-on that shows a window
		stop.set()
		thread.join(5)
		calls.append(thread.is_alive())

	thread, outcome = _in_worker(lambda: engine._call_on_main(nested, stop=stop))
	nvda.pump_until(lambda: calls)
	assert calls == [False] and isinstance(outcome[0], engine.WorkflowCancelled)


def test_the_result_of_a_call_that_ends_soon_after_a_stop(engine, nvda):
	"""Whoever has called it may have to close what it has opened."""
	stop, begun = threading.Event(), threading.Event()

	def open_something(problem=None):
		begun.set()
		stop.wait(5)
		time.sleep(0.3)
		if problem:
			raise problem
		return "opened"

	for problem in (None, OSError("no")):
		stop.clear(), begun.clear()
		thread, outcome = _in_worker(lambda problem=problem: engine._call_on_main(open_something, problem, stop=stop))
		threading.Thread(target=lambda: begun.wait(5) and stop.set()).start()
		nvda.pump_until(lambda: outcome)
		# Nobody wants to hear about an error after a stop.
		assert isinstance(outcome[0], engine.WorkflowCancelled) if problem else outcome == ["opened"]


def test_a_stop_during_a_long_call_ends_the_wait_soon(engine, nvda, monkeypatch):
	monkeypatch.setattr(engine, "_STOPPED_CALL_S", 0.3)
	stop, took = threading.Event(), []

	def long():
		stop.set()
		since = time.monotonic()
		thread.join(5)
		took.append(time.monotonic() - since)

	thread, outcome = _in_worker(lambda: engine._call_on_main(long, stop=stop))
	nvda.pump_until(lambda: took)
	assert isinstance(outcome[0], engine.WorkflowCancelled) and 0.25 < took[0] < at_most(2)


def test_a_stop_before_the_main_thread_begins(engine, nvda):
	import threading

	stop, calls = threading.Event(), []
	thread, outcome = _in_worker(lambda: engine._call_on_main(calls.append, 1, stop=stop))
	time.sleep(0.05)
	stop.set()
	thread.join(5)
	nvda.pump()
	assert isinstance(outcome[0], engine.WorkflowCancelled) and not calls
	# A call after the stop puts something back.
	thread, outcome = _in_worker(lambda: engine._call_on_main(calls.append, 2, stop=stop))
	time.sleep(0.3)
	nvda.pump_until(lambda: outcome)
	assert outcome == [None] and calls == [2]


def test_private_clipboard_contents_and_automatic_runs(run, nvda):
	nvda.clipboard, nvda.clipboard_is_private = "a password", True
	from_clipboard = action("transformText", operation="trim")
	from_clipboard.inputFrom = "clipboard"
	steps = [from_clipboard, action("announce", message="{clipboard}"), action("clipboard", mode="append", text="x")]
	for step in steps:
		nvda.spoken.clear()
		spoken = run([step], automatic=True)
		assert "What is on the clipboard is private" in spoken[1] and "a password" not in str(spoken)
	assert nvda.clipboard == "a password"
	nvda.spoken.clear()
	assert "a password" in run([action("announce", message="{clipboard}")])  # the user has started it


def test_a_password_is_copied_right_before_the_clipboard_is_opened(run, nvda, monkeypatch):
	import winUser

	real = winUser.openClipboard

	def open_clipboard(window):
		nvda.clipboard, nvda.clipboard_is_private = "a password", True
		return real(window)

	nvda.clipboard = "harmless"
	monkeypatch.setattr(winUser, "openClipboard", open_clipboard)
	spoken = run([action("announce", message="{clipboard}")], automatic=True)
	assert "What is on the clipboard is private" in spoken[1] and "a password" not in str(spoken)


def test_transform_applies_to_values_only(engine, state):
	result = engine._interpolate('"{input}" {{x}} {a b}', state(), "v", transform=str.upper)
	assert result == '"V" {x} {a b}'


def _with_failure_handler(nvda, handler_actions, **fields):
	from keycubes import config
	from keycubes.model import Category, Store, Workflow

	handler = Workflow(name="Handler", actions=handler_actions, onStart=[], onFinish=[], **fields)
	config._store = Store(categories=[Category(name="C", workflows=[handler])])
	return handler


def test_failure_workflow_gets_the_error(run, nvda):
	from keycubes import history

	report = action("announce", message="{failedWorkflow} / {failedAction} / {errorMessage}")
	handler = _with_failure_handler(nvda, [report])
	run([action("runSubWorkflow", workflowId="missing")], onFailure=handler.id)
	assert "Test / Run another workflow / The workflow to run no longer exists." in nvda.spoken
	assert [(e.name, e.result) for e in history.entries()] == [("Handler", "done"), ("Test", "failed")]


@pytest.mark.parametrize(
	("broken", "name"), [("read_input", "Workflow input"), ("_saved_value", "Remembered variables")]
)
def test_failure_workflow_after_a_failure_before_the_first_action(run, nvda, engine, monkeypatch, broken, name):
	def fail(*_args):
		raise RuntimeError("No answer.")

	monkeypatch.setattr(engine, broken, fail)
	handler = _with_failure_handler(nvda, [action("announce", message="{failedAction}: {errorMessage}")])
	run([action("setVariable", name="x", remember=True, value="1")], onFailure=handler.id)
	assert nvda.spoken[-2:] == ["Workflow error: No answer.", "%s: No answer." % name]


def test_failure_workflows_do_not_chain(run, nvda):
	handler = _with_failure_handler(nvda, [action("runSubWorkflow", workflowId="missing")])
	handler.onFailure = handler.id
	spoken = run([action("runSubWorkflow", workflowId="missing")], onFailure=handler.id)
	assert sum("Error in" in s for s in spoken) == 2


def test_nothing_starts_after_shutdown(nvda, engine):
	from keycubes.model import Workflow

	engine.shut_down(nvda_exiting=False)
	engine.run_workflow(Workflow(name="Late", actions=[]))
	nvda.pump()
	assert nvda.spoken == []


@pytest.mark.parametrize(("message", "reads"), [("hello", 0), ("{selectedText}", 1)])
def test_automatic_runs_read_the_selection_only_if_used(nvda, engine, monkeypatch, message, reads):
	from keycubes import config
	from keycubes.model import Category, Store, Workflow

	inner = Workflow(name="Inner", actions=[action("announce", message=message)])
	outer = Workflow(name="Outer", actions=[action("runSubWorkflow", workflowId=inner.id)])
	config._store = Store(categories=[Category(name="C", workflows=[inner, outer])])
	calls = []
	monkeypatch.setattr(engine, "_read_selection", lambda: calls.append(1) or "")
	engine.run_workflow(outer, automatic=True)
	nvda.pump_until(lambda: not engine.is_running(outer.id))
	assert len(calls) == reads


def test_missing_secret_is_named(run, nvda, monkeypatch):
	from keycubes import credential_manager

	monkeypatch.setattr(credential_manager, "read", lambda target: None)
	assert any("no secret named key" in s for s in run([action("announce", message="{secret:key}")], automatic=True))


@pytest.mark.parametrize("exiting", [True, False])
def test_shutdown_stops_runs_only_on_reload(nvda, engine, exiting):
	run_record = engine._Run("id")
	engine._runs.add(run_record)
	engine.shut_down(nvda_exiting=exiting)
	assert run_record.cancelled.is_set() is not exiting


# -- what other add-ons can rely on -----------------------------------------------------
@pytest.fixture
def own(engine):
	"""Registers an action whose ``run`` is the given function."""
	from keycubes import api

	def _own(run, **attributes):
		members = {"id": "test.own", "displayName": "Own", "run": lambda self, *args: run(*args), **attributes}
		return api.register_action(type("Own", (api.KeycubesAction,), members))

	return _own


def test_an_action_gets_a_value_for_every_field(own, run):
	from keycubes import api

	got, seen = [], []

	def form_state(self, values):
		seen.append(values)
		return api.FormState(disabled={"text"})

	own(
		lambda ctx, params, input: got.append(params),
		fields=[api.Field("speed", "S", "int", default=200), api.Field("text", "T"), api.Field("new", "N", "bool", default=True)],
		form_state=form_state,
	)  # fmt: skip
	run([action("test.own", speed=5, text="typed", other="kept")])
	assert got == [{"speed": 5, "text": "", "new": True, "other": "kept"}]
	assert all(set(values) >= {"speed", "text", "new", "inputFrom", "outputTo", "waitUntilFinished"} for values in seen)


def test_an_action_that_catches_every_error_can_still_be_stopped(own, engine, nvda):
	from keycubes.model import Workflow

	started = []

	def careless(ctx, params, input):
		while True:
			started.append(1)
			try:
				ctx.sleep(0.01)
			except Exception:
				pass

	own(careless)
	workflow = Workflow(name="Test", actions=[action("test.own")])
	engine.run_workflow(workflow)
	nvda.pump_until(lambda: started)
	engine.cancel_all()
	nvda.pump_until(lambda: not engine.is_running(workflow.id))
	assert nvda.spoken == ["Running Test"]


def test_a_workflow_can_be_ended_from_the_main_thread(own, run):
	own(lambda ctx, params, input: ctx.call_on_main(ctx.cancel))
	assert run([action("test.own"), action("announce", message="no")]) == ["Running Test"]


def test_the_first_registration_of_an_action_counts(own, engine):
	from keycubes import api

	first, second = own(None), type("Second", (api.KeycubesAction,), {"id": "test.own"})
	assert api.register_action(second) is first
	api.unregister_action(second)  # the one that does not count cannot remove the one that does
	assert api.get_action("test.own") is first
	api.unregister_action(type(first))
	assert api.get_action("test.own") is None and first not in api.all_actions()
	api.unregister_action(first)  # twice does no harm
	builtin = type("Announce", (api.KeycubesAction,), {"id": "announce"})
	assert api.register_action(builtin) is not builtin and type(api.get_action("announce")) is not builtin
	for wrong, error in ((object(), TypeError), (type("NoId", (api.KeycubesAction,), {}), ValueError)):
		with pytest.raises(error):
			api.register_action(wrong)


def test_another_add_on_starts_a_workflow(engine, nvda):
	from keycubes import api
	from keycubes.model import Category, Workflow

	workflow = Workflow(name="Test", actions=[action("announce", message="hi")])
	api.get_store().categories.append(Category(name="C", workflows=[workflow]))
	assert [found.name for _category, found in api.get_store().iter_workflows()] == ["Test"]
	api.run_workflow(api.get_store().find_workflow(workflow.id), automatic=True)
	nvda.pump_until(lambda: not engine.is_running(workflow.id))
	assert nvda.spoken == ["Running Test", "hi", "Test done"]


def _endless(engine, inner):
	"""A workflow with two nested repeats of 10,000 rounds each."""
	from keycubes.model import Workflow

	body = action("repeat", mode="times", count=10000)
	body.children = {"body": [inner]}
	outer = action("repeat", mode="times", count=10000)
	outer.children = {"body": [body]}
	workflow = Workflow(name="Endless", enabled=True, actions=[outer], onStart=[], onFinish=[])
	engine.run_workflow(workflow)
	return workflow


def test_a_loop_of_messages_waits_for_the_main_thread(nvda, engine):
	"""NVDA puts its key commands in the same queue, also the one that stops workflows."""
	workflow = _endless(engine, action("announce", message="hello"))
	time.sleep(0.5)
	assert 0 < nvda.queue.qsize() <= engine._MAX_QUEUED
	nvda.pump_until(lambda: len(nvda.spoken) > 50)  # it goes on as soon as there is room
	time.sleep(0.2)
	waiting = nvda.queue.qsize()
	assert waiting <= engine._MAX_QUEUED
	spoken = len(nvda.spoken)
	engine.cancel_all()
	nvda.pump_until(lambda: not engine.is_running(workflow.id))
	assert len(nvda.spoken) == spoken  # what was still waiting is dropped


def test_a_stopped_workflow_ends_although_the_main_thread_is_busy(engine):
	workflow = _endless(engine, action("announce", message="hello"))
	time.sleep(0.3)
	engine.cancel_all()
	deadline = time.monotonic() + 5
	while engine.is_running(workflow.id):  # without pumping
		assert time.monotonic() < deadline
		time.sleep(0.01)


def test_calls_on_the_main_thread_are_limited_but_never_dropped(nvda, engine):
	run = engine._Run("x")
	done = []
	thread = threading.Thread(target=lambda: [run.queue(done.append, n) for n in range(8)], daemon=True)
	thread.start()
	time.sleep(0.3)
	assert nvda.queue.qsize() == engine._MAX_QUEUED
	run.cancelled.set()
	thread.join(10)
	assert not thread.is_alive()
	nvda.pump()
	assert done == list(range(8))


def test_the_main_thread_never_waits_for_itself(nvda, engine):
	ctx = engine.ActionContext(engine._RunState({}), action("announce"), "", 0)
	for _number in range(20):
		ctx.speak("hello")
		ctx.run_on_main(nvda.spoken.append, "call")
	nvda.pump()
	assert len(nvda.spoken) == 40


# -- Wait until this is done -----------------------------------------------------------
def test_whether_an_action_is_waited_for(engine):
	"""What the user has not chosen is up to the type, also in a file from somebody else."""
	from keycubes.actions.base import form_values, waits
	from keycubes.actions.registry import get
	from keycubes.model import Action, _action_from_dict

	def waited(type_, **saved):
		stored = _action_from_dict({"type": type_, **saved})
		ctx = engine.ActionContext(engine._RunState({}), stored, "", 0)
		assert ctx.wait_until_finished == waits(get(type_), stored) == form_values(get(type_), stored)["waitUntilFinished"]
		return ctx.wait_until_finished

	assert waited("runScript") and not waited("runScript", waitUntilFinished=False)
	for type_ in ("playSound", "showDocument", "open", "announce"):
		assert not waited(type_) and waited(type_, waitUntilFinished=True) and not waited(type_, waitUntilFinished=None)
	assert waited("notification", waitUntilFinished=False)  # there is nothing to choose
	assert waits(None, Action(type="missing"))
