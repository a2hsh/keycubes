# -*- coding: UTF-8 -*-
# Keycubes - built-in action: manage the foreground window.

from __future__ import annotations

from ..base import KeycubesAction, Field
from ..registry import register
from ...translation import _
from ._util import unknown_choice


class ManageWindowAction(KeycubesAction):
	id = "manageWindow"
	# Translators: the action-picker category for system control actions.
	category = _("System")
	# Translators: display name of the action that manages the foreground window.
	displayName = _("Manage window")
	fields = [
		Field(
			"action",
			# Translators: label of the action-selection field of the Manage window action.
			_("&Do"),
			"choice",
			choices=[
				# Translators: Manage window choice: minimize the current window.
				("minimize", _("Minimize")),
				# Translators: Manage window choice: maximize the current window.
				("maximize", _("Maximize")),
				# Translators: Manage window choice: restore the current window.
				("restore", _("Restore")),
				# Translators: Manage window choice: close the current window.
				("close", _("Close")),
			],
			default="minimize",
			optional=False,
		),
	]
	summaryTemplate = "{action}"

	def takes_focus(self, params):
		return True  # another window can come to the front

	def run(self, ctx, params, input):
		import ctypes
		from ctypes import wintypes

		user32 = ctypes.WinDLL("user32")  # private, so these signatures affect nobody else
		user32.GetForegroundWindow.restype = wintypes.HWND
		user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
		user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
		hwnd = user32.GetForegroundWindow()
		if not hwnd:
			# Translators: error spoken when there is no foreground window to act on.
			raise RuntimeError(_("There is no active window."))
		action = params.get("action", "minimize")
		SW_MAXIMIZE = 3
		SW_MINIMIZE = 6
		SW_RESTORE = 9
		WM_CLOSE = 0x0010
		try:
			if action == "minimize":
				user32.ShowWindow(hwnd, SW_MINIMIZE)
			elif action == "maximize":
				user32.ShowWindow(hwnd, SW_MAXIMIZE)
			elif action == "restore":
				user32.ShowWindow(hwnd, SW_RESTORE)
			elif action == "close":
				user32.PostMessageW(hwnd, WM_CLOSE, 0, 0)
			else:
				raise unknown_choice(action)
		except Exception as e:
			# Translators: error when a window could not be minimized, closed and so on. {error} says why.
			raise RuntimeError(_("The window could not be changed: {error}").format(error=e))
		return None


register(ManageWindowAction)
