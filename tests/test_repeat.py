"""Repeat: how often, for what, and with which variables. test_actions_files.py has the files."""

import json

import pytest
from keycubes_helpers import action


def _repeat(*steps, **params):
	loop = action("repeat", **params)
	loop.children = {"body": list(steps)}
	return loop


def _say(text):
	return action("announce", message=text)


def _spoken(run, *actions):
	return run(list(actions), onStart=[], onFinish=[])


# -- a number of times ----------------------------------------------------------------
@pytest.mark.parametrize(
	("count", "expected"),
	[(2, 2), ("2", 2), (0, 0), ("{n}", 3), (" {n} ", 3), ("1{n}", 13)],
)
def test_times(run, count, expected):
	spoken = _spoken(run, action("setVariable", name="n", value="3"), _repeat(_say("{number}/{count}"), count=count))
	assert spoken == ["%d/%d" % (n, expected) for n in range(1, expected + 1)]


@pytest.mark.parametrize("value", ["3.0", "٣", " 3\n"])
def test_other_ways_to_write_a_number(run, value):
	result = action("setVariable", name="n", value=value)
	assert len(_spoken(run, result, _repeat(_say("x"), count="{previous}"))) == 3


@pytest.mark.parametrize("count", ["", None, "-1", -1, "1.5", "three", "{nothing}", 10001, "1e99", []])
def test_what_is_not_a_number_of_times(run, count):
	assert _spoken(run, _repeat(_say("x"), count=count)) == [
		"Error in Repeat: Times must be a whole number from 0 to 10000."
	]


def test_a_number_as_the_result_is_one_item(run):
	"""The content never decides between the two modes."""
	year = action("setVariable", name="n", value="2026")
	assert _spoken(run, year, _repeat(_say("{item}, {count}"), mode="items")) == ["2026, 1"]


def test_an_unknown_mode_does_nothing(run):
	(message,) = _spoken(run, _repeat(_say("x"), mode="forEachLine", items="a"))
	assert "unknown option" in message


# -- items ----------------------------------------------------------------------------
def test_blank_lines_are_no_items(run):
	assert _spoken(run, _repeat(_say("{number} {item}"), mode="items", items="\na\r\n\r\n b\n \t\nc\u2028d\n")) == [
		"1 a", "2  b", "3 c\u2028d",
	]  # fmt: skip


def test_after_the_loop(run, nvda):
	after = _say("[{item}] [{fileName}] {number} of {count}")
	assert _spoken(run, _repeat(mode="items", items="a\nC:\\b.txt"), after) == ["[C:\\b.txt] [b.txt] 2 of 2"]
	nvda.spoken.clear()
	# Two in a row: the second one says how it went, not the first.
	empty = _repeat(_say("never"), mode="items", items="{nothing}")
	assert _spoken(run, _repeat(mode="items", items="a\nb"), empty, after) == ["[] [] 0 of 0"]
	nvda.spoken.clear()
	# A loop that only counts has no item.
	assert _spoken(run, _repeat(mode="items", items="a"), _repeat(count=5), after) == ["[a] [] 5 of 5"]


def test_the_name_of_an_earlier_item_does_not_stay(run):
	assert _spoken(run, _repeat(_say("[{fileName}]"), mode="items", items="C:\\a.txt\nb")) == ["[a.txt]", "[]"]


# -- the entries of a JSON object -----------------------------------------------------
def _with(value, *steps):
	return action("setVariable", name="d", value=value), *steps


_TIMES = '{"day": {"Fajr": "05:35", "Asr": "15:26"}, "none": {}, "list": [{"a": 1, "b": 2}]}'
_ENTRY = "{number}/{count} {entryName}={item}"


def test_entries_of_an_object(run, nvda):
	expected = ["1/2 Fajr=05:35", "2/2 Asr=15:26"]
	assert _spoken(run, *_with(_TIMES, _repeat(_say(_ENTRY), mode="items", items="{d.day}"))) == expected
	nvda.spoken.clear()
	# On several lines, and as the result of the action before
	text = '\n{\n "Fajr": "05:35",\n "Asr": "15:26"\n}\n'
	assert _spoken(run, *_with(text, _repeat(_say(_ENTRY), mode="items", items=""))) == expected
	nvda.spoken.clear()
	assert _spoken(run, _repeat(_say(_ENTRY), mode="items", items=text)) == expected


def test_kinds_of_values(run):
	data = '{"a b": 1.50, "c": true, "d": null, "e": [1, 2], "f": {"g": "x"}, "": "two\\nlines"}'
	assert _spoken(run, *_with(data, _repeat(_say("{entryName}={item}{item.g}"), mode="items", items="{d}"))) == [
		"a b=1.50", "c=true", "d=", "e=1\n2", 'f={"g": "x"}x', "=two\nlines",
	]  # fmt: skip


def test_an_empty_object_has_no_entries(run):
	loop = _repeat(_say("never"), mode="items", items="{d.none}")
	assert _spoken(run, *_with(_TIMES, loop, _say("{count} [{entryName}]"))) == ["0 []"]


def test_objects_in_a_list_are_items(run, nvda):
	"""Also if there is only one. Its entries are what a Repeat inside goes through."""
	loop = _repeat(_say("{item.a} [{entryName}]"), mode="items", items="{d.list}")
	assert _spoken(run, *_with(_TIMES, loop)) == ["1 []"]
	nvda.spoken.clear()
	inner = _repeat(_say(_ENTRY), mode="items", items="{item}")
	assert _spoken(run, *_with(_TIMES, _repeat(inner, mode="items", items="{d.list}"))) == ["1/2 a=1", "2/2 b=2"]


@pytest.mark.parametrize("text", ["{a", "{a}, b", "{}x", '{"a": 1}, {"b": 2}', "[1, 2]", '"a"'])
def test_what_is_no_object_is_a_line(run, text):
	assert _spoken(run, *_with(text.replace("{a}", "{{a}}"), _repeat(_say("{item}"), mode="items", items="{d}"))) == [text]


def test_two_objects_are_two_lines(run):
	loop = _repeat(_say("{item.a} {entryName}"), mode="items", items="{d}")
	assert _spoken(run, *_with('{"a": 1}\n{"a": 2}', loop)) == ["1 ", "2 "]


def test_entries_with_paths(run, tmp_path):
	(tmp_path / "x.txt").touch()
	data = json.dumps({"work": str(tmp_path), "home": '"C:\\b.txt"'})
	say = _say("{entryName}: {fileName}")
	assert _spoken(run, *_with(data, _repeat(say, mode="items", items="{d}", inFolders=True))) == [
		"work: x.txt", "home: b.txt",
	]  # fmt: skip


def test_the_name_of_an_entry_with_another_variable(run):
	inner = _repeat(_say("{entryName} {part} {partEntryName} [{partName}]"), mode="items", items="{item}", variable="part")
	outer = _repeat(inner, _say("{entryName}"), mode="items", items="{d}")
	assert _spoken(run, *_with('{"a": {"b": 1}, "c": "d"}', outer)) == ["a 1 b []", "a", "c d  []", "c"]


# -- a Repeat inside a Repeat ---------------------------------------------------------
def test_with_the_same_names(run):
	inner = _repeat(_say("inner {item} {number} of {count}"), mode="items", items="{item}1\n{item}2")
	outer = _repeat(inner, _say("outer {item} {number} of {count}"), mode="items", items="a\nb")
	assert _spoken(run, outer) == [
		"inner a1 1 of 2", "inner a2 2 of 2", "outer a 1 of 2",
		"inner b1 1 of 2", "inner b2 2 of 2", "outer b 2 of 2",
	]  # fmt: skip


def test_with_another_name_both_are_available(run):
	inner = _repeat(_say("{item} {number} {fileName} {part} {partNumber} {partCount}"), mode="items", items="x\ny", variable="part")
	assert _spoken(run, _repeat(inner, mode="items", items="C:\\a")) == ["C:\\a 1 a x 1 2", "C:\\a 1 a y 2 2"]


def test_counting_inside_keeps_the_item(run):
	inner = _repeat(_say("{item} {number}"), count=2)
	assert _spoken(run, _repeat(inner, mode="items", items="a")) == ["a 1", "a 2"]


def test_lines_inside_keep_the_file(run):
	inner = _repeat(_say("{item} of {fileName}"), mode="items", items="line")
	assert _spoken(run, _repeat(inner, mode="items", items="C:\\a.txt")) == ["line of a.txt"]


def test_the_variables_come_back_after_an_inner_stop(run):
	"""Stopping a workflow that another one runs ends its loops too."""
	from keycubes import config
	from keycubes.model import Category, Store, Workflow

	inner = Workflow(name="Inner", actions=[_repeat(action("stopWorkflow"), count=9)])
	config._store = Store(categories=[Category(name="C", workflows=[inner])])
	outer = _repeat(action("runSubWorkflow", workflowId=inner.id), _say("{number}/{count}"), count=2)
	assert _spoken(run, outer) == ["1/2", "2/2"]


# -- the editor and the tree ----------------------------------------------------------
@pytest.fixture
def repeat(engine):
	from keycubes.actions.registry import get

	return get("repeat")


def test_editor_rules(repeat):
	folder = {"names", "subfolders", "order"}
	assert repeat.form_state({"mode": "times", "inFolders": True}).disabled == {"items", "inputFrom", "inFolders", *folder}
	assert repeat.form_state({"mode": "items", "inFolders": False}).disabled == {"count", *folder}
	assert repeat.form_state({"mode": "items", "inFolders": True}).disabled == {"count"}


def test_variables_for_later_actions(repeat):
	assert repeat.produced_vars({"mode": "times"}) == ["number", "count"]
	assert repeat.produced_vars({"mode": "items"}) == [
		"number", "count", "item", "fileName", "fileFolder", "fileExtension", "entryName",
	]  # fmt: skip
	assert repeat.produced_vars({"mode": "times", "variable": "x"}) == ["xNumber", "xCount"]
	assert repeat.produced_vars({"mode": "items", "variable": "x"}) == [
		"xNumber", "xCount", "x", "xName", "xFolder", "xExtension", "xEntryName",
	]  # fmt: skip


def test_the_names_are_free(engine):
	"""No other action or placeholder has them."""
	from keycubes.actions import registry

	taken = set(engine._SNAPSHOT_BUILTINS) | {"input", "previous", "clipboard", "battery", "date", "time"}
	for known in registry.all():
		if known.id != "repeat" and type(known).__module__.startswith("keycubes."):
			taken |= set(known.produced_vars({field.name: field.default for field in known.fields}))
	assert not taken & set(registry.get("repeat").produced_vars({"mode": "items"}))


@pytest.mark.parametrize(
	("params", "label"),
	[
		({}, "Repeat: 3 times"),
		({"count": 1}, "Repeat: 1 time"),
		({"count": "{previous}"}, "Repeat: {previous} times"),
		({"mode": "items", "items": "a\nb"}, "Repeat: for each item of a…"),
		({"mode": "items"}, "Repeat: for each item of nothing yet"),
		({"mode": "items", "items": "C:\\x", "names": "*.jpg"}, "Repeat: for each item of C:\\x"),
		({"mode": "items", "items": "C:\\x", "inFolders": True}, "Repeat: for each file in C:\\x"),
		({"mode": "items", "items": "C:\\x", "inFolders": True, "names": "*.jpg"}, "Repeat: for each *.jpg in C:\\x"),
	],
)
def test_labels(engine, params, label):
	from keycubes import outline
	from keycubes.model import Category, Store, Workflow

	loop = action("repeat", **params)
	store = Store(categories=[Category(name="C", workflows=[Workflow(name="W", actions=[loop])])])
	assert outline.action_label(loop, store) == label


@pytest.mark.parametrize(
	("text", "value"),
	[("3", 3), (" 0 ", 0), ("{previous}", "{previous}"), (" {a b} ", "{a b}"), ("", None), ("-1", None), ("x", None), ("1.5", None), ("{}", None)],
)
def test_what_the_editor_accepts(nvda, text, value):
	from keycubes.form_checks import parse_count

	assert parse_count(text) == value


def test_an_imported_loop_with_a_wrong_value(engine):
	from keycubes import transfer

	def pack(**params):
		return {"categories": [{"name": "C", "workflows": [{"name": "W", "actions": [{"type": "repeat", "params": params}]}]}]}

	assert transfer.parse_pack(pack(count="{previous}")).store.categories
	for params in ({"count": [1]}, {"items": ["a"]}, {"inFolders": "yes"}):
		with pytest.raises(transfer.PackError):
			transfer.parse_pack(pack(**params))
