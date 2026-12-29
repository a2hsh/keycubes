# -*- coding: UTF-8 -*-
# Keycubes - a window with a text to read, for a workflow that waits until the user has closed it.
#
# NVDA's own window for this, ui.browseableMessage, does not say when it is closed.

from __future__ import annotations

import api
import wx
from gui import guiHelper

from .conversation_page import Piece
from .conversation_view import bind_escape, create_view
from .dialogs import EditorDialog, announce
from .outline import field_name
from .translation import _


class ReadingDialog(EditorDialog):
	dismissButtons = wx.CLOSE

	def __init__(self, parent: wx.Window, title: str, piece: Piece) -> None:
		self._piece = piece
		super().__init__(parent, title)
		bind_escape(self, self.Close)

	def makeContent(self, sHelper) -> None:
		# Translators: the label of the field with the text that the action "Show text in a window" shows.
		label = _("&Text")
		self.view = create_view(sHelper, self.body, label, field_name(label))
		self.view.add(self._piece)
		buttons = guiHelper.ButtonHelper(wx.HORIZONTAL)
		# Translators: a button that copies the whole text of a window.
		self.copyButton = buttons.addButton(self.body, label=_("&Copy"))
		self.copyButton.Bind(wx.EVT_BUTTON, self._onCopy)
		sHelper.addItem(buttons)

	def initialFocus(self) -> wx.Window:
		return self.view.control

	def hasChanges(self) -> bool:
		return False  # not an editor of the manager

	def _onCopy(self, evt) -> None:
		if api.copyToClip(self._piece.text):
			# Translators: spoken after copying the text of a window.
			announce(_("Copied"))
		else:
			# Translators: spoken when the text of a window could not be copied.
			announce(_("The text could not be copied."))
