# -*- coding: UTF-8 -*-
# Keycubes - the dialog that asks the user one or several questions.
#
# Questions with a condition come and go while the user answers the ones before them. Each
# question is in a panel of its own, so that its label disappears together with its control
# and Tab passes over both.

from __future__ import annotations

from typing import Callable, NamedTuple, Optional

import wx
from gui import guiHelper
from logHandler import log

from .actions.base import PATH_FOLDER, PATH_OPEN
from .actions.builtins._questions import FILE, LIST, MULTILINE, PASSWORD, PATHS, YES_NO, Form, Question
from .dialogs import MULTILINE_STYLE, EditorDialog, add_browse_button, announce_after_focus, literal_label
from .translation import join_list, ngettext

_WIDTH = 450


class _Row(NamedTuple):
	question: Question
	panel: wx.Panel
	control: wx.Window
	read: Callable[[], str]


class QuestionsDialog(EditorDialog):
	def __init__(self, parent: wx.Window, title: str, form: Form, text: Optional[str] = None) -> None:
		"""``text`` is for a question that is alone: what to show above its field. Blank if the question is the
		title, because NVDA would say it twice otherwise."""
		self._form = form
		self._text = text
		self._rows: list[_Row] = []
		self._applicable: list[bool] = []
		super().__init__(parent, title)

	def makeContent(self, sHelper):
		self._problem = sHelper.addItem(wx.StaticText(self.body))
		self._problem.Hide()
		for question in self._form.questions:
			self._rows.append(self._makeRow(sHelper, question))
		self._applicable = self._form.submit(self.answers())
		self._showApplicable()

	def _makeRow(self, sHelper, question: Question) -> _Row:
		panel = wx.Panel(self.body)
		helper = guiHelper.BoxSizerHelper(panel, orientation=wx.VERTICAL)
		if question.kind == YES_NO:
			control = helper.addItem(wx.CheckBox(panel, label=literal_label(question.label)))
			control.SetValue(question.default == question.yes_or_no(True))
			control.Bind(wx.EVT_CHECKBOX, self._onAnswer)
			read = lambda: question.yes_or_no(control.GetValue())  # noqa: E731
		elif question.kind == LIST:
			control = self._addField(helper, panel, question, wx.ListBox, choices=question.items, size=(_WIDTH, 120))
			control.SetSelection(question.items.index(question.default))
			control.Bind(wx.EVT_LISTBOX, self._onAnswer)
			if self._isAlone:
				control.Bind(wx.EVT_LISTBOX_DCLICK, self._onDoubleClick)
			read = lambda: question.values[max(0, control.GetSelection())]  # noqa: E731
		else:
			style = {MULTILINE: MULTILINE_STYLE, PASSWORD: wx.TE_PASSWORD}.get(question.kind, 0)
			height = 100 if question.kind == MULTILINE else -1
			control = self._addField(helper, panel, question, wx.TextCtrl, style=style, size=(_WIDTH, height))
			control.ChangeValue(question.default)
			if question.kind != MULTILINE:
				control.SelectAll()  # typing replaces the default answer
			control.Bind(wx.EVT_TEXT, self._onAnswer)
			read = control.GetValue
			if question.kind in PATHS:
				name = "" if self._isAlone else question.label
				add_browse_button(helper, control, name, PATH_OPEN if question.kind == FILE else PATH_FOLDER)
				# "Copy as path" of File Explorer adds quotation marks.
				read = lambda: control.GetValue().strip().strip('"')  # noqa: E731
		panel.SetSizer(helper.sizer)
		sHelper.addItem(panel, flag=wx.EXPAND)
		return _Row(question, panel, control, read)

	@property
	def _isAlone(self) -> bool:
		return self._text is not None

	def _addField(self, helper, panel: wx.Panel, question: Question, control: type, **options) -> wx.Window:
		if not self._isAlone:
			return helper.addLabeledControl(literal_label(question.label), control, **options)
		if self._text:
			# Right before the field, so that it is the name of the field too.
			text = helper.addItem(wx.StaticText(panel, label=literal_label(self._text)))
			text.Wrap(self.FromDIP(_WIDTH))
		return helper.addItem(control(panel, **options))

	def answers(self) -> list[str]:
		"""What is in the fields at the moment, one answer per question."""
		return [row.read() for row in self._rows]

	def _showApplicable(self) -> None:
		for row, applies in zip(self._rows, self._applicable, strict=True):
			row.panel.Show(applies)

	def initialFocus(self):
		return next((row.control for row, applies in zip(self._rows, self._applicable, strict=True) if applies), None)

	def hasChanges(self) -> bool:
		return False  # not an editor of the manager

	def _onDoubleClick(self, evt):
		self.ProcessEvent(wx.CommandEvent(wx.EVT_BUTTON.typeId, wx.ID_OK))

	def _onAnswer(self, evt):
		try:
			applicable = self._form.submit(self.answers())
		except Exception:
			# For example an answer that is not a valid regular expression, or not yet.
			log.debugWarning("Keycubes: a condition of a question could not be checked", exc_info=True)
			return
		if applicable == self._applicable:
			return
		before, self._applicable = self._applicable, applicable
		self._showApplicable()
		self.fitToScreen()
		added = [
			row.question.label
			for row, was, applies in zip(self._rows, before, applicable, strict=True)
			if applies and not was
		]
		if added:
			announce_after_focus(
				ngettext(
					# Translators: spoken when an answer makes another question appear in a dialog.
					"Added question: {questions}",
					"Added questions: {questions}",
					len(added),
				).format(questions=join_list(added))
			)

	def onOk(self) -> bool:
		answers = self.answers()
		applicable = self._form.submit(answers)
		for row, answer, applies in zip(self._rows, answers, applicable, strict=True):
			problem = row.question.problem(answer) if applies else ""
			if problem:
				self._report(row, problem)
				return False
		return True

	def _report(self, row: _Row, message: str) -> None:
		"""Go straight to the question. A message box on top would be one more step for a
		user who pressed Enter in the first question to reach the next one."""
		self._problem.SetLabel(literal_label(message))
		self._problem.Show()
		self.fitToScreen()
		row.control.SetFocus()
		announce_after_focus(message)
