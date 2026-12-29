# -*- coding: UTF-8 -*-
# Keycubes - noticing that the user copied something, for the clipboard trigger.
#
# Windows numbers every clipboard change, so reading that number tells whether anything
# changed without opening the clipboard.
#
# A workflow that pastes a text borrows the clipboard for a moment and then puts back what was there. Nobody
# has copied anything then, so sequence_number() leaves these changes out.

from __future__ import annotations

import ctypes
import threading
import time
from collections import deque
from ctypes import wintypes
from typing import Optional

from .translation import _

_CF_UNICODETEXT = 13
# Password managers add this format to ask programs that watch the clipboard to ignore it.
_PRIVATE_FORMAT = "ExcludeClipboardContentFromMonitorProcessing"

# A private instance, so these signatures do not affect NVDA or other add-ons.
_user32 = ctypes.WinDLL("user32")
_user32.GetClipboardSequenceNumber.argtypes = []
_user32.GetClipboardSequenceNumber.restype = wintypes.DWORD
_user32.IsClipboardFormatAvailable.argtypes = [wintypes.UINT]
_user32.IsClipboardFormatAvailable.restype = wintypes.BOOL
_user32.RegisterClipboardFormatW.argtypes = [wintypes.LPCWSTR]
_user32.RegisterClipboardFormatW.restype = wintypes.UINT


_lock = threading.Lock()
# What sequence_number() says while a workflow has borrowed the clipboard, or None.
_before_loan: Optional[int] = None
# How many changes it has left out so far.
_left_out = 0


def actual_number() -> int:
	return _user32.GetClipboardSequenceNumber()


def sequence_number() -> int:
	"""Another number whenever something was copied."""
	with _lock:
		return actual_number() - _left_out if _before_loan is None else _before_loan


def borrow() -> None:
	"""From here on, changes do not count."""
	global _before_loan
	with _lock:
		_before_loan = actual_number() - _left_out


def give_back(changed: bool = False) -> None:
	"""The end of ``borrow``. ``changed`` says that somebody else has copied something in the meantime."""
	global _before_loan, _left_out
	with _lock:
		if _before_loan is not None:
			_left_out = actual_number() - _before_loan - changed
			_before_loan = None


def has_text() -> bool:
	return bool(_user32.IsClipboardFormatAvailable(_CF_UNICODETEXT))


def is_private() -> bool:
	"""Whether what is on the clipboard is marked as private. That can change at any time, unless this program has
	the clipboard open."""
	format_ = _user32.RegisterClipboardFormatW(_PRIVATE_FORMAT)
	return bool(format_ and _user32.IsClipboardFormatAvailable(format_))


class PrivateClipboard(RuntimeError):
	"""A workflow that starts by itself must not get what is on the clipboard."""


def refuse_private() -> None:
	"""Raise PrivateClipboard if what is on the clipboard is private. Call it while the clipboard is open to read it:
	otherwise a password could be copied between this check and the reading."""
	if is_private():
		raise PrivateClipboard(
			# Translators: error when a workflow that starts automatically, for example every hour, needs what is on the
			# clipboard, but a password manager has marked it as private.
			_("What is on the clipboard is private, so a workflow that starts automatically does not get it.")
		)


def read_text(public_only: bool) -> str:
	"""The text on the clipboard, or "". Main thread. Raises OSError if another program has the clipboard open, and
	PrivateClipboard if ``public_only`` and the text is private."""
	if not has_text():
		return ""
	with _opened():
		return _text(public_only)


def _read_copied() -> tuple[str, int]:
	"""The text on the clipboard, or "" if there is none or it is private, and the sequence_number() that belongs to
	it. Main thread. Raises OSError if another program has the clipboard open."""
	with _opened():
		number = sequence_number()
		try:
			return _text(True), number
		except PrivateClipboard:
			return "", number


def _opened():
	import gui
	import winUser

	return winUser.openClipboard(gui.mainFrame.Handle)


def _text(public_only: bool) -> str:
	"""Only while the clipboard is open."""
	import winUser

	if not has_text():
		return ""  # something else was copied meanwhile
	if public_only:
		refuse_private()
	return winUser.getClipboardData(_CF_UNICODETEXT) or ""


# Changes this soon after a workflow ran are still taken to be its own: a program it started
# may only get round to copying after the workflow has ended.
_OWN_CHANGE_S = 2.0
# This many runs within this time are hardly the user copying. More likely the workflow
# copies something even later than that, and so keeps starting itself.
_MAX_RUNS = 30
_RUNS_WINDOW_S = 180
# How long the clipboard has to be left alone before a suspended trigger works again.
_QUIET_S = 60
# So often ``poll`` tries to read a text that it cannot, for example because another program has the clipboard open.
_READ_ATTEMPTS = 10


class ClipboardWatch:
	"""Reports new text on the clipboard once per change.

	Call ``poll`` regularly. ``busy`` says whether a workflow started by this trigger is
	running. Changes made meanwhile, and shortly after, are taken to be its own work and are
	not reported: otherwise a workflow that copies something would start itself again.
	"""

	def __init__(self) -> None:
		self._seen = sequence_number()
		self._own_until = 0.0
		self._runs: deque = deque(maxlen=_MAX_RUNS)
		#: True while the trigger is held back because it kept starting itself. It is let go
		#: once the clipboard has been left alone for a minute.
		self.suspended = False
		self._last_change = 0.0
		self._failed_reads = 0

	def poll(self, busy: bool) -> Optional[str]:
		"""The text that has been copied since the last call, or None if there is none or it is private. Main thread."""
		now = time.monotonic()
		current = sequence_number()
		changed = current != self._seen
		if busy:
			self._own_until = now + _OWN_CHANGE_S
		if self.suspended and now - self._last_change > _QUIET_S:
			self.suspended = False
			self._runs.clear()
		if changed:
			self._last_change = now
		if not changed or self.suspended or now < self._own_until or not has_text():
			self._seen = current
			return None
		try:
			# The number too: if something else is copied right now, it is either in this text or in the next call.
			text, self._seen = _read_copied()
		except OSError:
			self._failed_reads += 1
			if self._failed_reads >= _READ_ATTEMPTS:
				self._seen, self._failed_reads = current, 0
			return None  # the next call tries again
		self._failed_reads = 0
		return text or None

	def started(self) -> bool:
		"""Tell the watch that it is about to cause a run. Returns False if there have been
		too many; the trigger is then suspended and nothing should run."""
		now = time.monotonic()
		if len(self._runs) == _MAX_RUNS and now - self._runs[0] < _RUNS_WINDOW_S:
			self.suspended = True
			return False
		self._runs.append(now)
		self._own_until = now + _OWN_CHANGE_S
		return True
