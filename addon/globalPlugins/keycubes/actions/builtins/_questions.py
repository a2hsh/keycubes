# -*- coding: UTF-8 -*-
# Keycubes - what "Ask a question" and "Ask several questions" have in common: the types of
# answers, their fields, which questions apply, and where the answers go. Not itself an action,
# and without wx: _dialogs.py and questions_dialog.py show the questions.

from __future__ import annotations

import os
from dataclasses import replace
from typing import Callable, Container, Optional

from ..base import Field
from . import _condition
from ._util import unknown_choice
from ...translation import _, pgettext

TEXT = "text"
MULTILINE = "multiline"
LIST = "list"
YES_NO = "yesNo"
PASSWORD = "password"
FILE = "file"
FOLDER = "folder"
#: The kinds whose answer is a path. It is typed, or chosen in a window.
PATHS = (FILE, FOLDER)
#: The kinds whose answer is typed, and can therefore be missing.
TYPED = (TEXT, MULTILINE, PASSWORD, *PATHS)

#: What is stored for Yes and No, in every language, so that a workflow works for everybody.
YES, NO = "yes", "no"

KINDS = [
	# Translators: a type of question: one line of text.
	(TEXT, pgettext("type of question", "Text")),
	# Translators: a type of question: a text that can have several lines.
	(MULTILINE, _("Text with several lines")),
	# Translators: a type of question: choose one of several items.
	(LIST, _("List")),
	# Translators: a type of question: the user answers with Yes or No.
	(YES_NO, _("Yes or no")),
	# Translators: a type of question: the path of a file, which can be typed or chosen in a window.
	(FILE, pgettext("type of question", "File")),
	# Translators: a type of question: the path of a folder, which can be typed or chosen in a window.
	(FOLDER, pgettext("type of question", "Folder")),
	# Translators: a type of question: a text that is hidden while it is typed.
	(PASSWORD, _("Password or key (hidden)")),
]


def question_fields(rare: Container[str] = ()) -> list[Field]:
	"""The fields that every question has, whether it is alone or one of several. Those in ``rare`` are
	under "More options"."""
	fields = [
		# Translators: the text of a question.
		Field("question", _("&Question"), "text", optional=False),
		# Translators: the type of a question, such as text or list.
		Field("kind", _("Answer t&ype"), "choice", choices=KINDS, default=TEXT, optional=False),
		# Translators: the items of a question of the type "List".
		Field("items", _("&Items, one per line"), "multiline", optional=False),
		# Translators: the answer a question starts with.
		Field("default", _("&Default answer"), "text"),
		# Translators: whether the user has to answer a question.
		Field("required", _("An answer is &required"), "bool", default=False),
	]
	return [replace(field, more=field.name in rare) for field in fields]


def unused_fields(kind: str) -> set:
	"""Which of these fields mean nothing for a type of question."""
	unused = set()
	if kind != LIST:
		unused.add("items")
	if kind == YES_NO:
		unused.add("default")
	if kind not in TYPED:
		unused.add("required")
	return unused


class Question:
	"""One question, with its texts filled in. ``params`` has the values of question_fields().

	``items`` are the items of a list if they do not come from ``params``. If two of them can be the same,
	``values`` has the answer for each one.
	"""

	def __init__(
		self,
		params: dict,
		interpolate: Callable[[str], str],
		items: Optional[list[str]] = None,
		values: Optional[list[str]] = None,
	) -> None:
		self.kind = params.get("kind") or TEXT
		if self.kind not in dict(KINDS):
			raise unknown_choice(self.kind)
		#: The question as it is, maybe with several lines, and in one line.
		self.text = interpolate(params.get("question", "")).strip()
		self.label = " ".join(self.text.split())
		self.variable = (params.get("varName") or "").strip()
		self.required = bool(params.get("required")) and self.kind in TYPED
		self.items: list[str] = []
		default = interpolate(params.get("default", ""))
		if self.kind == LIST:
			lines = interpolate(params.get("items", "")).splitlines() if items is None else items
			self.items = [line for line in lines if line.strip()]
			if not self.items:
				raise ValueError(
					# Translators: error when a question of the type "List" has nothing to choose from.
					_("The question {question} has no items to choose from.").format(question=self.label)
				)
			default = default if default in self.items else self.items[0]
		elif self.kind == YES_NO:
			default = self.yes_or_no(bool(params.get("checked")))
		#: The answers that the items of a list stand for.
		self.values = values or self.items
		#: The answer before the user changes anything.
		self.default = default
		self._condition = None
		if params.get("when") == "if":
			self._condition = params.get("expr", ""), params.get("op", "contains"), params.get("value", "")

	@staticmethod
	def yes_or_no(yes: bool) -> str:
		return YES if yes else NO

	def problem(self, answer: str) -> str:
		"""What is wrong with an answer, in words for the user, or "". Does not look whether a file or folder
		exists: NVDA would stand still while a computer in the network does not answer."""
		if self.required and not answer.strip():
			# Translators: error in a dialog with questions, when a required one has no answer.
			return _("This question needs an answer: {question}").format(question=self.label)
		if self.kind in PATHS and answer and not os.path.isabs(answer):
			# Translators: error in a dialog with questions, when the answer has to be a path such as C:\a.txt.
			return _("This question needs a full path, starting with the drive: {question}").format(question=self.label)
		return ""

	def applies(self, interpolate: Callable[[str], str]) -> bool:
		if self._condition is None:
			return True
		expression, operator, value = self._condition
		return _condition.compare(interpolate(expression), operator, interpolate(value))


class Form:
	"""The questions of one dialog.

	The answers are workflow variables from the start. That way a condition can refer to an
	earlier answer like any other action does. The workflow itself waits for the dialog, so
	nothing else uses its variables in the meantime.
	"""

	def __init__(self, ctx, questions: list[Question]) -> None:
		self._ctx = ctx
		self.questions = questions

	def submit(self, answers: list[str]) -> list[bool]:
		"""Store the answers, one per question, and return which questions apply.

		A question that does not apply has an empty answer. So its variable is empty, unless
		another question with the same variable applies.
		"""
		for question in self.questions:
			self._store(question, "")
		applicable = []
		for question, answer in zip(self.questions, answers, strict=True):
			applies = question.applies(self._ctx.interpolate)
			if applies:
				self._store(question, answer)
			applicable.append(applies)
		return applicable

	def _store(self, question: Question, answer: str) -> None:
		if question.kind == PASSWORD:
			self._ctx.mark_secret(answer)
		if question.variable:
			self._ctx.set_var(question.variable, answer)
