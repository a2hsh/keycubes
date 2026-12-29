# -*- coding: UTF-8 -*-
# Keycubes - finds an open window by its program, its title or its folder, and switches to it. Not itself
# an action.

from __future__ import annotations

import ctypes
import os
import time
from ctypes import wintypes
from typing import Callable, Container, Iterable, NamedTuple

_SW_RESTORE = 9
_GWL_EXSTYLE = -20
_WS_EX_TOOLWINDOW = 0x80
_DWMWA_CLOAKED = 14
_PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
# How long the target window has to come to the front before that counts as a failure.
_FOCUS_TIMEOUT_S = 2.0
# How often to look for a window, or whether it is still open.
_POLL_S = 0.25
# How long something may take until its window is there.
_OPENING_S = 20.0
# After this time, a window from before that is in front is taken for it. Until then, a new one may still come.
_REUSED_S = 2.0
# How long a program can show another window first while it starts, and how soon its real one follows.
_STARTING_S, _NEXT_WINDOW_S = 30.0, 2.0
# The desktop, the taskbar and its hidden icons. They belong to File Explorer, so its name would find them.
_NO_APP_WINDOWS = ("Progman", "WorkerW", "Shell_TrayWnd", "TopLevelWindowForOverflowXamlIsland")


def _libraries():
	"""user32, kernel32 and dwmapi with handle-safe signatures. Private instances, so
	the signatures do not affect NVDA or other add-ons that share ctypes.windll."""
	user32 = ctypes.WinDLL("user32")
	kernel32 = ctypes.WinDLL("kernel32")
	dwmapi = ctypes.WinDLL("dwmapi")
	for name in ("IsWindow", "IsWindowVisible", "IsIconic", "SetForegroundWindow", "GetWindowTextLengthW"):
		getattr(user32, name).argtypes = [wintypes.HWND]
	user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
	user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
	user32.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
	user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
	user32.GetForegroundWindow.restype = wintypes.HWND
	kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
	kernel32.OpenProcess.restype = wintypes.HANDLE
	kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
	kernel32.QueryFullProcessImageNameW.argtypes = [
		wintypes.HANDLE,
		wintypes.DWORD,
		wintypes.LPWSTR,
		ctypes.POINTER(wintypes.DWORD),
	]
	kernel32.GetApplicationUserModelId.argtypes = [
		wintypes.HANDLE,
		ctypes.POINTER(wintypes.UINT),
		wintypes.LPWSTR,
	]
	user32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
	dwmapi.DwmGetWindowAttribute.argtypes = [
		wintypes.HWND,
		wintypes.DWORD,
		ctypes.c_void_p,
		wintypes.DWORD,
	]
	return user32, kernel32, dwmapi


def _window_title(user32, hwnd) -> str:
	buf = ctypes.create_unicode_buffer(user32.GetWindowTextLengthW(hwnd) + 1)
	user32.GetWindowTextW(hwnd, buf, len(buf))
	return buf.value


def _is_app_window(user32, dwmapi, hwnd) -> bool:
	"""Whether the user could switch to this window. Apps also own visible windows that
	are helpers: untitled, tool windows, or cloaked (hidden by Windows itself)."""
	if not user32.IsWindowVisible(hwnd) or not user32.GetWindowTextLengthW(hwnd):
		return False
	if user32.GetWindowLongW(hwnd, _GWL_EXSTYLE) & _WS_EX_TOOLWINDOW:
		return False
	name = ctypes.create_unicode_buffer(256)
	user32.GetClassNameW(hwnd, name, len(name))
	if name.value in _NO_APP_WINDOWS:
		return False
	cloaked = wintypes.DWORD(0)
	dwmapi.DwmGetWindowAttribute(hwnd, _DWMWA_CLOAKED, ctypes.byref(cloaked), ctypes.sizeof(cloaked))
	return not cloaked.value


def _program_of(user32, kernel32, hwnd) -> tuple[str, str]:
	"""``(program, appId)`` of a window, see Window."""
	pid = wintypes.DWORD(0)
	user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
	handle = kernel32.OpenProcess(_PROCESS_QUERY_LIMITED_INFORMATION, False, pid.value)
	if not handle:
		return "", ""
	try:
		buf = ctypes.create_unicode_buffer(32768)
		size = wintypes.DWORD(len(buf))
		known = kernel32.QueryFullProcessImageNameW(handle, 0, buf, ctypes.byref(size))
		program = os.path.basename(buf.value).lower() if known else ""
		length = wintypes.UINT(len(buf))
		is_store_app = kernel32.GetApplicationUserModelId(handle, ctypes.byref(length), buf) == 0
		return program, buf.value if is_store_app else ""
	finally:
		kernel32.CloseHandle(handle)


class Window(NamedTuple):
	"""What tells which window it is."""

	handle: int
	title: str
	#: The name of the program file, in small letters, such as "winword.exe".
	program: str
	#: The id that Windows gives an app from the Store, or "".
	appId: str


def find_windows(matches: Callable[[Window], bool], only_first: bool = False) -> list[int]:
	"""The handles of the windows that ``matches``. The one that was in front last comes first."""
	user32, kernel32, dwmapi = _libraries()
	found = []

	@ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
	def _visit(hwnd, _lparam):
		if _is_app_window(user32, dwmapi, hwnd):
			window = Window(hwnd, _window_title(user32, hwnd), *_program_of(user32, kernel32, hwnd))
			if matches(window):
				found.append(hwnd)
		return not (found and only_first)

	user32.EnumWindows(_visit, 0)
	return found


def find_window(matches: Callable[[Window], bool]) -> int:
	"""The handle of the first window that ``matches``, or 0."""
	return next(iter(find_windows(matches, only_first=True)), 0)


def foreground_window() -> int:
	return _libraries()[0].GetForegroundWindow() or 0


def is_open(hwnd: int) -> bool:
	"""Whether a window is still there. One that its app only hides, such as in the notification area, is not."""
	user32 = _libraries()[0]
	return bool(user32.IsWindow(hwnd) and user32.IsWindowVisible(hwnd))


def wait_until_closed(ctx, find: Callable[[], list[int]], before: Iterable[int]) -> bool:
	"""Wait until the window of something that has just been opened is closed. False if it has none.

	``find`` returns the windows that can be it, the one that was in front last first, and ``before`` has all windows
	from before. The process would tell less: many programs hand over to one that is running already, or to another
	program, and end at once."""
	opened = time.monotonic()
	seen = set(before)
	window = _find_opened(ctx, find, seen)
	if not window:
		return False
	while window:
		while is_open(window):
			ctx.sleep(_POLL_S)
		seen.add(window)
		# The first window can be the one that a program shows while it starts.
		is_new = time.monotonic() - opened < _STARTING_S
		window = _find_opened(ctx, find, seen, _NEXT_WINDOW_S, only_new=True) if is_new else 0
	return True


def _find_opened(
	ctx, find: Callable[[], list[int]], before: Container[int], timeout: float = _OPENING_S, only_new: bool = False
) -> int:
	"""The window of what has been opened, or 0. A new one, or if there is none, one from before: a program can show
	the document in a window that it has already."""
	start = time.monotonic()
	while True:
		windows = find()
		for window in windows:
			if window not in before:
				return window
		passed = time.monotonic() - start
		if windows and not only_new and passed >= _REUSED_S and windows[0] == foreground_window():
			return windows[0]
		if passed >= timeout:
			return windows[0] if windows and not only_new else 0
		ctx.sleep(_POLL_S)


def switch_to(ctx, hwnd: int) -> bool:
	"""Bring a window to the front. False if Windows refused."""
	user32 = _libraries()[0]
	if user32.IsIconic(hwnd):
		user32.ShowWindow(hwnd, _SW_RESTORE)
	user32.SetForegroundWindow(hwnd)
	deadline = time.monotonic() + _FOCUS_TIMEOUT_S
	while user32.GetForegroundWindow() != hwnd:
		if time.monotonic() >= deadline:
			return False
		ctx.sleep(0.05)
	return True
