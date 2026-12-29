# -*- coding: UTF-8 -*-
# Keycubes - the dialog for choosing a command of NVDA or of an add-on.

from __future__ import annotations

from typing import Optional

import wx

from . import nvda_commands
from .dialogs import EditorDialog, SearchTree, is_enter
from .translation import _

_TREE_SIZE = (550, 300)


class NvdaCommandDialog(EditorDialog):
	"""Pick one command. ``command`` is the result."""

	def __init__(self, parent: wx.Window, current: str, origin: tuple):
		"""``current`` is the stored value of the field, and ``origin`` comes from
		nvda_commands.origin()."""
		self._commands = nvda_commands.available(origin)
		self.command: Optional[nvda_commands.Command] = nvda_commands.parse(current)
		# Translators: title of the dialog for choosing an NVDA command.
		super().__init__(parent, _("Choose an NVDA command"))
		self.Bind(wx.EVT_CHAR_HOOK, self._onCharHook)
		self._chooser.tree.Bind(wx.EVT_TREE_ITEM_ACTIVATED, self._onActivated)  # a double click

	def makeContent(self, sHelper):
		groups = {
			category: [(command.name, command) for command in commands]
			for category, commands in self._commands.items()
		}
		self._chooser = SearchTree(
			sHelper,
			# Translators: the label of the field that filters the list of NVDA commands.
			_("&Search commands"),
			# Translators: the label of the tree of NVDA commands, grouped by category.
			_("&Commands"),
			groups,
			# Translators: spoken when no NVDA command matches the search.
			_("No matching commands"),
			self.command,
			_TREE_SIZE,
		)

	def initialFocus(self):
		return self._chooser.search

	def hasChanges(self) -> bool:
		return False  # what is typed here is only a search

	def _onCharHook(self, evt):
		"""Enter in the search field goes to the first match, and on a command chooses it."""
		focus = wx.Window.FindFocus() if is_enter(evt) else None
		if focus is None or not self._chooser.onEnter(focus):
			if focus is self._chooser.tree:
				self._accept()
			else:
				evt.Skip()

	def _onActivated(self, evt):
		if self._chooser.tree.GetItemData(evt.GetItem()) is not None:
			self._accept()
		else:
			evt.Skip()

	def _accept(self) -> None:
		self.ProcessEvent(wx.CommandEvent(wx.wxEVT_BUTTON, wx.ID_OK))

	def onOk(self) -> bool:
		tree = self._chooser.tree
		item = tree.GetSelection()
		command = tree.GetItemData(item) if item.IsOk() else None
		if command is None:
			# Translators: error when the user presses OK without having chosen an NVDA command.
			return self.reject(_("Choose a command from the tree."), tree)
		self.command = command
		return True
