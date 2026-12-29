"""Set variable: variables of one run, and those that workflows remember."""

import threading

import pytest
from keycubes_helpers import action


def _remember(name, value="", **params):
	return action("setVariable", name=name, value=value, remember=True, **params)


def _say(message):
	return action("announce", message=message)


def _spoken(run, *actions):
	return list(run(list(actions), onStart=[], onFinish=[]))[-sum(a.type != "setVariable" for a in actions):]


@pytest.fixture
def state(nvda):
	from keycubes import state

	return state


def test_counting(act, state):
	def count(**params):
		return act("setVariable", name="runs", operation="add", **params)

	assert [count(), count(number="2")] == ["1", "2"]  # each time a run of its own
	assert state.get("runs") == ""
	assert [count(remember=True), count(remember=True, number="-3")] == ["1", "-2"]
	assert count(remember=True, number="{x}", variables={"x": "٠٫١"}) == "-1.9"
	assert count(variables={"runs": "0.1"}, number="0.2") == "0.3"
	assert count(variables={"runs": "9" * 40}) == "1" + "0" * 40
	assert state.get("runs") == "-1.9"


def test_only_numbers_can_be_added(act, state):
	state.set("runs", "a text")
	for params in ({"remember": True}, {"variables": {"runs": "a text"}}):
		with pytest.raises(ValueError, match="value of the variable is not a number"):
			act("setVariable", name="runs", operation="add", **params)
	with pytest.raises(ValueError, match="What to add is not a number"):
		act("setVariable", name="runs", operation="add", number="many", remember=True)
	assert state.get("runs") == "a text"


def test_setting_and_deleting(run, state):
	spoken = _spoken(run, _remember("x", "1"), _say("[{x}{global:x}]"), action("setVariable", name="x", operation="delete"), _say("[{x}{global:x}]"))
	assert spoken[-2:] == ["[11]", "[]"]
	run([_remember("x", "2")])
	assert state.get("x") == "2"
	run([action("setVariable", name="x", value="only now")])
	assert state.get("x") == "2"


def test_an_unknown_operation(act):
	with pytest.raises(ValueError, match="unknown option: read"):
		act("setVariable", name="x", operation="read")


def test_a_name_that_no_placeholder_can_have(act):
	for name in ("{x}", "a:b"):
		with pytest.raises(ValueError, match="cannot contain braces or a colon"):
			act("setVariable", name=name, value="1")
	with pytest.raises(ValueError, match='"Variable name" is empty'):
		act("setVariable", name="{x}", value="1", remember=True)


def test_a_workflow_has_what_it_remembered(run, state):
	state.set("last", "Monday")
	nested = action("conditional", subject="custom", expr="{last}", op="equals", value="Monday")
	nested.children = {"then": [_say("again, {last}"), _remember("last", "Tuesday")]}
	from_variable = _say("")
	from_variable.inputFrom = "var:last"
	assert _spoken(run, nested, from_variable) == ["again, Monday", "Tuesday"]


def test_values_inside_a_remembered_json_text(run, state):
	state.set("place", '{"city": "Makkah"}')
	assert _spoken(run, _say("{place.city}"), _remember("place", "{place}")) == ["Makkah"]


def test_other_workflows_need_to_say_so(run, state):
	"""Otherwise a name that is empty by mistake would have a value nobody expects, and any workflow could
	change what {clipboard} or {date} means in all others."""
	state.set("answer", "old")
	state.set("date", "never")
	spoken = _spoken(run, _say("[{answer}] {global:answer}"), _say("{date}"))
	assert spoken[0] == "[] old" and spoken[1] != "never"
	# In the workflow that remembers it, it counts as any other variable.
	assert _spoken(run, _say("{date}"), _remember("date", "always")) == ["never"]


def test_a_workflow_run_by_another_has_what_it_remembered(run, state):
	from keycubes import config
	from keycubes.model import Category, Store, Workflow

	state.set("n", "7")
	inner = Workflow(name="Inner", actions=[_say("{n}"), _remember("n", operation="add")])
	config.get_store()  # reads the file, which has to come before writing it
	config.set_store(Store(categories=[Category(name="C", workflows=[inner])]))
	again = action("runSubWorkflow", workflowId=inner.id)
	assert _spoken(run, again, again) == ["7", "8"]


def test_a_name_that_depends_on_the_app(run, nvda, state):
	nvda.app = "notepad"
	note = _remember("note for {focusedApp}", "Milk: {{date}}")
	assert _spoken(run, note, _say("{global:note for {focusedApp}}")) == ["Milk: {date}"]
	assert state.get("note for notepad") == "Milk: {date}"
	assert _spoken(run, _say("{global:note for {nothing}}{{global:x}}")) == ["{global:x}"]


def test_a_secret_is_named_openly(engine):
	"""A name that is only known during the run would be missing in the warning of an import."""
	run_state = engine._RunState()
	run_state.variables["x"] = "bank"
	assert engine._interpolate("{secret:{x}}", run_state, "") == "{secret:bank}"


def test_two_workflows_lose_no_step(act, state):
	def count():
		for _step in range(25):
			act("setVariable", name="n", operation="add", remember=True)

	threads = [threading.Thread(target=count) for _ in range(4)]
	for thread in threads:
		thread.start()
	for thread in threads:
		thread.join()
	assert state.get("n") == "100"


def test_which_placeholders_the_editor_offers(engine):
	from keycubes import outline
	from keycubes.model import Category, Store, Workflow

	own = Workflow(name="A", actions=[_remember("runs", operation="add"), action("setVariable", name="now", value="1")])
	other = Workflow(name="B", actions=[_remember("runs"), _remember("city"), _remember("note {focusedApp}")])
	store = Store(categories=[Category(name="C", workflows=[own, other])])
	assert outline.remembered_placeholders(store, own) == [("runs", "runs"), ("city", "global:city")]
	assert outline.produced_names(action("setVariable", name="x", operation="delete")) == []


def test_which_fields_apply(engine):
	from keycubes.actions import registry

	def state_of(**values):
		found = registry.get("setVariable").form_state({"operation": "set", "remember": False, **values})
		return found.disabled, found.literal

	assert state_of() == ({"number"}, {"name"})
	assert state_of(remember=True) == ({"number"}, set())
	assert state_of(operation="add") == ({"value", "inputFrom"}, {"name"})
	assert state_of(operation="delete") == ({"value", "inputFrom", "number", "remember", "outputTo"}, set())
