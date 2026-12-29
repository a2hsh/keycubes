# -*- coding: UTF-8 -*-
# Keycubes - shared condition model for the If and While actions (subjects,
# operators, the editor fields, and evaluation). Not itself a registered action.

from __future__ import annotations

from types import SimpleNamespace
from typing import Callable, Optional

from ..base import Field, FormState
from ._network import answers, is_online
from ._numbers import first_number
from ._util import empty_field
from . import _regex
from ...translation import _, pgettext

SUBJECTS = [
	# Translators: condition subject: the result of the action before this one.
	("previous", _("Previous result")),
	# Translators: condition subject: what the user has chosen as "Input from", which is one of the "More options".
	("input", _("Input (see More options)")),
	# Translators: condition subject: the text the workflow started with.
	("shortcutInput", _("Workflow input")),
	# Translators: condition subject: the clipboard contents.
	("clipboard", pgettext("condition subject", "Clipboard")),
	# Translators: condition subject: the focused app name.
	("focusedApp", _("Focused app")),
	# Translators: condition subject: the foreground window title.
	("windowTitle", _("Window title")),
	# Translators: condition subject: the selected text.
	("selectedText", _("Selected text")),
	# Translators: condition subject: the battery percentage.
	("battery", _("Battery")),
	# Translators: condition subject: the current date.
	("date", _("Date")),
	# Translators: condition subject: the current time.
	("time", _("Time")),
	# Translators: condition subject: whether the internet can be reached.
	("internet", _("Internet connection")),
	# Translators: condition subject: whether a certain computer in the network or a website answers. The user
	# types its name in the field Value.
	("computer", _("Computer or website (type it in Value)")),
	# Translators: condition subject: a custom expression.
	("custom", _("Custom expression")),
]

# Read at the moment of the check: a While waiting for a window, or an If after "Focus
# app", is about where the user is now, not where the workflow started.
_LIVE_SUBJECTS = ("focusedApp", "windowTitle")

# Subjects resolved through the interpolation built-ins. The selection stays as it was
# when the workflow started, because earlier actions may have moved the focus.
_INTERPOLATED_SUBJECTS = (
	"shortcutInput",
	"clipboard",
	"selectedText",
	"battery",
	"date",
	"time",
)

OPERATORS = [
	# Translators: condition operator: subject contains the value.
	("contains", _("contains")),
	# Translators: condition operator: subject equals the value.
	("equals", _("equals")),
	# Translators: condition operator: subject does not equal the value.
	("notEquals", _("does not equal")),
	# Translators: condition operator: subject starts with the value.
	("startsWith", _("starts with")),
	# Translators: condition operator: subject matches the regular expression.
	("regex", _("matches regular expression")),
	# Translators: condition operator: subject is greater than the number.
	("gt", _("is greater than (number)")),
	# Translators: condition operator: subject is less than the number.
	("lt", _("is less than (number)")),
	# Translators: condition operator: subject is at least the number.
	("gte", _("is at least (number)")),
	# Translators: condition operator: subject is at most the number.
	("lte", _("is at most (number)")),
	# Translators: condition operator: subject is empty.
	("isEmpty", _("is empty")),
	# Translators: condition operator: subject is not empty.
	("isNotEmpty", _("is not empty")),
]

# Subjects that are there or not, without a text to compare, and what the user can choose for them.
_CONNECTIONS = ("internet", "computer")
AVAILABILITY = [
	# Translators: condition operator, as in "Internet connection is available".
	("available", _("is available")),
	# Translators: condition operator, as in "Internet connection is not available".
	("notAvailable", _("is not available")),
]

_NUMERIC_OPS = {"gt", "lt", "gte", "lte"}
NO_VALUE_OPS = {"isEmpty", "isNotEmpty"}


#: The subjects a loop can wait for. The others keep the value they had when the workflow
#: started, so a While on them would never end by itself.
CHANGING_SUBJECTS = [s for s in SUBJECTS if s[0] not in ("shortcutInput", "selectedText")]


def condition_fields(subjects: list = SUBJECTS) -> list:
	"""The subject / expression / operator / value fields shared by If and While."""
	return [
		# Translators: the subject-to-check field of a condition.
		Field("subject", _("&Check"), "choice", choices=subjects, default="clipboard", optional=False),
		# Translators: the custom-expression field of a condition.
		Field("expr", _("Custom &expression (such as {battery} or {myVar})"), "text"),
		# Translators: the condition-operator field.
		Field("op", _("C&ondition"), "choice", choices=OPERATORS + AVAILABILITY, default="contains", optional=False),
		# Translators: the comparison-value field of a condition.
		Field("value", _("&Value"), "text"),
	]


def form_state(values) -> FormState:
	"""What applies given the current condition values."""
	disabled = set()
	subject = values.get("subject")
	is_connection = subject in _CONNECTIONS
	if subject == "internet" or (values.get("op") in NO_VALUE_OPS and not is_connection):
		disabled.add("value")
	if subject != "custom":
		disabled.add("expr")
	if subject != "input":
		disabled.add("inputFrom")
	offered = AVAILABILITY if is_connection else OPERATORS
	return FormState(disabled=disabled, choices={"op": [op for op, _label in offered]})


def _subject_value(ctx, subject: str) -> str:
	if subject == "input":
		return ctx.input or ""
	if subject == "previous":
		return ctx.previous or ""
	if subject in _LIVE_SUBJECTS:
		return ctx.live_context()[subject]
	if subject in _INTERPOLATED_SUBJECTS:
		return ctx.interpolate("{%s}" % subject)
	return ""


def compare(subjectValue: str, op: str, value: str, check_cancelled: Optional[Callable[[], None]] = None) -> bool:
	"""Whether a text meets a condition. ``op`` is one of OPERATORS. For ``check_cancelled``, see
	_regex.search()."""
	sv = subjectValue or ""
	if op == "isEmpty":
		return sv.strip() == ""
	if op == "isNotEmpty":
		return sv.strip() != ""
	if op == "contains":
		return value.lower() in sv.lower()
	if op == "equals":
		return sv.strip() == value.strip()
	if op == "notEquals":
		return sv.strip() != value.strip()
	if op == "startsWith":
		return sv.lower().startswith(value.lower())
	if op == "regex":
		return _regex.search(value, sv, check_cancelled) is not None
	if op in _NUMERIC_OPS:
		a = first_number(sv)
		b = first_number(value)
		if a is None or b is None:
			return False  # non-numeric operand: treat as not-matching
		if op == "gt":
			return a > b
		if op == "lt":
			return a < b
		if op == "gte":
			return a >= b
		return a <= b  # lte
	return False


def evaluate(ctx, params) -> bool:
	"""Evaluate the condition described by an action's params against ``ctx``."""
	subject = params.get("subject", "clipboard")
	op = params.get("op", "contains")
	value = ctx.interpolate(params.get("value", ""))
	if subject in _CONNECTIONS:
		if subject == "computer" and not value.strip():
			raise empty_field(SimpleNamespace(fields=condition_fields()), "value")
		return (is_online(ctx) if subject == "internet" else answers(ctx, value.strip())) != (op == "notAvailable")
	if subject == "custom":
		subjectValue = ctx.interpolate(params.get("expr", ""))
	else:
		subjectValue = _subject_value(ctx, subject)
	return compare(subjectValue, op, value, ctx.check_cancelled)
