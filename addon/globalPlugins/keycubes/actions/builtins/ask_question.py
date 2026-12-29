# -*- coding: UTF-8 -*-
# Keycubes - built-in action: ask the user one question.
#
# The dialog is on NVDA's main thread, and only the thread of the workflow waits for the answer.
# What a question can be is in _questions.py, together with "Ask several questions".

from __future__ import annotations

from ..base import Field, FormState, KeycubesAction
from ..registry import register
from ...translation import _, pgettext
from ._questions import FILE, FOLDER, LIST, MULTILINE, PASSWORD, YES_NO, Question, question_fields, unused_fields
from ._util import empty_field

# What the tree says after a question. A question for a line of text needs no explanation.
_ANSWERS = {
	# Translators: in the tree, a question whose answer is a text with several lines.
	MULTILINE: pgettext("answer to a question", "several lines"),
	# Translators: in the tree, a question whose answer is chosen from a list.
	LIST: pgettext("answer to a question", "list"),
	# Translators: in the tree, a question whose answer is Yes or No.
	YES_NO: pgettext("answer to a question", "yes or no"),
	# Translators: in the tree, a question whose answer is a file.
	FILE: pgettext("answer to a question", "file"),
	# Translators: in the tree, a question whose answer is a folder.
	FOLDER: pgettext("answer to a question", "folder"),
	# Translators: in the tree, a question whose answer is a password.
	PASSWORD: pgettext("answer to a question", "password"),
}

#: Leaves room for the type of the answer in the tree.
_MAX_QUESTION = 50


class AskQuestionAction(KeycubesAction):
	id = "askQuestion"
	# Translators: the action-picker category for flow-control actions.
	category = _("Flow")
	# Translators: display name of the action that asks the user a question.
	displayName = _("Ask a question")
	# Translators: other words by which the search finds the action "Ask a question". Users never see them.
	searchWords = _("ask yes-no, show dialog, choose from a list, input box, prompt, confirm")
	consumesInput = True
	producesOutput = True
	#: Only a list uses it. A question is never taken from a result by accident: {previous} says it.
	mainField = "items"
	fields = [
		*question_fields(rare=("required",)),
		# Translators: the field of the Ask a question action for a name under which later actions find the answer.
		Field("varName", _("&Store the answer in variable (optional)"), "text", placeholders=False),
	]

	def summarize(self, params):
		from ...outline import shorten

		parts = [shorten(params.get("question", ""), _MAX_QUESTION), _ANSWERS.get(params.get("kind"), "")]
		about = _(", ").join(part for part in parts if part)
		return "%s: %s" % (self.displayName, about) if about else self.displayName

	def form_state(self, values):
		disabled = unused_fields(values.get("kind"))
		if "items" in disabled:
			disabled.add("inputFrom")
		return FormState(disabled=disabled)

	def produced_vars(self, params):
		name = (params.get("varName") or "").strip()
		return [name] if name else []

	def takes_focus(self, params):
		return True

	def run(self, ctx, params, input):
		from ._dialogs import ask

		if not ctx.interpolate(params.get("question", "")).strip():
			raise empty_field(self, "question")
		question = Question(params, ctx.interpolate, input.splitlines() if input else None)
		answer = ask(ctx, question)
		if question.variable:
			ctx.set_var(question.variable, answer)
		return answer


register(AskQuestionAction)
