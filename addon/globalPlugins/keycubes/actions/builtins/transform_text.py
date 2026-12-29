# -*- coding: UTF-8 -*-
# Keycubes - built-in action: transform text (a large toolbox of string ops).

from __future__ import annotations

import html
import json
import re
import unicodedata

from ..base import FormState, KeycubesAction, Field
from ..json_values import Layout, parse, to_json
from ..registry import register
from ...normalization import normalized
from ...translation import _
from ._util import empty_field, interpolate_json, unknown_choice
from ._html import markdown_to_html
from ._post_length import post_length
from ._replacement_list import replace_by_list
from . import _arabic, _regex

_REPLACE_LIST = "replaceList"

OPERATIONS = [
	# Translators: transform: uppercase.
	("upper", _("Uppercase")),
	# Translators: transform: lowercase.
	("lower", _("Lowercase")),
	# Translators: transform: title case.
	("title", _("Title case")),
	# Translators: transform: camelCase.
	("camel", _("camelCase")),
	# Translators: transform: PascalCase.
	("pascal", _("PascalCase")),
	# Translators: transform: snake_case.
	("snake", _("snake_case")),
	# Translators: transform: kebab-case.
	("kebab", _("kebab-case")),
	# Translators: transform: CONSTANT_CASE.
	("constant", _("CONSTANT_CASE")),
	# Translators: transform: slugify (url-friendly).
	("slug", _("Slugify (URL-friendly)")),
	# Translators: transform: trim surrounding whitespace.
	("trim", _("Trim whitespace")),
	# Translators: transform: find and replace.
	("replace", _("Find and replace")),
	# Translators: transform: regex replace.
	("regex", _("Find and replace (regular expression)")),
	# Translators: transform: extract first regex match.
	("extract", _("Extract first match (regular expression)")),
	# Translators: transform: replace every word of the text that is in a list by what the list says about it.
	(_REPLACE_LIST, _("Replace using a list")),
	# Translators: transform: prepend text.
	("prepend", _("Add text before")),
	# Translators: transform: append text.
	("append", _("Add text after")),
	# Translators: transform: split by delimiter into lines.
	("split", _("Split by delimiter (into lines)")),
	# Translators: transform: join lines by delimiter.
	("join", _("Join lines by delimiter")),
	# Translators: transform: sort lines.
	("sortLines", _("Sort lines")),
	# Translators: transform: keep unique lines.
	("uniqueLines", _("Unique lines (keep order)")),
	# Translators: transform: reverse line order.
	("reverseLines", _("Reverse line order")),
	# Translators: transform: remove blank lines.
	("removeBlank", _("Remove blank lines")),
	# Translators: transform: keep the first N lines (N from Value).
	("firstLines", _("Keep first N lines (Value = N)")),
	# Translators: transform: keep the last N lines (N from Value).
	("lastLines", _("Keep last N lines (Value = N)")),
	# Translators: transform: strip HTML tags.
	("stripHtml", _("Remove HTML tags")),
	# Translators: transform: convert Markdown to HTML.
	("markdownToHtml", _("Markdown to HTML")),
	# Translators: transform: strip punctuation.
	("stripPunct", _("Remove punctuation")),
	# Translators: transform: strip diacritics / accents.
	("stripDiacritics", _("Remove diacritics and accents")),
	# Translators: transform: remove the vowel marks and the lengthening character of an Arabic text. The names
	# of the operations for Arabic text all begin with the same word, so that they are easy to find in the list.
	("arabicTashkeel", _("Arabic: remove tashkeel (diacritics)")),
	# Translators: transform: write the forms of alef, ya and ta marbuta the same way, and remove tashkeel.
	("arabicUnify", _("Arabic: unify alef, ya and ta, remove tashkeel")),
	# Translators: transform: write Arabic text in Latin letters, by the system of Buckwalter.
	("arabicToLatin", _("Arabic: to Latin letters (Buckwalter)")),
	# Translators: transform: the opposite of "Arabic: to Latin letters (Buckwalter)".
	("arabicFromLatin", _("Arabic: from Latin letters (Buckwalter)")),
	# Translators: transform: remove non-printable characters.
	("stripNonPrint", _("Remove non-printable characters")),
	# Translators: transform: JSON-escape the text.
	("jsonEscape", _("JSON-escape")),
	# Translators: transform: write a JSON text with one value per line and indentation.
	("formatJson", _("Format JSON for reading")),
	# Translators: transform: write a JSON text without line breaks and spaces between its values.
	("compactJson", _("Put JSON on one line")),
	# Translators: transform: number to ordinal (1 -> 1st).
	("ordinal", _("Number to ordinal (such as 1st)")),
	# Translators: transform: count the lines.
	("countLines", _("Count lines")),
	# Translators: transform: count the words.
	("countWords", _("Count words")),
	# Translators: transform: length in characters.
	("length", _("Length (characters)")),
	# Translators: transform: how long X (Twitter) considers a text to be. A post may have 280.
	("postLength", _("Length of a post on X")),
]

_JSON_FORMS = {"formatJson": Layout(",", ": ", "\n", "  "), "compactJson": Layout(",", ":")}

_ARABIC = {
	"arabicTashkeel": _arabic.remove_tashkeel,
	"arabicUnify": _arabic.normalize,
	"arabicToLatin": _arabic.to_buckwalter,
	"arabicFromLatin": _arabic.from_buckwalter,
}

_USES_FIND = {"replace", "regex", "extract"}
_USES_VALUE = {"replace", "regex", "prepend", "append", "split", "join", "firstLines", "lastLines"}


def _words(text: str) -> list:
	"""Split text into words, honouring spaces, separators AND camelCase boundaries.
	Letters, digits and combining marks (such as tashkeel) of any script are kept."""
	spaced = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", text)
	return "".join(c if unicodedata.category(c)[0] in "LNM" else " " for c in spaced).split()


# Combining maddah and hamza. They are part of the letters آ أ ؤ إ ئ, not vowel marks:
# dropping them would misspell Arabic words.
_ARABIC_LETTER_MARKS = "\u0653\u0654\u0655"


def _strip_diacritics(text: str) -> str:
	kept = (
		c
		for c in normalized("NFKD", text)
		if not unicodedata.combining(c) or c in _ARABIC_LETTER_MARKS
	)
	return normalized("NFC", "".join(kept))


def _strip_punctuation(text: str) -> str:
	return "".join(c for c in text if c == "_" or unicodedata.category(c)[0] not in "PS")


# Zero-width (non-)joiners. They are invisible but change how Persian and other words read.
_JOINERS = "\u200c\u200d"


def _strip_non_printable(text: str) -> str:
	"""Drop control and formatting characters. Every kind of space becomes a plain space,
	so that words stay apart."""
	return "".join(
		" " if unicodedata.category(c) == "Zs" else c
		for c in text
		if c.isprintable() or c in "\r\n\t" + _JOINERS or unicodedata.category(c) == "Zs"
	)


def _ordinal(text: str) -> str:
	try:
		n = int(text.strip())
	except (TypeError, ValueError):
		return text
	if 10 <= abs(n) % 100 <= 20:
		suffix = "th"
	else:
		suffix = {1: "st", 2: "nd", 3: "rd"}.get(abs(n) % 10, "th")
	return "%d%s" % (n, suffix)


def _rewrite_json(text: str, layout: Layout) -> str:
	if not text.lstrip("\ufeff").strip():
		return ""
	try:
		return to_json(parse(text), layout)
	except json.JSONDecodeError as e:
		raise ValueError(
			# Translators: error when a text is not JSON. {reason} is a technical description.
			_("Invalid JSON at line {line}, column {column}: {reason}.").format(
				line=e.lineno, column=e.colno, reason=e.msg
			)
		) from None
	except RecursionError:
		# Translators: error when a JSON document has too many levels.
		raise ValueError(_("The JSON is nested too deeply.")) from None


def _first_n(text: str, value: str, last: bool) -> str:
	try:
		n = max(0, int(value))
	except (TypeError, ValueError):
		return text
	lines = text.splitlines()
	return "\n".join(lines[max(0, len(lines) - n):] if last else lines[:n])


class TransformTextAction(KeycubesAction):
	id = "transformText"
	# Translators: the action-picker category for text actions.
	category = _("Text")
	# Translators: display name of the transform-text action.
	displayName = _("Transform text")
	# Translators: other words by which the search finds the action "Transform text". Users never see them.
	searchWords = _("JSON, pretty-print, minify, Arabic, tashkeel, diacritics, normalize, Buckwalter, transliterate, dictionary, look up in a list, translate, substitute")
	mainField = "text"
	fields = [
		# Translators: the text field of the transform-text action.
		Field("text", _("&Text"), "multiline", optional=False),
		# Translators: the operation field of the transform-text action.
		Field("operation", _("&Operation"), "choice", choices=OPERATIONS, default="upper", optional=False),
		# Translators: the find/pattern field of the transform-text action.
		Field("find", _("&Find (text or regular expression)"), "text"),
		# Translators: the value field of the transform-text action.
		Field("value", _("&Value (replacement, delimiter or number)"), "text"),
		# Translators: the field of the transform-text action for the list of what to replace. Keep the example in the form
		# "value, value = result", with one of the two commas "," and "،".
		Field("list", _("&List (one entry per line, such as: pdf, docx = Documents)"), "multiline"),
		# Translators: the field of the transform-text action for the result if the text has nothing that is in the list.
		Field("otherwise", _("If &nothing in it is in the list (blank = keep the text)"), "text"),
	]
	consumesInput = True
	producesOutput = True

	def summarize(self, params):
		from ...outline import shorten, unknown_option

		operation = params.get("operation")
		label = dict(OPERATIONS).get(operation) or unknown_option(operation)
		if operation == _REPLACE_LIST:
			# Translators: in the tree, for the operation "Replace using a list". {operation} is its name, and {entry}
			# the first entry of the list, as in "Replace using a list, pdf, docx = Documents".
			label = _("{operation}, {entry}").format(operation=label, entry=shorten(params.get("list", ""), 40))
		return "%s: %s" % (self.displayName, label)

	def form_state(self, values):
		op = values.get("operation")
		disabled = set()
		if op not in _USES_FIND:
			disabled.add("find")
		if op not in _USES_VALUE:
			disabled.add("value")
		if op != _REPLACE_LIST:
			disabled |= {"list", "otherwise"}
		return FormState(disabled=disabled)

	def run(self, ctx, params, input):
		op = params.get("operation", "upper")
		insert = ctx.interpolate if op not in _JSON_FORMS else lambda text: interpolate_json(ctx, text)
		text = input if input else insert(params.get("text", ""))
		find = ctx.interpolate(params.get("find", ""))
		value = ctx.interpolate(params.get("value", ""))

		if op == "upper":
			return text.upper()
		if op == "lower":
			return text.lower()
		if op == "title":
			# Not str.title(): it capitalises after an apostrophe ("Don'T").
			return re.sub(r"\S+", lambda m: m.group(0).capitalize(), text)
		if op == "camel":
			words = _words(text)
			return (words[0].lower() + "".join(w.capitalize() for w in words[1:])) if words else ""
		if op == "pascal":
			return "".join(w.capitalize() for w in _words(text))
		if op == "snake":
			return "_".join(w.lower() for w in _words(text))
		if op == "kebab":
			return "-".join(w.lower() for w in _words(text))
		if op == "constant":
			return "_".join(w.upper() for w in _words(text))
		if op == "slug":
			return "-".join(w.lower() for w in _words(_strip_diacritics(text)))
		if op == "trim":
			return text.strip()
		if op == "replace":
			if not find:
				raise empty_field(self, "find")
			return text.replace(find, value)
		if op == "regex":
			return _regex.replace(find, value, text, ctx.check_cancelled)
		if op == "extract":
			match = _regex.search(find, text, ctx.check_cancelled)
			if not match:
				return ""
			return (match.group(1) or "") if match.groups() else match.group(0)
		if op == _REPLACE_LIST:
			if not params.get("list", "").strip():
				raise empty_field(self, "list")
			result = replace_by_list(text, params["list"], ctx.interpolate, ctx.check_cancelled)
			if result is None:
				# Only a field that the user left blank keeps the text, not a placeholder that stands for nothing.
				result = ctx.interpolate(params["otherwise"]) if params.get("otherwise") else text
			return result
		if op == "prepend":
			return value + text
		if op == "append":
			return text + value
		if op == "split":
			return "\n".join(text.split(value) if value else text.split())
		if op == "join":
			return value.join(text.splitlines())
		if op == "sortLines":
			return "\n".join(sorted(text.splitlines()))
		if op == "uniqueLines":
			seen = set()
			out = []
			for line in text.splitlines():
				if line not in seen:
					seen.add(line)
					out.append(line)
			return "\n".join(out)
		if op == "reverseLines":
			return "\n".join(reversed(text.splitlines()))
		if op == "removeBlank":
			return "\n".join(line for line in text.splitlines() if line.strip())
		if op == "firstLines":
			return _first_n(text, value, last=False)
		if op == "lastLines":
			return _first_n(text, value, last=True)
		if op == "stripHtml":
			return html.unescape(re.sub(r"<[^<>]+>", "", text))
		if op == "markdownToHtml":
			return markdown_to_html(text)
		if op == "stripPunct":
			return _strip_punctuation(text)
		if op == "stripDiacritics":
			return _strip_diacritics(text)
		if op in _ARABIC:
			return _ARABIC[op](text)
		if op == "stripNonPrint":
			return _strip_non_printable(text)
		if op == "jsonEscape":
			return json.dumps(text, ensure_ascii=False)
		if op in _JSON_FORMS:
			return _rewrite_json(text, _JSON_FORMS[op])
		if op == "ordinal":
			return _ordinal(text)
		if op == "countWords":
			return str(len(text.split()))
		if op == "countLines":
			return str(len(text.splitlines()))
		if op == "length":
			return str(len(text))
		if op == "postLength":
			return str(post_length(text.strip()))  # X drops the white space around a post
		raise unknown_choice(op)


register(TransformTextAction)
