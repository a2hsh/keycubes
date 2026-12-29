# -*- coding: UTF-8 -*-
# Keycubes - copies, moves and renames one file (not an action). Imports nothing from NVDA.
#
# Two rules decide how this works. A file appears under its final name only when it is complete, so
# a copy is made under a temporary name in the target folder and then renamed. And a file is never
# overwritten by accident: Windows itself refuses to rename to a name that exists, so there is no
# moment between looking and writing in which another program could create the file.

from __future__ import annotations

import contextlib
import ctypes
import itertools
import os
import stat
from ctypes import wintypes

from ... import temp_files
from ...translation import _

COPY, MOVE, RENAME = "copy", "move", "rename"
#: What to do if the new name exists.
NUMBER, REPLACE, FAIL = "number", "replace", "fail"

# Error codes of Windows.
_NOT_SAME_DRIVE = 17
_REQUEST_ABORTED = 1235

# Longer paths need the prefix, and Windows allows 259 characters. The rest is for the name of a
# temporary file and for a number.
_LONGEST_PLAIN_PATH = 220
_PREFIX, _NETWORK_PREFIX = "\\\\?\\", "\\\\?\\UNC\\"

_COPY_FILE_FAIL_IF_EXISTS = 1
_PROGRESS_CONTINUE, _PROGRESS_CANCEL = 0, 1
_ProgressRoutine = ctypes.WINFUNCTYPE(
	wintypes.DWORD,
	*[wintypes.LARGE_INTEGER] * 4,
	*[wintypes.DWORD] * 2,
	*[wintypes.HANDLE] * 2,
	wintypes.LPVOID,
)
# A private instance, so this signature does not affect NVDA or other add-ons.
_kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
_kernel32.CopyFileExW.argtypes = [
	wintypes.LPCWSTR,
	wintypes.LPCWSTR,
	_ProgressRoutine,
	wintypes.LPVOID,
	wintypes.LPVOID,
	wintypes.DWORD,
]
_kernel32.CopyFileExW.restype = wintypes.BOOL


# ---------------------------------------------------------------------------
# Paths
# ---------------------------------------------------------------------------
def extended_path(path: str, always: bool = False) -> str:
	"""The path in the form that Windows needs if it is long. Others stay as they are, except with
	``always``: what is in the folder may have longer paths."""
	full = os.path.abspath(path)
	if (len(full) <= _LONGEST_PLAIN_PATH and not always) or full.startswith((_PREFIX, "\\\\.\\")):
		return path
	return _NETWORK_PREFIX + full[2:] if full.startswith("\\\\") else _PREFIX + full


def plain_path(path: str) -> str:
	"""The path as the user and other programs write it."""
	if path.startswith(_NETWORK_PREFIX):
		return "\\\\" + path[len(_NETWORK_PREFIX) :]
	return path.removeprefix(_PREFIX)


def _is_same_file(first: str, second: str) -> bool:
	"""Whether two paths lead to one place, also through links and in another case."""
	first, second = (os.path.normcase(plain_path(os.path.realpath(path))) for path in (first, second))
	return first == second


def full_target(operation: str, source: str, target: str, only_folders: bool = False) -> str:
	"""The full path that the file is to have, in a folder that exists. With ``only_folders``, ``target``
	has to be that folder. Raises RuntimeError with a message for the user."""
	if not target:
		# Translators: error when a file is to be copied, moved or renamed, but it is not said where to.
		raise RuntimeError(_("Say where to put the file, or what to call it."))
	if operation == RENAME:
		if "\\" in target or "/" in target:
			# Translators: error when the user gives a path instead of a new name. "Move to" is another operation.
			raise RuntimeError(_('Give only the new name. To put the file in another folder, use "Move to".'))
	elif not os.path.isabs(target):
		# Translators: error when a file is to be copied or moved to a path that is not complete.
		raise RuntimeError(_("Give the full path of the destination, starting with the drive."))
	# Windows would quietly change such a name, or give the file to a device. The backslash keeps a
	# new name such as "c:a" from being read as a drive.
	if os.path.isreserved("\\" + target if operation == RENAME else target):
		# Translators: error when a file is to get a name such as "CON" or "a?.txt".
		raise RuntimeError(_("Windows does not allow this name. Choose another one."))
	if operation == RENAME:
		return extended_path(os.path.join(os.path.dirname(os.path.abspath(source)), target))
	if os.path.isdir(extended_path(target)):
		return extended_path(os.path.join(os.path.abspath(target), os.path.basename(source)))
	if only_folders or target.endswith(("\\", "/")):
		raise _no_folder()
	if os.path.splitext(source)[1] and not os.path.splitext(target)[1]:
		# Most likely a folder that is missing. The file would get its name, and lose its type.
		raise RuntimeError(
			# Translators: error when a file is to be copied or moved to something that does not exist and
			# looks like a folder.
			_("There is no such folder. If you mean a file, add an extension to its name.")
		)
	target = extended_path(os.path.abspath(target))
	if not os.path.isdir(os.path.dirname(target)):
		raise _no_folder()
	return target


def _no_folder() -> RuntimeError:
	# Translators: error when a file is to be saved in a folder that does not exist.
	return RuntimeError(_("The destination folder does not exist."))


def check_free(target: str, if_exists: str) -> None:
	"""Raise RuntimeError with a message for the user if it is clear already that a file cannot get this path."""
	if if_exists == FAIL and os.path.lexists(target):
		raise name_is_taken()
	if if_exists == REPLACE and os.path.isdir(target):
		# Translators: error when a file should replace another one, but there is a folder with this name.
		raise RuntimeError(_("There is a folder with this name already."))


def temporary_path(target: str, for_folder: bool = False) -> str:
	"""A new path in the folder of ``target``, for as long as something is not complete. Call
	``temp_files.note_finished`` with it afterwards, whatever happens: until then, it is noted for the next start."""
	name = temp_files.unfinished_name()
	path = extended_path(os.path.join(os.path.dirname(target), name), always=for_folder)
	temp_files.note_unfinished(path)
	return path


# ---------------------------------------------------------------------------
# Files
# ---------------------------------------------------------------------------
def transfer(ctx, operation: str, source: str, target: str, if_exists: str) -> str:
	"""Copy, move or rename a file, and return its new path. Raises OSError, or RuntimeError with a
	message for the user. The original is untouched if this fails or if the workflow is stopped."""
	source = extended_path(source)
	if stat.S_ISDIR(os.stat(source).st_mode):
		# Translators: error when a folder is to be copied, moved or renamed.
		raise RuntimeError(_("This is a folder. Only files can be copied, moved or renamed."))
	target = full_target(operation, source, target)
	if _is_same_file(source, target):
		if operation != COPY:
			_change_case(source, target)
			return plain_path(target)
		if if_exists == REPLACE:
			return plain_path(target)
	check_free(target, if_exists)
	if operation == COPY:
		return plain_path(_copy(ctx, source, target, if_exists))
	try:
		return plain_path(give_name(source, target, if_exists))
	except OSError as e:
		if getattr(e, "winerror", None) != _NOT_SAME_DRIVE:
			raise
	target = plain_path(_copy(ctx, source, target, if_exists))
	try:
		_delete(source)
	except OSError:
		raise RuntimeError(
			_(
				# Translators: error when a file was moved to another drive, but is still in the old place too.
				"The file was copied, but the original could not be deleted. "
				"It may be open in another program."
			)
		) from None
	return target


def name_is_taken() -> RuntimeError:
	"""The error for the user when something else has the name already."""
	# Translators: error when a file is not copied, moved or renamed because the new name is taken.
	return RuntimeError(_("There is already a file or folder with this name."))


def _change_case(source: str, target: str) -> None:
	"""The file is where it should be. Only the case of its name may be different."""
	old, new = os.path.basename(os.path.realpath(source)), os.path.basename(target)
	if old != new and os.path.normcase(old) == os.path.normcase(new):
		os.rename(source, target)


def give_name(path: str, target: str, if_exists: str) -> str:
	"""Rename a file, or a folder unless it replaces something, on the same drive. Returns its path."""
	if if_exists == REPLACE:
		os.replace(path, target)
		return target
	start, extension = (target, "") if os.path.isdir(path) else os.path.splitext(target)
	for number in itertools.count(1):
		# As in File Explorer.
		name = "%s (%d)%s" % (start, number, extension) if number > 1 else target
		try:
			os.rename(path, name)
			return name
		except FileExistsError:
			if if_exists == FAIL:
				raise name_is_taken() from None


def _copy(ctx, source: str, target: str, if_exists: str) -> str:
	"""Copy a file under a temporary name, and rename it when it is complete. Returns its path."""
	temp = temporary_path(target)
	try:
		_copy_content(ctx, source, temp)
		return give_name(temp, target, if_exists)
	except BaseException:
		with contextlib.suppress(OSError):  # Windows may have deleted it already
			_delete(temp)
		raise
	finally:
		temp_files.note_finished(temp)


def _copy_content(ctx, source: str, target: str) -> None:
	"""Copy a file with its times and attributes, until the workflow is stopped."""

	@_ProgressRoutine
	def on_progress(*_details) -> int:
		return _PROGRESS_CANCEL if ctx.cancelled else _PROGRESS_CONTINUE

	if not _kernel32.CopyFileExW(source, target, on_progress, None, None, _COPY_FILE_FAIL_IF_EXISTS):
		error = ctypes.get_last_error()
		if error == _REQUEST_ABORTED:
			ctx.check_cancelled()
		raise ctypes.WinError(error)
	ctx.check_cancelled()


def _delete(path: str) -> None:
	"""Delete a file, also if it is read-only."""
	attributes = os.stat(path, follow_symlinks=False).st_mode
	if not attributes & stat.S_IWRITE:
		os.chmod(path, stat.S_IWRITE)
	try:
		os.remove(path)
	except OSError:
		if not attributes & stat.S_IWRITE:
			os.chmod(path, attributes)
		raise
