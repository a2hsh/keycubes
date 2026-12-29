# -*- coding: UTF-8 -*-
# Keycubes - the part of a window that shows something to read: the conversation of "Ask AI", or a part of the guide.
#
# With NVDA 2026.3 and later, this is a page that NVDA reads in browse mode. Earlier versions come without
# wx.html2, so there it is a text field. Both have the same three members: ``control`` for the focus,
# ``has_focus()`` and ``add(piece)``. Everything else is the same for both, and belongs in the dialog.
# The dialog has to call bind_escape().
#
# How the keys work in the page. It is a window of Internet Explorer inside of ours, but its messages come from
# the message loop of wx, which looks at them in this order:
# 1. EVT_CHAR_HOOK and the accelerator table of the dialog. Both are for Escape. NVDA relies on the table for its own
#    pages, because Internet Explorer takes Escape before a script could see it.
# 2. Internet Explorer. It takes Tab and Shift+Tab as long as there is another link in that direction, and
#    Control+C and the like. From the last link, or if there is none, it gives Tab back.
# 3. The keyboard navigation of wx. It moves the focus out of the page, and it handles the access keys.
# So the page needs no script for its keys, but one thing: Internet Explorer has to be active. If only its window
# has the focus, it ignores the keys, and Tab skips all links. See PageView._activate.

from __future__ import annotations

from typing import Callable, Protocol

import wx
from logHandler import log

from .actions.builtins._html import is_web_link
from .actions.builtins._util import open_with_windows
from .conversation_page import Piece, empty_page, script_to_add
from .dialogs import MULTILINE_STYLE, announce

_PAGE_SIZE = (650, 320)
_FIELD_SIZE = (550, 250)
# In relation to the font of the dialog, which is small for reading. It grows with the text size of Windows.
_FONT_FACTOR = 1.3


def open_web_link(address: str) -> None:
	"""Open a link in the browser of the user, unless it could be something else than a web page."""
	if is_web_link(address):
		open_with_windows(address)


class ConversationView(Protocol):
	#: The window that gets the focus.
	control: wx.Window

	def has_focus(self) -> bool:
		"""Whether the user is in the conversation."""

	def add(self, piece: Piece) -> None:
		"""Add something at the end. A user who is reading stays where they are."""


class TextView:
	"""The conversation in a read-only text field."""

	def __init__(self, sHelper, label: str) -> None:
		self.control = sHelper.addLabeledControl(
			label,
			wx.TextCtrl,
			style=MULTILINE_STYLE | wx.TE_READONLY,
			size=_FIELD_SIZE,
		)

	def has_focus(self) -> bool:
		return wx.Window.FindFocus() is self.control

	def add(self, piece: Piece) -> None:
		"""The cursor goes to the start of the answer, so that this is what NVDA reads when the user comes to
		the field. It stays where it is if the user is there."""
		control = self.control
		selection = control.GetSelection()
		if control.GetLastPosition():
			control.AppendText("\n\n")
		if piece.above:
			control.AppendText(piece.above + "\n\n")
		start = control.GetLastPosition()
		control.AppendText(piece.text)
		if self.has_focus():
			control.SetSelection(*selection)
		else:
			control.SetInsertionPoint(start)
			control.ShowPosition(start)


class PageView:
	"""The conversation as a page, in the same browser window that NVDA uses for its messages."""

	def __init__(self, sHelper, parent: wx.Window, name: str, openLink: Callable[[str], None]) -> None:
		import wx.html2 as html2  # raises ImportError before NVDA 2026.3

		self._openLink = openLink
		self.control = control = html2.WebView.New(
			parent, backend=html2.WebViewBackendIE, size=parent.FromDIP(wx.Size(*_PAGE_SIZE))
		)
		control.SetMinSize(control.GetSize())
		control.EnableContextMenu(False)
		control.EnableHistory(False)
		control.Bind(html2.EVT_WEBVIEW_NAVIGATING, self._onNavigating)
		control.Bind(html2.EVT_WEBVIEW_NEWWINDOW, self._onNavigating)
		control.Bind(wx.EVT_SET_FOCUS, self._onFocus)
		font_size = round(parent.GetFont().GetPixelSize().height * _FONT_FACTOR)
		control.SetPage(empty_page(name, font_size), "")
		# The page is there at once. Until this, it only counts as loading.
		if not control.RunScript("document.close(); addPiece.length")[0]:
			control.Destroy()
			raise RuntimeError("no scripts")  # the settings of Internet Explorer can forbid them
		sHelper.addItem(control, flag=wx.EXPAND, proportion=1)
		self._empty = True

	def has_focus(self) -> bool:
		focus = wx.Window.FindFocus()
		return focus is not None and self.control.IsDescendant(focus)

	def add(self, piece: Piece) -> None:
		# For those who see the page. NVDA's reading position does not depend on it.
		self._run(script_to_add(piece, reveal=not self._empty and not self.has_focus()))
		self._empty = False

	def _run(self, script: str) -> None:
		if not self.control.RunScript(script)[0]:
			log.error("Keycubes: the page of the conversation could not be changed")

	def _onFocus(self, evt: wx.FocusEvent) -> None:
		evt.Skip()
		wx.CallAfter(self._activate)

	def _activate(self) -> None:
		"""Make Internet Explorer active, and not only its window. This has to be done once, when the focus
		comes for the first time. Afterwards, it takes the focus by itself, and this is not called."""
		if self.control and self.has_focus():
			self._run("document.body.focus()")

	def _onNavigating(self, evt) -> None:
		"""Nothing opens in this window. Links open outside of it."""
		address = evt.GetURL()
		if address in ("", "about:blank"):
			return  # the empty page itself
		evt.Veto()
		wx.CallAfter(self._open, address)

	def _open(self, address: str) -> None:
		try:
			self._openLink(address)
		except RuntimeError as e:
			announce(str(e))


def create_view(
	sHelper, parent: wx.Window, label: str, name: str, openLink: Callable[[str], None] = open_web_link
) -> ConversationView:
	"""The page if this NVDA can show one, or else the text field. ``name`` is that of the page, and ``label`` the
	same with an access key for the field. ``openLink`` gets the address of a link, and can raise RuntimeError with a
	message for the user."""
	try:
		return PageView(sHelper, parent, name, openLink)
	except ImportError:
		pass
	except Exception:
		log.warning("Keycubes: no page, so the text is shown in a field", exc_info=True)
	return TextView(sHelper, label)


def bind_escape(dialog: wx.Dialog, handler: Callable[[], None]) -> None:
	"""Call ``handler`` for Escape from everywhere in ``dialog``, also from the page. See above for the two ways."""

	def onCharHook(evt: wx.KeyEvent) -> None:
		if evt.GetKeyCode() == wx.WXK_ESCAPE:
			handler()
		else:
			evt.Skip()

	dialog.Bind(wx.EVT_CHAR_HOOK, onCharHook)
	escape = wx.NewIdRef()
	dialog.Bind(wx.EVT_MENU, lambda evt: handler(), id=escape)
	dialog.SetAcceleratorTable(wx.AcceleratorTable([(wx.ACCEL_NORMAL, wx.WXK_ESCAPE, escape)]))
