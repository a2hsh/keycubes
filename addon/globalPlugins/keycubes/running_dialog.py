# -*- coding: UTF-8 -*-
# Keycubes - the window Running workflows.
#
# It is not modal, so that the workflows in it can open their own dialogs. The list is a virtual one: it
# asks for the text of a row whenever NVDA or the screen needs it. Changing the text of a normal list
# would make NVDA read the row again each time.

from __future__ import annotations

import ctypes
from ctypes import wintypes
from typing import Callable, Optional

import winUser
import wx
from gui import guiHelper, nvdaControls

from .actions import running
from .actions.builtins._dialogs import nvda_in_front
from .dialogs import EditorDialog, announce, announce_after_focus
from .running import Rows, report, stop_all
from .translation import _

_LIST_SIZE = (500, 200)
_UPDATE_MS = 1000


_LVM_INSERTITEM = 0x1000 + 77


class _ListItem(ctypes.Structure):
	# The beginning of the Windows structure LVITEMW, and more than enough room for the rest, which stays 0.
	_fields_ = [("mask", wintypes.UINT), ("index", ctypes.c_int), ("rest", ctypes.c_byte * 96)]


class _List(nvdaControls.AutoWidthColumnListCtrl):
	"""A virtual list with one column. ``labelOf`` gives the text of a row."""

	def __init__(self, parent: wx.Window, labelOf: Callable[[int], str]) -> None:
		super().__init__(
			parent,
			itemTextCallable=lambda index, _column: labelOf(index),
			style=wx.LC_REPORT | wx.LC_SINGLE_SEL | wx.LC_VIRTUAL | wx.LC_NO_HEADER,
			size=parent.FromDIP(wx.Size(*_LIST_SIZE)),
		)
		self.AppendColumn("")

	def resize(self, count: int) -> None:
		"""Add or remove rows at the end. SetItemCount would tell NVDA each time that the selected row has got
		the focus, and NVDA would read it again."""
		for index in range(self.GetItemCount(), count):
			item = _ListItem(index=index)
			# InsertItem of wx does the same, but refuses virtual lists.
			winUser.sendMessage(self.GetHandle(), _LVM_INSERTITEM, 0, ctypes.addressof(item))
		for index in reversed(range(count, self.GetItemCount())):
			self.DeleteItem(index)

	def choose(self, index: int) -> None:
		self.Select(index)
		self.Focus(index)


class RunningDialog(EditorDialog):
	dismissButtons = wx.CLOSE

	def __init__(self, parent: wx.Window) -> None:
		self._rows = Rows()
		self._drawn: list[str] = []
		# Translators: title of the window that lists the workflows that are running at the moment.
		super().__init__(parent, _("Running workflows"))
		self.Bind(wx.EVT_BUTTON, lambda evt: self.Close(), id=wx.ID_CLOSE)  # Escape presses it
		self.Bind(wx.EVT_CLOSE, lambda evt: self.close())
		self._timer = wx.Timer(self)
		self.Bind(wx.EVT_TIMER, lambda evt: self.update(), self._timer)
		self._timer.Start(_UPDATE_MS)

	def makeContent(self, sHelper):
		self._list = sHelper.addLabeledControl(
			# Translators: the label of the list in the window Running workflows.
			_("&Workflows"),
			_List,
			labelOf=self._rows.label,
		)
		self._list.resize(len(self._rows))
		if len(self._rows):  # else the last workflow has just ended
			self._list.choose(0)
		buttons = guiHelper.ButtonHelper(wx.HORIZONTAL)
		# Translators: a button in the window Running workflows: stops the selected one.
		stop = buttons.addButton(self.body, label=_("&Stop"))
		stop.Bind(wx.EVT_BUTTON, lambda evt: self.stop())
		# Translators: a button in the window Running workflows.
		stopAll = buttons.addButton(self.body, label=_("Stop &all"))
		stopAll.Bind(wx.EVT_BUTTON, lambda evt: self.close(stop_all()))
		sHelper.addItem(buttons)

	def initialFocus(self):
		return self._list

	def hasChanges(self) -> bool:
		return False  # not an editor of the manager

	def update(self) -> None:
		"""Show what has changed, without anything that NVDA would speak."""
		self._rows.update(self._list.GetFirstSelected())
		self._list.resize(len(self._rows))
		labels = [self._rows.label(index) for index in range(len(self._rows))]
		if labels != self._drawn:
			self._drawn = labels
			self._list.Refresh(False)  # only for the eyes

	def stop(self) -> None:
		"""Stop the selected workflow. The focus stays on the button, so NVDA says what is selected now."""
		index = self._list.GetFirstSelected()
		if index < 0:
			return
		message, following = self._rows.stop(index)
		if not len(self._rows):
			self.close(message)
			return
		self._list.resize(len(self._rows))
		self._list.choose(following)
		self._list.Refresh(False)
		announce(
			# Translators: spoken after the user has stopped one of the running workflows. {message} says so, and
			# {workflow} is the one that is selected then, with what it is doing.
			_("{message}. Selected: {workflow}").format(message=message, workflow=self._rows.label(following))
		)

	def close(self, message: str = "") -> None:
		"""Close the window, and say ``message`` when the focus is back where it was."""
		global _window
		_window = None
		self._timer.Stop()
		self.Destroy()
		if message:
			announce_after_focus(message, closing=self)


#: The window, while it is open.
_window: Optional[RunningDialog] = None


def show() -> None:
	"""Open the window, or go to it if it is open. If nothing is running, only say so. Main thread only."""
	global _window
	if _window is None and not running():
		announce_after_focus(report())
		return
	if _window is not None and not _window.IsEnabled():
		return  # the user has to answer a question of a workflow first
	with nvda_in_front() as parent:
		if _window is None:
			_window = RunningDialog(parent)
			_window.Show()
		else:
			_window.Raise()
			_window.SetFocus()


def close() -> None:
	"""Close the window if it is open, because the plugin ends."""
	if _window is not None:
		_window.close()
