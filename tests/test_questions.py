"""Ask several questions: which questions apply, what they answer, and where they can be."""

import pytest
from keycubes_helpers import action


def question(name, **params):
	return action("question", **{"question": name.title(), "varName": name, **params})


def when(expr, op="equals", value=""):
	return {"when": "if", "expr": expr, "op": op, "value": value}


@pytest.fixture
def form(nvda):
	"""Builds the form of some questions, with the variables its answers go to."""
	from keycubes.actions import engine
	from keycubes.actions.builtins._questions import Form, Question
	from keycubes.model import Action

	def _form(*questions, **variables):
		state = engine._RunState()
		state.variables.update(variables)
		ctx = engine.ActionContext(state, Action(type="askQuestions", children={"questions": list(questions)}), "", 0)
		asked = [Question(params, ctx.interpolate) for _type, params in ctx.block_items("questions")]
		return Form(ctx, asked), state.variables

	return _form


def test_answers_go_to_their_variables(form):
	built, variables = form(question("to"), question("urgent", kind="yesNo", checked=True))
	assert [q.default for q in built.questions] == ["", "yes"]
	assert built.submit(["Sara", "no"]) == [True, True]
	assert variables == {"to": "Sara", "urgent": "no"}


def test_a_condition_follows_the_earlier_answer(form):
	built, variables = form(
		question("what", kind="list", items="describe\nedit"),
		question("change", **when("{what}", "startsWith", "edit")),
	)
	assert built.submit(["describe", "typed before"]) == [True, False]
	assert variables["change"] == ""  # not the text of a question nobody can see
	assert built.submit(["edit", "brighter"]) == [True, True]
	assert variables["change"] == "brighter"


def test_hiding_a_question_hides_those_that_depend_on_it(form):
	built, _variables = form(
		question("a", kind="yesNo"),
		question("b", **when("{a}", value="yes")),
		question("c", **when("{b}", "isNotEmpty")),
	)
	assert built.submit(["yes", "text", ""]) == [True, True, True]
	assert built.submit(["no", "text", ""]) == [True, False, False]


def test_two_questions_can_share_a_variable(form):
	built, variables = form(
		question("kind", kind="list", items="short\nlong"),
		question("text", **when("{kind}", value="short")),
		action("question", question="Text", varName="text", kind="multiline", **when("{kind}", value="long")),
	)
	built.submit(["short", "one", "two"])
	assert variables["text"] == "one"
	built.submit(["long", "one", "two"])
	assert variables["text"] == "two"


def test_a_condition_can_use_earlier_actions(form):
	built, _variables = form(question("a", **when("{found}", "isEmpty")), found="something")
	assert built.submit([""]) == [False]


def test_texts_are_filled_in_and_the_default_item_is_selected(form):
	built, _variables = form(
		question("pick", question="Which {thing}?", kind="list", items="{names}", default="b"), thing="file", names="a\n\nb"
	)
	(only,) = built.questions
	assert (only.label, only.items, only.default) == ("Which file?", ["a", "b"], "b")


def test_a_list_without_items_is_an_error(form):
	with pytest.raises(ValueError, match="Pick has no items"):
		form(question("pick", kind="list", items="{nothing}"))


def test_fields_that_do_not_apply_are_ignored(form):
	built, _variables = form(question("a", kind="yesNo", default="old text", required=True))
	(only,) = built.questions
	assert (only.default, only.required) == ("no", False)


@pytest.mark.parametrize("kind", ["file", "folder"])
def test_a_path_has_to_be_complete(form, kind):
	built, _variables = form(question("a", kind=kind), question("b", kind=kind, required=True), question("c", required=True))
	optional, required, text = built.questions
	assert not optional.problem("") and not optional.problem("C:\\أ\\a.txt") and not required.problem("\\\\server\\share")
	assert required.problem("") == "This question needs an answer: B" == required.problem(" ")
	for path in ("a.txt", "C:a.txt", "\\a.txt", "https://a.example/"):
		assert required.problem(path) == "This question needs a full path, starting with the drive: B"
	assert text.problem("") and not text.problem("a.txt")


def test_a_path_works_in_a_condition(form):
	built, variables = form(question("a", kind="file", default="{x}"), question("b", **when("{a}", "isNotEmpty")), x="C:\\a")
	assert [q.default for q in built.questions] == ["C:\\a", ""]
	assert built.submit(["C:\\a", "x"]) == [True, True] and variables == {"x": "C:\\a", "a": "C:\\a", "b": "x"}
	assert built.submit(["", "x"]) == [True, False]


# -- the action -------------------------------------------------------------


def _ask(*questions, **params):
	result = action("askQuestions", **params)
	result.children = {"questions": list(questions)}
	return result


@pytest.mark.parametrize(
	("questions", "message"),
	[([], "There are no questions"), (["announce"], "can only hold questions")],
)
def test_a_block_without_questions_is_an_error(run, questions, message):
	assert any(message in text for text in run([_ask(*map(action, questions))]))


def test_no_dialog_if_no_question_applies(run):
	spoken = run([_ask(question("a", **when("{x}", value="1"))), action("announce", message="after")])
	assert "after" in spoken


def test_a_question_does_not_run_by_itself(run):
	assert any("only works in Ask several questions" in text for text in run([question("a")]))


# -- the manager ------------------------------------------------------------


@pytest.fixture
def store(nvda):
	from keycubes import actions  # noqa: F401 - registers the actions
	from keycubes.model import Category, Store, Workflow

	ask = _ask(question("a"), question("b"))
	steps = [ask, action("conditional"), action("announce", message="{a}")]
	other = Workflow(name="Other", actions=[_ask()])
	return Store(categories=[Category(name="C", workflows=[Workflow(name="W", actions=steps), other])])


def test_questions_are_only_offered_in_their_block(store):
	from keycubes import outline
	from keycubes.outline import ACTION, SLOT, WORKFLOW, Node

	workflow = store.categories[0].workflows[0]
	ids = lambda node: [t.id for t in outline.action_types(node)]  # noqa: E731
	assert ids(Node(ACTION, workflow.actions[0])) == ["question"]
	for node in (Node(WORKFLOW, workflow), Node(SLOT, workflow.actions[1], "then")):
		assert "question" not in ids(node) and "askQuestions" in ids(node)


def test_questions_only_move_to_other_questions(store):
	from keycubes import outline
	from keycubes.outline import ACTION, Node

	workflow = store.categories[0].workflows[0]
	places = [label for _node, label in outline.destinations(store, Node(ACTION, workflow.actions[0].children["questions"][0]))]
	assert places == ["C / Other / Ask several questions (one dialog)"]
	places = [label for _node, label in outline.destinations(store, Node(ACTION, workflow.actions[2]))]
	assert places and not any("questions" in label for label in places)


def test_later_actions_can_insert_the_answers(store):
	from keycubes import outline

	workflow = store.categories[0].workflows[0]
	names = [n for earlier in outline.actions_before(workflow, workflow.actions[2]) for n in outline.produced_names(earlier)]
	assert {"a", "b"} <= set(names)
	second = workflow.actions[0].children["questions"][1]
	names = [n for earlier in outline.actions_before(workflow, second) for n in outline.produced_names(earlier)]
	assert "a" in names and "b" not in names


def test_a_conditional_question_says_so_in_the_tree(store):
	from keycubes.outline import action_label

	assert action_label(question("a"), store) == "A"
	assert action_label(question("a", **when("{b}", value="1")), store) == "A (conditional)"
