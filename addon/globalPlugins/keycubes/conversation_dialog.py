# -*- coding: UTF-8 -*-
# Keycubes - the window of "Ask AI" in which the user goes on asking.
#
# The window belongs to the main thread and never waits: each question is a background task. The
# focus moves only when the user moves it. While the user listens to an answer or types the
# next question, nothing but a message is spoken.

from __future__ import annotations

from typing import Optional

import api
import wx
from gui import guiHelper
from logHandler import log

from .actions.builtins._ai import Conversation, ask
from .background import Task
from .conversation_page import Piece, turn_piece
from .conversation_view import bind_escape, create_view
from .dialogs import MULTILINE_STYLE, EditorDialog, announce, is_enter, literal_label
from .focus_settling import has_nvda_focus
from .translation import _

_QUESTION_SIZE = (530, 80)
_MAX_STATUS_WIDTH = 500
# How often, and how many times, to look whether NVDA has reached the window.
_FOCUS_POLL_MS = 50
_FOCUS_POLLS = 40


class Requests:
	"""The question that is waiting for its answer, if there is one."""

	def __init__(self) -> None:
		self._task: Optional[Task] = None

	@property
	def waiting(self) -> bool:
		return self._task is not None

	def start(self, work, finished) -> None:
		def done(result, error):
			self._task = None
			finished(result, error)

		self._task = Task(work, done)

	def cancel(self) -> None:
		"""Can be called from any thread, also when the window is gone."""
		task, self._task = self._task, None
		if task is not None:
			task.cancel()


class ConversationDialog(EditorDialog):
	dismissButtons = wx.CLOSE

	def __init__(
		self, parent: wx.Window, title: str, conversation: Conversation, timeout: float, begin: Piece
	) -> None:
		"""``begin`` is what the conversation begins with: the first question and its answer, or a text to read."""
		self._conversation = conversation
		self._timeout = timeout
		self._begin = begin
		self.requests = Requests()
		# Translators: title of the window for asking an AI model more questions. {name} is the workflow.
		super().__init__(parent, _("Ask AI: {name}").format(name=title))
		bind_escape(self, self._onEscape)
		self.Bind(wx.EVT_CHAR_HOOK, self._onCharHook)
		if conversation.turns:  # NVDA reads a text to read by itself, because the focus is there
			wx.CallAfter(self._speakFirstAnswer, _FOCUS_POLLS)

	def makeContent(self, sHelper):
		self.view = create_view(
			sHelper,
			self.body,
			# Translators: the label of the field with all questions and answers of a conversation with an AI model.
			_("C&onversation"),
			# Translators: the name of the page with all questions and answers of a conversation with an AI model.
			_("Conversation"),
		)
		self.view.add(self._begin)
		self.questionCtrl = sHelper.addLabeledControl(
			# Translators: the label of the field for the next question to an AI model.
			_("Your &next question"),
			wx.TextCtrl,
			style=MULTILINE_STYLE,
			size=self.FromDIP(wx.Size(*_QUESTION_SIZE)),
		)
		self._status = sHelper.addItem(wx.StaticText(self.body))
		self._status.Hide()
		buttons = guiHelper.ButtonHelper(wx.HORIZONTAL)
		# Translators: a button that sends a question to an AI model.
		self.sendButton = buttons.addButton(self.body, label=_("&Send (Control+Enter)"))
		self.sendButton.Bind(wx.EVT_BUTTON, lambda evt: self.send())
		# Translators: a button in a conversation with an AI model.
		self.copyButton = buttons.addButton(self.body, label=_("Copy the &last answer"))
		self.copyButton.Bind(wx.EVT_BUTTON, self._onCopy)
		self.copyButton.Enable(bool(self._conversation.turns))
		sHelper.addItem(buttons)

	def initialFocus(self):
		return self.questionCtrl if self._conversation.turns else self.view.control

	def hasChanges(self) -> bool:
		return False  # not an editor of the manager

	# -- the conversation -------------------------------------------------------
	def _speakFirstAnswer(self, polls: int) -> None:
		"""Speak the first answer after NVDA has read the title and the field in focus. Any earlier,
		the change of the focus would cut it off."""
		if not self or self.IsBeingDeleted():
			return
		try:
			arrived = has_nvda_focus(self.GetHandle())
		except Exception:  # a window that has just closed, for example
			arrived = False
		if arrived or not polls:
			announce(self._conversation.last_answer)
		else:
			wx.CallLater(_FOCUS_POLL_MS, self._speakFirstAnswer, polls - 1)

	# -- asking -----------------------------------------------------------------
	def _onCharHook(self, evt):
		"""Keys from everywhere in the window, also from the page: see conversation_view.py."""
		if is_enter(evt) and evt.ControlDown() and wx.Window.FindFocus() is self.questionCtrl:
			self.send()
		else:
			evt.Skip()

	def _onEscape(self) -> None:
		if self.requests.waiting:
			self._cancelRequest()
		else:
			self.Close()

	def send(self) -> None:
		if self.requests.waiting:
			announce(self._waitingText())
			return
		question = self.questionCtrl.GetValue()
		if not question.strip():
			# Translators: spoken when the user sends a question to an AI model without typing one.
			announce(_("Type a question first"))
			self.questionCtrl.SetFocus()
			return
		conversation, timeout = self._conversation, self._timeout
		# On this thread, because the conversation changes here.
		messages, private = conversation.messages(question), conversation.private(question)

		def work(task) -> tuple[str, Piece]:
			answer = ask(task, conversation.connection, messages, timeout, private)
			return answer, turn_piece(question, answer)

		self.requests.start(work, lambda result, error: self._onAnswer(question, result, error))
		self._report(self._waitingText())

	@staticmethod
	def _waitingText() -> str:
		# Translators: spoken and shown while an AI model works on its answer.
		return _("Waiting for the answer. Press Escape to cancel.")

	def _cancelRequest(self) -> None:
		self.requests.cancel()
		# Translators: spoken and shown after the user cancels a question to an AI model.
		self._report(_("Cancelled. Your question is still in the field."))

	def _onAnswer(self, question: str, result: Optional[tuple], error: Optional[Exception]) -> None:
		if not self or self.IsBeingDeleted():
			return
		if error is not None:
			if not isinstance(error, RuntimeError):
				# Only what went wrong: the error could hold a part of the conversation.
				log.error("Keycubes: a question to an AI model failed: %s" % type(error).__name__)
				# Translators: error when a question to an AI model fails for an unknown reason.
				error = _("The question could not be sent.")
			self._report(str(error))
			return
		answer, piece = result
		self._conversation.add(question, answer)
		self.view.add(piece)
		self.copyButton.Enable()
		if self.questionCtrl.GetValue() == question:  # else the user is typing the next one
			self.questionCtrl.ChangeValue("")
		self._showStatus("")
		# Translators: spoken when an AI model answers with nothing.
		announce(answer.strip() or _("The answer is empty."))

	def _report(self, text: str) -> None:
		"""Speak something, and leave it in the window to read again."""
		self._showStatus(text)
		announce(text)

	def _showStatus(self, text: str) -> None:
		self._status.SetLabel(literal_label(text))
		self._status.Wrap(self.FromDIP(_MAX_STATUS_WIDTH))
		self._status.Show(bool(text))
		size = self.GetSize()
		self.fitToScreen()
		self.SetSize(max(size.width, self.GetSize().width), max(size.height, self.GetSize().height))  # the user's

	def _onCopy(self, evt):
		if api.copyToClip(self._conversation.last_answer):
			# Translators: spoken after copying the last answer of an AI model.
			announce(_("Copied"))
		else:
			# Translators: spoken when the last answer of an AI model could not be copied.
			announce(_("The answer could not be copied."))
