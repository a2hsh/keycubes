# -*- coding: UTF-8 -*-
# Keycubes - built-in actions: ask several questions in one dialog.
#
# Every question is an action of its own type inside the block of the first one. So the
# manager's tree adds, moves and copies questions like any other action. A question holds
# data only and never runs by itself.

from __future__ import annotations

from ..base import Field, FormState, KeycubesAction
from ..registry import register
from . import _condition
from ._questions import YES_NO, Form, Question, question_fields, unused_fields
from ...translation import _

_SLOT = "questions"
_QUESTION = "question"

_WHEN = [
	# Translators: when a question is asked.
	("always", _("Always")),
	# Translators: when a question is asked. The fields that follow define the condition.
	("if", _("Only if a condition is met")),
]


class AskQuestionsAction(KeycubesAction):
	id = "askQuestions"
	# Translators: the action-picker category for flow-control actions.
	category = _("Flow")
	# Translators: display name of the action that asks several questions in one dialog.
	displayName = _("Ask several questions (one dialog)")
	# Translators: other words by which the search finds the action "Ask several questions". Users never see them.
	searchWords = _("form, input, check box, yes or no, file, folder, password, list")
	fields = [
		# Translators: the title field of the action that asks several questions.
		Field("title", _("Dialog &title (blank = name of the workflow)"), "text"),
	]
	# Translators: the block that holds the questions of one dialog. The tree only shows it if the action has several
	# blocks.
	blocks = [(_SLOT, _("Questions"))]
	blockTypes = {_SLOT: (_QUESTION,)}
	summaryTemplate = "{title}"

	def takes_focus(self, params):
		return True

	def run(self, ctx, params, input):
		import wx

		from ._dialogs import dialog_title, show_modal

		questions = ctx.block_items(_SLOT)
		# The manager does not allow anything else there, but an imported file may hold it.
		if any(type_id != _QUESTION for type_id, _params in questions):
			# Translators: error when "Ask several questions" holds an action that is not a question.
			raise ValueError(_("Ask several questions can only hold questions."))
		if not questions:
			# Translators: error when a dialog of questions has none. "Add question" is a button in the manager.
			raise ValueError(_("There are no questions. Select the action in the manager and press Add question."))
		form = Form(ctx, [Question(question, ctx.interpolate) for _type, question in questions])
		if not any(form.submit([question.default for question in form.questions])):
			return None  # nothing to ask, and no answer could change that
		title = ctx.interpolate(params.get("title", "")).strip() or dialog_title(ctx)

		def create(parent):
			from ...questions_dialog import QuestionsDialog

			return QuestionsDialog(parent, title, form)

		if not show_modal(ctx, create, lambda dialog, answer: answer == wx.ID_OK):
			ctx.cancel()
		return None


class QuestionAction(KeycubesAction):
	id = _QUESTION
	# Translators: the action-picker category for flow-control actions.
	category = _("Flow")
	# Translators: display name of one question in the action that asks several questions.
	displayName = _("Question")
	fields = [
		*question_fields(),
		# Translators: whether the check box of a question is checked at first.
		Field("checked", _("Chec&ked at first"), "bool", default=False),
		# Translators: the variable that holds the answer to a question.
		Field("varName", _("&Store the answer in variable"), "text", optional=False, placeholders=False),
		# Translators: when a question is asked: always, or only if a condition is met.
		Field("when", _("&Ask this question"), "choice", choices=_WHEN, default="always", optional=False),
		# Translators: what the condition of a question checks. {myAnswer} stands for the variable of an earlier question.
		Field("expr", _("&Text to check, such as {myAnswer}"), "text"),
		# Translators: the comparison in the condition of a question.
		Field("op", _("C&ondition"), "choice", choices=_condition.OPERATORS, default="equals", optional=False),
		# Translators: what the condition of a question compares with.
		Field("value", _("&Value"), "text"),
	]

	def summarize(self, params):
		question = params.get("question", "")
		if params.get("when") == "if":
			# Translators: a question in the tree that is only asked if a condition is met.
			return _("{question} (conditional)").format(question=question)
		return question

	def form_state(self, values):
		disabled = unused_fields(values.get("kind"))
		if values.get("kind") != YES_NO:
			disabled.add("checked")
		if values.get("when") != "if":
			disabled |= {"expr", "op", "value"}
		elif values.get("op") in _condition.NO_VALUE_OPS:
			disabled.add("value")
		return FormState(disabled=disabled)

	def produced_vars(self, params):
		name = (params.get("varName") or "").strip()
		return [name] if name else []

	def run(self, ctx, params, input):
		# Translators: error when a question is somewhere in a workflow where nothing asks it.
		raise RuntimeError(_("A question only works in Ask several questions."))


register(AskQuestionsAction)
register(QuestionAction)
