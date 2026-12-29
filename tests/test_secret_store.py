"""Named secrets. Credential Manager is replaced by a dictionary, so no real credential is
read or changed."""

import json

import pytest


@pytest.fixture
def vault(nvda, monkeypatch):
	from keycubes import credential_manager as cm

	items = {"git:https://example.com": "token", "Other/binary": ValueError("not text")}

	def _read(target):
		value = items.get(target)
		if isinstance(value, Exception):
			raise value
		return value

	monkeypatch.setattr(cm, "read", _read)
	monkeypatch.setattr(cm, "write", lambda target, value, user, comment: items.update({target: value}))
	monkeypatch.setattr(cm, "delete", lambda target: items.pop(target, None) is not None)
	monkeypatch.setattr(cm, "list_all", lambda: [cm.CredentialInfo(t, "") for t in sorted(items)])
	return items


def test_own_secrets(vault):
	from keycubes import secret_store

	secret_store.set_secret(" key ", "value")
	assert vault["Keycubes/key"] == "value"
	assert secret_store.get_secret("key") == "value"
	secret_store.remove_secret("key")
	with pytest.raises(secret_store.SecretError, match="no secret named key"):
		secret_store.get_secret("key")


def test_a_workflow_cannot_name_another_applications_credential(vault):
	from keycubes import secret_store

	for name in ("git:https://example.com", "Other/binary", "../git"):
		with pytest.raises(secret_store.SecretError):
			secret_store.get_secret(name)


def test_link(vault, nvda):
	from keycubes import secret_store

	secret_store.link_secret("GitHub", "git:https://example.com")
	assert secret_store.get_secret("github") == "token"
	assert "token" not in (nvda.config_dir / "keycubesSecretLinks.json").read_text(encoding="utf-8")
	assert [s.name for s in secret_store.list_secrets()] == ["GitHub"]
	with pytest.raises(secret_store.SecretError):
		secret_store.set_secret("github", "overwrite")
	# Nor can a workflow take the link away.
	with pytest.raises(secret_store.SecretError, match="in the manager"):
		secret_store.delete_own_secret("GITHUB")
	secret_store.remove_secret("GITHUB")
	assert vault["git:https://example.com"] == "token"
	assert secret_store.list_secrets() == []


def test_unusable_or_duplicate_links_are_refused(vault, nvda):
	from keycubes import secret_store

	with pytest.raises(secret_store.SecretError, match="does not contain text"):
		secret_store.link_secret("bin", "Other/binary")
	secret_store.set_secret("key", "value")
	with pytest.raises(secret_store.SecretError, match="already"):
		secret_store.link_secret("KEY", "git:https://example.com")
	assert [s.name for s in secret_store.list_secrets()] == ["key"]


@pytest.mark.parametrize(
	("value", "message"), [(None, "no longer exists"), (" ", "not contain text"), (OSError(), "could not read")]
)
def test_a_failed_link_leaves_nothing_behind(vault, nvda, value, message):
	from keycubes import secret_store

	vault["app"] = value
	with pytest.raises(secret_store.SecretError, match=message):
		secret_store.link_secret("app", "app")
	assert not (nvda.config_dir / "keycubesSecretLinks.json").exists()


@pytest.mark.parametrize(
	("target", "name"),
	[
		("git:https://github.com", "github.com2"),
		("https://me:x@www.Example.com:8080/a", "example.com"),
		("gh:gitlab.com:", "gh-gitlab.com"),
		("My {app} & key", "my-app-key"),
		("x" * 100, "x" * 40),
		(":{}", ""),
	],
)
def test_suggested_link_names(vault, target, name):
	from keycubes import secret_store

	assert secret_store.suggest_link_name(target, ["GitHub.com"]) == name
	if name:
		assert secret_store.clean_name(name) == name


def test_too_long_values_are_refused(vault):
	from keycubes import secret_store

	with pytest.raises(secret_store.SecretError, match="too long"):
		secret_store.set_secret("key", "é" * 1281)


def test_secret_action(vault, run, nvda):
	from keycubes import secret_store
	from keycubes_helpers import action

	read = action("announce", message="got {previous}")
	run([action("secret", name=" key ", mode="set", value="value")])
	assert secret_store.get_secret("key") == "value"
	assert "got value" in run([action("secret", name="key", mode="get"), read])
	run([action("secret", name="key", mode="delete")])
	assert "Keycubes/key" not in vault


def test_secret_action_leaves_links_alone(vault, run):
	from keycubes import secret_store
	from keycubes_helpers import action

	secret_store.link_secret("GitHub", "git:https://example.com")
	spoken = run([action("secret", name="github", mode="delete")])
	assert any("Only you can remove it" in text for text in spoken)
	assert secret_store.get_secret("github") == "token"


def test_secret_action_takes_its_name_literally(vault, run):
	"""An import can only tell the user about names that are written in the workflow."""
	from keycubes import secret_store
	from keycubes_helpers import action

	secret_store.set_secret("key", "value")
	name = action("setVariable", name="which", value="key")
	spoken = run([name, action("secret", name="{which}", mode="get"), action("announce", message="got {previous}")])
	assert any("cannot contain braces" in text for text in spoken)
	assert not any("got" in text for text in spoken)


def test_the_summary_of_a_secret_action_has_no_value(vault):
	import keycubes.actions  # noqa: F401 - registers the built-in action types
	from keycubes.model import Store
	from keycubes.outline import action_label
	from keycubes_helpers import action

	label = action_label(action("secret", name="key", mode="set", value="hidden"), Store())
	assert label == "Secret: Save, key"


def test_linkable_leaves_out_own_secrets(vault):
	from keycubes import secret_store

	secret_store.set_secret("key", "value")
	assert [i.target for i in secret_store.list_linkable()] == ["Other/binary", "git:https://example.com"]


@pytest.mark.parametrize("name", ["", "  ", "a:b", "{a}", "key\0x", "a\nb", "a\x1bb", "a\x85b", "a\u2028b", "a\ud83d"])
def test_bad_names(vault, name):
	from keycubes import secret_store

	with pytest.raises(secret_store.SecretError):
		secret_store.set_secret(name, "value")


def test_empty_value_does_not_replace_a_good_one(vault):
	from keycubes import secret_store

	secret_store.set_secret("key", "good")
	with pytest.raises(secret_store.SecretError):
		secret_store.set_secret("key", "")
	assert secret_store.get_secret("key") == "good"


def test_damaged_links_file(vault, nvda):
	from keycubes import secret_store

	(nvda.config_dir / "keycubesSecretLinks.json").write_text(json.dumps({"links": [1, {"name": 2}]}))
	assert secret_store.list_secrets() == []


def test_a_name_with_a_nul_does_not_reach_another_secret(vault, run):
	from keycubes import secret_store
	from keycubes_helpers import action

	secret_store.set_secret("key", "value")
	spoken = run([action("announce", message="got {secret:key\0x}")])
	assert any("control characters" in text for text in spoken) and "got value" not in spoken
	run([action("secret", name="key\0x", mode="set", value="other"), action("secret", name="key\0x", mode="delete")])
	assert vault["Keycubes/key"] == "value"


def test_values_that_are_not_text_are_refused(vault):
	from keycubes import secret_store

	with pytest.raises(secret_store.SecretError, match="cannot be part of a text"):
		secret_store.set_secret("key", "nul\0")
	assert "Keycubes/key" not in vault


def test_new_secrets_are_stored_all_or_none(vault):
	from keycubes import secret_store

	secret_store.add_secrets({"one": "1", "two": "2"})
	assert (vault["Keycubes/one"], vault["Keycubes/two"]) == ("1", "2")
	with pytest.raises(secret_store.AddError, match="already") as error:
		secret_store.add_secrets({"three": "3", "ONE": "other", "four": "4"})
	assert error.value.name == "ONE" and "other" not in str(error.value)
	assert vault["Keycubes/one"] == "1"
	assert not {"Keycubes/three", "Keycubes/four"} & vault.keys()


def test_secrets_that_cannot_be_taken_back_are_named(vault, monkeypatch):
	from keycubes import credential_manager, secret_store

	def _refuse(_target):
		raise OSError

	monkeypatch.setattr(credential_manager, "delete", _refuse)
	with pytest.raises(secret_store.AddError, match="too long.*could not be removed again: one"):
		secret_store.add_secrets({"one": "1", "two": "x" * 3000})
