# -*- coding: UTF-8 -*-
# Keycubes - bringing stored workflows of earlier versions to the current schema.
#
# config.py does this for the user's own file, and transfer.py for a file that is imported. Everything here works
# on the decoded JSON, before a Store is made of it, and takes nothing about it for granted: the user's own file
# may have been edited by hand.
#
# Version 2: ``waitUntilFinished`` says whether the workflow waits for an action, or is None for what its type does by
# itself. In version 1, every action had ``true`` there, which meant nothing for most types.

from __future__ import annotations

from typing import Iterator

from .model import SCHEMA_VERSION

# They have the option "Wait until this is done" only since version 2, or shortly before it.
_ANNOUNCE, _PLAY_SOUND = "announce", "playSound"
_WAITING_IS_NEW = ("open", "showDocument", _PLAY_SOUND)


def version_of(data: dict) -> int:
	"""The schema of a store or an exported file. One that does not say so counts as the first."""
	version = data.get("schemaVersion")
	return version if type(version) is int else 1


def upgrade(data: dict) -> None:
	"""Change ``data`` to the current schema, in place. Does nothing to what is current or later."""
	if version_of(data) < 2:
		_to_version_2(list(_actions(data.get("categories"))))
	data["schemaVersion"] = SCHEMA_VERSION


def _actions(value) -> Iterator[dict]:
	"""Every action in the categories of a store, also those in blocks and those of the choices of a menu."""
	if isinstance(value, list):
		for item in value:
			yield from _actions(item)
	elif isinstance(value, dict):
		if isinstance(value.get("type"), str) and "params" in value:
			yield value
		for key, inner in value.items():
			if key != "params":  # these belong to the action, whatever they look like
				yield from _actions(inner)


def _to_version_2(actions: list) -> None:
	is_recent = any(map(_is_recent, actions))
	for action in actions:
		type_, params = action["type"], action["params"]
		if type_ == _ANNOUNCE:
			action["waitUntilFinished"] = None
		elif type_ == _PLAY_SOUND and isinstance(params, dict) and "wait" in params:
			action["waitUntilFinished"] = bool(params.pop("wait"))
		elif type_ in _WAITING_IS_NEW and not is_recent:
			action["waitUntilFinished"] = None


def _is_recent(action: dict) -> bool:
	"""Whether a file with this action was saved after "Wait until this is done" had come, but before version 2. What
	it says for the other actions is then what the user wants. Earlier versions wrote ``true`` for all of these."""
	saved = action.get("waitUntilFinished", True)
	return saved is None or saved is False and action["type"] in _WAITING_IS_NEW
