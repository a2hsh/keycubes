# -*- coding: UTF-8 -*-
# Keycubes - helpers shared by the actions that run programs, use the web or work
# with files. Not itself an action; starts nothing and imports nothing from NVDA.

from __future__ import annotations

import codecs
import json
import os
import re
import threading
from typing import Any, Callable, Iterable, Optional

from ... import temp_files
from ...translation import _
from ._file_transfer import temporary_path

# UTF-32 comes first: its little-endian mark starts with the UTF-16 one.
_BOMS = (
	(codecs.BOM_UTF32_LE, "utf-32-le"),
	(codecs.BOM_UTF32_BE, "utf-32-be"),
	(codecs.BOM_UTF8, "utf-8"),
	(codecs.BOM_UTF16_LE, "utf-16-le"),
	(codecs.BOM_UTF16_BE, "utf-16-be"),
)

# The longest message taken from another program or server: it is spoken in full.
_MAX_DETAIL = 300
# Values shorter than this are only hidden where they stand alone, so that hiding "a"
# does not blank out half of the message.
_MIN_REDACT = 4
# So many characters in a row that are also in a private text are a quotation from it. Servers
# often repeat only a part of what they were sent.
_MIN_QUOTE = 12
# Only the start of a message is spoken, so no more of it is searched for quotations.
_MAX_SEARCHED = 4 * _MAX_DETAIL
# Base64 text, such as an image that was sent. Servers often repeat only the start of it, so it
# cannot be found by comparing.
_ENCODED_RE = re.compile(r"data:[\w.+/-]{1,80};base64,[\w+/=-]*|[A-Za-z0-9+/=]{100,}")


# A string that does not end reaches to the end of the text. Otherwise, the search would begin again at each of the
# quotation marks in it.
_JSON_STRING_RE = re.compile(r'("(?:[^"\\]|\\.?)*+(?:"|\Z))', re.DOTALL)


# ---------------------------------------------------------------------------
# Text
# ---------------------------------------------------------------------------
def detect_bom(data: bytes) -> tuple[str, int]:
	"""The encoding named by a byte order mark and the mark's length, or ("", 0)."""
	for mark, encoding in _BOMS:
		if data.startswith(mark):
			return encoding, len(mark)
	return "", 0


def decode_text(data: bytes, fallback: str) -> str:
	"""Decode text of unknown origin: by its byte order mark, else as UTF-8 if it is
	valid UTF-8, else as ``fallback`` ("mbcs" for files, "oem" for console output)."""
	encoding, skip = detect_bom(data)
	if encoding:
		return data[skip:].decode(encoding, "replace")
	try:
		return data.decode("utf-8")
	except UnicodeDecodeError:
		return data.decode(fallback, "replace")


def json_escape(value: str) -> str:
	"""Escape text so that it can stand inside a JSON string literal."""
	return json.dumps(value, ensure_ascii=False)[1:-1]


def interpolate_json(ctx, template: str) -> str:
	"""Substitute placeholders in a text that may be JSON.

	A value inside a JSON string is escaped, so quotes and line breaks in a selection cannot
	change the document. Anywhere else, a placeholder stands for a whole value, or for several in
	a list. Raises ValueError if it is something else: a web page could add fields that way. In a
	text that is not JSON, values are inserted unchanged.
	"""
	parts = _JSON_STRING_RE.split(template)  # the strings are at the odd positions

	def insert(other: Callable[[str], str]) -> str:
		return "".join(ctx.interpolate(part, json_escape if i % 2 else other) for i, part in enumerate(parts))

	if not isinstance(_parse_json(insert(lambda _value: "0")), (dict, list)):
		text = insert(lambda value: value)
		return text if _parse_json(text) is not None else ctx.interpolate(template)

	def whole_value(value: str) -> str:
		value = getattr(value, "json", value)  # of a list from another JSON text
		if _parse_json("[%s]" % value) is None:
			raise bad_value
		return value

	bad_value = ValueError(
		_(
			# Translators: error when a placeholder in a JSON text would break it. The text in quotation marks is
			# an example.
			"A value inserted in the JSON text is not JSON itself. If it is a text, put quotation marks around the "
			'placeholder: "{name}".'
		)
	)
	text = insert(whole_value)
	if _parse_json(text) is None:
		raise bad_value  # it is empty, for example
	return text


def _parse_json(text: str) -> Any:
	"""What a JSON text means, or None if it is not valid."""
	try:
		return json.loads(text)
	except (ValueError, RecursionError):
		return None


def redact(text: str, private: Iterable[str]) -> str:
	"""Shorten a message that came from another program or server, and remove ``private``
	values (secrets, the action's input) that it repeats. Error messages are spoken and
	written to NVDA's log, which users share when they report a problem. Long Base64 text is
	removed in any case."""
	text = (text or "")[:20000]
	private = list(private)
	pieces = set()
	for value in private:
		value = (value or "").strip()
		pieces.add(value)
		pieces.update(line.strip() for line in value.splitlines())
	# Longest first, so a value is hidden whole before any shorter value inside it.
	for piece in sorted(filter(None, pieces), key=len, reverse=True):
		if piece not in text:
			continue
		if len(piece) >= _MIN_REDACT:
			text = text.replace(piece, "***")
		else:
			text = re.sub(r"(?<!\w)%s(?!\w)" % re.escape(piece), "***", text)
	text = _ENCODED_RE.sub("***", text)
	text = _without_quotes(text[:_MAX_SEARCHED], private)
	# Collapse and shorten last: a value cut in half would no longer be recognized.
	text = " ".join(text.split())
	return text if len(text) <= _MAX_DETAIL else text[: _MAX_DETAIL - 3] + "..."


def _without_quotes(text: str, private: Iterable[str]) -> str:
	"""``text`` without the parts of at least _MIN_QUOTE characters that are also in ``private``."""
	hidden = bytearray(len(text))
	for value in {value for value in private if value and len(value) >= _MIN_QUOTE}:
		for start in range(len(text) - _MIN_QUOTE + 1):
			if text[start : start + _MIN_QUOTE] in value:
				hidden[start : start + _MIN_QUOTE] = b"\1" * _MIN_QUOTE
	return re.sub(r"\0+", "***", "".join("\0" if hide else c for c, hide in zip(text, hidden, strict=True)))


def os_error_text(error: OSError) -> str:
	"""The system's description of an error, without the file name str() would add."""
	return (error.strerror or type(error).__name__).rstrip(". \r\n")


def has_control_characters(address: str) -> bool:
	"""Whether an address contains something that is not shown, but can change where it leads."""
	return re.search(r"[\x00-\x1f\x7f-\x9f\u2028\u2029]", address) is not None


def open_with_windows(path: str, args: str = "") -> None:
	"""Open a file, folder, program or web address as the Run dialog would: Windows finds programs on
	the PATH, passes the arguments on exactly as written, and gives console programs a window. The
	error for the user does not repeat the path, in which a placeholder may have put something private."""
	try:
		if has_control_characters(path):
			raise ValueError
		if args and "://" not in path:
			os.startfile(path, "open", args)
		else:
			os.startfile(path)
	except OSError as e:
		raise RuntimeError(
			# Translators: error when a file, folder or address could not be opened.
			# {reason} comes from Windows.
			_("It could not be opened: {reason}.").format(reason=os_error_text(e))
		) from None
	except ValueError:
		# Translators: error when a path contains characters no path can have.
		raise RuntimeError(_("The path or its arguments contain invalid characters.")) from None


# ---------------------------------------------------------------------------
# Errors that many actions share
# ---------------------------------------------------------------------------
def field_label(action_type, name: str) -> str:
	"""The label of the field ``name``, for use in a sentence."""
	from ...outline import field_name

	return field_name(next(field.label for field in action_type.fields if field.name == name))


def empty_field(action_type, name: str) -> ValueError:
	"""The error for a required field without content. ``action_type`` is the action or its class,
	``name`` the name of the field."""
	# Translators: error when an action cannot run because a field has no content, or only a variable without a
	# value. {field} is the label of the field, such as Path.
	return ValueError(_('The field "{field}" is empty.').format(field=field_label(action_type, name)))


def unknown_choice(value) -> ValueError:
	"""The error for a stored choice that this version does not know."""
	# Translators: error when an action was saved with a choice that does not exist in this version of the
	# add-on. {value} is its internal name.
	return ValueError(_("This action has an unknown option: {value}").format(value=value))


# ---------------------------------------------------------------------------
# Files
# ---------------------------------------------------------------------------
def clean_path(text: str) -> str:
	"""A path as the user has typed or pasted it, without the quotation marks that "Copy as path" in File
	Explorer puts around it."""
	return text.strip().strip('"')


def open_temp_beside(path: str):
	"""Create a temporary file in the folder of ``path``. Returns ``(binary file, its path)``. Hand the path to
	``replace_by_temp`` or ``remove_temp`` in any case."""
	if not os.path.isdir(os.path.dirname(os.path.abspath(path))):
		# Translators: error when a file is to be saved in a folder that does not exist.
		raise RuntimeError(_("The destination folder does not exist."))
	if os.path.isdir(path):
		# Translators: error when the path to save to is an existing folder.
		raise RuntimeError(_("The path is a folder. Add a file name to it."))
	temp = temporary_path(os.path.abspath(path))
	try:
		return open(temp, "xb"), temp
	except BaseException:
		temp_files.note_finished(temp)
		raise


def replace_by_temp(path: str, temp: str) -> None:
	"""Give a complete temporary file its final name, in one step. Raises OSError."""
	os.replace(temp, path)
	temp_files.note_finished(temp)


def remove_temp(temp: str) -> None:
	"""Delete a temporary file, if there is one."""
	try:
		os.remove(temp)
	except OSError:
		pass
	temp_files.note_finished(temp)


# ---------------------------------------------------------------------------
# Blocking calls
# ---------------------------------------------------------------------------
def call_in_thread(
	ctx,
	fn: Callable[[threading.Event], Any],
	timeout: float,
	discard: Optional[Callable[[Any], None]] = None,
) -> Any:
	"""Run a blocking call so that the workflow can stop waiting for it.

	Name lookup, connecting and reading from a socket cannot be interrupted, so they run
	in a helper thread. ``fn`` receives an event that is set when nobody waits any more;
	it should check it between steps. If it returns a result after that, ``discard`` gets
	the result to clean up. Raises TimeoutError after ``timeout`` seconds.
	"""
	done = threading.Event()
	abandoned = threading.Event()
	lock = threading.Lock()
	box: dict = {}

	def _target() -> None:
		try:
			box["result"] = fn(abandoned)
		except BaseException as e:
			box["error"] = e
		with lock:
			if not abandoned.is_set():
				done.set()
				return
		if discard and "result" in box:
			discard(box["result"])

	threading.Thread(target=_target, name="Keycubes-blocking", daemon=True).start()
	finished = False
	try:
		finished = ctx.wait_for(done, timeout)
	finally:
		if not finished:
			with lock:
				abandoned.set()
			# It may have finished between the end of the wait and the lock.
			if done.is_set() and discard and "result" in box:
				discard(box["result"])
	if not finished:
		raise TimeoutError
	if "error" in box:
		raise box["error"]
	return box["result"]
