# -*- coding: UTF-8 -*-
# Keycubes - shared helper: HTML that NVDA may show in a window, and HTML from Markdown (not an action).
#
# What is shown comes from web pages, files and AI models, so it is untrusted. Everything passes through
# without_loaded_content(). It takes time with a long text: call these functions outside of the main thread.

from __future__ import annotations

import html as html_module
import re
from unicodedata import bidirectional

from ._html_layout import BLOCKS, TAG_RE, limited, quick_text

#: A picture in what nh3 returns.
_PICTURE_RE = re.compile(r'<img(?: alt="([^"]*)")?>')
_WEB_LINK_RE = re.compile(r"(?:https?://|mailto:)", re.IGNORECASE)
_HEAD_END_RE = re.compile(r"</head\s*>", re.IGNORECASE)


# ---------------------------------------------------------------------------
# HTML
# ---------------------------------------------------------------------------
def is_web_link(address: str) -> bool:
	"""Whether an address is that of a web page or an e-mail address, and may be opened from a text that
	someone else wrote. Others could be files on this computer, or start a program."""
	return _WEB_LINK_RE.match(address) is not None


def without_loaded_content(html: str) -> str:
	"""Clean HTML so that the window loads nothing from the internet, which would tell its author who
	reads it, and when. NVDA's own cleaning already removes scripts, styles, frames, sound and video, but
	leaves pictures. Here, their alternative text takes their place.

	Links stay if is_web_link() allows them: NVDA 2026.1 opens the others like the Run dialog does. The head of
	a whole page goes, or its title would be a part of the text. What would end or stall NVDA goes too, see
	_html_layout.py."""
	import nh3  # NVDA comes with it

	def only_web_links(_tag: str, name: str, value: str) -> str | None:
		return value if name != "href" or is_web_link(value) else None

	if _cleaning_would_take_long(html):
		return _without_structure(html)
	if head := _HEAD_END_RE.search(html):
		html = html[head.end() :]
	# The size of a line says nothing, and can be anything.
	html = nh3.clean(html, attributes={**nh3.ALLOWED_ATTRIBUTES, "img": {"alt"}, "hr": set()})
	html = _PICTURE_RE.sub(lambda match: (match[1] or "").replace("<", "&lt;"), html)
	# Again, because the texts now stand in another place. Many short descriptions can be one long text there.
	if _cleaning_would_take_long(html):
		return _without_structure(html)
	html = nh3.clean(html, tags=nh3.ALLOWED_TAGS - {"img"}, attribute_filter=only_web_links)
	return quick_text(limited(html), is_html=True)


def _without_structure(html: str) -> str:
	from .web_page import plain_text

	return quick_text(html_module.escape(plain_text(html)).replace("\n", "<br>"), is_html=True)


# All but those that have no end, or whose end can be left out: many of them say nothing about the depth.
_NESTING_TAG_RE = re.compile(
	r"<(/?)(?!(?:area|base|br|col|colgroup|dd|dt|hr|img|input|li|link|meta|option|p|rp|rt|source|wbr)\b)([a-z][a-z0-9]*)",
	re.IGNORECASE,
)
_MAX_OPEN = 500
_TABLE_PLACES = {"tbody", "td", "tfoot", "th", "thead", "tr"}
# An end tag in a cell does not end what is outside of the table.
_BARRIERS = {"table", "td", "th", "caption", "template", "svg", "math", "object"}
_SLOW_CHARACTERS_RE = re.compile("[&\x80-\xbf]+")
_MAX_SLOW_CHARACTERS = 100_000


def _cleaning_would_take_long(html: str) -> bool:
	"""Whether nh3 would need minutes or hours, in which the workflow cannot be stopped. Its time grows with the
	square of the depth, and with that of the number of "&" and some other characters in one text."""
	opened: list[str] = []
	for tag in _NESTING_TAG_RE.finditer(html):
		name = tag[2].lower()
		if name in _TABLE_PLACES:
			while opened and opened[-1] != "table":
				opened.pop()  # the cell before it is over
			if name in _BARRIERS and not tag[1]:
				opened.append(name)
		elif not tag[1]:
			opened.append(name)
			if len(opened) > _MAX_OPEN:
				return True
		else:
			for place in range(len(opened) - 1, -1, -1):
				if opened[place] == name:
					del opened[place:]
					break
				if opened[place] in _BARRIERS and name != "table":
					break
	return any(
		len(text) > _MAX_SLOW_CHARACTERS
		and sum(map(len, _SLOW_CHARACTERS_RE.findall(text))) > _MAX_SLOW_CHARACTERS
		for text in html.split("<")
	)


_HTML_START_RE = re.compile(r"\ufeff?\s*<(?:!doctype\s|!--|\?xml\s|[a-z][a-z0-9]*[\s/>])", re.IGNORECASE)
_LANGUAGE_RE = re.compile(r"<html\s(?:[^<>]*?\s)?lang\s*=\s*[\"']?([a-z]{2,3}(?:-[a-z0-9]{2,8})*)", re.IGNORECASE)
_START_SIZE = 4096


def looks_like_html(text: str) -> bool:
	"""Whether a text begins with a tag, a comment or a document type."""
	return _HTML_START_RE.match(text) is not None and "</" in text


def document_language(html: str) -> str:
	"""The language that a whole page says it is in, or ""."""
	found = _LANGUAGE_RE.search(html[:_START_SIZE])
	return found[1] if found else ""


_ENTITY_RE = re.compile(r"&#?\w+;")
_HEADING_RE = re.compile("h[1-6]")
# NVDA shows pages in a mode of Internet Explorer that does not know the elements of HTML 5, and loses the structure
# of what is in them.
_REPLACED_TAGS = {
	**dict.fromkeys(
		("article", "aside", "details", "figcaption", "figure", "footer", "header", "hgroup", "nav", "summary"), "div"
	),
	**dict.fromkeys(("bdi", "data", "mark", "time"), "span"),
}


def _direction(text: str) -> str:
	"""The direction of the first letter that has one, as dir="auto" would choose it, or ""."""
	for character in _ENTITY_RE.sub("", text):
		kind = bidirectional(character)
		if kind == "L":
			return "ltr"
		if kind in ("R", "AL"):
			return "rtl"
	return ""


def for_page(html: str, lower_headings: bool = False) -> str:
	"""Prepare HTML from without_loaded_content() for the page of a conversation.

	Every block gets the direction of its text. Internet Explorer does not support dir="auto". A block without
	letters keeps the direction of the block around it. ``lower_headings`` makes every heading one level lower."""
	out: list[str] = []
	# The places in ``out`` of the blocks that are open. All of them up to ``decided`` have their direction:
	# the first letter decides for every block around it.
	opened: list[int] = []
	decided = 0
	position = 0

	def add_text(text: str) -> None:
		nonlocal decided
		if decided < len(opened) and (direction := _direction(text)):
			for place in opened[decided:]:
				out[place] = '%s dir="%s">' % (out[place][:-1], direction)
			decided = len(opened)
		out.append(text)

	for tag in TAG_RE.finditer(html):
		add_text(html[position : tag.start()])
		position = tag.end()
		slash, name, attributes = tag.groups()
		name = _REPLACED_TAGS.get(name, name)
		if lower_headings and _HEADING_RE.fullmatch(name):
			name = "h%d" % min(int(name[1]) + 1, 6)
		if name in BLOCKS:
			if not slash:
				opened.append(len(out))
			elif opened:
				opened.pop()
				decided = min(decided, len(opened))
		out.append("<%s%s%s>" % (slash, name, attributes))
	add_text(html[position:])
	return "".join(out)


# ---------------------------------------------------------------------------
# Markdown
# ---------------------------------------------------------------------------
_EXTENSIONS = ("tables", "fenced_code", "sane_lists")

_COMPLETE_RE = re.compile(r"`[^`\n]+`|\[[^\[\]\n]*\]\([^()\n]*\)|<[^<>\n]*>")
_MAX_UNFINISHED = 1000


def _would_take_long(text: str) -> bool:
	"""Whether a text is made of so many beginnings of links, code or tags that Python-Markdown would take
	minutes. Some of its regular expressions would also stop all threads of NVDA meanwhile."""
	rest = _COMPLETE_RE.sub("", text)
	return (
		any(sum(map(block.count, "[`")) > _MAX_UNFINISHED for block in rest.split("\n\n"))
		or rest.count("<") > _MAX_UNFINISHED
		or rest.count("```") + rest.count("~~~") > _MAX_UNFINISHED
	)


def markdown_to_html(text: str, keep_lines: bool = False) -> str:
	"""Convert Markdown, as people and AI models write it. The result is not clean yet.

	``keep_lines`` makes every line break of the text a line break of the page. In Markdown, it is a space."""
	import markdown  # NVDA comes with it

	if _would_take_long(text):
		return "<p>" + html_module.escape(text).replace("\n", "<br>\n") + "</p>"
	extensions = (*_EXTENSIONS, "nl2br") if keep_lines else _EXTENSIONS
	return markdown.markdown(_for_python_markdown(text), extensions=["markdown.extensions." + n for n in extensions])


_ITEM_RE = re.compile(r"([-*+]|\d{1,9}[.)])[ ]+(?=\S)")
_RULE_RE = re.compile(r"(?:[-*_] *){3,}")
_FENCE_RE = re.compile(r"(`{3,}|~{3,})")
_TABLE_LINE_RE = re.compile(r"\|? *:?-+:? *(?:\| *:?-+:? *)*\|?")
_LEVEL = " " * 4


def _for_python_markdown(text: str) -> str:
	"""Python-Markdown follows the original rules of Markdown: a list or a table needs a blank line before it, a
	list in a list four spaces, and there are no blocks of code in lists between "```" lines. Today's writers,
	and all AI models, are used to more relaxed rules. Write the text in the strict form."""
	lines = text.expandtabs(4).splitlines()
	out: list[str] = []
	items: list[int] = []  # the indentation of the item the line is in, and of those around it
	numbered = None  # whether the outermost list has numbers, until it is over
	fence = ""  # what began the block of code the line is in
	fence_indent = 0
	in_item = ""  # the new indentation of the block, if it is in a list

	def blank_line() -> None:
		if out and out[-1].strip():
			out.append("")

	for number, line in enumerate(lines):
		content = line.strip()
		indent = len(line) - len(line.lstrip())
		if fence:
			if content.startswith(fence) and not content.strip(fence[0]):
				fence = ""
				if in_item:
					blank_line()
				else:
					out.append(content)
			else:
				out.append(in_item + line[min(indent, fence_indent) :])
			continue
		after_blank = not (out and out[-1].strip())
		if not content:
			out.append("")
			continue
		if items and after_blank and indent < items[0] + 2 and not _ITEM_RE.match(content):
			items.clear()  # the list is over
			numbered = None
		item = _ITEM_RE.match(content) if (items or indent < 4) and not _RULE_RE.fullmatch(content) else None
		if item or items and after_blank:
			while items and indent < items[-1] + 2:
				items.pop()
		if item:
			if not items:
				if numbered is not item[1][0].isdigit():
					blank_line()
				numbered = item[1][0].isdigit()
			out.append(_LEVEL * len(items) + item[1].replace(")", ".") + " " + content[item.end() :])
			items.append(indent)
		elif begin := _FENCE_RE.match(content):
			fence, fence_indent = begin[1], indent
			in_item = _LEVEL * (len(items) + 1) if items else ""
			if in_item:
				blank_line()
			else:
				out.append(content)
		elif items:
			out.append(_LEVEL * len(items) + content)
		else:
			following = lines[number + 1].strip() if number + 1 < len(lines) else ""
			if "|" in content and "|" in following and _TABLE_LINE_RE.fullmatch(following):
				blank_line()
			out.append(line)
	return "\n".join(out)
