# -*- coding: UTF-8 -*-
# Keycubes - shared helper for actions that read the screen (not an action).
#
# NVDA's objects may only be used on the main thread, and each question to one is a call into
# another program. A window can have thousands of objects. So everything that visits many of them
# is a generator, which ``in_slices`` advances on the main thread for a moment at a time. Between
# two slices NVDA speaks and reacts, and the workflow can be stopped.
#
# Functions marked "Main thread" run inside such a generator or through ``ctx.call_on_main``.
# Never let them return an NVDA object to the thread of the workflow.

from __future__ import annotations

import ctypes
import time
from ctypes import wintypes
from typing import Any, Callable, Iterable, Iterator

from logHandler import log

from ...translation import _

# How long the main thread works at a time, and how long it is left alone in between.
_SLICE_S = 0.03
_PAUSE_S = 0.01
# A slice that took this long was held up by a call into an application that hardly answers.
_STALLED_S = 2.0
# How long NVDA may take to notice that another window has come to the front.
_FOCUS_TIMEOUT_S = 1.0
# The limit for going through a window or a page once.
LONGEST_LOOK_S = 30.0
# Pauses between two looks at the screen. A look that took longer is followed by a longer pause.
_SHORTEST_PAUSE_S = 0.25
_STALLED_PAUSE_S = 5.0

# Private, so these signatures affect nobody else.
_user32 = ctypes.WinDLL("user32")
_user32.IsHungAppWindow.argtypes = [wintypes.HWND]
_user32.IsHungAppWindow.restype = wintypes.BOOL

#: The objects that an action can work on, as choices of a field. See chosen_object.
OBJECTS = [
	# Translators: what an action works on: the control or element the user is on.
	("item", _("Current item")),
	# Translators: what an action works on: the control with the keyboard focus. In browse mode, the user can be
	# somewhere else.
	("focus", _("Focused object")),
	# Translators: what an action works on: NVDA's navigator object.
	("navigator", _("Navigator object")),
]
# Translators: what an action works on: the active window.
WINDOW = ("window", _("Window"))
# Translators: what an action works on: a picture of all screens.
WHOLE_SCREEN = ("screen", _("Whole screen"))

#: Names of roles whose name repeats the texts inside them.
NAMED_BY_CONTENT = frozenset(
	"BUTTON TOGGLEBUTTON MENUBUTTON DROPDOWNBUTTON SPLITBUTTON LINK CHECKBOX SWITCH RADIOBUTTON MENUITEM"
	" CHECKMENUITEM RADIOMENUITEM TAB LISTITEM TREEVIEWITEM DATAITEM TABLEROW HEADING".split()
)
# Where a text has no place. Pasting would do nothing there, and typed letters can be commands.
_WITHOUT_TEXT = frozenset(
	"BUTTON TOGGLEBUTTON MENUBUTTON DROPDOWNBUTTON DROPDOWNBUTTONGRID SPLITBUTTON TREEVIEWBUTTON LINK CHECKBOX SWITCH"
	" RADIOBUTTON COMBOBOX DROPLIST LIST LISTITEM ICON DESKTOPICON TREEVIEW TREEVIEWITEM MENU MENUBAR POPUPMENU MENUITEM"
	" CHECKMENUITEM RADIOMENUITEM TEAROFFMENU TAB TABCONTROL SLIDER SCROLLBAR PROGRESSBAR BUSY_INDICATOR TOOLBAR STATUSBAR"
	" TITLEBAR HEADERITEM TABLECOLUMNHEADER TABLEROWHEADER GRAPHIC HOTKEYFIELD DIALOG TOOLTIP HELPBALLOON".split()
)
# Parts of a window that are not content: "Close" has to find the button in a dialog, not the one
# in the title bar.
_FRAME_ROLES = frozenset(("TITLEBAR", "SCROLLBAR"))


class Interrupted(RuntimeError):
	"""The screen could not be looked at completely, so nothing is known about what is on it."""


class NotResponding(Interrupted):
	def __init__(self) -> None:
		# Translators: error when the program in front hangs.
		super().__init__(_("The app is not responding."))


class WindowChanged(Interrupted):
	def __init__(self) -> None:
		# Translators: error when another window came to the front while an action looked at the screen.
		super().__init__(_("Another window came to the front."))


def _unreadable() -> Interrupted:
	# Translators: error when a window does not give access to its content.
	return Interrupted(_("The content of the window could not be read."))


# ---------------------------------------------------------------------------
# Time slices
# ---------------------------------------------------------------------------
def in_slices(ctx, steps: Iterator, longest: float, window: int = 0) -> Iterator:
	"""Run a generator on the main thread, a moment at a time, and yield here what it yields.

	``steps`` has to yield often: ``None`` after each object it visited, or a value. It must not
	yield an NVDA object. With ``window``, it ends with WindowChanged as soon as another window
	is in front. Raises Interrupted if it takes longer than ``longest`` seconds.
	"""

	def _advance() -> tuple:
		from comtypes import COMError
		from exceptions import CallCancelled

		if window:
			check_window(window)
		values = []
		started = now = time.monotonic()
		finished = False
		while not finished and now - started < _SLICE_S:
			try:
				value = next(steps)
			except StopIteration:
				finished = True
			except CallCancelled:
				raise NotResponding() from None
			except COMError:
				log.debugWarning("Keycubes: the screen could not be read", exc_info=True)
				raise _unreadable() from None
			except Exception as e:
				# The frames in the traceback hold NVDA objects, which must not be released on
				# another thread.
				e.__context__ = None
				raise e.with_traceback(None)
			else:
				if value is not None:
					values.append(value)
			now = time.monotonic()
		return finished, values, now - started

	deadline = time.monotonic() + longest
	try:
		while True:
			finished, values, taken = ctx.call_on_main(_advance)
			yield from values
			ctx.check_cancelled()
			if finished:
				return
			if taken > _STALLED_S:
				raise NotResponding()
			if time.monotonic() >= deadline:
				# Translators: error when a window has too much content to search or read.
				raise Interrupted(_("Reading the screen took too long."))
			ctx.sleep(_PAUSE_S)
	finally:
		# There as well, because this releases the objects.
		ctx.run_on_main(steps.close)


def poll(ctx, look: Callable[[], Any], seconds: float) -> Any:
	"""Call ``look`` until it returns something true or the time is over. Returns its last answer.

	A look that has begun is completed. If the last one was interrupted, its error is raised.
	"""
	deadline = time.monotonic() + max(0.0, seconds)
	while True:
		started = time.monotonic()
		answer = problem = None
		try:
			answer = look()
		except (Interrupted, TimeoutError) as e:
			problem = e
		if answer:
			return answer
		now = time.monotonic()
		if now >= deadline:
			if problem:
				raise problem
			return answer
		pause = max(_SHORTEST_PAUSE_S, now - started)
		if isinstance(problem, NotResponding):
			pause = max(pause, _STALLED_PAUSE_S)
		ctx.sleep(min(pause, deadline - now))


def is_hung(window: int) -> bool:
	"""Whether the program of a window does not react at the moment."""
	return bool(_user32.IsHungAppWindow(window))


def check_window(window: int) -> None:
	"""Raise Interrupted unless ``window`` is in front and reacts. Main thread."""
	import winUser

	if winUser.getForegroundWindow() != window:
		raise WindowChanged()
	if is_hung(window):
		raise NotResponding()


# ---------------------------------------------------------------------------
# Where the user is
# ---------------------------------------------------------------------------
def window_in_front(ctx) -> int:
	"""The handle of the window in front. Waits a moment for NVDA to notice it."""
	deadline = time.monotonic() + _FOCUS_TIMEOUT_S
	while True:
		window, noticed = ctx.call_on_main(_front)
		ctx.check_cancelled()
		if window and is_hung(window):
			raise NotResponding()
		late = time.monotonic() >= deadline
		if window and (noticed or late):
			return window
		if late:
			# Translators: error spoken when there is no foreground window to act on.
			raise Interrupted(_("There is no active window."))
		ctx.sleep(0.05)


def _front() -> tuple[int, bool]:
	"""The window in front, and whether NVDA's focus is in it. Main thread."""
	import eventHandler
	import winUser
	from winAPI.sessionTracking import isLockScreenModeActive

	if isLockScreenModeActive():
		# Translators: error when a workflow tries to read the screen while Windows is locked.
		raise Interrupted(_("The computer is locked."))
	window = winUser.getForegroundWindow()
	return window, _focus_belongs_to(window) and not eventHandler.isPendingEvents("gainFocus")


def _root_window(obj) -> int:
	import winUser

	return winUser.getAncestor(obj.windowHandle, winUser.GA_ROOT)


def _focus_belongs_to(window: int) -> bool:
	"""Whether NVDA's focus is in ``window``, or in an open menu of its program. Main thread."""
	import api
	import winUser

	focus = api.getFocusObject()
	if focus is None or not window:
		return False
	root = _root_window(focus)
	return root == window or (
		winUser.getWindowThreadProcessID(root)[0] == winUser.getWindowThreadProcessID(window)[0]
	)


def _document() -> Any:
	"""The document that has NVDA's focus, or None. Main thread."""
	import api
	import winUser
	from treeInterceptorHandler import DocumentTreeInterceptor

	focus = api.getFocusObject()
	document = getattr(focus, "treeInterceptor", None)
	if not isinstance(document, DocumentTreeInterceptor):
		return None
	return document if _root_window(focus) == winUser.getForegroundWindow() else None


def browse_document() -> Any:
	"""The document in which the user is in browse mode, or None. Main thread."""
	document = _document()
	return document if document is not None and not document.passThrough else None


def page_or_browse_document() -> Any:
	"""The document that stands for the whole window: a web page, also in focus mode, or any other
	document in browse mode. None if the window itself is what the user works with, such as a Word
	document that is being edited. Main thread."""
	document = _document()
	if document is None or (document.passThrough and not is_web_page(document)):
		return None
	require_loaded(document)
	return document


def require_loaded(document) -> None:
	if not document.isReady:
		# Translators: error when an action needs a web page that is still loading.
		raise Interrupted(_("The page is still loading."))


def is_web_page(document) -> bool:
	from virtualBuffers import VirtualBuffer

	return isinstance(document, VirtualBuffer)


def current_object() -> Any:
	"""The object the user is on, or None: in browse mode the one at the browse cursor, elsewhere
	the one with the focus. Never the navigator object, which does not always follow them. Main
	thread."""
	import api
	import textInfos

	document = browse_document()
	if document is not None:
		require_loaded(document)
		try:
			found = document.makeTextInfo(textInfos.POSITION_CARET).NVDAObjectAtStart
			if found:
				return found
		except (LookupError, NotImplementedError, RuntimeError):
			pass  # an empty place in the document
	return api.getFocusObject()


def is_terminal() -> bool:
	"""Whether the user is in a console or another terminal. Main thread."""
	import api

	return role_name(api.getFocusObject()) == "TERMINAL"


def takes_text() -> bool:
	"""Whether the user is where a text can be typed or pasted. Also True if NVDA cannot tell, because many apps
	have controls of their own: a cell, a canvas, or something without a role. Main thread."""
	import api
	import winUser

	focus = api.getFocusObject()
	if not _focus_belongs_to(winUser.getForegroundWindow()):
		return True  # NVDA does not know the control in this window
	document = ask(focus, "treeInterceptor")
	if document is not None and not ask(document, "passThrough", True):
		return False  # browse mode, also with the cursor on a field, where letters are commands too
	if is_terminal():
		return True  # a console is read only for NVDA, but it takes text
	if has_state(focus, "READONLY", "UNAVAILABLE"):
		return False
	return has_state(focus, "EDITABLE") or role_name(focus) not in _WITHOUT_TEXT


def chosen_object(choice: str) -> Any:
	"""The object, or None, that ``choice`` stands for, a value of OBJECTS or WINDOW. Main thread."""
	import api

	return {
		"item": current_object,
		"focus": api.getFocusObject,
		"navigator": api.getNavigatorObject,
		"window": foreground_object,
	}[choice]()


def foreground_object() -> Any:
	"""The object of the window in front at this moment. Main thread."""
	from comtypes import COMError
	from NVDAObjects import NVDAObject

	try:
		return NVDAObject.objectInForeground()
	except COMError:  # the window has just closed
		raise _unreadable() from None


def _open_menu(window: int) -> Any:
	"""The open menu that has the focus, if it has a window of its own. Main thread."""
	import api

	focus = api.getFocusObject()
	if focus is None or not _focus_belongs_to(window) or (root := _root_window(focus)) == window:
		return None
	return next((obj for obj in [*api.getFocusAncestors(), focus] if _root_window(obj) == root), None)


def uia_windows(window: int) -> list[int]:
	"""The handles of the windows to look in if NVDA reads ``window`` through UI Automation: an
	open menu first, then ``window``. Otherwise an empty list. Main thread."""
	import api
	from NVDAObjects.UIA import UIA

	if not isinstance(api.getFocusObject(), UIA) and not isinstance(foreground_object(), UIA):
		return []
	menu = _open_menu(window)
	return [_root_window(menu), window] if menu else [window]


# ---------------------------------------------------------------------------
# Objects
# ---------------------------------------------------------------------------
def ask(obj, attribute: str, default: Any = None) -> Any:
	"""A property of an NVDA object. An object can disappear at any time, which must not end the
	search among the others. Main thread."""
	from exceptions import CallCancelled

	try:
		return getattr(obj, attribute)
	except CallCancelled:
		raise NotResponding() from None  # each further question would block NVDA again
	except Exception:
		return default


def role_name(obj) -> str:
	return getattr(ask(obj, "role"), "name", "")


def is_content(obj) -> bool:
	return role_name(obj) not in _FRAME_ROLES


def has_state(obj, *names: str) -> bool:
	return any(getattr(state, "name", "") in names for state in ask(obj, "states") or ())


def walk(root, enters: Callable[[Any], bool]) -> Iterator:
	"""``root`` and everything in it, in reading order, without the inside of objects that are
	invisible or that ``enters`` refuses. Main thread."""
	pending = [root]
	while pending:
		obj = pending.pop()
		if not obj:
			continue
		yield obj
		if obj is not root:
			pending.append(ask(obj, "next"))
		if not enters(obj):
			continue
		child = ask(obj, "firstChild")
		if child and not has_state(obj, "INVISIBLE"):
			pending.append(child)


def window_objects(window: int, enters: Callable[[Any], bool]) -> Iterator:
	"""The objects of an open menu, then those of the window in front. Main thread."""
	menu = _open_menu(window)
	if menu:
		yield from walk(menu, enters)
	yield from walk(foreground_object(), enters)


# ---------------------------------------------------------------------------
# Text
# ---------------------------------------------------------------------------
class Transcript:
	"""Leaves out texts that only repeat the name of the control they are in, such as the text
	inside a button."""

	def __init__(self) -> None:
		self._last = ""
		self._container = ""

	def new_lines(self, texts: Iterable, is_control: bool) -> list[str]:
		"""Those of the ``texts`` of the next object that say something new."""
		lines = []
		for text in texts:
			text = text.strip() if isinstance(text, str) else ""
			if not text or text in lines:
				continue
			if not is_control and (text == self._last or text in self._container):
				continue
			lines.append(text)
		if is_control:
			self._container = "\n".join(lines)
		elif lines:
			self._container = ""
		if lines:
			self._last = lines[-1]
		return lines
