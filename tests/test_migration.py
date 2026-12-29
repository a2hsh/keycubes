"""Workflows that were stored by earlier versions."""

import copy
import json

import pytest


def _action(type_, waits=True, children=None, **params):
	"""An action as the first tested version saves it, apart from its id."""
	return {"type": type_, "params": params, "waitUntilFinished": waits, "onError": "stop", "children": children or {}}


def _file(*actions, version=1, **more):
	data = {"schemaVersion": version, "categories": [{"name": "C", "workflows": [{"name": "W", "actions": list(actions)}]}]}
	if version is None:
		del data["schemaVersion"]
	return {**data, **more}


def _waits(store):
	"""Type -> whether the workflow waits for it, for every action of a store."""
	import keycubes.actions  # noqa: F401 - loads the built-in actions
	from keycubes.actions import registry
	from keycubes.actions.base import waits
	from keycubes.outline import walk_actions

	return [
		(action.type, waits(registry.get(action.type), action))
		for _category, workflow in store.iter_workflows()
		for action in walk_actions(workflow.actions)
	]


@pytest.fixture(params=["stored", "imported"])
def load(request, nvda):
	"""The two ways by which a file becomes a store."""

	def _load(data):
		from keycubes import config, transfer

		data = json.loads(json.dumps(data))
		if request.param == "imported":
			return transfer.parse_pack(data).store
		(nvda.config_dir / "keycubes.json").write_text(json.dumps(data), encoding="utf-8")
		return config._load()

	return _load


TESTED = [
	_action("open", target="calc.exe"),
	_action("showDocument", content="x"),
	_action("announce", message="x"),
	_action("playSound", sound="done", wait=True),
	_action("playSound", sound="done", wait=False),
	_action("playSound", sound="done"),
	_action("runScript", script="x"),
	_action("runScript", waits=False, script="x"),
]
CONVERTED = [
	("open", False),
	("showDocument", False),
	("announce", None),
	("playSound", True),
	("playSound", False),
	("playSound", False),
	("runScript", True),
	("runScript", False),
]


def _expected(store):
	from keycubes.model import SCHEMA_VERSION
	from keycubes.outline import walk_actions

	assert store.schemaVersion == SCHEMA_VERSION == 2
	for found, wanted in zip(_waits(store), CONVERTED * 3, strict=False):
		assert wanted[1] is None or found == wanted
	for _category, workflow in store.iter_workflows():
		for action in walk_actions(workflow.actions):
			assert action.type != "announce" or action.waitUntilFinished is None  # as if the user had never chosen
			assert "wait" not in action.params


@pytest.mark.parametrize("version", [1, None, "x", True])
def test_a_file_of_the_first_tested_version(load, version):
	store = load(_file(*TESTED, version=version))
	assert len(_waits(store)) == len(TESTED)
	_expected(store)


def test_actions_in_blocks_and_in_the_choices_of_a_menu(load):
	menu = _action("chooseFromMenu", children={"choices": [_action("menuChoice", children={"actions": TESTED})]})
	loop = _action("repeat", children={"body": [_action("conditional", children={"then": TESTED, "else": [menu]})]})
	store = load(_file(loop))
	found = [item for item in _waits(store) if item[0] in dict(CONVERTED)]
	assert found == [(type_, found[i][1] if waits is None else waits) for i, (type_, waits) in enumerate(CONVERTED * 2)]
	from keycubes.outline import walk_actions

	for _category, workflow in store.iter_workflows():
		assert all(a.waitUntilFinished is None for a in walk_actions(workflow.actions) if a.type in ("announce", "open"))


def test_it_happens_once(load):
	"""After that, what a file says is what the user wants."""
	store = load(_file(*TESTED))
	for _category, workflow in store.iter_workflows():
		for action in workflow.actions:
			action.waitUntilFinished = True
	again = load(store.to_dict())
	assert again.to_dict() == store.to_dict() and all(waits for _type, waits in _waits(again))


def test_converting_twice_is_the_same(nvda):
	from keycubes import migration

	once = _file(*copy.deepcopy(TESTED))
	migration.upgrade(once)
	twice = copy.deepcopy(once)
	migration.upgrade(twice)
	assert twice == once


@pytest.mark.parametrize("sign", [_action("wait", waits=None), _action("showDocument", waits=False)])
def test_a_later_file_that_still_says_version_1(load, sign):
	"""The first tested version never writes these values, so here the user has chosen to wait. Nobody could choose
	that for Announce message."""
	kept = [_action("open"), _action("playSound"), _action("showDocument"), _action("announce")]
	store = load(_file(sign, *kept))
	actions = next(store.iter_workflows())[1].actions[1:]
	assert [action.waitUntilFinished for action in actions] == [True, True, True, None]


def test_a_current_file_stays_as_it_is(nvda):
	from keycubes import migration

	data = _file(*TESTED, version=2)
	before = copy.deepcopy(data)
	migration.upgrade(data)
	assert data == before


@pytest.mark.parametrize("categories", [None, 5, {}, [None, {"workflows": [3, {"actions": [{"type": 4}, {"type": "open"}]}]}]])
def test_a_file_edited_by_hand(nvda, categories):
	from keycubes import migration
	from keycubes.model import Store

	data = {"categories": categories}
	migration.upgrade(data)
	Store.from_dict(data)


def test_a_parameter_that_looks_like_an_action(nvda):
	from keycubes import migration

	inner = {"type": "announce", "params": {}, "waitUntilFinished": True}
	data = _file(_action("addon.other", data=inner))
	migration.upgrade(data)
	assert data["categories"][0]["workflows"][0]["actions"][0]["params"]["data"] == inner


@pytest.mark.parametrize("language", ["en", "ar"])
def test_the_starter_workflows_need_no_conversion(nvda, language):
	from keycubes import transfer
	from keycubes.model import SCHEMA_VERSION

	with open(transfer.starter_pack_path(language), encoding="utf-8") as file:
		assert json.load(file)["schemaVersion"] == SCHEMA_VERSION
