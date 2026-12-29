# -*- coding: UTF-8 -*-
# Keycubes - built-in action: wait for a time, or until something happens on the screen or in Windows.

from __future__ import annotations

import ctypes
import os
from ctypes import wintypes
from typing import Callable

from ... import clipboard_watch
from ..base import Field, FormState, KeycubesAction
from ..registry import register
from ...translation import _, ngettext, pgettext
from ._controls import Search, comparable, find_control, matcher
from ._file_list import DOWNLOAD_SUFFIXES, belongs_to_download
from ._numbers import parse_number, whole_number
from ._reading import page_or_window_text
from ._screen import Interrupted, poll
from ._util import call_in_thread, clean_path, empty_field, field_label, unknown_choice

TIME = "time"

EVENTS = [
	# Translators: something to wait for. "The text" is what the user typed.
	("title", _("The window title contains the text")),
	# Translators: something to wait for. "The text" is what the user typed.
	("notTitle", _("The window title no longer contains the text")),
	# Translators: something to wait for.
	("app", _("An app has the focus")),
	# Translators: something to wait for.
	("notApp", _("An app no longer has the focus")),
	# Translators: something to wait for. "The text" is what the user typed.
	("text", _("The text is on the screen")),
	# Translators: something to wait for. "The text" is what the user typed.
	("notText", _("The text is no longer on the screen")),
	# Translators: something to wait for. A control is a button, a link or something similar.
	("control", _("A control exists")),
	# Translators: something to wait for. A control is a button, a link or something similar.
	("notControl", _("A control no longer exists")),
	# Translators: something to wait for: a file exists, and nothing is written to it any more.
	("file", _("A file exists and is complete")),
	# Translators: something to wait for.
	("notFile", _("A file no longer exists")),
	# Translators: something to wait for.
	("notProgram", _("A program has ended")),
	# Translators: something to wait for.
	("program", _("A program is running")),
	# Translators: something to wait for: something is copied.
	("clipboard", _("The clipboard changes")),
]
_FILE_EVENTS = ("file", "notFile")

# The same in the tree, after "Wait: ", with what the user typed.
_IN_TREE = {
	# Translators: what the Wait action waits for, as in "Wait: until the window title contains Report".
	"title": _("until the window title contains {what}"),
	# Translators: what the Wait action waits for, as in "Wait: until the window title no longer contains Report".
	"notTitle": _("until the window title no longer contains {what}"),
	# Translators: what the Wait action waits for, as in "Wait: until notepad has the focus".
	"app": _("until {what} has the focus"),
	# Translators: what the Wait action waits for, as in "Wait: until notepad no longer has the focus".
	"notApp": _("until {what} no longer has the focus"),
	# Translators: what the Wait action waits for, as in "Wait: until the screen shows Finished".
	"text": _("until the screen shows {what}"),
	# Translators: what the Wait action waits for, as in "Wait: until the screen no longer shows Loading".
	"notText": _("until the screen no longer shows {what}"),
	# Translators: what the Wait action waits for, as in "Wait: until there is a control Save". {what} is its name.
	"control": _("until there is a control {what}"),
	# Translators: what the Wait action waits for, as in "Wait: until there is no control Cancel". {what} is its name.
	"notControl": _("until there is no control {what}"),
	# Translators: what the Wait action waits for, as in "Wait: until a file is complete, C:\\a.zip". {what} is a path.
	"file": _("until a file is complete, {what}"),
	# Translators: what the Wait action waits for, as in "Wait: until a file is gone, C:\\a.txt". {what} is a path.
	"notFile": _("until a file is gone, {what}"),
	# Translators: what the Wait action waits for, as in "Wait: until setup.exe has ended".
	"notProgram": _("until {what} has ended"),
	# Translators: what the Wait action waits for, as in "Wait: until setup.exe is running".
	"program": _("until {what} is running"),
	# Translators: what the Wait action waits for, as in "Wait: until the clipboard changes".
	"clipboard": _("until the clipboard changes"),
}

_MILLISECONDS, _SECONDS, _MINUTES = "milliseconds", "seconds", "minutes"
_LENGTHS = {_MILLISECONDS: 0.001, _SECONDS: 1, _MINUTES: 60}

# A mistake in a workflow from somebody else must not keep it running for days.
_MAX_HOURS = 24

FAIL = "fail"
GO_ON = "goOn"

# How long the size of a file has to stay the same.
_FILE_SETTLED_S = 1.0
# The answer about a file on a network drive that is gone can take very long.
_FILE_TIMEOUT_S = 10.0
_PARTIAL_SUFFIXES = (*DOWNLOAD_SUFFIXES, ".tmp")


class WaitAction(KeycubesAction):
	id = "wait"
	# Translators: the action-picker category for flow-control actions.
	category = _("Flow")
	# Translators: display name of the action that waits for a time, or until something happens.
	displayName = _("Wait")
	# Translators: other words by which the search finds the action "Wait". Users never see them.
	searchWords = _("delay, pause, sleep, timer, wait until")
	producesOutput = True
	fields = [
		Field(
			"until",
			# Translators: what the Wait action waits for.
			_("&Wait until"),
			"choice",
			# Translators: the first thing to wait for, after "Wait until". The next fields say how long the time is.
			choices=[(TIME, _("A time has passed")), *EVENTS],
			default=TIME,
			optional=False,
		),
		# Translators: the field of the Wait action for how long to wait, as a number.
		Field("length", _("&How long"), "count", default=5, optional=False),
		Field(
			"unit",
			# Translators: the unit field of the Wait action.
			_("&Unit"),
			"choice",
			choices=[
				# Translators: a unit of time.
				(_MILLISECONDS, _("Milliseconds")),
				# Translators: time unit: seconds.
				(_SECONDS, _("Seconds")),
				# Translators: time unit: minutes.
				(_MINUTES, _("Minutes")),
			],
			default=_SECONDS,
			optional=False,
		),
		# Translators: a field for what to wait for: depending on the choice above it, a text, the
		# name of a control, or the name of a program.
		Field("what", _("&Text, or name of the app, control or program")),
		# Translators: a field for the file to wait for.
		Field("file", _("&File"), "path", pathMode="save"),
		# Translators: a number field: how long to wait at most.
		Field("longest", _("&Longest wait (seconds)"), "int", default=30),
		Field(
			"otherwise",
			# Translators: what to do when the thing the user waits for does not happen in time.
			_("&If it does not happen"),
			"choice",
			choices=[
				# Translators: what to do when something did not happen in time: report an error.
				(FAIL, pgettext("if it does not happen", "Fail")),
				# Translators: what to do when something did not happen in time: continue.
				(GO_ON, pgettext("if it does not happen", "Go on")),
			],
			default=FAIL,
			more=True,
		),
	]

	def summarize(self, params):
		until = params.get("until", TIME)
		if until == TIME:
			return "%s: %s" % (self.displayName, _length_in_words(params))
		if until not in _IN_TREE:
			return self.displayName
		# Translators: stands for a blank value in a tree label.
		what = str(params.get("file" if until in _FILE_EVENTS else "what") or "").strip() or _("(blank)")
		return "%s: %s" % (self.displayName, _IN_TREE[until].format(what=what))

	def form_state(self, values):
		until = values.get("until")
		if until == TIME:
			return FormState(disabled={"what", "file", "longest", "otherwise", "outputTo"})
		disabled = {"length", "unit"}
		if until in _FILE_EVENTS or until == "clipboard":
			disabled.add("what")
		if until not in _FILE_EVENTS:
			disabled.add("file")
		return FormState(disabled=disabled)

	def run(self, ctx, params, input):
		until = params.get("until", TIME)
		if until == TIME:
			seconds = _seconds(ctx, params)
			ctx.set_status(seconds=seconds)
			ctx.sleep(seconds)
			return None
		check = _check_for(ctx, until, params)
		longest = whole_number(params.get("longest"), 30)
		# Without the text it waits for, which can be private.
		ctx.set_status("%s: %s" % (field_label(self, "until"), dict(EVENTS)[until]), longest)
		try:
			happened = poll(ctx, check, longest)
		except (Interrupted, TimeoutError):
			happened = False
		if happened:
			return "yes"
		if params.get("otherwise", FAIL) == GO_ON:
			return "no"
		# Translators: error when the thing a workflow waits for did not happen in time.
		raise RuntimeError(_("It did not happen in time."))


# ---------------------------------------------------------------------------
# A time
# ---------------------------------------------------------------------------
def _length_in_words(params) -> str:
	amount = str(params.get("length")).strip()
	# For a placeholder, a number that needs the general form in every language: Arabic says two without the digit.
	n = int(amount) if amount.isdecimal() else 100
	unit = params.get("unit")
	if unit == _MINUTES:
		# Translators: how long the Wait action waits, as in "Wait: 5 minutes". {n} is a number, or the name of a
		# variable in braces.
		length = ngettext("{n} minute", "{n} minutes", n)
	elif unit == _SECONDS:
		# Translators: how long the Wait action waits, as in "Wait: 5 seconds". {n} is a number, or the name of a
		# variable in braces.
		length = ngettext("{n} second", "{n} seconds", n)
	else:
		# Translators: how long the Wait action waits, as in "Wait: 500 ms". {n} is a number of milliseconds, or
		# the name of a variable in braces.
		length = _("{n} ms")
	return length.format(n=amount)


def _seconds(ctx, params) -> float:
	unit = params.get("unit")
	if unit not in _LENGTHS:
		raise unknown_choice(unit)
	number = parse_number(ctx.interpolate(str(params.get("length"))))
	seconds = None if number is None else float(number) * _LENGTHS[unit]
	if seconds is None or not 0 <= seconds <= _MAX_HOURS * 3600:
		raise ValueError(
			# Translators: error when the time in the Wait action is not a number, or is too long. {hours} is a number.
			_("The time to wait must be a number, and at most {hours} hours.").format(hours=_MAX_HOURS)
		)
	return seconds


# ---------------------------------------------------------------------------
# Something that happens
# ---------------------------------------------------------------------------
def _check_for(ctx, until: str, params) -> Callable[[], bool]:
	"""A function that tells whether the condition is met at this moment. It raises Interrupted if
	that cannot be told, so that an unreadable window does not count as "no longer there"."""
	if until == "clipboard":
		before = clipboard_watch.sequence_number()
		return lambda: clipboard_watch.sequence_number() != before
	subject = until[3:].lower() if until.startswith("not") else until
	if subject == "file":
		what = clean_path(ctx.interpolate(params.get("file", "")))
		if not what:
			raise empty_field(WaitAction, "file")
	else:
		what = ctx.interpolate(params.get("what", "")).strip()
		if not comparable(what):
			raise empty_field(WaitAction, "what")
	checks = {
		"title": _title_contains,
		"app": _app_has_focus,
		"text": _text_is_on_screen,
		"control": _control_exists,
		"file": _file_exists if until == "notFile" else _file_is_complete,
		"program": _program_runs,
	}
	if subject not in checks:
		raise unknown_choice(until)
	expected = subject == until
	return lambda: checks[subject](ctx, what) == expected


# ---------------------------------------------------------------------------
# The screen
# ---------------------------------------------------------------------------
def _title_contains(ctx, text: str) -> bool:
	return matcher(text)(ctx.live_context()["windowTitle"])


def _app_has_focus(ctx, name: str) -> bool:
	return _program_name(ctx.live_context()["focusedApp"]) == _program_name(name)


def _text_is_on_screen(ctx, text: str) -> bool:
	matches = matcher(text)
	return any(matches(line) for line in page_or_window_text(ctx))


def _control_exists(ctx, name: str) -> bool:
	control = find_control(ctx, Search(matcher(name), unavailable_too=True))
	if control:
		control.release(ctx)
	return bool(control)


# ---------------------------------------------------------------------------
# Files
# ---------------------------------------------------------------------------
def _on_disk(ctx, fn: Callable, path: str):
	return call_in_thread(ctx, lambda abandoned: fn(path), _FILE_TIMEOUT_S)


def _file_exists(ctx, path: str) -> bool:
	return _on_disk(ctx, os.path.exists, path)


def _file_is_complete(ctx, path: str) -> bool:
	size = _on_disk(ctx, readable_size, path)
	if size is None:
		return False
	ctx.sleep(_FILE_SETTLED_S)
	return size == _on_disk(ctx, readable_size, path) and not _on_disk(ctx, has_partial_download, path)


def readable_size(path: str):
	"""The size of a file, or None if it does not exist or a program keeps it locked."""
	try:
		with open(path, "rb") as f:
			return os.fstat(f.fileno()).st_size
	except (OSError, ValueError):
		return None


def has_partial_download(path: str) -> bool:
	"""Whether a browser is still downloading the file. It writes to another file meanwhile."""
	folder, name = os.path.split(os.path.abspath(path))
	try:
		with os.scandir(folder) as entries:
			others = [entry.name.lower() for entry in entries]
	except OSError:
		return False
	return any(other.endswith(_PARTIAL_SUFFIXES) and belongs_to_download(name, other) for other in others)


# ---------------------------------------------------------------------------
# Programs
# ---------------------------------------------------------------------------
class _ProcessEntry(ctypes.Structure):
	# Windows PROCESSENTRY32W.
	_fields_ = [
		("dwSize", wintypes.DWORD),
		("cntUsage", wintypes.DWORD),
		("th32ProcessID", wintypes.DWORD),
		("th32DefaultHeapID", ctypes.c_void_p),
		("th32ModuleID", wintypes.DWORD),
		("cntThreads", wintypes.DWORD),
		("th32ParentProcessID", wintypes.DWORD),
		("pcPriClassBase", wintypes.LONG),
		("dwFlags", wintypes.DWORD),
		("szExeFile", wintypes.WCHAR * 260),
	]


_SNAPSHOT_OF_PROCESSES = 2
_INVALID_HANDLE = ctypes.c_void_p(-1).value
# Private, so these signatures affect nobody else.
_kernel32 = ctypes.WinDLL("kernel32")
_kernel32.CreateToolhelp32Snapshot.argtypes = [wintypes.DWORD, wintypes.DWORD]
_kernel32.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
_kernel32.Process32FirstW.argtypes = [wintypes.HANDLE, ctypes.POINTER(_ProcessEntry)]
_kernel32.Process32NextW.argtypes = [wintypes.HANDLE, ctypes.POINTER(_ProcessEntry)]
_kernel32.CloseHandle.argtypes = [wintypes.HANDLE]


def running_programs() -> set[str]:
	"""The names of the files of all running programs, as ``_program_name`` returns them."""
	snapshot = _kernel32.CreateToolhelp32Snapshot(_SNAPSHOT_OF_PROCESSES, 0)
	if snapshot in (None, _INVALID_HANDLE):
		raise Interrupted
	try:
		entry = _ProcessEntry(dwSize=ctypes.sizeof(_ProcessEntry))
		names = set()
		more = _kernel32.Process32FirstW(snapshot, ctypes.byref(entry))
		while more:
			names.add(_program_name(entry.szExeFile))
			more = _kernel32.Process32NextW(snapshot, ctypes.byref(entry))
		return names
	finally:
		_kernel32.CloseHandle(snapshot)


def _program_name(name: str) -> str:
	"""``C:\\Windows\\Notepad.exe`` -> ``notepad``"""
	return os.path.basename(name.strip().strip('"')).lower().removesuffix(".exe")


def _program_runs(ctx, name: str) -> bool:
	return _program_name(name) in running_programs()


register(WaitAction)
