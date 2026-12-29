# -*- coding: UTF-8 -*-
# Keycubes - the folder for pictures and recordings that workflows make, and for small pages for the
# browser. It belongs to one session of the plugin: created for the first file, and deleted when the plugin
# ends. A picture of the screen or a recording can have anything in it, so nothing of them may stay behind.
#
# The folder also has notes about files that are not complete yet, such as a download. These are not in it, but where
# the user wants to have them, because only there they can get their final name in one step. If NVDA ends meanwhile,
# the next start of the plugin deletes what the notes name, and nothing else. It never searches for such files.

from __future__ import annotations

import glob
import itertools
import os
import re
import shutil
import stat
import tempfile
import threading
import time
import uuid

from logHandler import log

from .translation import _

_PREFIX = "keycubes-files-"
# Kept open while the folder is in use. Windows does not delete an open file, and closes it even
# if NVDA crashes. So a folder whose marker can be deleted belongs to nobody.
_MARKER = "in-use"
# A folder without a marker may be one that another NVDA is just creating.
_NEW_FOLDER_S = 60
# How many of them are kept: NVDA can run for weeks, and a workflow may take a picture every minute.
# Recordings are much larger.
IMAGE, RECORDING, PAGE = "image", "recording", "page"
_KEPT = {IMAGE: 200, RECORDING: 10, PAGE: 10}
# A note is a file with the path of what is not complete.
_NOTE = "unfinished"
_UNFINISHED_RE = re.compile(r"\.keycubes-[0-9a-f]{12}\.tmp")
# How long the next starts go on trying, for example because a drive is not connected.
_LONGEST_NOTE_S = 30 * 24 * 3600

_lock = threading.Lock()
_folder = ""
_marker = None
_ended = False
_numbers = {kind: itertools.count(1) for kind in (*_KEPT, _NOTE)}
# What is not complete yet: path -> path of the note.
_unfinished: dict[str, str] = {}


def new_path(extension: str, kind: str = IMAGE) -> str:
	"""A path for another picture or recording, in a folder that only the user can read. Raises
	OSError if the folder cannot be created."""
	with _lock:
		if _ended:
			# Translators: error when a workflow that is still running needs a file while the add-on closes.
			raise RuntimeError(_("Keycubes is closing."))
		_create_folder()
		number = next(_numbers[kind])
		_delete(kind, number - _KEPT[kind])
		return os.path.join(_folder, "%s-%d%s" % (kind, number, extension))


def _create_folder() -> None:
	"""Create the folder of this session, if there is none. Call it with the lock."""
	global _folder, _marker
	if not _folder:
		folder = tempfile.mkdtemp(prefix=_PREFIX)
		_marker = open(os.path.join(folder, _MARKER), "wb")
		_folder = folder


def _delete(kind: str, number: int) -> None:
	for path in glob.glob(os.path.join(glob.escape(_folder), "%s-%d.*" % (kind, number))):
		_delete_file(path)


# ---------------------------------------------------------------------------
# Files that are not complete yet
# ---------------------------------------------------------------------------
def unfinished_name() -> str:
	"""Another name for something that is not complete yet."""
	return ".keycubes-%s.tmp" % uuid.uuid4().hex[:12]


def note_unfinished(path: str) -> None:
	"""Note that a file or folder is going to be written at ``path``, which ends with an ``unfinished_name``. The next
	start of the plugin deletes it if NVDA ends before ``note_finished``. Never raises: the work is more important
	than the note. So it also goes on while the plugin ends."""
	try:
		with _lock:
			_create_folder()
			note = os.path.join(_folder, "%s-%d.txt" % (_NOTE, next(_numbers[_NOTE])))
			with open(note, "x", encoding="utf-8", errors="surrogatepass") as f:
				f.write(path)
			_unfinished[path] = note
	except OSError:
		log.warning("Keycubes: could not note a file that is not complete", exc_info=True)


def note_finished(path: str) -> None:
	"""Remove the note, after what was at ``path`` has got its final name or was deleted. If it is still there, because
	it could not be deleted, the note stays for the next start. Never raises."""
	if not _is_gone(path):
		return
	with _lock:
		note = _unfinished.pop(path, None)
		if note:
			_delete_file(note)
		if _ended and _folder and not _unfinished:
			_delete_folder()


def _is_gone(path: str) -> bool:
	"""Whether there is nothing at ``path``. False if that cannot be told, because the drive is not there."""
	return not os.path.lexists(path) and os.path.isdir(os.path.dirname(path))


def _delete_file(path: str) -> None:
	try:
		os.remove(path)
	except OSError:
		pass  # open in another program


def _delete_noted(note: str) -> bool:
	"""Delete what a note of an earlier session names. Returns False if the next start has to try it again."""
	try:
		with open(note, encoding="utf-8", errors="surrogatepass") as f:
			path = f.read()
		is_old = time.time() - os.path.getmtime(note) > _LONGEST_NOTE_S
	except (OSError, ValueError):
		return True
	# Whatever may have happened to the note, only something with such a name is ours.
	if is_old or not os.path.isabs(path) or not _UNFINISHED_RE.fullmatch(os.path.basename(path)):
		return True
	try:
		if os.path.isdir(path):
			shutil.rmtree(path, ignore_errors=True)  # it does not follow links
		else:
			os.chmod(path, stat.S_IWRITE)  # the copy of a read-only file is read-only too
			os.remove(path)
	except (OSError, ValueError):  # ValueError: characters that no path can have
		pass
	return _is_gone(path)


# ---------------------------------------------------------------------------
# The start and the end of the plugin
# ---------------------------------------------------------------------------
def start() -> None:
	"""Delete, in the background, what earlier sessions have left. Never raises."""
	try:
		threading.Thread(target=_delete_leftovers, name="Keycubes-cleaning", daemon=True).start()
	except Exception:
		log.error("Keycubes: could not look for old files", exc_info=True)


def end() -> None:
	"""Delete the files of this session, and refuse further pictures and recordings. Never raises."""
	global _ended
	try:
		with _lock:
			_ended = True
			if _folder:
				_delete_folder()
	except Exception:
		log.error("Keycubes: could not delete the temporary files", exc_info=True)


def _delete_folder() -> None:
	"""Delete the folder of this session. Call it with the lock."""
	global _folder
	if _unfinished:
		# Workflows go on until the process of NVDA is gone. The marker stays open until then, so that nobody deletes
		# what they are writing.
		_delete_all_but(_folder, {_MARKER, *map(os.path.basename, _unfinished.values())})
		return
	_marker.close()
	# What another program has open stays, until the next start.
	shutil.rmtree(_folder, ignore_errors=True)
	_folder = ""


def _delete_all_but(folder: str, kept: set[str]) -> None:
	for name in os.listdir(folder):
		if name not in kept:
			_delete_file(os.path.join(folder, name))


def _delete_leftovers() -> None:
	try:
		with os.scandir(tempfile.gettempdir()) as entries:
			folders = [entry.path for entry in entries if entry.name.startswith(_PREFIX) and entry.is_dir()]
	except Exception:
		log.error("Keycubes: could not look for old files", exc_info=True)
		return
	for folder in folders:
		try:
			_delete_leftover(folder)
		except Exception:  # the others are deleted all the same
			log.error("Keycubes: could not delete old files", exc_info=True)


def _delete_leftover(folder: str) -> None:
	"""Delete the folder of an earlier session, and what its notes name. A note that has to be tried again stays."""
	if not _is_abandoned(folder):
		return
	notes = [name for name in os.listdir(folder) if name.startswith(_NOTE)]
	kept = {name for name in notes if not _delete_noted(os.path.join(folder, name))}
	if kept:
		_delete_all_but(folder, kept)
	else:
		shutil.rmtree(folder, ignore_errors=True)


def _is_abandoned(folder: str) -> bool:
	try:
		os.remove(os.path.join(folder, _MARKER))
		return True
	except FileNotFoundError:
		return time.time() - os.path.getmtime(folder) > _NEW_FOLDER_S
	except OSError:
		return False  # open, in this NVDA or another one
