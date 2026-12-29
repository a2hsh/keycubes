# -*- coding: UTF-8 -*-
# Keycubes - which files and folders the user is on in File Explorer, on the desktop or in xplorer2.
# Not itself an action.
#
# NVDA only knows the names on the screen. The paths come from the file manager: Windows
# offers an automation object for its own folder windows, and xplorer2 shows its folder in
# an address box and its files in a standard list view. The results of a search in xplorer2 come from many
# folders, so there each row says its own. Such a call waits for the other
# program, so all of them run in a helper thread that the workflow can abandon.

from __future__ import annotations

import ctypes
import os
import re
from ctypes import wintypes
from dataclasses import dataclass
from typing import Callable, Iterable, Optional, Union

from logHandler import log

from ...translation import _
from ._file_list import existing
from ._util import call_in_thread

# How long the file manager may take.
TIMEOUT_S = 30.0
# How long a window may take to answer one message, in milliseconds.
_MESSAGE_TIMEOUT_MS = 1000

_WM_GETTEXT = 0x000D
_LVM_GETNEXTITEM = 0x100C
_LVNI_FOCUSED = 0x0001
_LVNI_SELECTED = 0x0002
_SMTO_ABORTIFHUNG = 0x0002
_MAX_PATH_LENGTH = 32768
# The names of the programs, as NVDA has them. That of xplorer2 can have an ending.
_EXPLORER, _XPLORER2 = "explorer", "xplorer2"
# The address box of xplorer2. It has the folder of the active pane.
_XPLORER2_ADDRESS = 1502

# IShellWindows.FindWindowSW: the desktop, as an automation object.
_SWC_DESKTOP = 8
_SWFO_NEEDDISPATCH = 1
_DESKTOP_CLASSES = ("Progman", "WorkerW")

_EnumProc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
# Private, so these signatures affect nobody else.
_user32 = ctypes.WinDLL("user32")
_user32.GetDlgCtrlID.argtypes = [wintypes.HWND]
_user32.EnumChildWindows.argtypes = [wintypes.HWND, _EnumProc, wintypes.LPARAM]
_user32.SendMessageTimeoutW.argtypes = [
	wintypes.HWND,
	wintypes.UINT,
	wintypes.WPARAM,
	wintypes.LPARAM,
	wintypes.UINT,
	wintypes.UINT,
	ctypes.POINTER(ctypes.c_ssize_t),
]


@dataclass(frozen=True)
class Place:
	"""What NVDA knows about where the user is in a file manager."""

	app: str
	title: str  # of the window
	name: str  # of the focused item
	window: int
	windowClass: str
	control: int
	controlClass: str


def current_place() -> Optional[Place]:
	"""Where the user is, or None if that is not in a file manager. Main thread only. It does not ask the
	file manager for anything, so it is quick."""
	import api
	import winUser

	from ..engine import read_focus

	where = read_focus()
	app = where["focusedApp"].casefold()
	if not (app == _EXPLORER or app.startswith(_XPLORER2)):
		return None
	focus = api.getFocusObject()
	window = winUser.getAncestor(focus.windowHandle, winUser.GA_ROOT)
	return Place(
		app=app,
		title=where["windowTitle"],
		name=focus.name or "",
		window=window,
		windowClass=winUser.getClassName(window),
		control=focus.windowHandle,
		controlClass=winUser.getClassName(focus.windowHandle),
	)


# ---------------------------------------------------------------------------
# File Explorer and the desktop
# ---------------------------------------------------------------------------
def _shell():
	import comtypes.client

	return comtypes.client.CreateObject("Shell.Application", dynamic=True)


def _folder_view(place: Place):
	"""The automation object of the folder the user is in, or None."""
	windows = _shell().Windows()
	if place.windowClass in _DESKTOP_CLASSES:
		handle = ctypes.c_long()
		desktop = windows.FindWindowSW(0, None, _SWC_DESKTOP, ctypes.byref(handle), _SWFO_NEEDDISPATCH)
		return desktop.Document if desktop else None
	# The tabs of one window share its handle. The title names the folder of the active tab, and
	# if two tabs show folders of the same name, the focused item decides.
	best, bestMatch = None, (False, False)
	for index in range(windows.Count):
		try:
			explorer = windows.Item(index)
			if explorer.HWND != place.window:
				continue
			view = explorer.Document
			match = (
				bool(explorer.LocationName) and explorer.LocationName in place.title,
				_is_focused(view, place),
			)
		except Exception:
			continue  # a window that is closing, or not a folder
		if best is None or match > bestMatch:
			best, bestMatch = view, match
	return best


def _is_focused(view, place: Place) -> bool:
	"""Whether the item NVDA has the focus on is the focused one of this folder. If the focus
	is outside the list of files, it is not."""
	item = view.FocusedItem
	return bool(item) and item.Name == place.name


def _explorer_paths(place: Place, selected: bool) -> list:
	view = _folder_view(place)
	if view is None:
		return []
	if selected:
		items = view.SelectedItems()
		if items.Count:
			return [items.Item(index).Path for index in range(items.Count)]
	return [view.FocusedItem.Path] if _is_focused(view, place) else []


# ---------------------------------------------------------------------------
# xplorer2
# ---------------------------------------------------------------------------
def _send(window: int, message: int, wParam: int = 0, lParam: int = 0) -> int:
	"""Send a message to a window of another program. Raises OSError if it does not answer."""
	result = ctypes.c_ssize_t()
	if not _user32.SendMessageTimeoutW(
		window, message, wParam, lParam, _SMTO_ABORTIFHUNG, _MESSAGE_TIMEOUT_MS, ctypes.byref(result)
	):
		raise OSError("The window did not answer")
	return result.value


def _child_window(window: int, control_id: int) -> int:
	found = []

	@_EnumProc
	def check(child, _param):
		if _user32.GetDlgCtrlID(child) == control_id:
			found.append(child)
		return not found

	_user32.EnumChildWindows(window, check, 0)
	return found[0] if found else 0


def _child_of_class(window: int, name: str) -> int:
	import winUser

	found = []

	@_EnumProc
	def check(child, _param):
		if winUser.getClassName(child) == name:
			found.append(child)
		return not found

	_user32.EnumChildWindows(window, check, 0)
	return found[0] if found else 0


def _window_text(window: int) -> str:
	text = ctypes.create_unicode_buffer(_MAX_PATH_LENGTH)
	_send(window, _WM_GETTEXT, _MAX_PATH_LENGTH, ctypes.addressof(text))
	return text.value


def _rows(listView: int, state: int) -> list:
	"""The positions of the selected items of a list view, or of the focused one, in the order of the list."""
	indexes = []
	index = -1
	while (index := _send(listView, _LVM_GETNEXTITEM, index & 0xFFFFFFFFFFFFFFFF, state)) >= 0:
		indexes.append(index)
	return indexes


def _accessible(window: int):
	import oleacc
	import winUser

	return oleacc.AccessibleObjectFromWindow(window, winUser.OBJID_CLIENT)


def _selected_names(listView: int) -> list:
	"""The names of the selected items of a list view, in the order of the list."""
	indexes = _rows(listView, _LVNI_SELECTED)
	if not indexes:
		return []
	accessible = _accessible(listView)
	return [accessible.accName(index + 1) or "" for index in indexes]


class PathUnknown(RuntimeError):
	"""The file manager does not show where a file is. The message is for the user."""


def _result_paths(place: Place, selected: bool) -> list:
	"""The paths in the results of a search in xplorer2, from the column with the folder of each. Which one that
	is cannot be told by its name, because that depends on the language of xplorer2."""
	if not place.controlClass.endswith("ListView"):
		return []
	indexes = (_rows(place.control, _LVNI_SELECTED) if selected else []) or _rows(place.control, _LVNI_FOCUSED)
	header = _child_of_class(place.control, "SysHeader32")
	columns = _accessible(header) if header else None
	names = [columns.accName(number + 1) or "" for number in range(columns.accChildCount)] if columns else []
	# The description of a row has all other columns, as in "Size: 1,234, Path: C:\\Reports".
	labels = "|".join(re.escape(name) for name in sorted(names, key=len, reverse=True) if name)
	accessible = _accessible(place.control)
	finders: dict = {}
	paths = []
	for index in indexes:
		values = re.split(r"(?:^|, )(?:%s): " % labels, accessible.accDescription(index + 1) or "") if labels else []
		folder = next((value for value in values if re.match(r"[A-Za-z]:\\|\\\\", value)), "")
		if not folder:
			raise PathUnknown(
				# Translators: error when a file is selected in the results of a search in the program xplorer2, but the
				# list does not have the column with the folder of each file. "Path" is the name of that column.
				_("The search results of xplorer2 do not show where the file is. Add the column Path to the list.")
			)
		if folder not in finders:
			with os.scandir(folder) as entries:
				finders[folder] = _name_finder([entry.name for entry in entries])
		if found := finders[folder](accessible.accName(index + 1) or ""):
			paths.append(os.path.join(folder, found))
	return paths


def _name_finder(files: Iterable[str]) -> Callable[[str], str]:
	"""A function that finds the file a list item stands for, or "". The text of an item may lack
	the extension, or be followed by other columns."""
	files = set(files)
	stems: dict = {}
	for file in files:
		stems.setdefault(os.path.splitext(file)[0], []).append(file)

	def find(text: str) -> str:
		if text in files:
			return text
		if text in stems:
			# Several files that differ only in the extension: any choice could be the wrong one.
			return stems[text][0] if len(stems[text]) == 1 else ""
		followed = [f for f in files if text.startswith(f) and not text[len(f)].isalnum()]
		return max(followed, key=len, default="")

	return find


def _xplorer2_paths(place: Place, selected: bool) -> list:
	address = _child_window(place.window, _XPLORER2_ADDRESS)
	if not address:
		return _result_paths(place, selected)
	folder = _window_text(address)
	if not os.path.isdir(folder):
		return []
	with os.scandir(folder) as entries:
		find = _name_finder([entry.name for entry in entries])
	names = _selected_names(place.control) if selected and place.controlClass.endswith("ListView") else []
	return [os.path.join(folder, found) for name in names or [place.name] if (found := find(name))]


# ---------------------------------------------------------------------------
# For the actions and the workflow input
# ---------------------------------------------------------------------------
def paths_at(
	ctx,
	place: Place,
	selected: bool = True,
	is_wanted: Callable[[str], bool] = lambda path: True,
	folders: bool = False,
) -> list:
	"""The full paths of what is selected at ``place``, or of the focused item if nothing is selected or
	``selected`` is False: files that ``is_wanted`` agrees to, and folders if ``folders`` is set. Can be
	empty. Not for the main thread. Raises RuntimeError with a message for the user if the file
	manager does not answer."""
	read = _xplorer2_paths if place.app.startswith(_XPLORER2) else _explorer_paths

	def work(_abandoned) -> Union[list, PathUnknown, None]:
		import comtypes

		comtypes.CoInitialize()
		try:
			return existing(read(place, selected), is_wanted, folders)
		except PathUnknown as e:
			return e
		except Exception:
			# Handled here, so that nothing keeps the objects of the other program alive after
			# CoUninitialize.
			log.debugWarning("Keycubes: could not read the files of the file manager", exc_info=True)
			return None
		finally:
			comtypes.CoUninitialize()

	try:
		found = call_in_thread(ctx, work, TIMEOUT_S)
	except TimeoutError:
		found = None
	if found is None:
		# Translators: error when File Explorer or xplorer2 does not say which files are selected.
		raise RuntimeError(_("The file manager did not answer. Try again."))
	if isinstance(found, PathUnknown):
		raise found
	return found


def _files(ctx, selected: bool) -> list:
	place = ctx.call_on_main(current_place)
	if place is None:
		raise RuntimeError(
			# Translators: error when an action needs a file from a file manager, but the user is elsewhere.
			_("Go to a file in File Explorer, on the desktop or in xplorer2 first.")
		)
	return paths_at(ctx, place, selected)


def selected_files(ctx) -> list:
	"""The paths of the selected files, or of the focused one if nothing is selected. Folders are
	left out, so the list can be empty. Raises RuntimeError with a message for the user if the
	focus is not in a file manager."""
	return _files(ctx, selected=True)


def focused_file(ctx) -> str:
	"""The path of the file that has the focus, or "". Raises like selected_files()."""
	return next(iter(_files(ctx, selected=False)), "")
