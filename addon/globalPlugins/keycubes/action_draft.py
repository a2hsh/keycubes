# -*- coding: UTF-8 -*-
# Keycubes - the values being edited in the action editor, per action type.
#
# The type tree changes the action type on every arrow press, so the user passes through
# many types on the way to the one they want. Every type therefore keeps its own values.
# Only what the user typed or picked follows them to a type with a matching field; the
# defaults of the types they passed through do not.

from __future__ import annotations

import re
from typing import Iterable

from .actions.base import NVDA_COMMAND
from .form_checks import parse_count

_TEXT_KINDS = ("text", "multiline", "path", "int", "count")


def takes_variables(field) -> bool:
	"""Whether the user can put {placeholders} into ``field``."""
	return field.placeholders and field.kind not in ("bool", "choice", "workflow", "category", "int", NVDA_COMMAND)


def _fits(field, value, source_kind: str) -> bool:
	"""Whether a value entered into a ``source_kind`` field is valid for ``field``."""
	if field.kind == "choice":
		return source_kind == "choice" and value in [v for v, _label in field.choices or []]
	if field.kind not in _TEXT_KINDS:
		return source_kind == field.kind
	if source_kind not in _TEXT_KINDS:
		return False
	text = str(value)
	if field.kind == "int":
		try:
			int(text)
			return True
		except ValueError:
			return False
	if field.kind == "count":
		return parse_count(text) is not None
	return field.kind == "multiline" or "\n" not in text


class ActionDraft:
	"""Field values for every action type visited in one action editor."""

	def __init__(self, action_type, params: dict):
		"""``action_type`` is the action's saved type and ``params`` its saved values,
		which count as entered by the user where they differ from the defaults."""
		self._values: dict = {}  # type id -> {field name: value}
		self._edits: dict = {}  # field name -> (sequence, value, field kind)
		self._own: dict = {}  # (type id, field name) -> sequence of its last edit there
		self._sequence = 0
		self.values(action_type)
		for field in action_type.fields:
			if field.name in params and params[field.name] != field.default:
				self.edit(action_type, field, params[field.name])

	def edit(self, action_type, field, value) -> None:
		"""Record that the user set ``field`` to ``value`` while on ``action_type``."""
		self._sequence += 1
		self._values[action_type.id][field.name] = value
		self._edits[field.name] = (self._sequence, value, field.kind)
		self._own[action_type.id, field.name] = self._sequence

	def values(self, action_type) -> dict:
		"""The values to show for ``action_type``, with newer edits carried over."""
		if action_type.id not in self._values:
			self._values[action_type.id] = {f.name: f.default for f in action_type.fields}
		values = self._values[action_type.id]
		for field in action_type.fields:
			sequence, value, kind = self._edits.get(field.name, (0, None, ""))
			if sequence > self._own.get((action_type.id, field.name), 0) and _fits(field, value, kind):
				values[field.name] = value
		return values


# ---------------------------------------------------------------------------
# Suggested output names
# ---------------------------------------------------------------------------
def _output_base(type_id: str) -> str:
	return (re.sub(r"[^0-9A-Za-z]", "", type_id) or "action") + "Output"


def next_free_name(base: str, taken: Iterable) -> str:
	"""``base``, or ``base`` with the first number that makes it differ from ``taken``."""
	taken = set(taken)
	name, number = base, 2
	while name in taken:
		name = "%s%d" % (base, number)
		number += 1
	return name


def suggest_output_name(action_type, taken: Iterable) -> str:
	"""A default output name such as "transformTextOutput", not in ``taken``. Empty for
	a type without output."""
	if action_type is None or not action_type.producesOutput:
		return ""
	return next_free_name(_output_base(action_type.id), taken)


def is_suggested_name(name: str, type_id: str) -> bool:
	"""Whether ``name`` came from suggest_output_name for this type."""
	return re.fullmatch(re.escape(_output_base(type_id)) + r"\d*", name) is not None
