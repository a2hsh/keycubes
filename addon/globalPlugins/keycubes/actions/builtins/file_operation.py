# -*- coding: UTF-8 -*-
# Keycubes - built-in action: read, write, append, copy, move, rename, delete or test a file, or
# create a folder, compress files, or extract a zip file.

from __future__ import annotations

import errno
import os

from ..base import Field, FormState, KeycubesAction
from ..registry import register
from ...translation import _
from ._file_list import files_in_text
from ._file_transfer import (
	COPY,
	FAIL,
	MOVE,
	NUMBER,
	RENAME,
	REPLACE,
	extended_path,
	name_is_taken,
	transfer,
)
from ._util import (
	clean_path,
	decode_text,
	detect_bom,
	empty_field,
	open_temp_beside,
	os_error_text,
	remove_temp,
	replace_by_temp,
	unknown_choice,
)
from ._zip_files import COMPRESS, EXTRACT, compress, extract

# Text beyond this size would block the actions that work on it.
_MAX_READ_BYTES = 50 * 1024 * 1024

OPERATIONS = [
	# Translators: file operation: read a file.
	("read", _("Read file")),
	# Translators: file operation: write a file.
	("write", _("Write file")),
	# Translators: file operation: append to a file.
	("append", _("Append to file")),
	# Translators: file operation: copy a file to a folder, or to a file with another name.
	(COPY, _("Copy to")),
	# Translators: file operation: move a file to a folder, or to a file with another name.
	(MOVE, _("Move to")),
	# Translators: file operation: give a file another name in the same folder.
	(RENAME, _("Rename to")),
	# Translators: file operation: put files and folders into a zip file.
	(COMPRESS, _("Compress")),
	# Translators: file operation: put the files in a zip file into a folder.
	(EXTRACT, _("Extract")),
	# Translators: file operation: create a folder, unless it exists.
	("createFolder", _("Create folder")),
	# Translators: file operation: delete a file.
	("delete", _("Delete file")),
	# Translators: file operation: test whether a file exists.
	("exists", _("File exists?")),
]
_TRANSFERS = (COPY, MOVE, RENAME)
# The operations that use each field.
_WITH_CONTENT = ("write", "append", COMPRESS)
_WITH_TARGET = (*_TRANSFERS, EXTRACT)
_WITH_NEW_NAME = (*_WITH_TARGET, COMPRESS)

IF_EXISTS = [
	# Translators: what to do if a file with this name exists: the new file is called "name (2)", for example.
	(NUMBER, _("Add a number to the name")),
	# Translators: what to do if a file with this name exists already.
	(REPLACE, _("Replace the file")),
	# Translators: what to do if a file with this name exists already: the action fails.
	(FAIL, _("Report an error")),
]

# Error codes of Windows.
_ACCESS_DENIED, _IN_USE, _LOCKED = 5, 32, 33
_DISK_FULL = (39, 112)


def _read(path: str) -> str:
	"""Read a text file, leaving its line endings as they are."""
	with open(path, "rb") as f:
		data = f.read(_MAX_READ_BYTES + 1)
	if len(data) > _MAX_READ_BYTES:
		raise RuntimeError(
			# Translators: error when a file is too large to read as text.
			_("The file is larger than the limit of {size} megabytes.").format(
				size=_MAX_READ_BYTES // (1024 * 1024)
			)
		)
	# "mbcs" is the code page of older Windows programs, such as Windows-1256 for Arabic.
	return decode_text(data, "mbcs")


def _write(path: str, content: str) -> None:
	"""Replace a file's content in one step, so a failure cannot leave half of it."""
	data = content.encode("utf-8", "replace")
	path = os.path.realpath(path)  # replacing a link itself would detach it from its target
	try:
		out, temp = open_temp_beside(path)
		try:
			with out:
				out.write(data)
			replace_by_temp(path, temp)
			return
		except BaseException:
			remove_temp(temp)
			raise
	except PermissionError:
		pass
	# The folder allows no new files, or another program has the file open in a way that
	# only prevents replacing it.
	with open(path, "wb") as f:
		f.write(data)


def _append(path: str, content: str) -> None:
	"""Add text to a file on a line of its own, in the encoding and with the line endings
	the file already has."""
	head = tail = b""
	if os.path.exists(path):
		with open(path, "rb") as f:
			head = f.read(4)
			# An even distance from the start, so UTF-16 text is not cut inside a character.
			f.seek(max(0, os.path.getsize(path) - 4096) & ~3)
			tail = f.read()
	encoding = detect_bom(head)[0] or "utf-8"
	end = tail.decode(encoding, "replace")
	if end.strip("\ufeff") and not end.endswith(("\n", "\r")) and not content.startswith(("\n", "\r")):
		unix = "\n" in end and "\r\n" not in end
		content = ("\n" if unix else "\r\n") + content
	with open(path, "ab") as f:
		f.write(content.encode(encoding, "replace"))


def _create_folder(path: str) -> str:
	"""Create a folder, and those above it that are missing. Returns its path."""
	if not os.path.isabs(path):
		# It would end up in the folder of NVDA.
		# Translators: error when a folder is to be created, but its path is not complete.
		raise RuntimeError(_("Give the full path of the folder, starting with the drive."))
	try:
		os.makedirs(extended_path(path), exist_ok=True)
	except FileExistsError:
		raise name_is_taken() from None
	return path


def _path(ctx, params, name: str) -> str:
	"""A field with a path."""
	return clean_path(ctx.interpolate(params.get(name, "")))


def _explain(error: OSError) -> str:
	"""What went wrong with a file, and what the user can do about it."""
	code = getattr(error, "winerror", None)
	if code in (_IN_USE, _LOCKED):
		# Translators: error when a file cannot be used because another program has it open.
		return _("The file is open in another program. Close it there and try again.")
	if code == _ACCESS_DENIED:
		return _(
			# Translators: error when Windows refuses to read, change or create a file.
			"Windows denied access. The file may be read-only or open in another program, "
			"or you may not be allowed to change this folder."
		)
	if code in _DISK_FULL or error.errno == errno.ENOSPC:
		# Translators: error when a file does not fit on a drive.
		return _("There is not enough space on the drive.")
	# Translators: error spoken when the file operation failed. {reason} comes from Windows.
	return _("File operation failed: {reason}.").format(reason=os_error_text(error))


class FileOperationAction(KeycubesAction):
	id = "fileOperation"
	# Translators: the action-picker category for data actions.
	category = _("Data")
	# Translators: display name of the file operation action.
	displayName = _("File operation")
	consumesInput = True
	mainField = "content"
	producesOutput = True
	fields = [
		# Translators: the operation field of the File operation action.
		Field("operation", _("&Operation"), "choice", choices=OPERATIONS, default="read", optional=False),
		# Translators: the path field of the File operation action.
		Field("path", _("&Path"), "path", optional=False, pathMode="save"),
		# Translators: the content field of the File operation action.
		Field("content", _("&Content"), "multiline"),
		# Translators: where the File operation action copies or moves a file, or how it renames it.
		Field("target", _("&To (a folder, a full path, or the new name)"), "path", pathMode="folder"),
		Field(
			"ifExists",
			# Translators: what the File operation action does if there is already a file with the new name.
			_("If the file &exists already"),
			"choice",
			choices=IF_EXISTS,
			default=NUMBER,
		),
	]

	def summarize(self, params):
		operation = params.get("operation")
		what = dict(OPERATIONS).get(operation, "")
		if operation in _TRANSFERS and params.get("target"):
			what = "%s %s" % (what, params["target"])
		return ": ".join(text for text in (self.displayName, what, params.get("path", "")) if text)

	def form_state(self, values):
		disabled = set()
		if values.get("operation") not in _WITH_CONTENT:
			disabled.update({"content", "inputFrom"})
		if values.get("operation") not in _WITH_TARGET:
			disabled.add("target")
		if values.get("operation") not in _WITH_NEW_NAME:
			disabled.add("ifExists")
		if values.get("operation") in ("write", "append", "delete"):
			disabled.add("outputTo")
		return FormState(disabled=disabled)

	def run(self, ctx, params, input):
		path = _path(ctx, params, "path")
		if not path:
			raise empty_field(self, "path")
		op = params.get("operation", "read")
		contents = self._files(ctx, params, input) if op == COMPRESS else []
		try:
			if op in _TRANSFERS:
				target = _path(ctx, params, "target")
				return transfer(ctx, op, path, target, params.get("ifExists", NUMBER))
			if op == COMPRESS:
				return compress(ctx, contents, path, params.get("ifExists", NUMBER))
			if op == EXTRACT:
				return extract(ctx, path, _path(ctx, params, "target"), params.get("ifExists", NUMBER))
			if op == "createFolder":
				return _create_folder(path)
			path = extended_path(path)
			if op == "read":
				return _read(path)
			if op in ("write", "append"):
				content = input if input else ctx.interpolate(params.get("content", ""))
				(_write if op == "write" else _append)(path, content)
				return None
			if op == "delete":
				if os.path.exists(path):
					os.remove(path)
				return None
			if op == "exists":
				return "true" if os.path.exists(path) else ""
		except FileNotFoundError:
			# Translators: error spoken when a file to read or write does not exist.
			raise RuntimeError(_("The file or folder does not exist.")) from None
		except OSError as e:
			raise RuntimeError(_explain(e)) from None
		except ValueError:
			# Translators: error when a path contains characters no path can have.
			raise RuntimeError(_("The path contains invalid characters.")) from None
		raise unknown_choice(op)

	def _files(self, ctx, params, input) -> list:
		"""The files and folders to compress."""
		text = input if input else ctx.interpolate(params.get("content", ""))
		files = files_in_text(text, ctx._run.cancelled, folders=True)
		ctx.check_cancelled()
		if not files:
			raise empty_field(self, "content")
		return files


register(FileOperationAction)
