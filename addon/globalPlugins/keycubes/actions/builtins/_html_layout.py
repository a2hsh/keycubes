# -*- coding: UTF-8 -*-
# Keycubes - keeps HTML and texts from ending or stalling NVDA when Internet Explorer lays them out (not an action).
#
# The windows that show them belong to NVDA, and so do their stack and their thread. A few kilobytes from a web page
# or an AI model are enough to exhaust the first or to block the second for minutes. The limits are far from what
# real texts have. Beyond them the text stays, and only its structure is lost. The times are from NVDA's own page
# for messages, with a stack of 1 megabyte.

from __future__ import annotations

import re
from collections import defaultdict
from unicodedata import category

#: A tag in what nh3 returns: "<" and ">" are escaped everywhere else, and every value has double quotes.
TAG_RE = re.compile(r'<(/?)([a-z][a-z0-9]*)((?:[^<>"]|"[^"]*")*+)>')
BLOCKS = {
	"blockquote", "caption", "center", "dd", "div", "dl", "dt", "h1", "h2", "h3", "h4", "h5", "h6", "li", "ol", "p",
	"pre", "table", "td", "th", "ul",
}  # fmt: skip

# Internet Explorer lays out a page with a recursion, and NVDA reads it with one. About 540 <div> in each other
# exhaust the stack, and NVDA ends without a message. The deepest of 11,000 real pages had 34 levels.
_MAX_DEPTH = 50
# These mean nothing without the element they are in, so a table or a list is there as a whole or not at all.
_TABLE_PARTS = {"caption", "col", "colgroup", "tbody", "td", "tfoot", "th", "thead", "tr"}
_PARTS = {*_TABLE_PARTS, "dd", "dt", "li", "rp", "rt"}
_MAX_PARTS_DEPTH = 3
# Each <bdo> is an embedding like those of the marks below. 46 around a thousand words take 10 seconds, and 5 around
# 20,000 words 1.4.
_MAX_BDO, _MAX_ALL_BDO = 2, 10_000
_WITHOUT_CONTENT = {"area", "br", "hr", "img", "wbr"}

# Every place in the grid of a table takes time, also those that no cell fills: a million take up to half a second.
# This is for all tables together. One row with 100,000 columns takes 23 seconds, and one with 5,000 0.1.
_MAX_PLACES, _MAX_COLUMNS = 1_000_000, 5_000
_SPAN_RE = re.compile(r'\b(row|col)span="\s*\+?(\d{1,9})')
# Internet Explorer takes no larger ones.
_MAX_COLSPAN, _MAX_ROWSPAN = 1000, 65534


class _Table:
	"""Counts the places in the grid of a table while its tags go by."""

	def __init__(self) -> None:
		#: Where its tags are in the output.
		self.tags: list[int] = []
		self._rows = self._columns = self._widest = 0
		# How many columns the cells of earlier rows take in the current one, and how that changes in later rows.
		self._from_above = 0
		self._changes: defaultdict[int, int] = defaultdict(int)

	def add_row(self) -> None:
		self._rows += 1
		self._from_above += self._changes.pop(self._rows, 0)
		self._columns = 0

	def add_cell(self, attributes: str) -> None:
		spans = {name: int(number) for name, number in _SPAN_RE.findall(attributes)}
		columns = min(max(spans.get("col", 1), 1), _MAX_COLSPAN)
		rows = min(max(spans.get("row", 1), 1), _MAX_ROWSPAN)
		self._columns += columns
		self._widest = max(self._widest, self._from_above + self._columns)
		self._changes[self._rows + 1] += columns
		self._changes[self._rows + rows] -= columns

	def fits(self, places: int) -> bool:
		return self._widest <= _MAX_COLUMNS and self.places <= places

	@property
	def places(self) -> int:
		return self._rows * self._widest


def _instead_of(tag: str, name: str) -> str:
	"""What stands for a tag that is left out, so that no words run together."""
	if name == "tr":
		return "<br>" if tag.startswith("</") else ""
	return " " if name in BLOCKS else ""


def limited(html: str) -> str:
	"""HTML from nh3 without the tags of elements that are in too many others, and of tables that are too large to be
	laid out. Takes time: call it outside of the main thread."""
	out: list[str] = []
	kept: list[bool] = []  # for each element that is open
	tables: list[_Table] = []  # those that are open and kept
	places_left = _MAX_PLACES
	bdo_open = bdo_count = 0
	position = 0
	for match in TAG_RE.finditer(html):
		out.append(html[position : match.start()])
		position = match.end()
		tag, slash, name, attributes = match.group(0, 1, 2, 3)
		if name in _WITHOUT_CONTENT:
			out.append(tag)
			continue
		if slash:
			keep = not kept or kept.pop()
			if keep and name == "bdo":
				bdo_open -= 1
		else:
			if name in _PARTS:
				keep = (not kept or kept[-1]) and len(kept) < _MAX_DEPTH + _MAX_PARTS_DEPTH
			else:
				keep = len(kept) < _MAX_DEPTH
			if keep and name == "bdo":
				keep = bdo_open < _MAX_BDO and bdo_count < _MAX_ALL_BDO
				bdo_open += keep
				bdo_count += keep
			if name != "col":  # it has no end
				kept.append(keep)
			if keep and name == "table":
				tables.append(_Table())
		if keep and tables and (name == "table" or name in _TABLE_PARTS):
			table = tables[-1]
			if not (slash and name == "table"):
				table.tags.append(len(out))
			else:
				tables.pop()
				if table.fits(places_left):
					places_left -= table.places
				else:
					for place in table.tags:
						left_out = TAG_RE.match(out[place])
						out[place] = _instead_of(left_out[0], left_out[2])
					keep = False
			if name == "tr" and not slash:
				table.add_row()
			elif name in ("td", "th") and not slash:
				table.add_cell(attributes)
		out.append(tag if keep else _instead_of(tag, name))
	return "".join([*out, html[position:]])


# An embedding or override of the direction takes a third of a millisecond for every character after it, up to 60 of
# them in each other, and Internet Explorer closes them only at the end of a block. Nobody needs more than two.
_MAX_EMBEDDINGS = 5
# Many lines with them in one block are slow too: 75,000 take 17 seconds.
_MAX_ALL_EMBEDDINGS = 10_000
_START_CLASS, _END_MARK = "\u202a\u202b\u202d\u202e", "\u202c"
_ALL_EMBEDDINGS_RE = re.compile("[%s%s]" % (_START_CLASS, _END_MARK))
_EMBEDDING_RE = re.compile(
	"(?P<start>[%s])|%s|\r?\n|\r|<(?=/?(?:br|hr|tr|%s)\\b)" % (_START_CLASS, _END_MARK, "|".join(sorted(BLOCKS)))
)
# 30,000 vowel marks on one letter take 9 seconds, and invisible characters in a row are as slow. The expression only
# finds what could be so many of them.
_MAX_MARKS = 20
_MANY_MARKS_RE = re.compile(r"[^\s\w!-/:-@\[-`{-~]{%d,}" % (_MAX_MARKS + 1))


# The time for some characters grows with the square of how many stand together: 1,000 tabs take half a second, 2,000
# take 2, and 4,000 take 9. 20 in each of 20,000 lines take 1.
_MAX_TABS = 20
# So it is with letters of some scripts, if no line ends between them: 4,000 of N'Ko or Tibetan take 10 to 20
# seconds. These are the blocks in which a letter was slow, and those from which none was measured alone. In all others,
# the measured letters were quick: Latin, Greek, Cyrillic, Hebrew, Arabic, the scripts of India, Thai, Burmese, Khmer,
# Chinese, Japanese, Korean, and emojis. A space is not enough: 20,000 letters of Mongolian in words of 100 take 38
# seconds, in lines of 100 4, and in lines of 50 1.
_MAX_UNBROKEN = 50
_SLOW_CLASS = (
	"\u0780-\u07ff\u0f00-\u0fff\u10a0-\u167f\u1681-\u177f\u1800-\u1fff\u2010-\u2027\u2030-\u205e\u2070-\u2125"
	"\U00010a80-\U0001efff"
)
_SLOW_RE = re.compile("[%s]" % _SLOW_CLASS)
# In these, the form of a letter depends on others, and 10,000 letters take up to 2 seconds also in words of usual length.
# So there is a limit for all of them together, about 20 pages.
_MAX_SHAPED = 30_000
_SHAPED_RE = re.compile(
	"[\u07c0-\u07ff\u0f00-\u0fff\u1700-\u177f\u1800-\u18af\u1900-\u1cff\U00010a80-\U00011fff\U00013000-\U0001d3ff"
	"\U0001d800-\U0001efff]+"
)
# Tibetan has a mark after each syllable instead of spaces between words, and Internet Explorer looks for the end of the
# line at each of them again: 100,000 letters take minutes. With an invisible space after the mark, they take 4 seconds.
_SYLLABLE_MARK = "\u0f0b"
_SYLLABLE_RE = re.compile(_SYLLABLE_MARK + "(?=[\u0f00-\u0fff])")
# Nobody sees them, and no line ends there for certain.
_INVISIBLE_CLASS = "\xa0\xad\u2007\u200b-\u200f\u202a-\u202f\u2060-\u206f\ufeff"
_PIECE = "(?P<end>[\r\n])|(?P<tabs>\t+)|(?P<space>[ \u3000]+)|(?P<slow>[{0}]+)|[{1}]+|(?P<other><|[^<\r\n\t \u3000{0}{1}]+)".format(
	_SLOW_CLASS, _INVISIBLE_CLASS
)
_PIECE_RE = re.compile(_PIECE)
# nh3 writes a non-breaking space as "&nbsp;", and every other character as itself.
_PIECE_OF_HTML_RE = re.compile("(?P<end></?(?:br|hr|tr|%s)\\b[^<>]*>)|</?[a-z][^<>]*>|(?:&nbsp;)+|%s" % (
	"|".join(sorted(BLOCKS)), _PIECE.replace("(?P<end>[\r\n])", "(?P<line>[\r\n])")
))


def quick_text(text: str, is_html: bool = False) -> str:
	"""A text, or HTML from nh3, without what would make the layout stand still. The direction marks that a line
	leaves open are closed at its end, which is what they mean in a text. Letters are left out only beyond
	_MAX_SHAPED."""
	if re.search("[%s]" % _START_CLASS, text):
		# Together with <bdo>, they take four times as long as each of the two alone.
		text = _ALL_EMBEDDINGS_RE.sub("", text) if is_html and "<bdo" in text else _with_few_embeddings(text)
	text = _MANY_MARKS_RE.sub(_without_many_marks, text)
	slow = len(_SLOW_RE.findall(text))
	if slow > _MAX_SHAPED:
		text = _with_few_shaped(text)
	text = _SYLLABLE_RE.sub(_SYLLABLE_MARK + "\u200b", text)
	if text.count("\t") > _MAX_TABS or slow > _MAX_UNBROKEN:
		text = _with_breaks(text, is_html)
	return text


def _with_few_shaped(text: str) -> str:
	left = _MAX_SHAPED

	def replace(run: re.Match) -> str:
		nonlocal left
		if left < 0:
			return ""
		found = run[0][:left]
		left -= len(run[0])
		return found if left >= 0 else found + "…"

	return _SHAPED_RE.sub(replace, text)


def _with_breaks(text: str, is_html: bool) -> str:
	"""Leave out tabs after many others with nothing to see between them, and begin a new line in very long words of
	_SLOW_CLASS."""
	tabs = unbroken = 0
	line_end = "<br>" if is_html else "\n"

	def replace(piece: re.Match) -> str:
		nonlocal tabs, unbroken, line_end
		found, kind = piece[0], piece.lastgroup
		if kind == "tabs":
			found = found[: _MAX_TABS - tabs]
			tabs += len(found)
		elif kind in ("end", "line"):
			tabs = unbroken = 0
			if found.startswith(("<pre", "</pre")):
				line_end = "\n" if found[1] == "p" else "<br>"
		elif kind == "space":
			unbroken = 0
		elif kind == "other":
			if not found.isspace():  # such as an em space
				tabs = 0
		elif kind == "slow":
			tabs = 0
			parts = []
			while len(found) > _MAX_UNBROKEN - unbroken:
				place = _MAX_UNBROKEN - unbroken
				while place < len(found) and category(found[place])[0] == "M":  # it belongs to the letter before it
					place += 1
				parts.append(found[:place])
				found = found[place:]
				unbroken = 0
			unbroken = 0 if found.endswith(_SYLLABLE_MARK) else unbroken + len(found)
			found = line_end.join([*parts, found])
		return found

	return (_PIECE_OF_HTML_RE if is_html else _PIECE_RE).sub(replace, text)


def _with_few_embeddings(text: str) -> str:
	count = opened = left_out = 0

	def replace(match: re.Match) -> str:
		nonlocal count, opened, left_out
		found = match[0]
		if match["start"]:
			if opened == _MAX_EMBEDDINGS or count == _MAX_ALL_EMBEDDINGS:
				left_out += 1
				return ""
			count += 1
			opened += 1
		elif found == _END_MARK:
			if left_out:
				left_out -= 1
				return ""
			opened = max(opened - 1, 0)
		else:
			found = _END_MARK * opened + found
			opened = left_out = 0
		return found

	return _EMBEDDING_RE.sub(replace, text)


def _without_many_marks(run: re.Match) -> str:
	kept = []
	marks = 0
	for character in run[0]:
		marks = marks + 1 if category(character) in ("Mn", "Mc", "Me", "Cf") else 0
		if marks <= _MAX_MARKS:
			kept.append(character)
	return "".join(kept)
