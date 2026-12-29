# -*- coding: UTF-8 -*-
# Keycubes - built-in action: show a text or HTML in a window. Either as a page, which the user reads in browse mode, in the
# window that NVDA has for this (ui.browseableMessage). NVDA does not say when that one is closed, so there
# is reading_dialog.py for a workflow that waits. Or in a message box, for which the workflow always waits.

from __future__ import annotations

from ..base import Field, FormState, KeycubesAction
from ..registry import register
from ...translation import _
from ._dialogs import WAITING, show_modal
from ._html import without_loaded_content
from ._html_layout import quick_text
from ._util import unknown_choice

_PAGE, _MESSAGE = "page", "message"

# The most that a message box shows. NVDA gives it no scroll bar, so OK would be outside of the screen, and NVDA reads
# all of it at once.
_MAX_MESSAGE_LENGTH = 1000
_MAX_MESSAGE_LINES = 15


def _show(message, title, is_html):
	import ui

	# It is clean already. That was done outside of the main thread.
	ui.browseableMessage(message, title, is_html, closeButton=True, copyButton=True, sanitizeHtmlFunc=str)


def _show_message(ctx, message: str, title: str) -> None:
	"""Returns when the user has closed it. OK and Escape are the same: there is nothing to decide."""
	from gui.message import MessageDialog

	show_modal(ctx, lambda parent: MessageDialog(parent, message, title), lambda dialog, answer: None)


def _show_page(ctx, content: str, title: str, is_html: bool) -> None:
	"""Returns when the user has closed the page."""
	from ...conversation_page import clean_piece

	piece = clean_piece(content, is_html)

	def create(parent):
		from ...reading_dialog import ReadingDialog

		return ReadingDialog(parent, title, piece)

	show_modal(ctx, create, lambda dialog, answer: None)


class ShowDocumentAction(KeycubesAction):
	id = "showDocument"
	# Translators: the action-picker category for text actions.
	category = _("Text")
	# Translators: display name of the action that shows a text in a window for reading.
	displayName = _("Show text in a window")
	consumesInput = True
	supportsWait = True
	waitsByDefault = False
	mainField = "content"
	fields = [
		# Translators: the main field of the action that shows a text in a window.
		Field("content", _("Te&xt"), "multiline", optional=False),
		# Translators: the field for the title of the window that shows a text.
		Field("title", _("&Title"), "text"),
		Field(
			"showAs",
			# Translators: the field of the action "Show text in a window" for the kind of window.
			_("Sh&ow as"),
			"choice",
			choices=[
				# Translators: a kind of window for a text. The user reads it like a web page, and the workflow goes on.
				(_PAGE, _("A page to read")),
				# Translators: a kind of window for a text: a small one with the button OK. The workflow waits for it.
				(_MESSAGE, _("A message box")),
			],
			default=_PAGE,
			optional=False,
		),
		# Translators: a check box: the text is HTML and is shown like a web page.
		Field("isHtml", _("The text is &HTML"), "bool", default=False, more=True),
	]
	summaryTemplate = "{title}"

	def form_state(self, values):
		return FormState(disabled={"isHtml", "waitUntilFinished"} if values.get("showAs") == _MESSAGE else set())

	def takes_focus(self, params):
		return True

	def run(self, ctx, params, input):
		show_as = params.get("showAs", _PAGE)
		if show_as not in (_PAGE, _MESSAGE):
			raise unknown_choice(show_as)
		content = input if input else ctx.interpolate(params.get("content", ""))
		if not content.strip():
			# Translators: error when a window should show a text, but the text is empty.
			raise ValueError(_("There is no text to show."))
		title = ctx.interpolate(params.get("title", "")) or _("Keycubes")
		is_html = bool(params.get("isHtml", False))
		content = without_loaded_content(content) if is_html else quick_text(content)
		if show_as == _PAGE and not ctx.wait_until_finished:
			# The browse-mode document is GUI; build it on the main thread.
			ctx.call_on_main(_show, content, title, is_html)
			return None
		ctx.set_status(WAITING)
		if show_as == _MESSAGE and len(content) <= _MAX_MESSAGE_LENGTH and len(content.strip().splitlines()) <= _MAX_MESSAGE_LINES:
			_show_message(ctx, content.strip(), title)
		else:
			_show_page(ctx, content, title, is_html)
		return None


register(ShowDocumentAction)
