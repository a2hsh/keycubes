"""Values while the user arrows through action types in the action editor."""

import types

import pytest


@pytest.fixture
def draft_module(nvda):
	from keycubes import action_draft

	return action_draft


def _type(type_id, *fields, producesOutput=False):
	return types.SimpleNamespace(id=type_id, fields=list(fields), producesOutput=producesOutput)


@pytest.fixture
def kinds(nvda):
	from keycubes.actions.base import Field

	mode_a = [("get", "Get"), ("set", "Set")]
	mode_b = [("set", "Set"), ("delete", "Delete")]
	return types.SimpleNamespace(
		first=_type("first", Field("text", "T", "multiline"), Field("mode", "M", "choice", mode_a, "get")),
		second=_type("second", Field("text", "T", default="second"), Field("mode", "M", "choice", mode_b, "delete")),
		number=_type("number", Field("text", "T", "int", default=3)),
		flag=_type("flag", Field("text", "T", "bool", default=False)),
	)


def test_defaults_do_not_follow_the_user(draft_module, kinds):
	draft = draft_module.ActionDraft(kinds.second, {})
	assert draft.values(kinds.first) == {"text": "", "mode": "get"}
	assert draft.values(kinds.number) == {"text": 3}
	assert draft.values(kinds.second) == {"text": "second", "mode": "delete"}


def test_edits_follow_where_they_fit(draft_module, kinds):
	draft = draft_module.ActionDraft(kinds.first, {})
	draft.edit(kinds.first, kinds.first.fields[0], "typed")
	draft.edit(kinds.first, kinds.first.fields[1], "set")
	assert draft.values(kinds.number) == {"text": 3}
	assert draft.values(kinds.flag) == {"text": False}
	assert draft.values(kinds.second) == {"text": "typed", "mode": "set"}


def test_edits_that_do_not_fit_stay_behind(draft_module, kinds):
	draft = draft_module.ActionDraft(kinds.first, {})
	draft.edit(kinds.first, kinds.first.fields[0], "two\nlines")
	draft.edit(kinds.first, kinds.first.fields[1], "get")
	assert draft.values(kinds.second) == {"text": "second", "mode": "delete"}
	assert draft.values(kinds.first)["text"] == "two\nlines"


def test_the_latest_edit_wins_on_return(draft_module, kinds):
	draft = draft_module.ActionDraft(kinds.first, {})
	draft.edit(kinds.first, kinds.first.fields[0], "old")
	draft.values(kinds.second)
	draft.edit(kinds.second, kinds.second.fields[0], "new")
	assert draft.values(kinds.first)["text"] == "new"


def test_saved_values_count_as_edits_unless_they_are_defaults(draft_module, kinds):
	draft = draft_module.ActionDraft(kinds.second, {"text": "second", "mode": "set"})
	assert draft.values(kinds.first) == {"text": "", "mode": "set"}


def test_output_names(draft_module):
	producer = _type("my.type", producesOutput=True)
	suggest = draft_module.suggest_output_name
	assert suggest(producer, []) == "mytypeOutput"
	assert suggest(producer, ["mytypeOutput", "mytypeOutput2"]) == "mytypeOutput3"
	assert suggest(_type("silent"), []) == ""
	assert draft_module.is_suggested_name("mytypeOutput2", "my.type")
	assert not draft_module.is_suggested_name("total", "my.type")
	assert not draft_module.is_suggested_name("", "my.type")


@pytest.mark.parametrize(
	("options", "expected"),
	[({}, True), ({"kind": "path"}, True), ({"kind": "int"}, False), ({"kind": "bool"}, False), ({"placeholders": False}, False)],
)
def test_which_fields_take_variables(draft_module, options, expected):
	from keycubes.actions.base import Field

	assert draft_module.takes_variables(Field("name", "Label", **options)) is expected
