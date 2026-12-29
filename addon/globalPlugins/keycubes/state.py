# -*- coding: UTF-8 -*-
# Keycubes - a tiny persistent key-value store for the variables that workflows remember
# across runs and NVDA restarts. Kept separate from the workflow store (config.py) and
# from nvda.ini, in its own JSON file.
#
# Accessed from the action worker thread, so all access is guarded by a lock. ``change`` is
# therefore atomic: two workflows that count at the same time lose no step.

from __future__ import annotations

import threading

from typing import Callable

from . import storage
from .translation import _

_LOCK = threading.RLock()
_file = storage.StoreFile("keycubesState.json")
_cache = None  # type: dict | None


def _load() -> dict:
	"""The stored values. Raises if they cannot be read, so that counting never restarts
	from zero just because another program had the file open."""
	global _cache
	if _cache is None:
		_cache = _file.read()
		if _file.problem == storage.DAMAGED:
			_report_damage()
	if _cache is None:
		# Translators: error when the variables that workflows remember could not be read.
		raise RuntimeError(_("The remembered variables cannot be read at the moment."))
	return _cache


def _report_damage() -> None:
	"""Tell the user on the main thread, as the plugin does for the workflows. The values are only read when a workflow
	needs them, so that is when the damage is found."""
	import queueHandler
	import ui

	message = _(
		# Translators: spoken when the file with the variables that workflows remember is damaged.
		"The file with the remembered variables is damaged, so all of them start empty. "
		"A copy of the file was kept in the NVDA configuration folder."
	)
	queueHandler.queueFunction(queueHandler.eventQueue, ui.message, message)


def _save(data: dict) -> None:
	"""Save ``data`` and make it current. Pass a changed copy: if saving fails, the old
	values stay in effect, so trying again does not count twice."""
	global _cache
	if not _file.write(data):
		# Translators: error when a value of a workflow could not be saved.
		raise RuntimeError(_("The value could not be saved."))
	_cache = data


def get(key: str, default: str = "") -> str:
	with _LOCK:
		value = _load().get(key, default)
	return "" if value is None else str(value)


def set(key: str, value: str) -> None:  # noqa: A001 - deliberate simple name
	with _LOCK:
		data = dict(_load())
		data[key] = str(value)
		_save(data)


def delete(key: str) -> None:
	with _LOCK:
		data = dict(_load())
		if key in data:
			del data[key]
			_save(data)


def change(key: str, new_value: Callable[[str], str]) -> str:
	"""Replace the value at ``key`` with what ``new_value`` makes of it ("" if there is none), and return it.
	Nothing else changes the value meanwhile. If ``new_value`` raises, the old one stays."""
	with _LOCK:
		value = str(new_value(get(key)))
		set(key, value)
	return value
