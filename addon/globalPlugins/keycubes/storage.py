# -*- coding: UTF-8 -*-
# Keycubes - shared JSON file storage for the workflow, state and secret-link stores.
#
# One implementation of the rules every store depends on:
#   1. Writes are atomic and flushed (temp file + replace), so a crash or power loss
#      cannot truncate a store. The text is complete before any file is opened.
#   2. A store is never written before it has been read. A backup or sync program can
#      hold the file for a moment; saving then would replace the user's data with an
#      empty store.
#   3. A file that cannot be parsed is copied aside before the caller starts empty, and
#      stays untouched if that copy cannot be made.
#   4. The same goes for a file that holds more than the caller understands, see keep_copy().

from __future__ import annotations

import json
import os
import shutil
import tempfile
import time
from typing import Any

from logHandler import log


def config_path(filename: str) -> str:
	"""Full path of a store file in NVDA's runtime config directory (which respects
	portable copies, ``-c`` and temporary copies)."""
	from NVDAState import WritePaths

	return os.path.join(WritePaths.configDir, filename)


def _should_write() -> bool:
	from NVDAState import shouldWriteToDisk

	return shouldWriteToDisk()


def back_up(path: str, reason: str) -> str | None:
	"""Copy ``path`` to ``<path>.<reason>-<timestamp>``. Returns the copy's path, or
	None if it could not be made."""
	if not _should_write():
		return None
	target = "%s.%s-%s" % (path, reason, time.strftime("%Y%m%d-%H%M%S"))
	try:
		shutil.copy2(path, target)
		return target
	except OSError:
		log.error("Keycubes: could not back up %s" % path, exc_info=True)
		return None


# Values of StoreFile.problem.
UNREADABLE = "unreadable"  # the file exists but cannot be opened, or not copied aside
DAMAGED = "damaged"  # the file was not valid; a copy was kept and the store starts empty

_READ_ATTEMPTS = 5
_READ_RETRY_S = 0.1


class StoreFile:
	"""One JSON object on disk. Not thread-safe; the owning module does the locking."""

	def __init__(self, filename: str) -> None:
		self._filename = filename
		self._was_read = False
		self._attempted = False
		self._keep_as = ""  # see keep_copy()
		self.problem: str | None = None

	@property
	def path(self) -> str:
		return config_path(self._filename)

	def read(self) -> dict | None:
		"""The stored object, ``{}`` if there is none yet, or None if it cannot be read at
		the moment. After None, ``write`` refuses until a later ``read`` succeeds."""
		# Only the first read waits for the file: later ones may be on a busy thread.
		attempts = 1 if self._attempted else _READ_ATTEMPTS
		self._attempted = True
		data = None
		for attempt in range(attempts):
			if attempt:
				time.sleep(_READ_RETRY_S)
			try:
				with open(self.path, "r", encoding="utf-8-sig") as f:
					data = json.load(f)
				if not isinstance(data, dict):
					raise ValueError("expected a JSON object, found %s" % type(data).__name__)
				self.problem = None
				break
			except FileNotFoundError:
				data, self.problem = {}, None
				break
			except (ValueError, RecursionError):
				backup = back_up(self.path, "corrupt")
				log.error("Keycubes: %s is damaged (copy: %s)" % (self.path, backup), exc_info=True)
				data, self.problem = ({}, DAMAGED) if backup else (None, UNREADABLE)
				break
			except OSError:
				data, self.problem = None, UNREADABLE
		if data is None:
			log.warning("Keycubes: could not read %s; it will not be written" % self.path)
			return None
		self._was_read = True
		self._keep_as = ""
		return data

	def keep_copy(self, reason: str) -> None:
		"""From here on, ``write`` first copies the file that was read aside, see ``back_up``. It writes
		nothing while that fails."""
		self._keep_as = reason

	def write(self, data: dict) -> bool:
		"""Save ``data``. Returns False if it was not written."""
		if not self._was_read:
			log.error("Keycubes: not writing %s, because it was never read" % self.path)
			return False
		if self._keep_as and os.path.lexists(self.path) and not back_up(self.path, self._keep_as):
			return False
		self._keep_as = ""
		return write_json(self.path, data)


def encode_json(data: Any) -> bytes:
	"""``data`` as the content of a JSON file. Raises ValueError, TypeError or RecursionError
	if it cannot be stored; the message says where a text is that cannot be."""
	try:
		return json.dumps(data, ensure_ascii=False, indent=2).encode("utf-8")
	except UnicodeEncodeError:
		place = " / ".join(map(ascii, _unencodable(data) or ["?"]))
		raise ValueError("the text at %s contains half of a surrogate pair" % place) from None


def _unencodable(data: Any) -> list | None:
	"""The keys and indexes that lead to the first text which UTF-8 cannot hold."""
	if isinstance(data, str):
		try:
			data.encode("utf-8")
		except UnicodeEncodeError:
			return []
	elif isinstance(data, dict):
		for key, value in data.items():
			if isinstance(key, str) and _unencodable(key) is not None:
				return [key]
			if (rest := _unencodable(value)) is not None:
				return [key, *rest]
	elif isinstance(data, (list, tuple)):
		for index, value in enumerate(data):
			if (rest := _unencodable(value)) is not None:
				return [index, *rest]
	return None


def replace_file(path: str, content: bytes) -> None:
	"""Write a file in one step: on failure, which raises OSError, an existing file at
	``path`` stays as it was."""
	# Beside the target, because only a move within one drive happens in one step.
	fd, temp = tempfile.mkstemp(prefix=os.path.basename(path) + ".", suffix=".tmp", dir=os.path.dirname(path) or ".")
	try:
		with os.fdopen(fd, "wb") as f:
			f.write(content)
			f.flush()
			os.fsync(f.fileno())
		os.replace(temp, path)
	except BaseException:
		try:
			os.remove(temp)
		except OSError:
			pass
		raise


def write_json(path: str, data: Any) -> bool:
	"""Atomically write ``data`` to ``path``. Returns False if it was not written, either
	because NVDA forbids disk writes here or because it failed; the log then says why."""
	if not _should_write():
		return False
	try:
		replace_file(path, encode_json(data))
		return True
	except (OSError, TypeError, ValueError, RecursionError) as e:
		log.error("Keycubes: could not write %s: %s" % (path, e), exc_info=True)
		return False
