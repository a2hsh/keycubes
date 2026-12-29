"""Setting up what an action lacks while its workflow waits. The windows are functions here; the real
ones are in dialogs/check_setup.py."""

import sys
import threading
import types

import pytest
from keycubes_helpers import action


@pytest.fixture
def world(nvda, engine, monkeypatch):
	"""An action "needy" that does not work before ``world.works`` is set, and what the user does in
	its window, ``world.window``."""
	from keycubes import history, setup_needed
	from keycubes.actions import registry
	from keycubes.actions.base import Field, KeycubesAction
	from keycubes.model import Workflow

	state = types.SimpleNamespace(works=False, shown=0, runs=0, inputs=[], history=history, setup=setup_needed)

	def window(parent):
		state.works = True
		return True

	state.window = window

	def show(parent):
		assert threading.current_thread() is threading.main_thread()
		state.shown += 1
		return state.window(parent)

	class Needy(KeycubesAction):
		id = "test.needy"
		displayName = "Needy"
		fields = [Field("text", "Text")]
		consumesInput = True
		producesOutput = True

		def run(self, ctx, params, input):
			state.runs += 1
			state.inputs.append(ctx.interpolate(params.get("text", "")) or input)
			if not state.works:
				raise setup_needed.SetupNeeded("It is missing.", "Set it up?", show)
			return "result"

	registry.register(Needy)
	nvda.accepts = lambda: True

	def start(*actions, automatic=False, store=None, name="Test", **fields):
		workflow = Workflow(name=name, actions=list(actions) or [action("test.needy")], onStart=[], **fields)
		engine.run_workflow(workflow, automatic=automatic, store=store)
		return workflow

	state.start = start
	state.finish = lambda *workflows: nvda.pump_until(lambda: not any(engine.is_running(w.id) for w in workflows))
	yield state
	assert setup_needed._asking.acquire(timeout=1), "the lock was not released"
	setup_needed._asking.release()


# -- the answers ------------------------------------------------------------
def test_yes_goes_on_with_the_same_action(world, nvda):
	world.finish(world.start(action("test.needy"), action("announce", message="got {previous}")))
	assert nvda.questions == [("Test", "Set it up?")]
	assert nvda.spoken == ["got result", "Test done"] and world.runs == 2


def test_no_ends_the_workflow_quietly(world, nvda):
	from keycubes import config
	from keycubes.model import Category, Store, Workflow

	handler = Workflow(name="Handler", actions=[action("announce", message="failed")])
	config._store = Store(categories=[Category(workflows=[handler])])
	nvda.accepts = lambda: False
	world.finish(world.start(action("test.needy"), action("announce", message="after"), onFailure=handler.id))
	assert nvda.spoken == [] and world.shown == 0
	assert [(entry.result, entry.error) for entry in world.history.entries()] == [("stopped", "")]


@pytest.mark.parametrize("cancelled", ["question", "window"])
def test_a_loop_does_not_ask_again_after_no(world, nvda, cancelled):
	needy = action("test.needy")
	needy.onError = "continue"
	loop = action("repeat", mode="times", count=5)
	loop.children = {"body": [needy]}
	nvda.accepts = lambda: cancelled == "window"
	world.window = lambda parent: False
	world.finish(world.start(loop))
	assert len(nvda.questions) == 1 and world.runs == 1 and nvda.spoken == []


def test_what_is_still_missing_is_an_error_and_not_asked_twice(world, nvda):
	world.window = lambda parent: True
	world.finish(world.start())
	assert len(nvda.questions) == 1 and nvda.spoken == ["Error in Needy: It is missing."]


def test_an_error_in_the_window_is_reported(world, nvda):
	world.window = lambda parent: 1 / 0
	world.finish(world.start())
	assert nvda.spoken == ["Error in Needy: division by zero"]


def test_a_workflow_that_starts_by_itself_never_asks(world, nvda):
	world.finish(world.start(automatic=True))
	assert not nvda.questions and nvda.spoken == ["Error in Needy: It is missing."]
	assert world.history.entries()[0].error == "It is missing."


def test_its_failure_workflow_does_not_ask_either(world, nvda):
	from keycubes import config
	from keycubes.model import Category, Store, Workflow

	handler = Workflow(name="Handler", onStart=[], actions=[action("test.needy")])
	config._store = Store(categories=[Category(workflows=[handler])])
	world.finish(world.start(automatic=True, onFailure=handler.id))
	assert not nvda.questions and world.runs == 2


# -- several workflows ------------------------------------------------------
@pytest.mark.parametrize("answer", [True, False])
def test_one_answer_counts_for_all_that_wait_for_it(world, nvda, answer):
	started = []

	def accepts():
		if not started:
			# The others get there while the question is open.
			started.extend(world.start(name=name) for name in "BC")
			nvda.pump_until(lambda: world.runs == 3)
		return answer

	nvda.accepts = accepts
	first = world.start(name="A")
	nvda.pump_until(lambda: started)
	world.finish(first, *started)
	assert nvda.questions == [("A", "Set it up?")] and world.shown == answer
	assert sorted(nvda.spoken) == (["A done", "B done", "C done"] if answer else [])


def test_an_answer_about_something_else_does_not_count(world, nvda, engine):
	from keycubes.actions import registry
	from keycubes.actions.base import KeycubesAction
	from keycubes.setup_needed import SetupNeeded

	runs, found = [], []

	class Other(KeycubesAction):
		id = "test.other"

		def run(self, ctx, params, input):
			runs.append(1)
			if not found:
				raise SetupNeeded("Other.", "Other?", lambda parent: found.append(1) or True)

	registry.register(Other)
	started = []

	def accepts():
		if not started:
			started.append(world.start(action("test.other"), name="B"))
			nvda.pump_until(lambda: runs)
		return True

	nvda.accepts = accepts
	first = world.start(name="A")
	nvda.pump_until(lambda: started)
	world.finish(first, *started)
	assert [question for _title, question in nvda.questions] == ["Set it up?", "Other?"]
	assert sorted(nvda.spoken) == ["A done", "B done"]


def test_a_later_workflow_asks_again_after_no(world, nvda):
	nvda.accepts = lambda: False
	world.finish(world.start())
	world.finish(world.start())
	assert len(nvda.questions) == 2


def test_different_things_are_asked_one_after_the_other(world, nvda, engine):
	from keycubes.actions import registry
	from keycubes.actions.base import KeycubesAction
	from keycubes.setup_needed import SetupNeeded

	missing = {"one", "two"}

	class Both(KeycubesAction):
		id = "test.both"

		def run(self, ctx, params, input):
			for name in sorted(missing):
				raise SetupNeeded(name, name + "?", lambda parent: missing.discard(name) or True)

	registry.register(Both)
	world.finish(world.start(action("test.both")))
	assert [question for _title, question in nvda.questions] == ["one?", "two?"] and nvda.spoken == ["Test done"]


# -- stopping ---------------------------------------------------------------
def test_stopping_while_the_window_is_open(world, nvda, engine, monkeypatch):
	import wx

	closed = []

	class Window:
		def __init__(self, name):
			self.name = name

		def Close(self, force):
			closed.append(self.name)
			opened.remove(self)

	before = Window("the manager's")
	opened = [before]
	monkeypatch.setattr(world.setup, "_open_dialogs", lambda: list(opened))

	def window(parent):
		opened.extend([Window("outer"), Window("inner")])
		engine.cancel_all()
		nvda.pump_until(lambda: opened == [before])
		return False

	world.window = window
	workflow = world.start()
	nvda.pump_until(lambda: world.shown)
	world.finish(workflow)
	assert closed == ["inner", "outer"] and nvda.spoken == []
	assert wx  # the stand-in


def test_stopping_while_waiting_for_another_question(world, nvda, engine):
	started = []

	def accepts():
		started.append(world.start(name="B"))
		nvda.pump_until(lambda: world.runs == 2)
		for run in list(engine._runs):
			if run.workflow_id == started[0].id:
				run.cancelled.set()
		nvda.pump_until(lambda: not engine.is_running(started[0].id))
		return True

	nvda.accepts = accepts
	first = world.start(name="A")
	nvda.pump_until(lambda: started)
	world.finish(first)
	assert nvda.spoken == ["A done"] and len(nvda.questions) == 1


# -- the program the user was in --------------------------------------------
def test_the_action_waits_for_the_window_it_is_about(world, nvda):
	def window(parent):
		nvda.foreground = nvda.focus_window = 7  # the browser with the key
		return True

	seen = []
	world.window = lambda parent: window(parent) and setattr(world, "works", True) is None
	from keycubes.actions import registry

	needy = registry.get("test.needy")
	original = needy.run
	needy.run = lambda *args: seen.append((nvda.foreground, nvda.focus_window)) or original(*args)
	world.finish(world.start())
	assert seen == [(100, 100), (100, 100)] and nvda.spoken == ["Test done"]


def test_no_action_in_the_wrong_window(world, nvda, monkeypatch):
	monkeypatch.setattr(world.setup, "_RETURN_TIMEOUT_S", 0.1)

	def window(parent):
		nvda.closed_windows.add(100)
		nvda.foreground = nvda.focus_window = 7
		world.works = True
		return True

	world.window = window
	world.finish(world.start())
	assert world.runs == 1 and "no longer in front" in nvda.spoken[0]


@pytest.mark.parametrize("before", ["what the workflow is about", ""])
def test_a_copied_key_does_not_get_into_the_workflow(world, nvda, before):
	nvda.clipboard = before

	def window(parent):
		nvda.clipboard = "SECRETKEY"
		world.works = True
		return True

	world.window = window
	from_clipboard = action("test.needy")
	from_clipboard.inputFrom = "clipboard"
	world.finish(world.start(from_clipboard, action("announce", message="[{clipboard}]")))
	assert world.inputs == [before, before] and nvda.clipboard == before
	assert nvda.spoken == ["[%s]" % before, "Test done"]


# -- services and secrets ---------------------------------------------------
@pytest.fixture
def ai(world, server, monkeypatch):
	"""The user sets up a service for Ask AI on the test server. ``ai.set_up`` lists the arguments."""
	import json

	from keycubes import config, credential_manager
	from keycubes.model import Category, Service, Store

	server.routes["/v1/chat/completions"] = json.dumps({"choices": [{"message": {"content": "answer"}}]}).encode()
	vault = {}
	monkeypatch.setattr(credential_manager, "read", vault.get)
	monkeypatch.setattr(credential_manager, "list_all", lambda: [credential_manager.CredentialInfo(t, "") for t in vault])
	monkeypatch.setattr(credential_manager, "write", lambda target, value, *more: vault.update({target: value}))
	set_up = []

	def set_up_service(parent, capability, service_id):
		set_up.append((capability, service_id))
		service = Service("Test", "other", server.url + "/v1", models={"chat": "m"})
		service.id = service_id or service.id
		config.amend(lambda store: store.services.append(Service(**vars(service))))
		return True

	monkeypatch.setitem(sys.modules, "keycubes.services_dialog", types.SimpleNamespace(set_up_service=set_up_service))
	config.get_store()  # reads the file, which has to come before writing it
	config._store = Store(categories=[Category(name="C")])
	return types.SimpleNamespace(set_up=set_up, vault=vault, server=server, config=config, Service=Service)


def _saved(nvda):
	import json

	return json.loads((nvda.config_dir / "keycubes.json").read_text(encoding="utf-8"))


def test_the_first_service(ai, world, nvda):
	world.finish(world.start(action("aiRequest", prompt="Hi"), action("announce", message="{previous}")))
	assert nvda.questions == [("Test", "This needs a service for asking AI. Do you want to set one up?")]
	assert ai.set_up == [("chat", "")] and nvda.spoken == ["answer", "Test done"]
	assert [service["name"] for service in _saved(nvda)["services"]] == ["Test"]


def test_a_service_that_was_removed_gets_its_id_back(ai, world, nvda):
	world.finish(world.start(action("aiRequest", prompt="Hi", service="gone")))
	assert ai.set_up == [("chat", "gone")] and nvda.spoken == ["Test done"]


def test_the_working_copy_of_the_manager(ai, world, nvda):
	"""Run now: services that are not saved yet count, and what is set up gets into every copy."""
	import copy

	unsaved = ai.Service("Unsaved", "other", ai.server.url + "/v1", models={"chat": "m"})
	working = ai.config.follow(copy.deepcopy(ai.config.get_store()))
	working.categories[0].name = "Changed"
	working.services.append(unsaved)
	snapshot = copy.deepcopy(working)
	world.finish(world.start(action("aiRequest", prompt="Hi"), store=snapshot))
	assert not nvda.questions and nvda.spoken == ["Test done"]
	working.services.clear()
	snapshot = copy.deepcopy(working)
	world.finish(world.start(action("aiRequest", prompt="Hi"), store=snapshot))
	assert len(nvda.questions) == 1 and nvda.spoken == ["Test done", "Test done"]
	assert not any(store is snapshot for store in ai.config.all_copies())
	for store in (working, snapshot, ai.config.get_store()):
		assert [service.name for service in store.services] == ["Test"]
	assert working.categories[0].name == "Changed"
	assert ai.config.get_store().categories[0].name == _saved(nvda)["categories"][0]["name"] == "C"


def test_copies_that_nobody_uses_are_forgotten(ai):
	import gc

	from keycubes.model import Store

	kept = ai.config.follow(Store())
	ai.config.follow(Store())
	gone = ai.config.follow(Store())
	ai.config.unfollow(gone)
	gc.collect()
	assert ai.config.all_copies() == [ai.config.get_store(), kept]


def test_a_service_that_cannot_be_saved(ai, world, nvda):
	nvda.can_write = False
	assert ai.config.amend(lambda store: store.services.clear()) is False


def test_nothing_is_offered_if_no_add_on_knows_a_service(ai):
	from keycubes import services
	from keycubes.model import Store

	with pytest.raises(services.ServiceError, match="add-on that is not installed") as caught:
		services.connect_for(Store(), "", "later.transcribe")
	assert not isinstance(caught.value, services.ServiceMissing)


@pytest.fixture
def typed(ai, monkeypatch):
	"""The names of the secrets for which the user has typed the value KEY1."""
	names = []

	class SecretValueDialog:
		def __init__(self, parent, name, store):
			self.name, self.store = name, store

		def run(self):
			names.append(self.name)
			self.store(self.name, "KEY1")
			return True

	monkeypatch.setitem(
		sys.modules, "keycubes.secrets_dialog", types.SimpleNamespace(SecretValueDialog=SecretValueDialog)
	)
	return names


def test_a_missing_secret(ai, world, nvda, typed):
	world.finish(world.start(action("setVariable", name="x", value="{secret:my key}")))
	assert nvda.questions[0][1] == "This needs the secret my key, which does not exist yet. Do you want to add it?"
	assert typed == ["my key"] and ai.vault == {"Keycubes/my key": "KEY1"} and nvda.spoken == ["Test done"]


def test_the_missing_key_of_a_service(ai, world, nvda, typed):
	ai.config.get_store().services.append(
		ai.Service("Mine", "other", ai.server.url + "/v1", key="hidden name", models={"chat": "m"})
	)
	world.finish(world.start(action("aiRequest", prompt="Hi")))
	assert nvda.questions[0][1] == "The key of the service Mine is missing. Do you want to type it?"
	assert typed == ["hidden name"] and ai.server.requests[0].headers["Authorization"] == "Bearer KEY1"
	assert "KEY1" not in repr([nvda.spoken, nvda.questions, nvda.log.records, world.history.entries(), _exists(nvda)])


def _exists(nvda):
	return [path.read_text(encoding="utf-8") for path in nvda.config_dir.glob("*.json")]


def test_a_link_without_its_credential_is_an_error(ai):
	from keycubes import secret_store

	ai.vault["Other"] = "x"
	secret_store.link_secret("linked", "Other")
	del ai.vault["Other"]
	with pytest.raises(secret_store.SecretError, match="no longer exists") as caught:
		secret_store.get_secret("linked")
	assert not isinstance(caught.value, secret_store.SecretMissing)


# -- changing the action itself ---------------------------------------------
def test_replacing_a_value_of_the_action(ai, world, nvda, engine):
	"""As for a voice that the synthesizer does not have."""
	import copy

	from keycubes.model import Workflow

	step = action("changeSetting", setting="synth.voice", value="Zoe")
	ai.config.get_store().categories[0].workflows.append(Workflow(name="W", actions=[step]))
	untouched = ai.config.follow(copy.deepcopy(ai.config.get_store()))
	changed = ai.config.follow(copy.deepcopy(untouched))
	changed.categories[0].workflows[0].actions[0].params["value"] = "the user's choice"
	ctx = engine.ActionContext(engine._RunState(), step, "", 0)
	before = ai.config.amendments()
	assert ctx._replace_param("value", "Ann") and ai.config.amendments() == before + 1
	values = [
		store.categories[0].workflows[0].actions[0].params["value"]
		for store in (ai.config.get_store(), untouched, changed)
	]
	assert values == ["Ann", "Ann", "the user's choice"] and step.params["value"] == "Ann"
	assert _saved(nvda)["categories"][0]["workflows"][0]["actions"][0]["params"]["value"] == "Ann"
