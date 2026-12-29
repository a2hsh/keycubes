# -*- coding: UTF-8 -*-
# Keycubes - built-in action: ask a model of an AI service something, with pictures and recordings
# if there are any. The answer goes on to the next action, or into a window where the user can ask
# more. The window can also begin with a text to read, before anything is asked.

from __future__ import annotations

from ..base import Field, FormState, KeycubesAction
from ..registry import register
from ...services import CHAT, connect_for, service_field
from ...translation import _
from ._ai import ANSWER_TIMEOUT_S, Conversation, ask
from ._attachments import attachment_parts
from ._util import clean_path
from ._web import request_timeout, timeout_field

_PASS_ON = "passOn"
_ASK_MORE = "askMore"
_READ_FIRST = "readFirst"
_LAST = "lastAnswer"
_ALL = "conversation"

_WHEN_ANSWERED = [
	# Translators: a choice of the Ask AI action for what happens with the answer.
	(_PASS_ON, _("Pass it to the next action")),
	# Translators: a choice of the Ask AI action for what happens with the answer. It opens a window.
	(_ASK_MORE, _("Show it and let me ask more")),
	# Translators: a choice of the Ask AI action. No question is sent at first. A window opens with the text that
	# would otherwise be the question, and the user can ask questions about this text there.
	(_READ_FIRST, _("Show the text first, then let me ask")),
]
_CONTINUE_WITH = [
	# Translators: a choice of the Ask AI action for what later actions get after a conversation.
	(_LAST, _("The last answer")),
	# Translators: a choice of the Ask AI action for what later actions get after a conversation.
	(_ALL, _("The whole conversation")),
]


class AiRequestAction(KeycubesAction):
	id = "aiRequest"
	# Translators: the action-picker category for AI actions.
	category = _("AI")
	# Translators: display name of the action that asks an AI model something.
	displayName = _("Ask AI")
	consumesInput = True
	producesOutput = True
	mainField = "prompt"
	fields = [
		# Translators: the main field of the Ask AI action: what to ask.
		Field("prompt", _("&Question"), "multiline"),
		Field(
			"attachments",
			# Translators: the field of the Ask AI action for the paths of files that are sent with the question.
			_("&Attachments: pictures, WAV or MP3 (one file per line)"),
			"multiline",
		),
		service_field(CHAT),
		# Translators: the field of the Ask AI action for the name of the AI model.
		Field("model", _("&Model (blank = the one chosen for the service)"), "text", suggestions=True),
		# Translators: the field of the Ask AI action for what happens with the answer.
		Field("whenAnswered", _("&When the answer arrives"), "choice", choices=_WHEN_ANSWERED, default=_PASS_ON),
		# Translators: the field of the Ask AI action for what later actions get after a conversation.
		Field("continueWith", _("The&n continue with"), "choice", choices=_CONTINUE_WITH, default=_LAST),
		# Translators: the field of the Ask AI action for standing instructions, such as "Answer in one sentence".
		Field("system", _("Instru&ctions for the AI"), "multiline", more=True),
		timeout_field(ANSWER_TIMEOUT_S),
	]
	summaryTemplate = "{prompt}"
	aboutField = "system"

	def form_state(self, values):
		return FormState(disabled=set() if self.takes_focus(values) else {"continueWith"})

	def suggestions(self, name, values):
		from ...config import get_store

		return self._suggestions_from(get_store(), name, values, None)

	def _suggestions_from(self, store, name, values, ready):
		"""Like ``suggestions``, for an editor whose services may not be saved yet. The models of a
		service arrive later: the first answer can be [], and then ``ready()`` is called on the
		main thread when it is worth asking again."""
		if name != "model":
			return []
		from ...service_models import model_suggestions

		return model_suggestions(store, values.get("service") or "", CHAT.id, ready)

	def takes_focus(self, params):
		return params.get("whenAnswered") in (_ASK_MORE, _READ_FIRST)

	def run(self, ctx, params, input):
		connection = connect_for(
			ctx.get_store(), params.get("service") or "", CHAT.id, ctx.interpolate(params.get("model", "")).strip()
		)
		ctx.mark_secret(connection.key)
		question = input if input else ctx.interpolate(params.get("prompt", ""))
		system = ctx.interpolate(params.get("system", ""))
		paths = _paths(ctx, params.get("attachments", ""))
		if question.splitlines() == paths:
			# The previous result is the attachment, not the question.
			question = ""
		when = params.get("whenAnswered")
		if when == _READ_FIRST and not question.strip():
			# Translators: error spoken when the Ask AI action has no text to show.
			raise ValueError(_("There is no text to ask about."))
		if not question.strip() and not paths:
			# Translators: error spoken when the Ask AI action has neither a question nor a file to send.
			raise ValueError(_("There is no question to ask."))
		attachments = attachment_parts(paths)
		private = [*paths, *ctx.inserted_values]
		timeout = request_timeout(ctx, params, ANSWER_TIMEOUT_S)
		if when == _READ_FIRST:
			from ...conversation_page import text_to_read

			text, piece = text_to_read(question)
			conversation = Conversation(connection, system, attachments, private, text)
			_ask_more(ctx, conversation, timeout, piece)
			return _result(conversation, params)
		conversation = Conversation(connection, system, attachments, private)
		answer = ask(ctx, connection, conversation.messages(question), timeout, conversation.private(question))
		conversation.add(question, answer)
		if when != _ASK_MORE:
			return answer
		from ...conversation_page import turn_piece

		_ask_more(ctx, conversation, timeout, turn_piece(question, answer))
		return _result(conversation, params)


def _result(conversation: Conversation, params: dict) -> str:
	return conversation.transcript() if params.get("continueWith") == _ALL else conversation.last_answer


def _paths(ctx, template: str) -> list[str]:
	"""The paths in the field for attachments. A placeholder can stand for several."""
	paths = []
	for line in filter(str.strip, (template or "").splitlines()):
		found = [clean_path(path) for path in ctx.interpolate(line).splitlines()]
		found = [path for path in found if path]
		if not found:
			# The model would describe a picture that it never got.
			# Translators: error spoken when a line with a file for the Ask AI action refers to something empty.
			raise ValueError(_("An attachment is empty. The variable it refers to has no value."))
		paths += found
	return paths


def _ask_more(ctx, conversation: Conversation, timeout: float, begin) -> None:
	"""Show the conversation, which begins with the Piece ``begin``, and wait until the user closes the window."""
	from ._dialogs import dialog_title, show_modal

	box = []

	def create(parent):
		from ...conversation_dialog import ConversationDialog

		dialog = ConversationDialog(parent, dialog_title(ctx), conversation, timeout, begin)
		box.append(dialog.requests)
		return dialog

	try:
		show_modal(ctx, create, lambda dialog, _result: None)
	finally:
		# Also when the workflow was stopped, and the window is only about to close.
		for requests in box:
			requests.cancel()


register(AiRequestAction)
