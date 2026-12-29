# -*- coding: UTF-8 -*-
# Keycubes - shared helper: inserts a text by pasting it, and brings back what was on the clipboard (not an action).
# Also brings it back after the user has copied a key to set something up.
#
# The clipboard belongs to the user, so the text is only a guest there. It is marked, so that the clipboard
# history and the cloud clipboard of Windows leave it out, and the clipboard trigger does not see it.
#
# There is no way to learn that a program has taken a text. Windows could ask us for it only when a program wants
# it (delayed rendering), but clipboard tools want it too, and a program would wait for NVDA's main thread while
# NVDA may be waiting for that program. So everything is there from the start, and it stays for a moment.

from __future__ import annotations

import contextlib
import ctypes
import re
import struct
import threading
import time
from typing import Any, Callable, Iterator, NamedTuple, Union

from logHandler import log

from ... import clipboard_watch
from ...translation import _
from . import _clipboard_files as _clipboard
from ._keystrokes import wait_for_release
from ._screen import is_hung
from ._util import call_in_thread

_CF_TEXT, _CF_OEMTEXT, _CF_DIB, _CF_UNICODETEXT, _CF_HDROP, _CF_LOCALE, _CF_DIBV5 = 1, 7, 8, 13, 15, 16, 17
# What these stand for is not a block of memory that could be copied: bitmaps, palettes, metafiles, and what a
# program draws itself. Those from 0x200 on belong to a single program.
_HANDLES = {2, 3, 9, 14, 0x80, 0x82, 0x83, 0x8E, *range(0x200, 0x400)}
# They lead back to the program that copied, and to nothing once the clipboard has had something else.
_LINKS = ("DataObject", "Ole Private Data")
# Files that exist only inside a program, such as an attachment of a mail.
_VIRTUAL_FILES = "FileGroupDescriptorW"
# See "Cloud Clipboard and Clipboard History Clipboard Formats" in the documentation of Windows. The first also
# asks other programs that watch the clipboard to leave it alone.
_KEEP_OUT = "ExcludeClipboardContentFromMonitorProcessing"
_NOT_REMEMBERED = ("CanIncludeInClipboardHistory", "CanUploadToCloudClipboard")
_NO = struct.pack("<L", 0)
# Tells our text from whatever somebody else copies.
_OURS = "KeycubesPastedText"

_MOST_BYTES = 100 * 1024 * 1024
# A program that is asked for what it has copied may hang.
_LONGEST_READ_S = 3.0
_ATTEMPTS = 3
# Long enough for a busy browser. The text is there at once, so the user notices nothing of it.
_TAKEN_S = 1.0
# How much longer a program can take that does not react at the moment.
_LONGEST_HANG_S = 10.0

# Two workflows at once would take the text of the other for that of the user.
_one_at_a_time = threading.Lock()
_CHANGED = object()


class Paste(NamedTuple):
	text: str
	gesture: Any  # the keys by which the program pastes


def paste(ctx, prepare: Callable[[], Union[Paste, str]]) -> str:
	"""Insert a text into the program in front.

	``prepare`` is called on the main thread, right before. It returns what to paste, or the reason why not. Then
	nothing happens, and the reason is returned; otherwise "". Raises RuntimeError if the clipboard is in use."""
	from ..engine import with_clipboard

	with _alone(ctx):
		wait_for_release(ctx)
		clipboard_watch.borrow()
		loan = _Loan(ctx)
		try:
			for attempt in range(1, _ATTEMPTS + 1):
				content = _read(ctx)
				reason = with_clipboard(lambda: loan.begin(content, prepare, attempt == _ATTEMPTS))
				if reason is not _CHANGED:
					break
			if not reason:
				_wait_until_taken(ctx)
			return reason
		finally:
			if loan.is_open:
				try:
					with_clipboard(loan.end)
				except (RuntimeError, TimeoutError):
					log.debugWarning("Keycubes: the clipboard is brought back at the end of the workflow")
			else:
				clipboard_watch.give_back()


def remember(ctx) -> "_Content":
	"""What is on the clipboard, for ``bring_back``. Raises RuntimeError if the clipboard is in use."""
	with _alone(ctx):
		return _read(ctx)


def bring_back(ctx, content: "_Content") -> None:
	"""Put ``content`` on the clipboard again if anything was copied since. Says so if a part of it is lost. Raises
	RuntimeError if the clipboard is in use.

	It does not come back if it is private and the clipboard is empty by now: a password manager deletes a password
	there after a while, and nobody would delete it again."""
	from ..engine import with_clipboard

	def put() -> None:
		if content.is_private and _is_empty():
			return
		_clipboard._put(content.blocks)
		if not content.complete:
			_say_lost()

	with _alone(ctx):
		if clipboard_watch.actual_number() != content.number:
			with_clipboard(put)


@contextlib.contextmanager
def _alone(ctx) -> Iterator[None]:
	"""While no other workflow uses the clipboard in this way."""
	while not _one_at_a_time.acquire(timeout=0.1):
		ctx.check_cancelled()
	try:
		yield
	finally:
		_one_at_a_time.release()


def _wait_until_taken(ctx) -> None:
	import winUser

	window = winUser.getForegroundWindow()
	# Also if the user stops the workflow: the program would paste what comes back.
	time.sleep(_TAKEN_S)
	until = time.monotonic() + _LONGEST_HANG_S
	while is_hung(window) and time.monotonic() < until and not ctx.cancelled:
		time.sleep(0.1)


class _Loan:
	"""The clipboard while it has our text. Main thread only, apart from ``is_open``."""

	def __init__(self, ctx) -> None:
		self._ctx = ctx
		self._content = _Content([], 0, True)
		self._is_registered = False
		self.is_open = False

	def begin(self, content: "_Content", prepare: Callable[[], Union[Paste, str]], in_any_case: bool) -> Any:
		"""Put the text on the clipboard and paste it, at one go, so that the user cannot be somewhere else by then.
		Returns the reason if there is one not to, or _CHANGED if ``content`` is not on the clipboard any more."""
		self._ctx.check_cancelled()
		what = prepare()
		if isinstance(what, str):
			return what
		if clipboard_watch.actual_number() != content.number and not in_any_case:
			return _CHANGED
		if not self._is_registered:
			self._ctx.at_end(self._end_at_last)
			self._is_registered = True
		data = (re.sub(r"\r\n?|\n", "\r\n", what.text) + "\0").encode("utf-16-le", "surrogatepass")
		blocks = [(_CF_UNICODETEXT, data), (_clipboard._registered(_OURS), _NO), (_clipboard._registered(_KEEP_OUT), _NO)]
		try:
			_clipboard._put(blocks + _not_remembered())
		except RuntimeError:
			_clipboard._put(content.blocks)  # it may be empty by now
			raise
		self._content, self.is_open = content, True
		try:
			what.gesture.send()
		except OSError as e:
			raise RuntimeError(str(e)) from None  # an OSError would mean that all of this should be tried again
		return ""

	def end(self) -> None:
		"""Bring back what was there, unless somebody has copied something else. Raises OSError if another program
		uses the clipboard."""
		if not self.is_open:
			return
		is_ours = _clipboard._user32.IsClipboardFormatAvailable(_clipboard._registered(_OURS))
		complete = True
		if is_ours:
			try:
				_clipboard._put(self._content.blocks)
				complete = self._content.complete
			except RuntimeError:  # there is not enough memory
				complete = False
		self.is_open, self._content = False, _Content([], 0, True)
		clipboard_watch.give_back(changed=not is_ours)
		if not complete:
			_say_lost()

	def _end_at_last(self) -> None:
		"""When the workflow or the plugin ends, if it has not been done yet."""
		try:
			self.end()
		except OSError:
			clipboard_watch.give_back(changed=True)
			_say_lost()


def _say_lost() -> None:
	import ui

	# Translators: spoken after a workflow has pasted a text, if the clipboard cannot have again what the user had
	# copied before.
	ui.message(_("What you had copied before could not be put back on the clipboard."))


# ---------------------------------------------------------------------------
# What was there
# ---------------------------------------------------------------------------
class _Content(NamedTuple):
	blocks: list  # (format, data), as _clipboard_files._put takes them
	number: int
	complete: bool  # False if the user would miss something

	@property
	def is_private(self) -> bool:
		"""Whether the program that copied it has marked it as private, as password managers do."""
		return any(format_ == _clipboard._registered(_KEEP_OUT) for format_, _data_ in self.blocks)


def _is_empty() -> bool:
	"""Whether there is nothing on the clipboard, or only an empty text, by which some programs delete what they have
	copied. Main thread. Raises OSError if another program has the clipboard open."""
	import gui
	import winUser

	with winUser.openClipboard(gui.mainFrame.Handle):
		formats = set(_formats())
		if formats - {_CF_TEXT, _CF_OEMTEXT, _CF_UNICODETEXT, _CF_LOCALE}:
			return False
		# None stands for a text that is too large to read.
		text = _data(_CF_UNICODETEXT, _MOST_BYTES) if _CF_UNICODETEXT in formats else b""
		return text is not None and not text.strip(b"\0")


def _read(ctx) -> _Content:
	"""What is on the clipboard. In a thread of its own, because the program that copied it may only make it now.
	Also if it is private and the workflow is automatic: it only comes back, and the workflow does not get it."""
	from ..engine import clipboard_in_use, with_clipboard

	def work(abandoned: threading.Event) -> _Content:
		blocks, complete = with_clipboard(lambda: _read_blocks(abandoned), on_main=False)
		return _Content(blocks, clipboard_watch.actual_number(), complete)

	try:
		return call_in_thread(ctx, work, _LONGEST_READ_S)
	except TimeoutError:
		raise clipboard_in_use() from None


def _not_remembered() -> list:
	return [(_clipboard._registered(name), _NO) for name in _NOT_REMEMBERED]


def _read_blocks(abandoned: threading.Event) -> tuple[list, bool]:
	import winUser

	with winUser.openClipboard(None):  # NVDA's own window may be in use on the main thread
		formats = _formats()
		if not formats:
			return [], True
		left_out = {_clipboard._registered(name) for name in _LINKS} | _HANDLES
		# Windows makes each of these from the others.
		if _CF_UNICODETEXT in formats:
			left_out |= {_CF_TEXT, _CF_OEMTEXT}
		if _CF_DIB in formats and _CF_DIBV5 in formats:
			left_out.add(max(_CF_DIB, _CF_DIBV5, key=formats.index))
		marks = dict(_not_remembered())
		blocks, size, too_large = [], 0, False
		for format_ in formats:
			if abandoned.is_set():
				break
			if format_ in left_out or format_ in marks:
				continue
			data = _data(format_, _MOST_BYTES - size)
			if data is None:
				too_large = True
			elif data:
				blocks.append((format_, data))
				size += len(data)
			elif format_ == _clipboard._registered(_KEEP_OUT):
				blocks.append((format_, _NO))  # it says enough by being there
		is_missing = _clipboard._registered(_VIRTUAL_FILES) in formats and _CF_HDROP not in formats
		has_content = any(format_ not in (_CF_LOCALE, _clipboard._registered(_KEEP_OUT)) for format_, _data_ in blocks)
	# The history has it already, from when the user copied it.
	return blocks + list(marks.items()), has_content and not too_large and not is_missing


def _formats() -> list[int]:
	"""In the order in which the program gave them, and then those that Windows adds."""
	found, format_ = [], 0
	while format_ := _clipboard._user32.EnumClipboardFormats(format_):
		found.append(format_)
	return found


def _data(format_: int, most: int) -> Union[bytes, None]:
	"""b"" if the program does not give it, None if it is larger than ``most``."""
	handle = _clipboard._user32.GetClipboardData(format_)
	size = _clipboard._kernel32.GlobalSize(handle) if handle else 0
	if size > most:
		return None
	address = size and _clipboard._kernel32.GlobalLock(handle)
	if not address:
		return b""
	try:
		return ctypes.string_at(address, size)
	finally:
		_clipboard._kernel32.GlobalUnlock(handle)
