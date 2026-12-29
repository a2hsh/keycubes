# -*- coding: UTF-8 -*-
# Keycubes - values inside a JSON text, by a path such as "results.0.name". For placeholders and for
# Repeat. Imports nothing from NVDA or the package.

from __future__ import annotations

import json
from collections import OrderedDict
from decimal import Decimal, InvalidOperation
from typing import Any, Iterator, NamedTuple

# "1e99999999" is a valid number, but nobody can read it with all of its zeros.
_MAX_ZEROS = 100
# So many parsed texts are kept while a workflow runs. A loop has one for each of its items.
_MAX_DOCUMENTS = 8

_MISSING = object()


class _Number(str):
	"""A number as it is written in the JSON text, so that a long id keeps all of its digits, and 1.10
	or 0.00001 their form."""


class ListText(str):
	"""A list as text, with one item per line. ``json`` is the same list as JSON."""

	json: str

	def __new__(cls, text: str, as_json: str) -> ListText:
		self = super().__new__(cls, text)
		self.json = as_json
		return self


def forms(value: str) -> list[str]:
	"""The forms in which a value that a placeholder stands for can get into a text."""
	return [str(value), value.json] if isinstance(value, ListText) else [value]


def _number(text: str) -> _Number:
	# Not the class itself: only a function in Python lets other threads continue during a long text.
	return _Number(text)


def parse(text: str) -> Any:
	"""What a JSON text means. Numbers are texts of a class of their own, which only this module
	understands. Raises ValueError or RecursionError."""
	# Files saved as "UTF-8 with BOM" start with this mark.
	return json.loads(text.lstrip("\ufeff"), parse_float=_number, parse_int=_number)


def find(data: Any, path: str) -> Any:
	"""The value at a path such as "choices.0.message", or None if there is none. A number is a position
	in a list. A name that contains dots itself is written as it is."""
	found = _find(data, path.split("."))
	return None if found is _MISSING else found


def _find(value: Any, parts: list[str]) -> Any:
	while parts and not parts[0].strip():
		parts = parts[1:]
	if not parts:
		return value
	if isinstance(value, list):
		try:
			return _find(value[int(parts[0])], parts[1:])
		except (ValueError, IndexError):
			return _MISSING
	if isinstance(value, dict):
		for end in range(1, len(parts) + 1):
			name = ".".join(parts[:end])
			for spelling in (name, name.strip()):
				if spelling in value:
					found = _find(value[spelling], parts[end:])
					if found is not _MISSING:
						return found
	return _MISSING


class Layout(NamedTuple):
	"""What is between the values of a JSON text."""

	comma: str = ", "
	colon: str = ": "
	#: Before each value and each closing bracket. Every level adds ``indent``.
	line_break: str = ""
	indent: str = ""


def to_json(value: Any, layout: Layout = Layout()) -> str:
	"""A value from ``parse`` as JSON, with the numbers as they were written. On one line, unless ``layout`` says
	something else. Raises RecursionError."""
	if isinstance(value, _Number):
		return str(value)
	if not value or not isinstance(value, (dict, list)):
		return json.dumps(value, ensure_ascii=False)
	inside = layout._replace(line_break=layout.line_break + layout.indent)
	if isinstance(value, dict):
		items = [to_json(name) + layout.colon + to_json(item, inside) for name, item in value.items()]
	else:
		items = [to_json(item, inside) for item in value]
	start, end = "{}" if isinstance(value, dict) else "[]"
	content = (layout.comma + inside.line_break).join(items)
	return start + inside.line_break + content + layout.line_break + end


def to_text(value: Any) -> str:
	"""A value from ``parse`` for the user to hear or for the next action. An object is JSON, and so is a
	list inside of a list. ``None`` is empty."""
	if value is None:
		return ""
	if isinstance(value, _Number):
		return _without_exponent(value)
	if isinstance(value, str):
		return value
	if isinstance(value, list):
		# An item stays on its line, or a loop would take it for several.
		return ListText("\n".join(" ".join(_item_text(item).splitlines()) for item in value), to_json(value))
	return to_json(value)


def _item_text(item: Any) -> str:
	return to_json(item) if isinstance(item, list) else to_text(item)


def _without_exponent(number: str) -> str:
	if "e" not in number and "E" not in number:
		return str(number)
	try:
		value = Decimal(number)
	except InvalidOperation:
		return str(number)
	return format(value, "f") if abs(value.adjusted()) <= _MAX_ZEROS else str(number)


def entries(text: str) -> list[tuple[str, str]] | None:
	"""The entries of a JSON object as ``(name, value)``, with the values as ``to_text`` gives them. None if
	``text`` as a whole is anything else."""
	if not text.lstrip("\ufeff \t\r\n").startswith("{"):
		return None  # without reading a long text
	try:
		data = parse(text)
		return [(name, to_text(value)) for name, value in data.items()]
	except (ValueError, RecursionError):
		return None


def splits(name: str) -> Iterator[tuple[str, str]]:
	"""The ways to read a placeholder such as "a.b.c" as ``(variable, path)``, the longest variable first,
	because the name of a variable can contain dots too."""
	end = name.rfind(".")
	while end > 0:
		if name[end:].strip(". "):
			yield name[:end], name[end + 1 :]
		end = name.rfind(".", 0, end)


class Documents:
	"""The JSON texts in the variables of one run. Each is parsed only once, however often it is used."""

	def __init__(self) -> None:
		self._parsed: OrderedDict[str, tuple[str, Any]] = OrderedDict()  # variable -> (text, data)

	def value(self, variable: str, text: str, path: str) -> str:
		"""The value at ``path`` in ``text``, which is what ``variable`` holds at the moment. Empty if there
		is none, or if the text is not JSON."""
		known = self._parsed.pop(variable, None)
		if known is None or known[0] != text:
			try:
				known = (text, parse(text))
			except (ValueError, RecursionError):
				known = (text, None)
		self._parsed[variable] = known
		if len(self._parsed) > _MAX_DOCUMENTS:
			self._parsed.popitem(last=False)
		try:
			return to_text(find(known[1], path))
		except RecursionError:
			return ""
