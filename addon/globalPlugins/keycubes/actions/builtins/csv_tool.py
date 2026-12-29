# -*- coding: UTF-8 -*-
# Keycubes - built-in action: read / reshape delimited (CSV/TSV) text.

from __future__ import annotations

import csv
import io

from ..base import Field, FormState, KeycubesAction
from ..registry import register
from ...translation import _
from ._util import unknown_choice

MODES = [
	# Translators: CSV mode: get a single cell by row and column.
	("cell", _("Get cell (row, column)")),
	# Translators: CSV mode: get a whole column.
	("column", _("Get a column")),
	# Translators: CSV mode: get a whole row.
	("row", _("Get a row")),
	# Translators: CSV mode: convert to a Markdown table.
	("markdown", _("To Markdown table")),
	# Translators: CSV mode: count the rows.
	("count", _("Row count")),
]

_NEEDS_ROW = {"cell", "row"}
_NEEDS_COL = {"cell", "column"}


def _int(value, default=0) -> int:
	try:
		return int(str(value).strip())
	except (TypeError, ValueError):
		return default


# Python's default limit of 128 KB per cell rejects valid tables. This is process-wide, but
# a higher limit cannot break anyone else's parsing.
csv.field_size_limit(max(csv.field_size_limit(), 16 * 1024 * 1024))


def _delimiter(text: str) -> str:
	"""The delimiter as the csv module needs it: one character. A tab is typed as \\t."""
	return text.replace("\\t", "\t")[:1] or ","


def _rows(raw: str, delimiter: str) -> list:
	"""The rows of a table. Blank lines are not rows."""
	raw = raw.removeprefix("\ufeff")  # files saved as "UTF-8 with BOM" start with this mark
	try:
		# newline="" leaves every kind of line ending to the csv module.
		return [row for row in csv.reader(io.StringIO(raw, newline=""), delimiter=delimiter) if row]
	except (csv.Error, TypeError, ValueError):
		# Translators: error when text could not be read as rows and columns.
		raise ValueError(_("The text could not be read as a table. Check it and the delimiter.")) from None


def _row_text(row: list, delimiter: str) -> str:
	"""One row as delimited text, with quotes around cells that need them."""
	output = io.StringIO(newline="")
	csv.writer(output, delimiter=delimiter, lineterminator="").writerow(row)
	return output.getvalue()


def _markdown(rows: list) -> str:
	if not rows:
		return ""
	width = max(len(r) for r in rows)
	# A table row is one line, and "|" ends a cell.
	cells = [[" ".join(c.replace("|", "\\|").split()) for c in r] for r in rows]
	norm = [r + [""] * (width - len(r)) for r in cells]
	header = norm[0]
	lines = ["| " + " | ".join(header) + " |", "| " + " | ".join(["---"] * width) + " |"]
	for r in norm[1:]:
		lines.append("| " + " | ".join(r) + " |")
	return "\n".join(lines)


class CsvToolAction(KeycubesAction):
	id = "csvTool"
	# Translators: the action-picker category for data actions.
	category = _("Data")
	# Translators: display name of the CSV / table tool action.
	displayName = _("CSV / table tool")
	consumesInput = True
	producesOutput = True
	mainField = "data"
	fields = [
		# Translators: the CSV text field of the CSV tool action.
		Field("data", _("&CSV / delimited text"), "multiline", optional=False),
		# Translators: the mode field of the CSV tool action.
		Field("mode", _("&Mode"), "choice", choices=MODES, default="cell", optional=False),
		# Translators: the column delimiter field of the CSV tool action.
		Field("delimiter", _("&Delimiter (blank = comma)"), "text", more=True),
		# Translators: the row-index field (0-based) of the CSV tool action.
		Field("row", _("&Row (0 = first)"), "int", default=0),
		# Translators: the column-index field (0-based) of the CSV tool action.
		Field("col", _("Col&umn (0 = first)"), "int", default=0),
	]
	summaryTemplate = "{mode}"

	def form_state(self, values):
		disabled = set()
		mode = values.get("mode")
		if mode not in _NEEDS_ROW:
			disabled.add("row")
		if mode not in _NEEDS_COL:
			disabled.add("col")
		return FormState(disabled=disabled)

	def run(self, ctx, params, input):
		raw = input if input else ctx.interpolate(params.get("data", ""))
		delimiter = _delimiter(ctx.interpolate(params.get("delimiter", "")))
		rows = _rows(raw, delimiter)
		mode = params.get("mode", "cell")
		r = _int(params.get("row"))
		c = _int(params.get("col"))
		if mode == "count":
			return str(len(rows))
		if mode == "markdown":
			return _markdown(rows)
		if mode == "row":
			return _row_text(rows[r], delimiter) if 0 <= r < len(rows) else ""
		if mode == "column":
			if not any(0 <= c < len(row) for row in rows):
				return ""
			# A missing cell gives an empty line, so line numbers still match row numbers.
			return "\n".join(row[c] if c < len(row) else "" for row in rows)
		if mode == "cell":
			if 0 <= r < len(rows) and 0 <= c < len(rows[r]):
				return rows[r][c]
			return ""
		raise unknown_choice(mode)


register(CsvToolAction)
