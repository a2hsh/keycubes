# -*- coding: UTF-8 -*-
# Keycubes - the apps in the Start menu of Windows, and how to tell whether a window is what the user
# wants to open. Not itself an action.
#
# People know an app by its name in the Start menu. Windows opens "notepad" and "outlook" by the names of
# their program files, but it does not know "Word", "Calculator" or "Teams". The names in the Start menu are
# in a folder of the shell, with an id to open each app.

from __future__ import annotations

import os
import re
from typing import Callable, NamedTuple, Optional

from logHandler import log

from ._windows import Window

_APPS_FOLDER = "shell:AppsFolder"
#: Many people leave out the maker, as in "Teams" for "Microsoft Teams". An app that only contains the name is
#: never taken for it: it can be the one that uninstalls it.
_MAKERS = ("microsoft ", "windows ", "google ")
#: The program that has the windows of some apps from the Store, instead of the app itself.
_FRAME_HOST = "applicationframehost.exe"
_PROGRAM_SUFFIXES = (".exe", ".com")
#: What can be before the name of a document in a title, for changes that are not saved.
_CHANGED_MARKS = "*• "


class App(NamedTuple):
	name: str
	#: What Windows opens, as "shell:AppsFolder\\" and the id.
	address: str
	#: The id. For an app from the Store, its processes have the same.
	id: str
	#: The program file, or "" for an app from the Store.
	program: str


def is_name(target: str) -> bool:
	"""Whether ``target`` can be the name of an app, and is not a path or an address."""
	return re.search(r"[\\/:]", target) is None


def find_app(name: str) -> Optional[App]:
	"""The app with this name in the Start menu, or None. Can take a second. COM has to be ready in this
	thread."""
	import comtypes.client

	wanted = " ".join(name.casefold().split())
	wanted = wanted.removesuffix(".exe")
	try:
		shell = comtypes.client.CreateObject("Shell.Application", dynamic=True)
		items = shell.NameSpace(_APPS_FOLDER).Items()
		found = {}
		for index in range(items.Count):
			item = items.Item(index)
			found.setdefault(item.Name.casefold(), item)
		item = next((found[n] for n in (wanted, *(maker + wanted for maker in _MAKERS)) if n in found), None)
		if item is None:
			return None
		program = item.ExtendedProperty("System.Link.TargetParsingPath") or ""
		return App(item.Name, "%s\\%s" % (_APPS_FOLDER, item.Path), item.Path, program)
	except Exception:
		# Without the name, which a placeholder may have filled in.
		log.debugWarning("Keycubes: could not read the apps of the Start menu", exc_info=True)
		return None


def shows_app(app: App) -> Callable[[Window], bool]:
	"""Whether a window belongs to an app of the Start menu."""
	program = os.path.basename(app.program).lower()
	name = app.name.casefold()

	def check(window: Window) -> bool:
		if program:
			return program.endswith(_PROGRAM_SUFFIXES) and window.program == program
		if window.program == _FRAME_HOST:
			title = window.title.casefold()
			return title == name or title.endswith("- " + name)
		return window.appId.casefold() == app.id.casefold()

	return check


def shows_program(name: str) -> Callable[[Window], bool]:
	"""Whether a window belongs to a program, such as "notepad" or "C:\\Tools\\tool.exe"."""
	program = os.path.basename(name).lower()
	if not program.endswith(_PROGRAM_SUFFIXES):
		program += ".exe"
	return lambda window: window.program == program


def shows_document(path: str) -> Callable[[Window], bool]:
	"""Whether a window shows a file, as far as its title tells: it has the whole name with the extension in
	it, at the start, after a dash or at the end of a path, or it begins with the name without extension. So
	Report.docx is not found in "Annual report.docx - Word"."""
	name = os.path.basename(path).casefold()
	stem = os.path.splitext(name)[0]
	whole = re.compile(r"(?:^|[\\/]|[-|:] )%s(?!\w|\.\w)" % re.escape(name))

	def check(window: Window) -> bool:
		title = window.title.casefold().lstrip(_CHANGED_MARKS)
		return whole.search(title) is not None or title == stem or title.startswith(stem + " - ")

	return check


def folder_windows(path: str) -> list[int]:
	"""The handles of the windows of File Explorer that show a folder. COM has to be ready in this thread."""
	import comtypes.client

	wanted = _same_form(path)
	found = []
	try:
		windows = comtypes.client.CreateObject("Shell.Application", dynamic=True).Windows()
		for index in range(windows.Count):
			try:
				explorer = windows.Item(index)
				if _same_form(explorer.Document.Folder.Self.Path) == wanted:
					found.append(explorer.HWND)
			except Exception:
				continue  # a window that is closing, or not a folder
	except Exception:
		log.debugWarning("Keycubes: could not read the windows of File Explorer", exc_info=True)
	return found


def _same_form(path: str) -> str:
	return os.path.normcase(os.path.normpath(path))
