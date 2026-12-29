"""The manager's tree: structure, labels, moving items and filtering."""

import copy

import pytest
from keycubes_helpers import action, run_from


@pytest.fixture
def outline(nvda):
	import keycubes.actions  # noqa: F401 - registers the built-in action types
	from keycubes import outline

	return outline


@pytest.fixture
def store(outline):
	"""Two categories; the first workflow holds: If (Then: inner), last."""
	from keycubes.model import Category, Store, Workflow

	block = action("conditional")
	block.children = {"then": [action("announce", message="inner")]}
	first = Workflow(name="First", enabled=True, actions=[block, action("announce", message="last")])
	return Store(
		categories=[
			Category(name="Work", workflows=[first, Workflow(name="Second")]),
			Category(name="Home", apps=["winword"]),
		],
	)


def _at(outline, store, *path):
	nodes, node = outline.roots(store), None
	for index in path:
		node = nodes[index]
		nodes = outline.children(node)
	return node


def test_reading_the_tree_does_not_change_the_data(outline, store):
	before = store.to_dict()
	labels = [outline.label(node, store) for node, _parent in outline.walk(store)]
	assert "Then, 1 action" in labels and "Else, empty" in labels
	assert "Home (only in winword), 0 workflows" in labels
	assert store.to_dict() == before


def test_label_is_the_first_line_cut_short(outline, store):
	assert outline.action_label(action("announce", message="one\ntwo"), store) == "Announce message: one…"
	assert len(outline.action_label(action("announce", message="x" * 500), store)) <= outline.MAX_LABEL


def test_labels_name_the_target_workflow(outline, store):
	target = store.categories[0].workflows[1]
	assert outline.action_label(action("runSubWorkflow", workflowId=target.id), store).endswith("Work / Second")
	assert "(missing workflow)" in outline.action_label(action("runSubWorkflow", workflowId="gone"), store)


# -- which blocks are items -------------------------------------------------------------
def _in_first_workflow(outline, store, type_, **children):
	"""An action with these blocks, as the only one of the first workflow."""
	block = action(type_)
	block.children = children
	store.categories[0].workflows[0].actions = [block]
	return outline.Node(outline.ACTION, block)


def _shown(outline, store, node):
	return [outline.label(child, store) for child in outline.children(node)]


def test_the_content_of_a_single_block_is_directly_under_the_action(outline, store):
	wait = action("wait", length=1, unit="milliseconds")
	loop = _in_first_workflow(outline, store, "repeat", body=[wait])
	(inner,) = outline.children(loop)
	assert (inner.kind, inner.obj) == (outline.ACTION, wait) and outline.parent_of(store, inner).key == loop.key
	assert outline.label(loop, store) == "Repeat: 3 times"
	assert outline.remove(store, inner).key == loop.key  # nothing is left, so the action itself
	assert outline.children(loop) == [] and outline.label(loop, store) == "Repeat: 3 times, empty"
	assert outline.name(loop, store) == "Repeat: 3 times"


def test_reading_and_filling_a_block_that_was_never_filled(outline, store):
	loop = _in_first_workflow(outline, store, "repeat")
	assert outline.items(loop) == [] and loop.obj.children == {}
	assert outline.label(loop, store).endswith(", empty") and loop.obj.children == {}
	new = action("wait", length=1, unit="milliseconds")
	outline.add_item(loop, new)
	assert loop.obj.children == {"body": [new]}


def test_actions_of_a_missing_addon_stay_visible(outline, store):
	"""Nobody knows their blocks, so they have those that hold something."""
	first, second = action("announce", message="1"), action("announce", message="2")
	node = _in_first_workflow(outline, store, "other.addon", body=[first])
	assert outline.label(node, store) == "Unavailable action: other.addon"
	assert _shown(outline, store, node) == ["Announce message: 1"]
	outline.shift(store, outline.children(node)[0], 1)
	node.obj.children["rest"] = [second]
	assert _shown(outline, store, node) == ["body, 1 action", "rest, 1 action"]
	# The block goes with the last action in it, and what stays moves up one level.
	assert outline.remove(store, outline.Node(outline.ACTION, second)).key == node.key
	assert _shown(outline, store, node) == ["Announce message: 1"]
	assert outline.remove(store, outline.Node(outline.ACTION, first)).key == node.key
	assert not outline.holds_items(node) and "empty" not in outline.label(node, store)


def test_a_type_that_gets_or_loses_a_block_hides_nothing(outline, store):
	from keycubes import api

	class Changing(api.KeycubesAction):
		id = "test.changing"
		displayName = "Changing"
		blocks = [("body", "Body")]

	registered = api.register_action(Changing)
	inner, old = action("announce", message="1"), action("announce", message="2")
	node = _in_first_workflow(outline, store, "test.changing", body=[inner])
	assert _shown(outline, store, node) == ["Announce message: 1"]
	registered.blocks = [("body", "Body"), ("end", "At the end")]
	assert _shown(outline, store, node) == ["Body, 1 action", "At the end, empty"]
	registered.blocks = [("body", "Body")]
	node.obj.children = {"body": [], "gone": [old]}
	assert _shown(outline, store, node) == ["Body, empty", "gone, 1 action"]
	body, gone = outline.children(node)
	outline.move_to(store, outline.children(gone)[0], body)
	assert _shown(outline, store, node) == ["Announce message: 2"] and node.obj.children["body"] == [old]
	node.obj.children = {"gone": [old]}
	assert outline.remove(store, outline.Node(outline.ACTION, old)).key == node.key


def test_a_filter_finds_empty_actions(outline, store):
	_in_first_workflow(outline, store, "repeat")
	assert _filtered(outline, store, "repeat empty")[1].workflows == 1




def test_removing_selects_a_neighbour_then_the_parent(outline, store):
	last = _at(outline, store, 0, 0, 2)
	block = _at(outline, store, 0, 0, 1)
	assert outline.remove(store, last).key == block.key
	inner = _at(outline, store, 0, 0, 1, 0, 0)
	assert outline.remove(store, inner).key == _at(outline, store, 0, 0, 1, 0).key
	assert outline.remove(store, block).key == _at(outline, store, 0, 0, 0).key  # the input
	outline.move_to(store, _at(outline, store, 0, 0), _at(outline, store, 1))
	assert outline.remove(store, _at(outline, store, 1, 0)).key == _at(outline, store, 1).key


def test_shift_stops_at_the_ends(outline, store):
	first = _at(outline, store, 0, 0)
	assert outline.shift(store, first, -1) is False
	assert outline.shift(store, first, 1) is True
	assert [wf.name for wf in store.categories[0].workflows] == ["Second", "First"]
	assert outline.shift(store, first, 1) is False


def test_an_action_cannot_move_into_itself_or_where_it_is(outline, store):
	block = _at(outline, store, 0, 0, 1)
	assert [label for _node, label in outline.destinations(store, block)] == ["Work / Second"]
	inner = _at(outline, store, 0, 0, 1, 0, 0)
	labels = [label for _node, label in outline.destinations(store, inner)]
	assert "Work / First" in labels
	assert not any(label.endswith("Then") for label in labels)
	assert any(label.endswith("Else") for label in labels)


def test_moving_in_and_out_of_a_block(outline, store):
	last = _at(outline, store, 0, 0, 2)
	otherwise = _at(outline, store, 0, 0, 1, 1)
	outline.move_to(store, last, otherwise)
	first = store.categories[0].workflows[0]
	assert first.actions[0].children["else"] == [last.obj]
	outline.move_to(store, last, _at(outline, store, 0, 0))
	assert first.actions[-1] is last.obj


def test_places_with_the_same_name_are_numbered(outline, store):
	first, second = store.categories[0].workflows
	loops = [action("repeat") for _number in range(3)]
	wait = action("wait", length=1, unit="milliseconds")
	loops[0].children = {"body": [wait]}
	first.actions, second.actions = loops, [action("repeat")]
	node = outline.Node(outline.ACTION, wait)
	places = outline.destinations(store, node)
	assert [label for _place, label in places] == [
		"Work / First",
		"Work / First / Repeat: 3 times (2)",
		"Work / First / Repeat: 3 times (3)",
		"Work / Second",
		"Work / Second / Repeat: 3 times",
	]
	outline.move_to(store, node, places[1][0])
	assert loops[1].children == {"body": [wait]} and not loops[0].children["body"]


def test_whether_an_item_can_move(outline, store):
	for node, _parent in outline.walk(store):
		assert outline.can_move(store, node) == bool(outline.destinations(store, node))
	del store.categories[1], store.categories[0].workflows[1:]
	assert not outline.can_move(store, _at(outline, store, 0, 0))


def test_how_a_title_names_a_place(outline, store):
	loop = _in_first_workflow(outline, store, "repeat")
	assert outline.place_name(loop, store) == "Repeat"
	choice = action("choice", name="Mail")
	menu = _in_first_workflow(outline, store, "chooseFromMenu", choices=[choice])
	assert outline.place_name(menu, store) == "Choose from a menu"
	assert outline.place_name(outline.Node(outline.ACTION, choice), store) == "Mail"
	assert outline.place_name(outline.Node(outline.SLOT, action("conditional"), "then"), store) == "Then"
	assert outline.place_name(_at(outline, store, 0, 0), store) == ""


def test_moving_a_workflow_to_another_category(outline, store):
	workflow = _at(outline, store, 0, 0)
	((home, label),) = outline.destinations(store, workflow)
	assert label == "Home"
	outline.move_to(store, workflow, home)
	assert store.categories[1].workflows == [workflow.obj]


def _filtered(outline, store, query):
	"""The names of the items that the filter shows, the open ones with ">", and its result."""
	texts = outline.search_texts(store, outline.labels(store))
	found = outline.matches(store, outline.search_key(query).split(), texts)
	shown = [node for node, _parent in outline.walk(store) if node.key not in found.hidden]
	return [">" * (n.key in found.opened) + outline.name(n, store) for n in shown], found


def test_a_filter_shows_matches_and_what_they_are_in(outline, store):
	names, found = _filtered(outline, store, "INNER")
	assert names == [">Work", ">First", ">If condition: Clipboard contains (blank)", ">Then", "Announce message: inner"]
	assert found.workflows == 1 and [node.obj.params["message"] for node in found.found] == ["inner"]
	names, found = _filtered(outline, store, "nothing")
	assert (names, found.found, found.workflows) == ([], [], 0)


def test_a_match_has_everything_in_it(outline, store):
	names, found = _filtered(outline, store, "if cond")
	assert names[2:] == ["If condition: Clipboard contains (blank)", "Then", "Announce message: inner", "Else"]
	names, found = _filtered(outline, store, "work")
	assert names[0] == "Work" and "Announce message: last" in names and "Second" in names and not found.opened
	assert found.workflows == 2 and len(found.found) == 1
	names, found = _filtered(outline, store, "home")  # an empty category
	assert (names, found.workflows) == (["Home"], 0)


def test_the_words_of_a_filter_can_be_in_the_items_around(outline, store):
	assert _filtered(outline, store, "last work")[0] == [">Work", ">First", "Announce message: last"]
	assert _filtered(outline, store, "last home")[0] == []


def test_an_empty_filter_shows_everything(outline, store):
	names, found = _filtered(outline, store, "  ")
	assert len(names) == len(list(outline.walk(store))) and not found.hidden and not found.opened
	assert found.workflows == 2


def test_a_filter_skips_inputs_and_blocks(outline, store):
	store.categories[0].workflows[1].inputChain = ["clipboard"]
	assert _filtered(outline, store, "input")[0] == _filtered(outline, store, "then")[0] == []
	assert "Input: clipboard" in _filtered(outline, store, "second")[0]
	assert not any("Input" in name for name in _filtered(outline, store, "last")[0])


def test_all_labels_at_once_are_the_same_as_one_by_one(outline, store):
	second = store.categories[0].workflows[1]
	second.actions = [action("announce", message="")]
	store.categories[1].workflows.append(type(second)(name="Third", actions=[action("announce", message="")]))
	store.categories[0].workflows[0].actions.append(action("runSubWorkflow", workflowId=second.id))
	labels = outline.labels(store)
	assert labels == {node.key: outline.label(node, store) for node, _parent in outline.walk(store)}
	assert labels[_at(outline, store, 0, 1, 0).key] == "Input: nothing"  # another workflow runs it
	assert labels[_at(outline, store, 1, 0, 0).key] == "Input: nothing, but Announce message needs something"


def test_removing_selects_what_the_filter_shows(outline, store):
	workflow = store.categories[0].workflows[0]
	workflow.actions = [action("announce", message=text) for text in "abcd"]
	hidden = {_at(outline, store, 0, 0, index).key for index in (0, 1, 3)}  # the input, a and c
	assert outline.remove(store, _at(outline, store, 0, 0, 2), hidden).obj.params["message"] == "d"
	assert outline.remove(store, _at(outline, store, 0, 0, 3), hidden).key == _at(outline, store, 0, 0).key


@pytest.mark.parametrize(
	("typed", "name"),
	[("اظهار", "إظهار إشعار"), ("الى", "إلي"), ("الحافظه", "الحافظة"), ("محدد", "مُحدَّد"), ("resume", "Résumé")],
)
def test_search_ignores_marks_and_loose_letters(outline, typed, name):
	assert outline.search_key(typed) in outline.search_key(name)


def test_dependents_include_readers_of_nested_outputs(outline, store):
	workflow = store.categories[0].workflows[0]
	block, last = workflow.actions
	block.children["then"][0].outputName = "my result"
	last.params["message"] = "{my result}"
	assert outline.dependents(workflow, block) == [last]
	assert outline.dependents(workflow, last) == []


def test_variables_of_the_other_block_are_not_offered(outline, store):
	workflow = store.categories[0].workflows[0]
	block, last = workflow.actions
	then = block.children["then"][0]
	otherwise = action("wait", length=1, unit="milliseconds")
	block.children["else"] = [otherwise]
	assert outline.actions_before(workflow, otherwise) == [block]
	assert outline.actions_before(workflow, last) == [block, then, otherwise]


@pytest.mark.parametrize(
	("label", "name"),
	[("API &key (blank if none)", "API key"), ("&Path:", "Path"), ("(&N)", "(N)")],
)
def test_field_name(outline, label, name):
	assert outline.field_name(label) == name


@pytest.mark.parametrize(
	("params", "label"),
	[
		({"subject": "clipboard", "op": "contains", "value": "http"}, "If condition: Clipboard contains http"),
		({"subject": "clipboard", "op": "isEmpty", "value": "x"}, "If condition: Clipboard is empty"),
		({"subject": "custom", "expr": "{battery}", "op": "lt", "value": "20"}, "If condition: {battery} is less than 20"),
		({"value": " "}, "If condition: Clipboard contains (blank)"),
		({"subject": "internet", "op": "available", "value": "x"}, "If condition: Internet connection is available"),
		({"subject": "computer", "op": "notAvailable", "value": "nas"}, "If condition: Computer or website nas is not available"),
	],
)
def test_condition_labels_hold_the_whole_condition(outline, store, params, label):
	assert outline.action_label(action("conditional", **params), store) == label


def test_labels_use_the_names_of_choices(outline, store):
	# Also for a choice that was never stored, which means its default.
	assert outline.action_label(action("repeat"), store) == "Repeat: 3 times"
	assert "unknown option" in outline.action_label(action("repeat", mode="from the future"), store)
	loop = action("while", subject="focusedApp", op="equals", value="notepad")
	assert outline.action_label(loop, store) == "While condition, repeat: Focused app equals notepad"


@pytest.mark.parametrize(
	("language", "script", "shown"),
	[
		("python", "import re\n# Later", "Python, import re…"),
		("python", "\n  # Count the words\nimport re", "Python, comment: Count the words"),
		("python", "#!/usr/bin/env python\n# -*- coding: utf-8 -*-\n\n#####\n## Count #1 ##\n", "Python, comment: Count #1 ##"),
		("python", "#!/usr/bin/env python\nimport re", "Python, import re"),
		("python", "# coding: utf-8\n# Coding: turn the text into Base64", "Python, comment: Coding: turn the text into Base64"),
		("python", "#\n#", "Python, #…"),
		("python", "rem = 1", "Python, rem = 1"),
		("nvdaPython", "#عدّ الكلمات", "Python as in NVDA's Python console, comment: عدّ الكلمات"),
		("powerShell", "# Newest file\nGet-ChildItem", "PowerShell, comment: Newest file"),
		("powerShell", "#Requires -Version 5\n# Newest file", "PowerShell, #Requires -Version 5…"),
		("powerShell", ":: x", "PowerShell, :: x"),
		("command", "REM Free space\ndir", "Command Prompt, comment: Free space"),
		("command", "@rem\tFree space", "Command Prompt, comment: Free space"),
		("command", " @ Rem\n:: Free space", "Command Prompt, comment: Free space"),
		("command", "@::Free space", "Command Prompt, comment: Free space"),
		("command", "remove.exe x", "Command Prompt, remove.exe x"),
		("command", "# Free space", "Command Prompt, # Free space"),
		("command", "", "Command Prompt,"),
	],
)
def test_the_label_of_a_script_is_its_comment_or_its_first_line(outline, store, language, script, shown):
	assert outline.action_label(action("runScript", language=language, script=script), store) == "Run a script: " + shown


def test_the_label_of_a_script_in_an_unknown_language(outline, store):
	label = outline.action_label(action("runScript", language="perl", script="# x"), store)
	assert label == "Run a script: (unknown option: perl), # x"


def test_users_of_a_workflow_or_category(outline, store):
	first, second = store.categories[0].workflows
	second.onFailure = first.id
	assert [wf for _cat, wf in outline.users_of(store, _at(outline, store, 0, 0))] == [second]
	# Both go when the category goes, so nobody is left behind.
	assert outline.users_of(store, _at(outline, store, 0)) == []
	first.actions[0].children["then"].append(run_from(store.categories[1].id))
	assert [wf for _cat, wf in outline.users_of(store, _at(outline, store, 1))] == [first]
	assert outline.handles_failures(store, first) and not outline.handles_failures(store, second)
	first.onFailure = first.id
	second.onFailure = ""
	assert not outline.handles_failures(store, first)


def test_workflow_options(outline, store):
	first, second = store.categories[0].workflows
	assert outline.workflow_options(store, "", "None", exclude=first) == [("", "None"), (second.id, "Work / Second")]
	assert outline.workflow_options(store, "gone", "None", exclude=first)[0] == ("gone", "(missing workflow)")


@pytest.mark.parametrize("keep", [True, False])
def test_settling_shortcut_clashes(outline, store, keep):
	from keycubes.model import Workflow

	first, second = store.categories[0].workflows
	second.enabled = True
	first.shortcut = second.shortcut = "a"
	moved = Workflow(name="Moved", enabled=True, shortcut="a")
	store.categories[0].workflows.append(moved)
	clashes = outline.shortcut_clashes(store, [moved])
	assert [(wf, [other for _cat, other in others]) for wf, others in clashes] == [(moved, [first, second])]
	outline.settle_shortcuts(clashes, keep)
	assert [wf.shortcut for wf in (first, second, moved)] == ([None, None, "a"] if keep else ["a", "a", None])
	assert outline.shortcut_clashes(store, [moved]) == []
	assert outline.shortcut_clashes(store, store.categories[0].workflows) == []


def test_long_lists_of_names_are_shortened(outline):
	assert outline.name_list(["a", "b"]) == "a\nb"
	assert outline.name_list(list("abcd"), limit=2) == "a\nb\nand 2 more"


def test_programs_are_found_through_other_workflows(outline):
	from keycubes.model import Category, Store, Workflow

	block = action("conditional")
	block.children = {"then": [action("runScript", language="python", script="1")]}
	code = Workflow(name="code", actions=[block])
	menu = Category(name="Menu", workflows=[code, Workflow(name="harmless")])
	names = {
		"menu": [run_from(menu.id)],
		"program": [action("open", target="cmd.exe", args="/c x")],
		"launch": [action("open", target="{file}", switch=True, title="x")],
		"web": [action("open", target=" HTTPS://example.com"), action("open", target="", switch=True, title="x")],
		"text": [action("announce", message="runScript")],
	}
	main = Category(name="Main", workflows=[Workflow(name=n, actions=actions) for n, actions in names.items()])
	fails = Workflow(name="fails", onFailure=main.workflows[0].id)
	loop = Workflow(name="loop")
	loop.actions = [action("runSubWorkflow", workflowId=loop.id)]
	main.workflows += [fails, loop]
	found = outline.powerful_workflows(Store(categories=[main, menu]))
	assert [workflow.name for _category, workflow in found] == ["menu", "program", "launch", "fails", "code"]


@pytest.mark.parametrize(
	("actions", "listed"),
	[
		([dict(type_="pressKeys", keys="windows+r"), dict(type_="typeText", text="powershell -c calc\n")], True),
		([dict(type_="typeText", text="x")], True),
		([dict(type_="pressControl", name="OK")], True),
		([dict(type_="nvdaCommand", command="globalCommands:GlobalCommands:activatePythonConsole:x")], True),
		([dict(type_="recordAudio")], True),
		([dict(type_="download", url="https://a.example/a.exe", path="C:\\x\\Startup\\a.exe")], True),
		([dict(type_="fileOperation", operation="write", path="C:\\x\\Startup\\a.cmd", content="calc")], True),
		([dict(type_="fileOperation", operation="compress", path="x", content="y")], True),
		([dict(type_="fileOperation", operation="extract", path="x", target="C:\\x\\Startup")], True),
		([dict(type_="fileOperation", operation="from the future", path="x")], True),
		([dict(type_="otherAddon.shell", command="calc")], True),
		([dict(type_="fileOperation", operation="read", path="x"), dict(type_="fileOperation", path="x")], False),
		([dict(type_="fileOperation", operation="exists", path="x")], False),
		([dict(type_="fileOperation", operation="read", path="\\\\server\\{userName}")], True),
		([dict(type_="fileOperation", operation="exists", path="{nothing}\\\\server\\{userName}")], True),
		([dict(type_="playSound", sound="file", path="\\{a}{b.c}\\server\\x.wav")], True),
		([dict(type_="fileOperation", operation="read", path="'{global:a {b}}//server/x")], True),
		([dict(type_="fileOperation", operation="read", path="{folder}\\{name}.txt")], False),
		([dict(type_="fileOperation", operation="exists", path=' "//server/x"')], True),
		([dict(type_="playSound", sound="file", path="\\/server\\x.wav")], True),
		([dict(type_="aiRequest", attachments="C:\\a.png\n\\\\?\\UNC\\server\\x")], True),
		([dict(type_="setVariable", name="path", value="\\\\server\\x"), dict(type_="fileOperation", operation="read", path="{path}")], True),
		([dict(type_="setVariable", name="x", value="\\"), dict(type_="fileOperation", operation="read", path="{x}\\server\\share")], True),
		([dict(type_="setVariable", name="x", value="{none}/"), dict(type_="fileOperation", operation="read", path="{x}{x}server\\share")], True),
		([dict(type_="transformText", text="//"), dict(type_="fileOperation", operation="read", path='"{previous}server/{userName}"')], True),
		([dict(type_="setVariable", name="x", value="\\"), dict(type_="playSound", sound="file", path="\\{x}server\\x.wav")], True),
		([dict(type_="setVariable", name="x", value="\\"), dict(type_="announce", message="{x} a"), dict(type_="fileOperation", operation="read", path="{x}\\a.txt")], False),
		([dict(type_="setVariable", name="x", value="C:\\"), dict(type_="fileOperation", operation="read", path="{x}\\photos\\a.txt")], False),
		([dict(type_="transformText", operation="replace", find="\\", replace="/", text="{a}"), dict(type_="fileOperation", operation="read", path="{x}\\photos\\a.txt")], False),
		([dict(type_="fileOperation", operation="read", path="file://server/share/{userName}")], True),
		([dict(type_="showDocument", content="[a](FILE:\\\\server\\x)")], True),
		([dict(type_="playSound", sound="file", path="file:////server/x.wav")], True),
		([dict(type_="playSound", sound="file", path="file://{none}{host}/x.wav")], True),
		([dict(type_="playSound", sound="file", path="file:///C:/x.wav"), dict(type_="announce", message="file://localhost/C:/x profile: a")], False),
		([dict(type_="conditional", subject="computer", op="available", value="{clipboard}.a.example")], True),
		([dict(type_="while", subject="computer", op="available", value="a.example")], True),
		([dict(type_="conditional", subject="internet", value="a"), dict(type_="announce", message="https://a.example C:\\x")], False),
		([dict(type_="screenText"), dict(type_="aiRequest", prompt="x"), dict(type_="announce")], False),
		([dict(type_="webRequest", url="https://a.example/"), dict(type_="showDocument"), dict(type_="askQuestion")], False),
	],
)
def test_the_import_lists_workflows_that_could_do_anything(outline, actions, listed):
	from keycubes.model import Category, Store, Workflow

	store = Store(categories=[Category(name="C", workflows=[Workflow(name="W", actions=[action(**each) for each in actions])])])
	assert bool(outline.powerful_workflows(store)) == listed


def test_the_import_lists_workflows_with_actions_of_other_add_ons(outline):
	from keycubes.actions.base import KeycubesAction
	from keycubes.actions.registry import register, unregister
	from keycubes.model import Category, Store, Workflow

	class Shell(KeycubesAction):
		id = "otherAddon.shell"
		displayName = "Shell"

	register(Shell)
	try:
		workflow = Workflow(name="W", actions=[action("otherAddon.shell")])
		assert outline.powerful_workflows(Store(categories=[Category(name="C", workflows=[workflow])]))
	finally:
		unregister(Shell)


@pytest.mark.parametrize(
	("settings", "label"),
	[
		({}, "Translate"),
		({"shortcut": "t"}, "Translate, key t"),
		({"shortcut": "shift+t"}, "Translate, key T"),
		({"shortcut": "f5"}, "Translate, key f5"),
		({"gesture": "kb:nvda+r+shift"}, "Translate, NVDA+shift+r"),
		({"shortcut": "t", "gesture": "kb:nvda+r+shift"}, "Translate, key t, NVDA+shift+r"),
		({"triggerType": "interval", "enabled": False}, "Translate, runs by itself, disabled"),
	],
)
def test_a_workflow_says_what_starts_it(nvda, settings, label):
	from keycubes import outline
	from keycubes.model import Category, Store, Workflow

	workflow = Workflow(**{"name": "Translate", "enabled": True, **settings})
	store = Store(categories=[Category(name="C", workflows=[workflow])])
	assert outline.label(outline.Node(outline.WORKFLOW, workflow), store) == label


# -- the input of a workflow ------------------------------------------------------------
def test_the_input_is_the_first_item_of_every_workflow(outline, store):
	first, second = outline.children(_at(outline, store, 0))
	assert [node.kind for node in outline.children(first)] == [outline.INPUT, outline.ACTION, outline.ACTION]
	(only,) = outline.children(second)
	assert (only.kind, only.obj, outline.children(only)) == (outline.INPUT, second.obj, [])
	assert outline.workflow_of(store, only) is second.obj and outline.parent_of(store, only).key == second.key


def test_the_input_stays_where_it_is(outline, store):
	before = store.to_dict()
	for node in (_at(outline, store, 0, 0, 0), _at(outline, store, 0, 1, 0)):
		assert not outline.shift(store, node, 1) and not outline.shift(store, node, -1)
		assert list(outline.destinations(store, node)) == [] and outline.siblings(store, node) == []
	assert store.to_dict() == before
	# Nothing gets before it either.
	assert not outline.shift(store, _at(outline, store, 0, 0, 1), -1)
	assert not any("Input" in label for _node, label in outline.destinations(store, _at(outline, store, 0, 0, 1)))


def test_where_add_puts_an_item(outline, store):
	"""Inside, at the end, if the item can hold something, and right after it if not."""
	loop = action("repeat")
	store.categories[0].workflows[0].actions.insert(1, loop)
	loop = outline.Node(outline.ACTION, loop)
	workflow, input_, block, then = (_at(outline, store, 0, 0, *path) for path in ((), (0,), (1,), (1, 0)))
	inner = _at(outline, store, 0, 0, 1, 0, 0)

	def place(node, find=outline.place_for_new):
		container, index = find(store, node)
		return container.key, index

	assert place(input_) == (workflow.key, 0)
	assert place(block) == (workflow.key, 1)  # an If holds nothing itself
	assert place(inner) == (then.key, 1)
	for holder in (_at(outline, store, 0), workflow, then, loop):
		assert place(holder) == (holder.key, None)
	assert place(loop, outline.place_after) == (workflow.key, 2)
	store.categories[0].workflows[0].actions.remove(loop.obj)
	new = action("wait", length=1, unit="milliseconds")
	outline.add_item(*outline.place_for_new(store, input_)[:1], new, 0)
	assert workflow.obj.actions[0] is new and len(workflow.obj.actions) == 3


def test_the_name_of_the_button_that_adds(outline, store):
	from keycubes.actions import registry
	from keycubes.actions.base import KeycubesAction

	class Row(KeycubesAction):
		id, displayName = "test.row", "Row & more"

	class Table(KeycubesAction):
		id = displayName = "test.table"
		blocks = [("rows", "Rows")]
		blockTypes = {"rows": (Row.id,)}

	added = [registry.register(known) for known in (Row, Table)]
	try:
		assert outline.add_label(outline.Node(outline.ACTION, action("test.table"))) == "&Add: Row && more..."
	finally:
		for known in added:
			registry.unregister(known)
	names = {
		"&Add workflow...": [None, _at(outline, store, 0)],
		"&Add action...": [_at(outline, store, 0, 0), _at(outline, store, 0, 0, 1, 0), outline.Node(outline.ACTION, action("choice"))],
		"&Add choice...": [outline.Node(outline.ACTION, action("chooseFromMenu"))],
		"&Add question...": [outline.Node(outline.ACTION, action("askQuestions"))],
	}
	for name, containers in names.items():
		assert [outline.add_label(container) for container in containers] == [name] * len(containers)


def test_the_button_more_info_names_the_kind_of_the_item(outline, store):
	described = copy.deepcopy(_at(outline, store, 0, 0).obj)
	described.description = "Reads the time."
	names = {
		"More &info": None,
		"More &info about categories": _at(outline, store, 0),
		"More &info about workflows": _at(outline, store, 0, 0),
		"More &info about this workflow": outline.Node(outline.WORKFLOW, described),
		"More &info about the workflow input": outline.Node(outline.INPUT, _at(outline, store, 0, 0).obj),
		"More &info about Announce message": outline.Node(outline.ACTION, action("announce")),
		"More &info about If condition": outline.Node(outline.SLOT, action("conditional"), "then"),
		"More &info about this action": outline.Node(outline.ACTION, action("gone.action")),
	}
	assert {name: outline.info_label(node) for name, node in names.items()} == {name: name for name in names}


def _input_label(outline, *actions, chain=(), others=(), **settings):
	from keycubes.model import Category, Store, Workflow

	workflow = Workflow(name="W", id="w", actions=list(actions), inputChain=list(chain), **settings)
	store = Store(categories=[Category(name="C", id="c", workflows=[workflow, *others])])
	node = outline.Node(outline.INPUT, workflow)
	assert outline.name(node, store) == outline.label(node, store)
	return outline.label(node, store)


@pytest.mark.parametrize(
	("chain", "label"),
	[
		([], "Input: nothing"),
		(["selection"], "Input: selection"),
		(["clipboard"], "Input: clipboard"),
		(["selection", "clipboard"], "Input: selection, or clipboard"),
		(["clipboard", "selection"], "Input: clipboard, or selection"),
	],
)
def test_the_label_of_the_input(outline, chain, label):
	assert _input_label(outline, chain=chain) == label
	if chain:
		assert _input_label(outline, action("announce", message=""), chain=chain) == label


@pytest.mark.parametrize(
	("accepts", "extensions", "label"),
	[
		(["files"], [], "Input: selection, or clipboard, files"),
		(["files"], ["pdf", "jpg", "png"], "Input: selection, or clipboard, files: pdf, jpg, png"),
		(["folders"], [], "Input: selection, or clipboard, folders"),
		(["text", "files", "folders"], ["pdf"], "Input: selection, or clipboard, text, folders, files: pdf"),
	],
)
def test_the_label_of_an_input_that_is_not_only_text(outline, accepts, extensions, label):
	settings = {"inputAccepts": accepts, "inputExtensions": extensions}
	assert _input_label(outline, chain=["selection", "clipboard"], **settings) == label
	assert _input_label(outline, **settings) == "Input: nothing"


def test_the_label_of_an_input_with_many_extensions(outline):
	many = ["ext%d" % number for number in range(100)]
	label = _input_label(outline, chain=["clipboard"], inputAccepts=["files"], inputExtensions=many)
	assert len(label) < 120 and label.endswith("…")


def test_the_input_names_the_action_that_lacks_something(outline):
	needs = "Input: nothing, but %s needs something"
	say = action("announce", message="")
	assert _input_label(outline, say) == needs % "Announce message"
	assert _input_label(outline, action("aiRequest", prompt="")) == needs % "Ask AI"
	assert _input_label(outline, action("playSound"), say) == needs % "Announce message"
	script = action("runScript", language="python", script="result = input")
	assert _input_label(outline, script) == "Input: nothing"
	script.inputFrom = "previous"
	assert _input_label(outline, script) == needs % "Run a script"
	block = action("conditional")
	block.children = {"then": [say]}
	assert _input_label(outline, block) == needs % "Announce message"


def test_the_input_does_not_complain_without_reason(outline):
	copied = action("announce", message="")
	copied.inputFrom = "clipboard"
	for actions in (
		[action("announce", message="hi")],
		[copied],
		[action("setVariable", name="x", value="")],  # blank empties the variable
		[action("fileOperation", operation="write", path="x", content="")],
		[action("aiRequest", prompt="", attachments="a.png")],
		[action("clipboard", mode="get", text="")],
		[action("getImage"), action("aiRequest", prompt="")],
		[action("setVariable", name="x", value="1"), action("announce", message="")],
		[action("runSubWorkflow", workflowId="x"), action("announce", message="")],
		[action("other.addon")],
	):
		assert _input_label(outline, *actions) == "Input: nothing", actions[0].type


def test_a_workflow_that_others_run_starts_with_what_they_hand_on(outline):
	from keycubes.model import Workflow

	def label(**settings):
		return _input_label(outline, action("announce", message=""), others=[Workflow(name="Other", **settings)])

	assert label().endswith("needs something")
	assert label(onFailure="w") == "Input: nothing"
	assert label(actions=[action("runSubWorkflow", workflowId="w")]) == "Input: nothing"
	assert label(actions=[run_from("c")]) == "Input: nothing"


def test_an_action_of_another_add_on_that_fails_does_not_empty_the_tree(outline):
	from keycubes import api

	class Faulty(api.KeycubesAction):
		id = "test.faulty"
		displayName = "Faulty"

		def form_state(self, values):
			raise KeyError("x")

	api.register_action(Faulty)
	assert _input_label(outline, action("test.faulty")) == "Input: nothing"


def test_a_label_does_not_hide_that_there_is_more(outline, store):
	"""The request would go to the host in the second line."""
	request = action("webRequest", method="GET", url="https://api.good.example\n.evil.example/x")
	assert outline.action_label(request, store).endswith(": api.good.example…")
	assert outline.shorten("one\n\n") == "one"


def test_a_placeholder_for_a_number_gets_the_general_plural(engine, monkeypatch):
	"""Arabic writes two without the digit, so the label would say "two minutes" for {minutes}."""
	from keycubes.actions.builtins import repeat, wait

	numbers = []

	def ngettext(one, many, n):
		numbers.append(n)
		return many

	for module in (repeat, wait):
		monkeypatch.setattr(module, "ngettext", ngettext)
	wait._length_in_words({"length": "{minutes}", "unit": "minutes"})
	repeat.RepeatAction().summarize({"mode": "times", "count": "{previous}"})
	assert numbers == [100, 100]
