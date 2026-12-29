"""Stop or go back: menus and repetitions inside each other, and what stays afterwards."""

import types

import pytest
from keycubes_helpers import action


def _choice(name, *steps):
	result = action("choice", name=name)
	result.children = {"body": list(steps)}
	return result


def _menu(name, *choices, **params):
	result = action("chooseFromMenu", prompt=name, **params)
	result.children = {"choices": list(choices)}
	return result


def _repeat(count, *steps, **params):
	loop = action("repeat", **({"count": count} | params))
	loop.children = {"body": list(steps)}
	return loop


def _if(value, *then):
	"""Runs ``then`` if {number} is ``value``."""
	result = action("conditional", subject="custom", expr="{number}", op="equals", value=str(value))
	result.children = {"then": list(then)}
	return result


def _say(text):
	return action("announce", message=text)


def _set(name, value):
	return action("setVariable", name=name, value=value)


def _go(operation, **params):
	return action("stopWorkflow", operation=operation, **params)


@pytest.fixture
def menus(nvda, engine, monkeypatch):
	"""Answers menus with the names in ``answers``, and Escape with None. ``shown`` has their questions."""
	from keycubes.actions.builtins import _dialogs

	state = types.SimpleNamespace(answers=[], shown=[])

	def choose(ctx, question, items):
		state.shown.append(question)
		answer = state.answers.pop(0)
		if answer is None:
			ctx.cancel()
		return items.index(answer)

	monkeypatch.setattr(_dialogs, "choose", choose)
	return state


@pytest.fixture
def spoken(run, nvda, engine):
	def _spoken(*actions):
		del nvda.spoken[:]
		run(list(actions), onStart=[], onFinish=["speak"])
		assert not engine.running() and not engine._at_end
		return list(nvda.spoken)

	return _spoken


# -- menus ----------------------------------------------------------------------------
def test_showing_a_menu_again(menus, spoken):
	menu = _menu("M {n}", _choice("Again", _set("n", "2"), _go("menu"), _say("never")), _choice("Done", _say("{n}")))
	menus.answers = ["Again", "Again", "Done"]
	assert spoken(_set("n", "1"), menu, _say("after {choice}")) == ["2", "after Done", "Test done"]
	assert menus.shown == ["M 1", "M 2", "M 2"]  # the texts are those of the moment


def test_back_to_the_previous_menu(menus, spoken):
	inner = _menu("Inner", _choice("Back", _go("previousMenu")), _choice("Go", _say("{choice}, {in}")), variable="in")
	outer = _menu("Outer", _choice("More", inner, _say("rest")), _choice("Exit", _go("stop", message="Bye")))
	menus.answers = ["More", "Back", "More", "Go"]
	assert spoken(outer, _say("after")) == ["More, Go", "rest", "after", "Test done"]
	assert menus.shown == ["Outer", "Inner"] * 2
	menus.answers = ["More", "Back", "Exit"]
	assert spoken(outer, _say("after")) == ["Bye", "Test done"]


def test_three_menus(menus, spoken):
	third = _menu("3", _choice("Back", _go("previousMenu")), _choice("Same", _go("menu")))
	second = _menu("2", _choice("On", third), _choice("Back", _go("previousMenu")))
	first = _menu("1", _choice("On", second), _choice("End"))
	menus.answers = ["On", "On", "Same", "Back", "Back", "End"]
	assert spoken(first) == ["Test done"]
	assert menus.shown == ["1", "2", "3", "3", "2", "1"]


def test_escape_ends_everything_also_after_going_back(menus, spoken, run, nvda):
	inner = _menu("Inner", _choice("Back", _go("previousMenu")), _choice("x"))
	outer = _menu("Outer", _choice("More", inner), _choice("x"))
	for answers in (["More", None], ["More", "Back", None], ["More", "Back", "More", None]):
		menus.answers = answers
		assert spoken(_repeat(3, outer), _say("after")) == []


def test_the_result_after_going_back(menus, spoken):
	menu = _menu("{previous}", _choice("Set", _set("x", "new"), _go("menu")), _choice("Done"))
	menus.answers = ["Set", "Done"]
	assert spoken(_set("x", "old"), menu, action("announce", message="")) == ["new", "Test done"]
	assert menus.shown == ["old", "new"]


# -- repetitions ----------------------------------------------------------------------
def test_ending_a_round_or_all(spoken):
	loop = _repeat(4, _say("{number}"), _if(2, _go("nextRound")), _if(3, _go("endLoop")), _say("end of {number}"))
	assert spoken(loop, _say("{number} of {count}")) == ["1", "end of 1", "2", "3", "3 of 4", "Test done"]


def test_only_the_nearest_repetition_ends(spoken):
	def nested(operation):
		inner = _repeat(3, _if(2, _go(operation)), _say("{number}"))
		return _repeat(0, inner, _say("{item} {number}/{count}"), mode="items", items="a\nb")

	# The variables of the outer one come back.
	assert spoken(nested("endLoop")) == ["1", "a 1/2", "1", "b 2/2", "Test done"]
	assert spoken(nested("nextRound")) == ["1", "3", "a 1/2", "1", "3", "b 2/2", "Test done"]


def test_while(spoken):
	loop = action("while", subject="custom", expr="{n}", op="notEquals", value="0")
	loop.children = {"body": [
		action("setVariable", name="n", operation="add"), _say("{n}"),
		_repeat(1, _set("number", "{n}"), _if(2, _go("endLoop"))),
		action("conditional", subject="custom", expr="{n}", op="equals", value="4"), _say("same round"),
	]}  # fmt: skip
	loop.children["body"][3].children = {"then": [_go("endLoop")], "else": [_go("nextRound")]}
	assert spoken(_set("n", "1"), loop, _say("after")) == ["2", "3", "4", "after", "Test done"]


# -- both -----------------------------------------------------------------------------
def test_a_menu_in_a_repetition(menus, spoken):
	menu = _menu(
		"{number}", _choice("Skip", _go("nextRound")), _choice("Enough", _go("endLoop")), _choice("Again", _go("menu")),
		_choice("Do", _say("did {number}")),
	)  # fmt: skip
	menus.answers = ["Do", "Skip", "Again", "Again", "Do", "Enough"]
	assert spoken(_repeat(9, menu, _say("rest")), _say("after")) == ["did 1", "rest", "did 3", "rest", "after", "Test done"]
	assert menus.shown == ["1", "2", "3", "3", "3", "4"]


def test_a_repetition_between_two_menus(menus, spoken):
	inner = _menu("{number}/{count}", _choice("Next", _go("nextRound")), _choice("Back", _go("previousMenu")), _choice("Same", _go("menu")))
	outer = _menu("Outer", _choice("Loop", _repeat(3, inner), _say("after the loop")), _choice("End"))
	menus.answers = ["Loop", "Next", "Same", "Back", "Loop", "Next", "Next", "Next"]
	assert spoken(_repeat(1, outer, _say("{number}/{count}"))) == ["after the loop", "1/1", "Test done"]
	assert menus.shown == ["Outer", "1/3", "2/3", "2/3", "Outer", "1/3", "2/3", "3/3"]
	# A repetition around the menus ends from inside of all of them.
	menus.answers = ["Leave"]
	assert spoken(_repeat(3, _menu("M", _choice("Leave", _go("endLoop"), _say("never")))), _say("on")) == ["on", "Test done"]


# -- where it cannot work --------------------------------------------------------------
_NO_LOOP, _NO_MENU = "This action is not inside a repetition.", "This action is not in a menu."
_NO_SECOND_MENU = "This action is not in a menu that is inside another menu."


@pytest.mark.parametrize(
	("operation", "message"),
	[("endLoop", _NO_LOOP), ("nextRound", _NO_LOOP), ("menu", _NO_MENU), ("previousMenu", _NO_SECOND_MENU), ("x", "This action has an unknown option: x")],
)
def test_in_the_wrong_place_it_fails(menus, spoken, operation, message):
	error = "Error in Stop or go back: " + message
	assert spoken(_go(operation), _say("never")) == [error]
	go = _go(operation)
	go.onError = "continue"
	assert spoken(go, _say("on")) == [error, "on", "Test done"]
	if operation not in ("menu", "x"):
		menus.answers = ["a"]
		assert spoken(_menu("M", _choice("a", _go(operation)))) == [error]


def test_a_workflow_does_not_leave_the_one_that_runs_it(menus, spoken):
	from keycubes import config
	from keycubes.model import Category, Store, Workflow

	inner = Workflow(name="Inner", actions=[_say("in"), _go("endLoop"), _say("never")])
	config._store = Store(categories=[Category(name="C", workflows=[inner])])
	call = action("runSubWorkflow", workflowId=inner.id)
	assert spoken(_repeat(3, call), _say("never")) == ["in", "Error in Stop or go back: " + _NO_LOOP]
	# Its own repetitions and menus work, and afterwards those of the caller again.
	inner.actions = [_repeat(3, _say("in {number}"), _go("endLoop"))]
	assert spoken(_repeat(5, call, _go("endLoop")), _say("on")) == ["in 1", "on", "Test done"]
	inner.actions = [_go("stop"), _say("never")]
	menus.answers = ["Run", "End"]
	assert spoken(_menu("M", _choice("Run", call, _go("menu")), _choice("End"))) == ["Test done"]
	assert menus.shown == ["M", "M"]


# -- a menu without an end, the stop command, and what is running ----------------------
class _Endless:
	"""An action of another add-on that is a menu, and chooses without asking."""

	def __new__(cls, shown):
		from keycubes.actions.base import KeycubesAction

		class Endless(KeycubesAction):
			id = displayName = "test.endless"
			blocks = [("body", "Actions")]
			isMenu = consumesInput = True

			def run(self, ctx, params, input):
				shown.append((input, [step.name for step in ctx._run.steps]))
				ctx.run_children("body")

		return Endless


@pytest.fixture
def endless(engine):
	from keycubes.actions import registry

	shown = []
	added = registry.register(_Endless(shown))
	result = action("test.endless")
	result.inputFrom = "previous"
	yield result, shown
	registry.unregister(added)


def test_a_menu_that_is_shown_without_an_end(endless, engine, monkeypatch, spoken):
	menu, shown = endless
	monkeypatch.setattr(engine, "MAX_ROUNDS", 5)
	menu.children = {"body": [_set("x", "new"), _go("menu")]}
	assert spoken(_set("x", "old"), menu, _say("never")) == ["Error in test.endless: The menu was shown 5 times."]
	assert shown == [("old", ["test.endless"])] * 5  # the same input, and nothing piles up


def test_the_stop_command_ends_it(endless, engine, nvda):
	from keycubes.model import Workflow

	menu, shown = endless
	menu.children = {"body": [_go("menu")]}
	workflow = Workflow(name="W", actions=[menu, _say("never")], onStart=[])
	engine.run_workflow(workflow)
	nvda.pump_until(lambda: len(shown) > 3)
	engine.cancel_all()
	nvda.pump_until(lambda: not engine.is_running(workflow.id))
	assert nvda.spoken == []


def test_what_is_put_back_at_the_end_waits_for_the_end(endless, engine, spoken, nvda):
	"""Going back is not the end of the workflow."""
	from keycubes.actions import registry
	from keycubes.actions.base import KeycubesAction

	log = []

	class Change(KeycubesAction):
		id = displayName = "test.change"

		def run(self, ctx, params, input):
			ctx.call_on_main(lambda: ctx.at_end(log.append, "back"))

	added = registry.register(Change)
	try:
		assert spoken(_repeat(2, action("test.change"), _go("nextRound")), _say("on")) == ["on", "Test done"]
	finally:
		registry.unregister(added)
	assert log == ["back", "back"]


# -- the editor and the tree -----------------------------------------------------------
def test_what_the_editor_offers(engine):
	from keycubes import outline
	from keycubes.actions.registry import get
	from keycubes.model import Workflow

	go = {name: _go("stop") for name in ("top", "loop", "if", "menu", "inner", "both")}
	inner = _menu("Inner", _choice("a", go["inner"], _repeat(2, go["both"])))
	workflow = Workflow(name="W", actions=[
		go["top"], _repeat(2, go["loop"], _if(1, go["if"])), _menu("M", _choice("a", go["menu"], inner)),
	])  # fmt: skip
	offered = {name: outline.jumps_at(workflow, target) for name, target in go.items()}
	loop = ["stop", "endLoop", "nextRound"]
	assert offered == {
		"top": ["stop"], "loop": loop, "if": loop, "menu": ["stop", "menu"], "inner": ["stop", "previousMenu", "menu"],
		"both": ["stop", "previousMenu", "menu", "endLoop", "nextRound"],
	}  # fmt: skip
	assert outline.jumps_at(None, go["top"]) == ["stop"]
	form_state = get("stopWorkflow").form_state
	state = form_state({"operation": "stop", "jumps": loop})
	assert set(state.choices["operation"]) == set(loop) and not state.disabled
	# An action that has been copied to another place keeps its choice until the user makes another one.
	state = form_state({"operation": "menu", "jumps": ["stop"]})
	assert state.choices["operation"] == ["stop", "menu"] and state.disabled == {"message"}


def test_labels(engine):
	from keycubes import outline
	from keycubes.model import Store

	def label(**params):
		return outline.action_label(action("stopWorkflow", **params), Store())

	assert label() == "Stop or go back: Stop the workflow" == label(message=" \n")
	assert label(message="Not found.\nSorry") == "Stop or go back: Stop the workflow, Not found.…".replace(".…", "…")
	assert label(operation="previousMenu", message="old") == "Stop or go back: Back to the previous menu"
	assert "x" in label(operation="x")


def test_what_a_choice_can_use_after_going_back(engine):
	from keycubes import outline
	from keycubes.model import Workflow

	def before(*steps):
		target = action("announce", message="")
		menu = _menu("M", _choice("Set", _set("city", "x"), *steps), _choice("Use", target))
		workflow = Workflow(name="W", actions=[_set("first", "1"), menu])
		names = [name for earlier in outline.actions_before(workflow, target) for name in outline.produced_names(earlier)]
		result = outline.result_before(workflow, target)
		return names, result is workflow.actions[0], result is outline.UNKNOWN

	assert before() == (["first", "choice"], True, False)
	assert before(_go("menu")) == (["first", "choice", "city"], False, True)
	assert before(_go("endLoop")) == (["first", "choice"], True, False)
