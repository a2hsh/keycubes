# -*- coding: UTF-8 -*-
# Keycubes - built-in action: open an app, a file, a folder or a web page, or switch to its window.

from __future__ import annotations

import os
import re
from typing import Callable, Optional

from ..base import Field, FormState, KeycubesAction
from ..registry import register
from ...translation import _
from ._apps import App, find_app, folder_windows, is_name, shows_app, shows_document, shows_program
from ._dialogs import WAITING
from ._util import call_in_thread, empty_field, open_with_windows
from ._windows import find_window, find_windows, switch_to, wait_until_closed

# How long Windows may take to say what is in the Start menu, or whether a path on a network is a folder.
_LOOK_TIMEOUT_S = 30.0
_PROGRAM_SUFFIXES = (".exe", ".com", ".bat", ".cmd", ".lnk")
# Of a web page, or another address such as "ms-settings:display". A path has only one letter before the colon.
_ADDRESS_RE = re.compile(r"[a-z][\w+.-]+:", re.IGNORECASE | re.ASCII)


class OpenAction(KeycubesAction):
	id = "open"
	# Translators: display name of the action that opens an app, a file, a folder or a web page.
	displayName = _("Open")
	# Translators: other words by which the search finds the action "Open". Users never see them.
	searchWords = _("launch, start, run, app, program, file, folder, URL, website, focus, switch, window")
	# Translators: the action-picker category for launch actions.
	category = _("Launch")
	fields = [
		# Translators: the field for what the action Open opens. The user types the name of an app, a path or an
		# address.
		Field("target", _("App, file, folder or web &address"), "path"),
		# Translators: a check box of the action Open.
		Field("switch", _("&Switch to it if it is already open"), "bool", default=False),
		# Translators: a field of the action Open, for finding its window: to switch to it, or to wait until it is closed.
		Field("title", _("Part of its window &title (blank = any window of it)"), "text"),
		# Translators: the field for what is passed to a program that is opened.
		Field("args", _("Ar&guments (apps and files only)"), "text", more=True),
	]

	supportsWait = True
	waitsByDefault = False

	def summarize(self, params):
		from ...outline import shorten

		target, title = (shorten(params.get(name, ""), 40) for name in ("target", "title"))
		if target and params.get("args") and "://" not in target:
			target += " " + shorten(params["args"], 30)
		if not params.get("switch"):
			text = target
		elif not target:
			# Translators: what the action Open does, as in "Open: only switch to Inbox". {title} is a part of the
			# title of a window.
			text = _("only switch to {title}").format(title=title) if title else ""
		elif title:
			# Translators: what the action Open does, as in "Open: outlook, or switch to Inbox". {title} is a part of
			# the title of a window.
			text = _("{target}, or switch to {title}").format(target=target, title=title)
		else:
			# Translators: what the action Open does, as in "Open: notepad, or switch to it".
			text = _("{target}, or switch to it").format(target=target)
		return "%s: %s" % (self.displayName, text) if text else self.displayName

	def form_state(self, values):
		needs_window = values.get("switch") or values.get("waitUntilFinished")
		return FormState(disabled=set() if needs_window else {"title"})

	def takes_focus(self, params):
		return True

	def run(self, ctx, params, input):
		target = ctx.interpolate(params.get("target", "")).strip()
		# File Explorer's "Copy as path" puts quotes around the path.
		if len(target) > 2 and target[0] == target[-1] == '"':
			target = target[1:-1]
		title = ctx.interpolate(params.get("title", "")).strip()
		if not target and not (title and params.get("switch")):
			raise empty_field(self, "target")
		# A placeholder could stand for something private.
		shown = params.get("title") or params.get("target", "")
		app = None
		waits = ctx.wait_until_finished
		if waits and not title and _ADDRESS_RE.match(target):
			raise ValueError(
				# Translators: error of the action Open. Many web pages share one window of a browser.
				_("Keycubes cannot tell when a web page is closed. Type a part of its window title, or do not wait for it.")
			)
		if params.get("switch"):
			window, app = _open_window(ctx, target, title)
			if window:
				if not switch_to(ctx, window):
					# Translators: error when a window was found but could not be brought to the front. {target} is the
					# name of an app or a window title.
					raise RuntimeError(_("Windows could not switch to {target}.").format(target=shown))
				if waits:
					_wait(ctx, lambda: [window], ())
				return None
			if not target:
				# Translators: error when no matching window was found. {target} is a part of a window title.
				raise RuntimeError(_("There is no window for {target}.").format(target=shown))
		before = find_windows(lambda window: True) if waits else []
		app = _open(ctx, target, ctx.interpolate(params.get("args", "")).strip(), app)
		if waits:
			_wait(ctx, _finder(ctx, target, title, app), before)
		return None


def _wait(ctx, find: Callable[[], list[int]], before) -> None:
	"""Wait until the window is closed, see wait_until_closed."""
	ctx.set_status(WAITING)
	if not wait_until_closed(ctx, find, before):
		raise RuntimeError(
			_(
				# Translators: error of the action Open, if it should wait until what it has opened is closed.
				"It was opened, but Keycubes does not recognize its window, and cannot tell when it is closed. Type a part "
				"of its window title."
			)
		)
	ctx.focus_moved()


def _finder(ctx, target: str, title: str, app: Optional[App]) -> Callable[[], list[int]]:
	"""What finds the windows of ``target`` after it has been opened."""
	if title:
		return lambda: find_windows(_has_title(title))
	if app:
		return lambda: find_windows(shows_app(app))
	if is_name(target) or _is_program(target):
		return lambda: find_windows(shows_program(_program_name(target)))
	if _is_folder(ctx, target):
		return lambda: _look(ctx, folder_windows, target)
	return lambda: find_windows(shows_document(target))


def _has_title(part: str) -> Callable:
	wanted = part.casefold()
	return lambda window: wanted in window.title.casefold()


def _is_program(path: str) -> bool:
	return os.path.splitext(path)[1].lower() in _PROGRAM_SUFFIXES


def _program_name(target: str) -> str:
	"""The name of the program for shows_program. A shortcut usually has the name of its program."""
	return os.path.basename(os.path.splitext(target)[0]) if _is_program(target) else target


def _is_folder(ctx, path: str) -> bool:
	return call_in_thread(ctx, lambda _abandoned: os.path.isdir(path), _LOOK_TIMEOUT_S)


def _look(ctx, fn, *args):
	"""Call ``fn`` in a thread that is ready for COM, so that the workflow can be stopped meanwhile."""

	def work(_abandoned):
		import comtypes

		comtypes.CoInitialize()
		try:
			return fn(*args)
		finally:
			comtypes.CoUninitialize()

	return call_in_thread(ctx, work, _LOOK_TIMEOUT_S)


def _open_window(ctx, target: str, title: str) -> tuple[int, Optional[App]]:
	"""The handle of the window to switch to, or 0. Also the app of the Start menu, if it was looked up."""
	if title:
		return find_window(_has_title(title)), None
	if is_name(target):
		window = find_window(shows_program(target))
		app = None if window else _look(ctx, find_app, target)
		return find_window(shows_app(app)) if app else window, app
	if "://" in target:
		raise ValueError(
			# Translators: error of the action Open. Nothing but the title tells what a browser shows.
			_("To switch to a web page that is open, type a part of its window title.")
		)
	if _is_program(target):
		return find_window(shows_program(_program_name(target))), None
	if _is_folder(ctx, target):
		return next(iter(_look(ctx, folder_windows, target)), 0), None
	return find_window(shows_document(target)), None


def _open(ctx, target: str, args: str, app: Optional[App]) -> Optional[App]:
	"""Open something the way the Run dialog does. A name that Windows does not know there can be the one of an
	app in the Start menu. ``app`` is that app, if it is known already. Returns the app that was opened like this."""
	try:
		open_with_windows(target, args)
		return app
	except RuntimeError as e:
		if not (is_name(target) and isinstance(e.__context__, FileNotFoundError)):
			raise
		app = app or _look(ctx, find_app, target)
		if app is None:
			raise RuntimeError(
				_(
					# Translators: error when the action Open does not find what the user typed.
					"There is nothing with this name to open. Type the name of an app as it is in the Start menu, or a "
					"full path."
				)
			) from None
		open_with_windows(app.address, args)
		return app


register(OpenAction)
