"""Persistence: nothing a damaged file or a failed write does may cost the user data."""

import json

import pytest


def _write(nvda, text, name="keycubes.json"):
	(nvda.config_dir / name).write_text(text, encoding="utf-8")


def test_round_trip(nvda):
	from keycubes import config
	from keycubes.model import Action, Category, Store, Workflow

	nested = Action(type="conditional", children={"then": [Action(type="announce", params={"m": "نص"})]})
	store = Store(categories=[Category(name="فئة", workflows=[Workflow(name="W", actions=[nested])])])
	config.get_store()
	assert config.set_store(store) is True
	assert config._load().to_dict() == store.to_dict()


@pytest.mark.parametrize("content", ["", "{not json", "[1, 2]", "\x00\x00"])
def test_damaged_store_is_kept_aside(nvda, content):
	from keycubes import config

	_write(nvda, content)
	assert config.get_store().categories == []
	assert config.problem() == "damaged"
	copies = list(nvda.config_dir.glob("keycubes.json.corrupt-*"))
	assert len(copies) == 1
	assert copies[0].read_text(encoding="utf-8") == content


def test_missing_store_is_a_normal_first_run(nvda):
	from keycubes import config

	assert config.get_store().categories == []
	assert config.problem() is None


def test_newer_schema_is_kept_aside(nvda):
	from keycubes import config

	later = json.dumps({"schemaVersion": 99, "categories": [], "more": "than we know"})
	_write(nvda, later)
	assert config.set_store(config.get_store()) and config.set_store(config.get_store())
	(copy,) = nvda.config_dir.glob("keycubes.json.schema99-*")
	assert copy.read_text(encoding="utf-8") == later and "more" not in _saved(nvda)


def _saved(nvda):
	return json.loads((nvda.config_dir / "keycubes.json").read_text(encoding="utf-8"))


def test_newer_schema_is_not_overwritten_without_a_copy(nvda, monkeypatch):
	from keycubes import config, storage

	real = storage.shutil.copy2
	later = {"schemaVersion": 99, "categories": [{"name": "Kept"}], "more": "than we know"}
	_write(nvda, json.dumps(later))
	store = config.get_store()
	assert [category.name for category in store.categories] == ["Kept"]  # its workflows run

	def full(*paths):
		raise OSError(28, "No space left on device")

	monkeypatch.setattr(storage.shutil, "copy2", full)
	assert not config.set_store(store) and not config.amend(lambda store: None) and _saved(nvda) == later
	monkeypatch.setattr(storage.shutil, "copy2", real)
	assert config.set_store(store) and "more" not in _saved(nvda)
	assert len(list(nvda.config_dir.glob("keycubes.json.schema99-*"))) == 1


def test_a_later_file_that_is_gone_does_not_prevent_saving(nvda):
	from keycubes import config

	_write(nvda, json.dumps({"schemaVersion": 99, "categories": []}))
	store = config.get_store()
	(nvda.config_dir / "keycubes.json").unlink()
	assert config.set_store(store)


def test_bad_entries_do_not_lose_the_good_ones(nvda):
	from keycubes.model import Store

	store = Store.from_dict(
		{
			"schemaVersion": "x",
			"categories": [
				None,
				7,
				{
					"name": None,
					"apps": "notepad",
					"workflows": [
						"bad",
						{"name": "Good", "shortcut": 5, "triggerParams": [], "actions": [{"params": "x"}, 3]},
					],
				},
			],
		},
	)
	(category,) = store.categories
	(workflow,) = category.workflows
	assert (workflow.name, workflow.shortcut, workflow.triggerParams) == ("Good", None, {})
	assert category.apps == []


def test_a_failed_save_changes_nothing(nvda):
	"""An automatic workflow would run otherwise, before the user can discard it."""
	from keycubes import config
	from keycubes.model import Store

	before, told = config.get_store(), []
	config.register_change_listener(lambda: told.append(config.get_store()))
	nvda.can_write = False
	store = Store()
	assert config.set_store(store) is False
	assert config.get_store() is before and not told
	nvda.can_write = True
	assert config.set_store(store) is True
	assert config.get_store() is store and told == [store]


def test_what_a_waiting_workflow_needs_is_in_use_although_it_cannot_be_saved(nvda):
	from keycubes import config
	from keycubes.model import Category

	config.get_store()
	told = []
	config.register_change_listener(lambda: told.append(True))
	nvda.can_write = False
	assert config.amend(lambda store: store.categories.append(Category(name="C"))) is False
	assert [category.name for category in config.get_store().categories] == ["C"] and told
	nvda.can_write = True
	assert config.set_store(config.get_store()) and _saved(nvda)["categories"][0]["name"] == "C"


def _one_more(value):
	return int(value or 0) + 1


def test_damaged_state_store_is_kept_aside(nvda):
	from keycubes import state

	_write(nvda, "{", "keycubesState.json")
	assert state.change("n", _one_more) == "1"
	assert list(nvda.config_dir.glob("keycubesState.json.corrupt-*"))


def test_the_user_is_told_once_about_a_damaged_state_store(nvda):
	from keycubes import state

	_write(nvda, "{", "keycubesState.json")
	assert state.get("n") == "" and nvda.spoken == []  # any thread can be here, but only the main one speaks
	state.change("n", _one_more)
	nvda.pump()
	assert len(nvda.spoken) == 1
	assert "remembered variables is damaged" in nvda.spoken[0] and "configuration folder" in nvda.spoken[0]


def test_nothing_is_said_about_a_sound_state_store(nvda):
	from keycubes import state

	state.get("n")
	_write(nvda, '{"n": "1"}', "keycubesState.json")
	state._cache = None
	assert state.get("n") == "1"
	nvda.pump()
	assert nvda.spoken == []


@pytest.fixture
def locked(nvda, monkeypatch):
	"""Make every store file unreadable until the returned function is called."""
	import builtins

	from keycubes import storage

	real, state = builtins.open, {"locked": True}

	def _open(path, mode="r", *args, **kwargs):
		if state["locked"] and "keycubes" in str(path):
			raise PermissionError(13, "in use", str(path))
		return real(path, mode, *args, **kwargs)

	monkeypatch.setattr(builtins, "open", _open)
	monkeypatch.setattr(storage, "_READ_RETRY_S", 0)
	return lambda: state.update(locked=False)


def test_a_locked_store_is_never_overwritten(nvda, locked):
	from keycubes import config
	from keycubes.model import Store

	original = json.dumps({"categories": [{"name": "Kept"}]})
	(nvda.config_dir / "keycubes.json").write_bytes(original.encode())
	told = []
	config.register_change_listener(lambda: told.append(True))
	assert config.get_store().categories == []
	assert config.problem() == "unreadable"
	assert config.set_store(Store()) is False
	assert not config.retry()
	locked()
	assert (nvda.config_dir / "keycubes.json").read_text() == original
	told.clear()
	assert config.retry()
	assert config.get_store().categories[0].name == "Kept"
	assert told and config.problem() is None


def test_a_locked_counter_does_not_restart(nvda, locked):
	from keycubes import state

	(nvda.config_dir / "keycubesState.json").write_bytes(b'{"n": 41}')
	with pytest.raises(RuntimeError):
		state.change("n", _one_more)
	locked()
	assert state.change("n", _one_more) == "42"


def test_a_brief_lock_is_waited_out(nvda, locked, monkeypatch):
	from keycubes import config, storage

	(nvda.config_dir / "keycubes.json").write_bytes(b'{"categories": [{"name": "Kept"}]}')
	monkeypatch.setattr(storage.time, "sleep", lambda _s: locked())
	assert config.get_store().categories[0].name == "Kept"


def test_a_failed_save_does_not_count(nvda):
	from keycubes import state

	assert state.change("n", _one_more) == "1"
	nvda.can_write = False
	with pytest.raises(RuntimeError):
		state.change("n", _one_more)
	nvda.can_write = True
	assert state.change("n", _one_more) == "2"


def test_text_that_cannot_be_stored_leaves_the_file_alone(nvda):
	from keycubes import config
	from keycubes.model import Category, Store, Workflow

	config.get_store()
	config.set_store(Store(categories=[Category(name="Kept")]))
	before = (nvda.config_dir / "keycubes.json").read_bytes()
	broken = Store(categories=[Category(workflows=[Workflow(name="private \ud83d")])])
	assert config.set_store(broken) is False
	assert (nvda.config_dir / "keycubes.json").read_bytes() == before
	assert [path.name for path in nvda.config_dir.iterdir()] == ["keycubes.json"]
	(message,) = [text for level, text in nvda.log.records if level == "error"]
	assert "'categories' / 0 / 'workflows' / 0 / 'name' contains half of a surrogate pair" in message
	assert "private" not in message


def test_a_failed_replacement_leaves_the_file_alone(nvda, tmp_path, monkeypatch):
	from keycubes import storage

	def _refuse(*_args):
		raise PermissionError(13, "in use")

	path = tmp_path / "file.json"
	path.write_bytes(b"old")
	monkeypatch.setattr(storage.os, "replace", _refuse)
	assert storage.write_json(str(path), {"a": 1}) is False
	assert [p.name for p in tmp_path.iterdir()] == ["file.json"] and path.read_bytes() == b"old"
