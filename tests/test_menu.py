"""Choose from a menu: the choices, their blocks, and what the manager does with them."""

import pytest
from keycubes_helpers import action, run_from


def _choice(name, *steps):
	result = action("choice", name=name)
	result.children = {"body": list(steps)}
	return result


def _menu(*choices, **params):
	result = action("chooseFromMenu", **params)
	result.children = {"choices": list(choices)}
	return result


def _say(text=""):
	return action("announce", message=text)


def _result(text):
	return action("setVariable", name="x", value=text)


def _spoken(run, *actions):
	return run(list(actions), onStart=[], onFinish=[])


# -- running --------------------------------------------------------------------------
def test_the_chosen_block_runs(run, nvda, dialogs):
	menu = _menu(_choice("One", _say("1")), _choice("Two", _say("2"), _say("{choice}")), prompt="Which {x}?")
	assert _spoken(run, _result("number"), menu, _say("after {choice}")) == ["2", "Two", "after Two"]
	assert dialogs.texts == ("", "Which number?") and dialogs.question.items == ["One", "Two"]
	assert dialogs.events == ["pre", "shown", "post", "destroyed"]
	nvda.spoken.clear()
	dialogs.index = 0
	assert _spoken(run, menu) == ["1"]


def test_names_that_are_equal_missing_or_filled_in(run, nvda, dialogs):
	menu = _menu(_choice("Same", _say("1")), _choice("Same", _say("2")), _choice("{x}", _say("3")), _choice("a {y}\n b", _say("4")))
	for index, spoken in enumerate(("1", "2", "3", "4")):
		nvda.spoken.clear()
		dialogs.index = index
		assert _spoken(run, action("setVariable", name="y", value="{date"), menu, _say("[{choice}]"))[0] == spoken
		assert dialogs.question.items == ["Same", "Same", "(unnamed)", "a {date b"]
	assert nvda.spoken[-1] == "[a {date b]"


def test_a_name_from_another_place_is_not_expanded_again(run, nvda, dialogs):
	nvda.clipboard = "{selectedText}"
	_spoken(run, _menu(_choice("{clipboard}"), _choice("b")))
	assert dialogs.question.items == ["{selectedText}", "b"]


def test_a_choice_without_actions(run, dialogs):
	assert _spoken(run, _result("before"), _menu(_choice("a"), _choice("b")), _say()) == ["before"]


def test_the_result_of_the_block_goes_on(run, dialogs):
	menu = _menu(_choice("a", _result("1")), _choice("b", action("transformText", operation="upper"), _say("inside")))
	assert _spoken(run, _result("before"), menu, _say()) == ["inside", "BEFORE"]


def test_cancelling_ends_the_workflow_quietly(run, dialogs):
	dialogs.answer = 5101
	assert run([_menu(_choice("a", _say("1"))), _say("after")]) == ["Running Test"]


def test_stopping_and_failing_inside(run, nvda, dialogs):
	menu = _menu(_choice("a"), _choice("b", action("stopWorkflow"), _say("never")))
	assert run([menu, _say("after")]) == ["Running Test", "Test done"]
	nvda.spoken.clear()
	fails = action("calculate", expression="1/0")
	menu = _menu(_choice("a"), _choice("b", fails, _say("next")))
	assert run([menu, _say("after")]) == ["Running Test", "Error in Calculate: The calculation divides by zero."]
	nvda.spoken.clear()
	fails.onError = "continue"
	assert run([menu, _say("after")])[2:] == ["next", "after", "Test done"]


def test_a_menu_in_a_menu(run, nvda, dialogs):
	inner = _menu(_choice("x"), _choice("y", _say("{choice}, {inner}")), variable="inner")
	assert _spoken(run, _menu(_choice("a"), _choice("b", inner))) == ["b, y"]


@pytest.mark.parametrize(
	("choices", "message"),
	[([], "The menu has no choices"), ([_say], "can only hold choices")],
)
def test_a_block_without_choices_is_an_error(run, dialogs, choices, message):
	(spoken,) = _spoken(run, _menu(*(make("x") for make in choices)))
	assert message in spoken and not dialogs.events


def test_a_choice_does_not_run_by_itself(run):
	(message,) = _spoken(run, _choice("a", _say("never")))
	assert "only works in Choose from a menu" in message


# -- the manager ----------------------------------------------------------------------
@pytest.fixture
def outline(engine):
	from keycubes import outline

	return outline


def _store(*actions):
	from keycubes.model import Category, Store, Workflow

	return Store(categories=[Category(name="C", workflows=[Workflow(name="W", actions=list(actions))])])


def _labels(outline, *actions):
	store = _store(*actions)
	found = outline.labels(store)
	return [found[node.key] for node, _parent in outline.walk(store)][3:]


def test_the_tree(outline):
	menu = _menu(_choice("Mail", _say("1")), _choice(""), prompt="Send how?")
	assert _labels(outline, menu) == [
		"Choose from a menu: Send how?", "Mail", "Announce message: 1", "Choice, empty",
	]  # fmt: skip
	assert _labels(outline, _menu(prompt="Which?")) == ["Choose from a menu: Which?, empty"]


def test_what_can_be_added_where(outline):
	from keycubes.outline import ACTION, WORKFLOW, Node

	menu = _menu(_choice("a", _say()))
	choice, store = menu.children["choices"][0], _store(menu)
	menu, choice = Node(ACTION, menu), Node(ACTION, choice)
	assert outline.only_type(menu).id == "choice" == outline.default_type(menu).id
	for ordinary in (choice, Node(WORKFLOW, store.categories[0].workflows[0])):
		types = {known.id for known in outline.action_types(ordinary)}
		assert outline.only_type(ordinary) is None and "chooseFromMenu" in types and "choice" not in types
	# Add on the menu gives a choice, and on a choice an action.
	for node in (menu, choice):
		assert outline.place_for_new(store, node) == (node, None)
	container, index = outline.place_after(store, choice)
	assert (container.key, index) == (menu.key, 1)
	assert outline.is_alternative(store, choice) and not outline.is_alternative(store, menu)
	assert not outline.is_alternative(store, outline.children(choice)[0])


def test_a_new_menu_has_two_choices(outline):
	from keycubes.actions.registry import get

	first, second = (outline.first_items(get("chooseFromMenu"))["choices"] for _time in range(2))
	assert [item.params for item in first] == [{"name": "Choice 1"}, {"name": "Choice 2"}]
	assert first[0] is not second[0] and first[0].id != second[0].id and first[0].params is not second[0].params
	assert outline.first_items(get("askQuestions")) == {}


def test_moving_a_choice(outline):
	from keycubes.outline import ACTION, Node

	menu, other = _menu(_choice("a", _say("1")), _choice("b")), _menu(prompt="Other")
	store = _store(menu, other)
	first = menu.children["choices"][0]
	node = Node(ACTION, first)
	assert outline.shift(store, node, 1) and menu.children["choices"][1] is first
	((place, label),) = outline.destinations(store, node)
	assert label == "C / W / Choose from a menu: Other"
	outline.move_to(store, node, place)
	assert other.children["choices"] == [first] and first.children["body"]


def test_a_copy_of_a_choice_keeps_the_names_of_its_results(outline):
	from keycubes import transfer
	from keycubes.outline import ACTION, Node

	step = action("calculate", expression="1")
	step.outputName = "sum"
	menu = _menu(_choice("a", step))
	store = _store(menu)
	copied, _cleared = transfer.duplicate(Node(ACTION, menu.children["choices"][0]), store)
	assert copied.params["name"] == "a" and copied.children["body"][0].outputName == "sum"
	assert copied.children["body"][0].id != step.id
	copied, _cleared = transfer.duplicate(Node(ACTION, menu), store)  # both menus run
	assert copied.children["choices"][0].children["body"][0].outputName == "sum2"


def test_the_filter_finds_choices(outline):
	menu = _menu(_choice("Mail", _say("1")), _choice("Chat"))
	store = _store(menu)
	texts = outline.search_texts(store, outline.labels(store))
	assert [node.obj for node in outline.matches(store, ["mail"], texts).found] == [menu.children["choices"][0]]


# -- results and variables ------------------------------------------------------------
def _last(outline, *actions):
	return _labels(outline, *actions)[-1]


def test_what_comes_after_a_menu_works_on(outline):
	say = "Announce message: "
	sums = [_choice(name, _say("x"), action("calculate", expression="1")) for name in "ab"]
	assert _last(outline, _result("1"), _menu(*sums), _say()) == say + "result of Choose from a menu"
	assert _last(outline, _result("1"), _menu(*sums, _choice("c")), _say()) == say + "previous result"
	assert _last(outline, _result("1"), _menu(_choice("c", _say("x"))), _say()) == say + "result of Set variable"
	nested = _choice("n", _menu(*sums))
	assert _last(outline, _menu(sums[0], nested), _say()) == say + "result of Choose from a menu"


def test_what_a_choice_works_on(outline):
	"""Not on what other choices do, and it is no loop."""
	steps = [_say(), action("calculate", expression="1")]
	labels = _labels(outline, _result("1"), _menu(_choice("a", *steps), _choice("b", _say())))
	assert [label for label in labels if label.startswith("Announce")] == ["Announce message: result of Set variable"] * 2


def test_variables_that_a_choice_can_use(outline):
	first, second = (action("setVariable", name=name, value="1") for name in ("first", "second"))
	inside = _say()
	menu, after = _menu(_choice("a", first), _choice("b", second, inside), variable="picked"), _say()
	workflow = _store(menu, after).categories[0].workflows[0]

	def names(target):
		return [name for earlier in outline.actions_before(workflow, target) for name in outline.produced_names(earlier)]

	assert names(inside) == ["picked", "second"]
	assert names(after) == ["picked", "first", "second"]


# -- import ---------------------------------------------------------------------------
def test_an_import_looks_inside_the_choices(outline):
	from keycubes import transfer
	from keycubes.model import Category, Service, Workflow

	store = _store(
		_menu(_choice("a"), _choice("{secret:one}", action("runScript", language="python", script="x"))),
		_menu(_choice("b", action("aiRequest", prompt="{secret:two}", service="s"), run_from("other"))),
	)
	store.services.append(Service(id="s", name="S", kind="other", address="https://example.com"))
	timed = Workflow(name="Timed", triggerType="interval", triggerParams={"minutes": 5})
	store.categories.append(Category(name="O", id="other", workflows=[timed]))
	main = store.categories[0].workflows[0]
	assert [workflow.name for _category, workflow in transfer.powerful_imports(store, _store())] == ["W"]
	assert outline.secret_names([main]) == ["one", "two"]
	assert {service_id for _capability, service_id in outline.services_used([main])} == {"s"}
	assert [workflow for _category, workflow in transfer.missing_targets(store, [main])] == [timed]
	assert transfer.parse_pack(store.to_dict()).store.to_dict()["categories"] == store.to_dict()["categories"]


@pytest.mark.parametrize("inner", [{"type": "choice", "params": {"name": ["a"]}}, {"type": "choice", "children": {"body": [{"type": "announce", "params": {"message": {}}}]}}])
def test_an_import_checks_the_values_in_choices(outline, inner):
	from keycubes import transfer

	menu = {"type": "chooseFromMenu", "params": {}, "children": {"choices": [inner]}}
	with pytest.raises(transfer.PackError):
		transfer.parse_pack({"categories": [{"name": "C", "workflows": [{"name": "W", "actions": [menu]}]}]})


def test_the_name_of_the_variable_is_free(engine):
	from keycubes.actions import registry

	taken = set(engine._SNAPSHOT_BUILTINS) | {"input", "previous", "clipboard", "battery", "date", "time"}
	for known in registry.all():
		if type(known).__module__.startswith("keycubes.") and known.id != "chooseFromMenu":
			taken |= set(known.produced_vars({field.name: field.default for field in known.fields}))
	assert registry.get("chooseFromMenu").produced_vars({}) == ["choice"] and "choice" not in taken
