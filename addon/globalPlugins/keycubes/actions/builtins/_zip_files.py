# -*- coding: UTF-8 -*-
# Keycubes - puts files and folders into a zip file, and extracts one (not an action). Imports nothing
# from NVDA.
#
# SECURITY: a zip file often comes from someone else. So it is checked as a whole before anything is
# written: no name may lead out of the folder or mean something special to Windows, and there are limits
# for the number and the size of the files. Links are refused. Everything is extracted to a temporary
# folder, which gets its name when it is complete. Only the two usual ways of compression are accepted: some
# versions of Python expand the others in memory without a limit, whatever size the zip file claims.

from __future__ import annotations

import contextlib
import io
import os
import shutil
import stat
import time
import zipfile
import zlib
from typing import Iterator

from ... import temp_files
from ...normalization import DIRECTION_RE
from ...translation import _
from ._file_list import MAX_FILES
from ._file_transfer import (
	COPY,
	FAIL,
	REPLACE,
	check_free,
	extended_path,
	full_target,
	give_name,
	name_is_taken,
	plain_path,
	temporary_path,
)
from ._util import remove_temp

COMPRESS, EXTRACT = "compress", "extract"

_MEGABYTE = 1024 * 1024
#: The most that the files may have together. The same as for a download.
MAX_BYTES = 4096 * _MEGABYTE
# Files that are much larger than the zip file could fill the drive. Texts can become 20 times smaller, and
# in small amounts nothing can go wrong.
_MAX_RATIO, _HARMLESS_BYTES = 200, 100 * _MEGABYTE
# The list of the files in a zip file, which is read at once. More than enough for MAX_FILES names.
_MAX_LIST_BYTES = 8 * _MEGABYTE

_IS_ENCRYPTED, _IS_UTF8 = 0x1, 0x800
_USUAL_COMPRESSION = (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED)
# The encoding of names from old programs: the code page of the Command Prompt.
_OLD_ENCODING = "oem"
# Windows notes there that a file comes from the internet, and warns before it starts such a program.
_ZONE = ":Zone.Identifier"
# A virus scanner that looks at the new files keeps the folder from being renamed for a moment.
_RENAME_ATTEMPTS, _RENAME_PAUSE_S = 20, 0.25


# ---------------------------------------------------------------------------
# Compressing
# ---------------------------------------------------------------------------
def compress(ctx, paths: list[str], target: str, if_exists: str) -> str:
	"""Write a zip file with these files and folders, and return its path. ``target`` is its path, or the
	folder for it. Raises OSError, or RuntimeError with a message for the user."""
	if not (target.endswith(("\\", "/")) or target.lower().endswith(".zip") or os.path.isdir(extended_path(target))):
		target += ".zip"
	target = full_target(COPY, os.path.splitext(_name_of(paths[0]))[0] + ".zip", target)
	check_free(target, if_exists)
	contents = _contents(ctx, paths, target)
	temp = temporary_path(target)
	try:
		with zipfile.ZipFile(temp, "x", zipfile.ZIP_DEFLATED) as archive:
			for path, name in contents:
				_add(ctx, archive, path, name)
		ctx.check_cancelled()
		return plain_path(give_name(temp, target, if_exists))
	finally:
		remove_temp(temp)  # it is only there if this has failed


def _name_of(path: str) -> str:
	"""The name of a file or folder, or the letter of a drive."""
	path = path.rstrip("\\/")
	return os.path.basename(path) or path[:1]


def _contents(ctx, paths: list[str], target: str) -> list[tuple[str, str]]:
	"""The paths and the names in the zip file of all files, and of folders that are empty. Links in the
	folders are left out: they can lead anywhere, also back to the start. So is an older zip file that
	this one replaces."""
	names: set[str] = set()
	pending = []
	for path in dict.fromkeys(paths):
		name = _name_of(path)
		start, extension = (name, "") if os.path.isdir(path) else os.path.splitext(name)
		number = 1
		while name.casefold() in names:  # from another folder
			number += 1
			name = "%s (%d)%s" % (start, number, extension)
		names.add(name.casefold())
		pending.append((extended_path(path), name))
	pending.reverse()
	replaced = os.path.normcase(plain_path(target))
	found = []
	size = 0
	while pending:
		ctx.check_cancelled()
		path, name = pending.pop()
		if os.path.isdir(path):
			with os.scandir(path) as entries:
				inside = [entry for entry in entries if not (entry.is_symlink() or entry.is_junction())]
			pending += [(extended_path(entry.path), "%s/%s" % (name, entry.name)) for entry in inside]
			if inside:
				continue
		elif os.path.normcase(plain_path(path)) == replaced:
			continue
		else:
			size += os.path.getsize(path)
		found.append((path, name))
		_check_limits(len(found), size)
	return found


def _add(ctx, archive: zipfile.ZipFile, path: str, name: str) -> None:
	info = zipfile.ZipInfo.from_file(path, name, strict_timestamps=False)
	if info.is_dir():
		archive.writestr(info, b"")
		return
	info.compress_type = zipfile.ZIP_DEFLATED
	with open(path, "rb") as source, archive.open(info, "w") as out:
		_copy(ctx, source, out)


def _copy(ctx, source, out, limit: int = MAX_BYTES) -> None:
	"""Copy an open file to another one, until the workflow is stopped or there are more than ``limit`` bytes."""
	size = 0
	while data := source.read(_MEGABYTE):
		ctx.check_cancelled()
		size += len(data)
		if size > limit:
			raise _harmful()
		out.write(data)


def _check_limits(files: int, size: int) -> None:
	if files > MAX_FILES:
		raise _too_many_files()
	if size > MAX_BYTES:
		raise RuntimeError(
			# Translators: error when files are too large to be compressed or extracted. {size} is a number.
			_("The files are too large. Together, they can have up to {size} megabytes.").format(
				size=MAX_BYTES // _MEGABYTE
			)
		)


def _harmful() -> RuntimeError:
	# Translators: error when a zip file seems to be made to fill the drive.
	return RuntimeError(_("The files are far larger than the zip file. It may be meant to do harm."))


def _too_many_files() -> RuntimeError:
	# Translators: error when too many files should be compressed or extracted. {limit} is a number.
	return RuntimeError(_("There are too many files. A zip file can have up to {limit}.").format(limit=MAX_FILES))


# ---------------------------------------------------------------------------
# Extracting
# ---------------------------------------------------------------------------
class _ZipFileReader(io.FileIO):
	"""An open file that refuses to read a giant list of files, which would exhaust the memory."""

	def read(self, size: int = -1) -> bytes:
		if size > _MAX_LIST_BYTES:
			raise _too_many_files()
		return super().read(size)


def extract(ctx, path: str, folder: str, if_exists: str) -> str:
	"""Extract a zip file to a folder with its name in ``folder``, or beside it if that is blank. Returns the
	path of the new folder. If a folder with this name exists, REPLACE puts the files into it, and only
	files with the same name are replaced. Raises OSError, or RuntimeError with a message for the user."""
	source = extended_path(path)
	name = os.path.splitext(os.path.basename(path))[0].rstrip(". ") or "zip"
	target = full_target(COPY, name, folder or os.path.dirname(os.path.abspath(path)), only_folders=True)
	merges = if_exists == REPLACE and os.path.isdir(target)
	if not merges:
		check_free(target, FAIL if if_exists == REPLACE else if_exists)
	temp = temporary_path(target, for_folder=True)
	zone = _zone_of(source)
	try:
		with _ZipFileReader(source) as file, zipfile.ZipFile(file) as archive:
			members = list(_checked(archive, os.path.getsize(source)))
			os.mkdir(temp)
			for info, parts in members:
				_extract_one(ctx, archive, info, os.path.join(temp, *parts), zone)
		ctx.check_cancelled()
		if merges:
			_merge(temp, target)
			return plain_path(target)
		return plain_path(_name_folder(ctx, temp, target, if_exists))
	except (zipfile.BadZipFile, zlib.error, EOFError):
		# Translators: error when a file cannot be extracted.
		raise RuntimeError(_("This is not a zip file, or it is damaged.")) from None
	except NotImplementedError:
		# Translators: error when a zip file cannot be extracted because of the way it was made.
		raise RuntimeError(_("The zip file uses a type of compression that is not supported.")) from None
	finally:
		shutil.rmtree(temp, ignore_errors=True)
		temp_files.note_finished(temp)


def _name_folder(ctx, temp: str, target: str, if_exists: str) -> str:
	for _attempt in range(_RENAME_ATTEMPTS):
		with contextlib.suppress(PermissionError):
			return give_name(temp, target, if_exists)
		ctx.sleep(_RENAME_PAUSE_S)
	return give_name(temp, target, if_exists)


def _checked(archive: zipfile.ZipFile, zip_bytes: int) -> Iterator[tuple[zipfile.ZipInfo, list[str]]]:
	"""The files and folders in a zip file, with the parts of their paths. Raises RuntimeError with a
	message for the user if one of them must not be extracted."""
	infos = archive.infolist()
	# No more of a file is written than it has according to this list.
	size = sum(info.file_size for info in infos)
	_check_limits(len(infos), size)
	if size > max(_HARMLESS_BYTES, _MAX_RATIO * zip_bytes):
		raise _harmful()
	for info in infos:
		if info.flag_bits & _IS_ENCRYPTED:
			# Translators: error when a zip file cannot be extracted because it is protected.
			raise RuntimeError(_("The zip file is protected with a password. Extract it with another program."))
		if info.compress_type not in _USUAL_COMPRESSION:
			raise NotImplementedError
		# With a direction mark, a program can look like a picture: "a\u202egpj.exe" is shown as "aexe.jpg".
		name = DIRECTION_RE.sub("", _readable_name(info))
		parts = [part for part in name.split("/") if part not in ("", ".")]
		if (
			name.startswith("/")  # an absolute path
			or ":" in name  # a drive, or a hidden part of another file
			or ".." in parts
			or os.path.isreserved("\\".join(parts))
			or stat.S_ISLNK(info.external_attr >> 16)
		):
			raise RuntimeError(
				_(
					# Translators: error when a zip file has names that Windows does not allow, or files that would be
					# saved somewhere else than in the chosen folder.
					"The zip file was not extracted. It has links, or names that are not safe or not allowed "
					"in Windows."
				)
			)
		if parts:
			yield info, parts


def _readable_name(info: zipfile.ZipInfo) -> str:
	"""The name of a file in a zip file. Without a note about its encoding, macOS uses UTF-8, and old
	Windows programs the code page of the Command Prompt. Python takes it for the American one."""
	raw = info.orig_filename.partition("\0")[0].replace("\\", "/")
	if info.flag_bits & _IS_UTF8 or info.filename != raw:
		return info.filename  # known, or there was a second name with a known encoding
	data = raw.encode("cp437")
	try:
		return data.decode("utf-8")
	except UnicodeDecodeError:
		return data.decode(_OLD_ENCODING, "replace").replace("\\", "/")


def _zone_of(path: str) -> bytes:
	try:
		with open(path + _ZONE, "rb") as f:
			return f.read(4096)
	except OSError:
		return b""


def _extract_one(ctx, archive: zipfile.ZipFile, info: zipfile.ZipInfo, path: str, zone: bytes) -> None:
	ctx.check_cancelled()
	try:
		if info.is_dir():
			os.makedirs(path, exist_ok=True)
			return
		os.makedirs(os.path.dirname(path), exist_ok=True)
		if os.path.isdir(path):
			raise FileExistsError
		with archive.open(info) as source, open(path, "xb") as out:
			_copy(ctx, source, out, info.file_size)
	except (FileExistsError, NotADirectoryError):
		# Translators: error when a zip file cannot be extracted because its files would replace each other.
		raise RuntimeError(_("The zip file has several files with the same name.")) from None
	if zone:
		with contextlib.suppress(OSError):  # not every drive can keep it
			with open(path + _ZONE, "wb") as f:
				f.write(zone)
	with contextlib.suppress(ValueError, OverflowError, OSError):  # the date may be nonsense
		changed = time.mktime((*info.date_time, 0, 0, -1))
		os.utime(path, (changed, changed))


def _merge(temp: str, target: str) -> None:
	"""Move everything in the folder ``temp`` to the same place in the folder ``target``. Looks first
	whether all of it can go there."""
	moves = []
	for folder, _folders, files in os.walk(temp):
		place = extended_path(target + folder[len(temp) :])
		if os.path.islink(place) or os.path.isjunction(place):
			# Translators: error when files would be put in a folder that is a link to another folder.
			raise RuntimeError(_("A folder with this name is a link to another place. Choose another folder."))
		if os.path.lexists(place) and not os.path.isdir(place):
			raise name_is_taken()
		moves.append((None, place))
		for name in files:
			new = extended_path(os.path.join(place, name))
			if os.path.isdir(new):
				raise name_is_taken()
			moves.append((os.path.join(folder, name), new))
	for old, new in moves:
		if old is None:
			os.makedirs(new, exist_ok=True)
		else:
			os.replace(old, new)
