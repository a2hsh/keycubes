# -*- coding: UTF-8 -*-
# Keycubes - the window that shows a part of the user guide: the button More info in the manager, and F1 in its editors.

from __future__ import annotations

from typing import Optional

import wx

from . import guide
from .conversation_view import bind_escape, create_view, open_web_link
from .dialogs import EditorDialog, announce
from .translation import _


def _open_link(address: str) -> None:
	if address.startswith(guide.LINK):
		guide.open_in_browser(address.removeprefix(guide.LINK))
	else:
		open_web_link(address)


class _GuideDialog(EditorDialog):
	dismissButtons = wx.CLOSE

	def __init__(self, parent: wx.Window, section: guide.Section) -> None:
		self._section = section
		# Translators: title of the window that explains an action or a part of the manager. {name} is the action, such as
		# "Wait", or the heading of a part of the user guide, such as "Category settings".
		super().__init__(parent, _("About: {name}").format(name=section.title))
		bind_escape(self, self.Close)

	def makeContent(self, sHelper) -> None:
		self.view = create_view(
			sHelper,
			self.body,
			# Translators: the label of the field with the explanation of an action or of a part of the manager.
			_("&Description"),
			# Translators: the name of the page with the explanation of an action or of a part of the manager.
			_("Description"),
			_open_link,
		)
		self.view.add(self._section.content)
		if self._section.anchor:
			# Translators: a button that opens the user guide in the browser, at the place that the window shows.
			button = sHelper.addItem(wx.Button(self.body, label=_("Open the user &guide")))
			button.Bind(wx.EVT_BUTTON, lambda evt: open_guide(self._section.anchor))

	def initialFocus(self) -> wx.Window:
		return self.view.control

	def hasChanges(self) -> bool:
		return False


def open_guide(anchor: str = "") -> None:
	"""Open the user guide in the browser, at its beginning or at a place in it."""
	try:
		guide.open_in_browser(anchor)
	except RuntimeError as e:
		announce(str(e))


def show(parent: wx.Window, section: Optional[guide.Section]) -> None:
	"""Show a part of the guide over ``parent``. Afterwards, the focus is where it was. Without a section, say so."""
	if section is None:
		# Translators: spoken when the user presses F1 on something about which there is nothing to read.
		announce(_("There is no description"))
		return
	focus = wx.Window.FindFocus()
	# Windows selects all of the text in a combo box that gets the focus, and the next letter would replace it.
	selection = focus.GetTextSelection() if isinstance(focus, wx.ComboBox) else None
	_GuideDialog(parent, section).run()
	if focus:  # not destroyed
		focus.SetFocus()
		if selection is not None:
			focus.SetTextSelection(*selection)
