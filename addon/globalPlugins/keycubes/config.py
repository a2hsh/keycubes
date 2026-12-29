# -*- coding: UTF-8 -*-
# Keycubes - persistence of the workflow tree as versioned JSON.
#
# The nested Category > Workflow > Action tree cannot be modelled by NVDA's
# ConfigObj/validate spec (flat scalars only), so we keep only a tiny spec entry
# for versioning and store the real data as our own JSON file in NVDA's runtime
# config dir (respects portable / -c / temp copies via NVDAState.WritePaths).

from __future__ import annotations

import weakref
from typing import Callable, Optional

from logHandler import log

from . import migration, storage
from .model import Store, SCHEMA_VERSION

_FILENAME = "keycubes.json"


_file = storage.StoreFile(_FILENAME)


def _migrate(data: dict) -> dict:
	"""Upgrade an older on-disk schema to the current one.

	A file written by a LATER release is copied aside before it is overwritten, because
	saving it back drops whatever this release does not know about.
	"""
	version = migration.version_of(data)
	if version > SCHEMA_VERSION:
		log.warning("Keycubes: %s uses the later schema %d" % (_file.path, version))
		_file.keep_copy("schema%d" % version)
	migration.upgrade(data)
	return data


def problem() -> Optional[str]:
	"""What went wrong reading the workflows: storage.UNREADABLE, storage.DAMAGED or None.

	While it is UNREADABLE the store is empty and cannot be saved; call ``retry`` later,
	and do not let the user edit it.
	"""
	return _file.problem


def _load() -> Optional[Store]:
	raw = _file.read()
	return None if raw is None else Store.from_dict(_migrate(raw))


# A process-wide cache so the GUI and the runtime layer share one Store instance.
_store: Optional[Store] = None

# Callbacks run after the store changes (e.g. the GlobalPlugin re-binds gestures).
_listeners: list = []


def register_change_listener(cb) -> None:
	if cb not in _listeners:
		_listeners.append(cb)


def unregister_change_listener(cb) -> None:
	try:
		_listeners.remove(cb)
	except ValueError:
		pass


def _notify_changed() -> None:
	for cb in list(_listeners):
		try:
			cb()
		except Exception:
			log.error("Keycubes: change listener failed", exc_info=True)


def get_store() -> Store:
	"""The workflows. Empty while the file cannot be read (see ``problem``)."""
	global _store
	if _store is None:
		_store = _load() or Store()
	return _store


def retry() -> bool:
	"""Read the store again if it could not be read before. Returns whether it is usable
	now; listeners are told if it has just become so."""
	global _store
	if _file.problem != storage.UNREADABLE:
		return True
	store = _load()
	if store is None:
		return False
	_store = store
	_notify_changed()
	return True


def set_store(store: Store) -> bool:
	"""Save ``store`` and put it to use (called by the GUI after an edit).

	Returns False if it cannot be written. Nothing changes then: automatic workflows that the
	user can still discard must not begin to run.
	"""
	global _store
	if not _file.write(store.to_dict()):
		return False
	_store = store
	_notify_changed()
	return True


# ---------------------------------------------------------------------------
# Copies of the workflows that are in use beside the saved ones. Main thread only.
# ---------------------------------------------------------------------------
# id of the object -> the object. Weak, so that a copy nobody uses any more needs no care.
_copies: weakref.WeakValueDictionary = weakref.WeakValueDictionary()
_amendments = 0


def follow(store: Store) -> Store:
	"""Make the changes of ``amend`` to this copy as well. Returns it."""
	_copies[id(store)] = store
	return store


def unfollow(store: Store) -> None:
	_copies.pop(id(store), None)


def all_copies() -> list[Store]:
	"""The saved store and the copies that are in use: those of the manager, and those that runs
	started there work with."""
	saved = get_store()
	return [saved, *(store for store in _copies.values() if store is not saved)]


def amendments() -> int:
	"""How often ``amend`` has changed something, for a window that shows a copy."""
	return _amendments


def amend(change: Callable[[Store], None]) -> bool:
	"""Change something at once while the manager may have a copy with unsaved changes, so that
	neither overwrites the other. ``change(store)`` is called for each copy. It must not take
	anything for granted, as the user may have removed what it is about.

	Returns False if the saved store could not be written. Unlike ``set_store``, this change is in
	use even so, until NVDA exits: it is what the user has just set up for a workflow that waits
	for it. It is saved with the next change that can be.
	"""
	global _amendments
	_amendments += 1
	for store in all_copies():
		change(store)
	saved = _file.write(get_store().to_dict())
	_notify_changed()
	return saved
