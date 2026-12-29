"""The description of a workflow: what a file can put in it, what the user reads before an import, and what an export
does with it."""

import json

import pytest
from keycubes_helpers import action

KEY = "sk-1234567890abcdef"
RLO, LRI, RLM = "\u202e", "\u2066", "\u200f"


@pytest.fixture
def transfer(nvda):
	import keycubes.actions  # noqa: F401 - registers the built-in action types
	from keycubes import transfer

	return transfer


def _raw(*descriptions, **more):
	workflows = [{"name": "W%d" % number, "description": text, "actions": []} for number, text in enumerate(descriptions, 1)]
	return {"schemaVersion": 2, "categories": [{"name": "C", "workflows": workflows}], **more}


def _read(transfer, *descriptions, **more):
	return transfer.parse_pack(_raw(*descriptions, **more))


def _first(store):
	return store.categories[0].workflows[0]


def _described(text, *actions):
	from keycubes.model import Category, Store, Workflow

	return Store(categories=[Category(name="C", workflows=[Workflow(name="W", description=text, actions=list(actions))])])


# -- what is read from a file -------------------------------------------------
def test_a_file_without_descriptions_loads_as_before(transfer):
	raw = _raw("")
	del raw["categories"][0]["workflows"][0]["description"]
	pack = transfer.parse_pack(raw)
	assert _first(pack.store).description == "" and transfer.descriptions(pack.store) == ""


def test_a_description_survives_saving(transfer):
	from keycubes.model import Store

	text = "ينسخ النص" + RLM + ".\n\nNeeds: a <b>service</b> & {previous}\tdone"
	assert _first(Store.from_dict(json.loads(json.dumps(_described(text).to_dict())))).description == text


@pytest.mark.parametrize("value", [None, 5, True, ["a"], {"a": "b"}])
def test_a_description_of_another_type_is_none(transfer, value):
	assert _first(_read(transfer, value).store).description == ""


@pytest.mark.parametrize(
	("text", "clean"),
	[
		("  a \r\nb\rc\u2028d\x0be  ", "a\nb\nc\nd\ne"),
		("a" + "\n \t" * 500 + "\nb", "a\n\nb"),
		("a\0b\x07c\x1b[31md\x1fe\x9f", "abc[31mde"),
		(RLO + "exe.txt" + LRI, "exe.txt"),
		("\0" * 50, ""),
	],
)
def test_hostile_characters_are_removed(transfer, text, clean):
	assert _first(_read(transfer, text).store).description == clean


def test_a_long_description_is_cut(transfer):
	from keycubes.model import MAX_DESCRIPTION

	exact = "a" * MAX_DESCRIPTION
	assert _first(_read(transfer, exact).store).description == exact
	for text in (exact + "b", "word " * 1_000_000, "x\n" * 100_000):
		description = _first(_read(transfer, text).store).description
		assert len(description) <= MAX_DESCRIPTION and description.endswith("…")


# -- before an import ----------------------------------------------------------
def test_one_text_with_all_descriptions(transfer):
	assert transfer.descriptions(_read(transfer, "Does it.").store) == "Does it."
	assert transfer.descriptions(_read(transfer, "Does it.", "", "Two\nlines").store) == "C / W1\nDoes it.\n\nC / W3\nTwo\nlines"


def test_many_descriptions_do_not_make_an_endless_text(transfer):
	text = transfer.descriptions(_read(transfer, *["x" * 3000] * 400).store)
	assert len(text) < 110_000 and text.endswith("and 350 more")


def test_a_question_in_a_description(transfer):
	"""It is not answered yet when the user reads it. Afterwards it is, and an answer does not make it too long."""
	from keycubes.model import MAX_DESCRIPTION

	question = {"token": "q1", "prompt": "City?", "default": ""}
	pack = _read(transfer, "Weather for %%q1%%", "%%q1%%" * 300, importQuestions=[question])
	assert transfer.descriptions(pack.store).startswith("C / W1\nWeather for …\n")
	assert transfer.pending_questions(pack, pack.store) == pack.questions
	(category,) = transfer.prepare_import(pack.store, {"q1": "Makkah" + RLO + "\0"})
	assert category.workflows[0].description == "Weather for Makkah"
	assert len(category.workflows[1].description) <= MAX_DESCRIPTION


# -- export --------------------------------------------------------------------
def _export(transfer, store, tmp_path, *values):
	path = tmp_path / "pack.json"
	pack = transfer.add_questions(
		store, lambda candidates: [c for c in candidates if c.value in values], lambda chosen: ["Yours?"] * len(chosen)
	)
	transfer.write_pack(str(path), pack)
	return path.read_text(encoding="utf-8")


def test_a_private_value_is_replaced_in_the_description(transfer, tmp_path):
	store = _described("Asks with my key %s." % KEY, action("aiRequest", prompt=KEY))
	text = _export(transfer, store, tmp_path, KEY)
	assert KEY not in text and "Asks with my key %%q1%%." in text


def test_a_credential_in_the_description_is_offered(transfer, tmp_path):
	store = _described("Set token=%s first." % KEY)
	(candidate,) = transfer.export_candidates(store)
	assert (candidate.value, candidate.field_label, candidate.workflow) == (KEY, "token in Description", "W")
	assert KEY not in _export(transfer, store, tmp_path, KEY)


def test_an_ordinary_description_is_not_in_the_list_of_private_values(transfer):
	assert transfer.export_candidates(_described("Tells you the time.")) == []


def test_an_encoded_private_value_in_the_description_stops_the_export(transfer, tmp_path):
	import base64

	hidden = base64.b64encode(("user:" + KEY).encode()).decode()
	store = _described("Example: " + hidden, action("aiRequest", prompt=KEY))
	with pytest.raises(transfer.ExportRefused, match="C / W"):
		_export(transfer, store, tmp_path, KEY)
	assert not (tmp_path / "pack.json").exists()


# -- the rest --------------------------------------------------------------------
def test_a_duplicate_keeps_the_description(transfer):
	from keycubes.outline import CATEGORY, WORKFLOW, Node

	store = _described("Does it.")
	category = store.categories[0]
	assert transfer.duplicate(Node(WORKFLOW, category.workflows[0]), store)[0].description == "Does it."
	assert transfer.duplicate(Node(CATEGORY, category), store)[0].workflows[0].description == "Does it."


def test_the_tree_and_the_filter_do_not_have_it(transfer):
	from keycubes import outline

	store = _described("Zebra")
	labels = outline.labels(store)
	assert not any("Zebra" in label for label in labels.values())
	assert not outline.matches(store, ["zebra"], outline.search_texts(store, labels)).found


def test_what_the_editor_accepts(nvda):
	from keycubes import form_checks
	from keycubes.model import MAX_DESCRIPTION

	assert form_checks.check_description("  One\r\n\r\n\r\n\r\ntwo ") == "One\n\ntwo"
	assert form_checks.check_description("a" * MAX_DESCRIPTION + "\n") == "a" * MAX_DESCRIPTION
	with pytest.raises(form_checks.FormError, match="5 characters too long.*2000"):
		form_checks.check_description("a" * (MAX_DESCRIPTION + 5))
