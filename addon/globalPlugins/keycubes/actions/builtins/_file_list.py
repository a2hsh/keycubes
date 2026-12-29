# -*- coding: UTF-8 -*-
# Keycubes - makes lists of files, for "Repeat" and for the selected or copied files.
# Not itself an action; imports nothing from NVDA.

from __future__ import annotations

import ctypes
import fnmatch
import functools
import os
import re
import stat
import threading
from ctypes import wintypes
from typing import Callable, Iterable

from ...translation import _
from ._util import clean_path

#: A mistake in a folder or pattern must not start an endless run.
MAX_FILES = 10000

#: What browsers add to the name of a file while they download it.
DOWNLOAD_SUFFIXES = (".crdownload", ".part")

BY_NAME, NEWEST_FIRST, OLDEST_FIRST = "name", "newest", "oldest"

_shlwapi = ctypes.WinDLL("shlwapi")
_shlwapi.StrCmpLogicalW.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR]
#: The full path of a file or folder, on a drive or in the network, without the characters that a name
#: cannot have. Stricter than os.path.isabs, for which "// a comment" is an address in the network.
_FULL_PATH_RE = re.compile(r"""(?:[A-Za-z]:[\\/]|\\\\[^\\/:?.\s"<>|*][^\\/:?\s"<>|*]*\\)[^:?"<>|*\x00-\x1f]*""")

#: Sort key for names in the order of File Explorer, with 2 before 10.
natural_key = functools.cmp_to_key(_shlwapi.StrCmpLogicalW)


def _check_count(files: list) -> None:
	if len(files) > MAX_FILES:
		raise RuntimeError(
			# Translators: error when an action would have to go through too many files. {limit} is a number.
			_("There are more than {limit} files. Choose a smaller folder or fewer names.").format(
				limit=MAX_FILES
			)
		)


def name_filter(patterns: str) -> Callable[[str], bool]:
	"""A test for file names. ``patterns`` is a list such as "*.jpg; *.png"; blank means all."""
	wanted = [pattern.strip().lower() for pattern in patterns.split(";") if pattern.strip()]
	# As everywhere in Windows, *.* also stands for names without a dot.
	if not wanted or "*.*" in wanted:
		return lambda name: True
	# Only * and ? are special in Windows, while fnmatch also knows [abc].
	combined = re.compile("|".join(fnmatch.translate(pattern.replace("[", "[[]")) for pattern in wanted))
	return lambda name: combined.match(name.lower()) is not None


def belongs_to_download(name: str, partial: str) -> bool:
	"""Whether ``partial`` is what a browser writes while it downloads the file ``name``, such as
	report.pdf.crdownload, report.crdownload or report.Xy12.pdf.part for report.pdf."""
	name, partial = name.lower(), partial.lower()
	return partial != name and partial.startswith(os.path.splitext(name)[0] + ".")


def _unfinished_downloads(names: list, patterns: str) -> set:
	"""Those of the ``names`` in a folder that a browser is still writing to, and the empty files that some
	browsers create under the final name meanwhile. A pattern such as "*.part" asks for the former."""
	partial = [name for name in names if name.lower().endswith(DOWNLOAD_SUFFIXES)]
	asked = tuple(s for s in DOWNLOAD_SUFFIXES if any(p.strip().lower().endswith(s) for p in patterns.split(";")))
	unfinished = {name for name in partial if not name.lower().endswith(asked)}
	return unfinished | {name for name in names if any(belongs_to_download(name, other) for other in partial)}


def _is_hidden(entry: os.DirEntry) -> bool:
	attributes = entry.stat(follow_symlinks=False).st_file_attributes
	return bool(attributes & (stat.FILE_ATTRIBUTE_HIDDEN | stat.FILE_ATTRIBUTE_SYSTEM))


def files_in_folder(folder: str, patterns: str, subfolders: bool, order: str, stop: threading.Event) -> list:
	"""The paths of the matching files in ``folder``, sorted. Hidden and system files, files
	that a browser is still downloading and links to folders are left out, and so are subfolders that
	cannot be read. Gives up when ``stop`` is set."""
	matches = name_filter(patterns)
	found = []  # (sort key, time of the last change, path)
	pending = [(os.path.abspath(folder), [])]  # (folder, sort key of its place below the first one)
	while pending and not stop.is_set():
		current, place = pending.pop()
		try:
			with os.scandir(current) as entries:
				entries = list(entries)
		except OSError:
			if not place:
				raise
			continue
		unfinished = _unfinished_downloads([entry.name for entry in entries], patterns)
		for entry in entries:
			if stop.is_set():
				break
			try:
				if _is_hidden(entry):
					continue
				if entry.is_dir():
					if subfolders and not entry.is_symlink() and not entry.is_junction():
						pending.append((entry.path, [*place, natural_key(entry.name)]))
				elif entry.is_file() and matches(entry.name) and entry.name not in unfinished:
					found.append(((place, natural_key(entry.name)), entry.stat().st_mtime, entry.path))
			except OSError:
				continue  # it has just been deleted, or it is a link to nothing
		_check_count(found)
	found.sort(key=lambda file: file[0])
	if order in (NEWEST_FIRST, OLDEST_FIRST):
		found.sort(key=lambda file: file[1], reverse=order == NEWEST_FIRST)
	return [path for _key, _time, path in found]


def existing(paths: Iterable[str], is_wanted: Callable[[str], bool], folders: bool) -> list:
	"""Those of ``paths`` that are files with a name that ``is_wanted`` agrees to, and with ``folders``
	also those that are folders, in the same order. Slow if they are on a network. What has no path in
	the file system, such as the Recycle Bin, is left out."""
	found = []
	for path in paths:
		if folders and os.path.isabs(path) and os.path.isdir(path):
			bare = path.rstrip("\\/")
			found.append(bare + "\\" if bare.endswith(":") else bare)  # "C:" would be another folder
		elif is_wanted(path) and os.path.isfile(path):
			found.append(path)
	return found


def _full_path(text: str) -> str:
	"""The path that ``text`` is, without the quotation marks that "Copy as path" of File Explorer adds, or
	"" if it is something else. Judged by its form only: any text can contain the address of a computer,
	and asking the file system about that would contact it."""
	path = text.strip()
	if len(path) > 1 and path[0] == path[-1] == '"':
		path = path[1:-1]
	return path if _FULL_PATH_RE.fullmatch(path) else ""


def clean_item(item: str) -> str:
	"""``item``, or if it is a path, the path without spaces or quotation marks around it."""
	return _full_path(item) or item


def items_in_text(text: str) -> list:
	"""The lines of ``text`` that are not blank, see clean_item."""
	# Not splitlines(), which also splits at characters that a file name can contain.
	return [clean_item(line) for line in re.split(r"\r\n?|\n", text) if line.strip()]


def path_parts(item: str) -> tuple:
	"""The name, the folder and the extension of a file, or three times None if ``item`` is not a full
	path. The extension has no dot and only small letters. Does not look whether the file exists."""
	path = _full_path(item)
	if not path:
		return None, None, None
	bare = path.rstrip("\\/")
	folder, name = os.path.split(path if bare.endswith(":") else bare)
	start, _dot, extension = name.rpartition(".")
	return name, folder, extension.lower() if start else ""


def files_in_items(items: list, patterns: str, subfolders: bool, order: str, stop: threading.Event) -> list:
	"""``items`` with the files of each folder in its place; see files_in_folder. Everything else stays, also
	paths of what does not exist."""
	found: list = []
	for item in items:
		if stop.is_set():
			break
		if _full_path(item) and os.path.isdir(item):
			found += files_in_folder(item, patterns, subfolders, order, stop)
		else:
			found.append(item)
		_check_count(found)
	return found


def files_in_text(text: str, stop: threading.Event, folders: bool = False) -> list:
	"""The paths in ``text``, one per line, in the same order. Raises ValueError if a line is
	something else: leaving it out would hide a mistake. ``folders`` accepts folders as well."""
	files = []
	# Not splitlines(), which also splits at characters that a file name can contain.
	for number, line in enumerate(text.split("\n"), 1):
		if stop.is_set():
			break
		path = clean_path(line)
		if not path:
			continue
		if not os.path.isabs(path) or not (os.path.isfile(path) or (folders and os.path.isdir(path))):
			if folders:
				# Translators: error when a list of files and folders has a line that is something else. {number} is
				# its position in the list.
				message = _("Line {number} is not the full path of an existing file or folder.")
			else:
				# Translators: error when a list of files has a line that is something else. {number} is its
				# position in the list.
				message = _("Line {number} is not the full path of an existing file.")
			raise ValueError(message.format(number=number))
		files.append(path)
		_check_count(files)
	return files
