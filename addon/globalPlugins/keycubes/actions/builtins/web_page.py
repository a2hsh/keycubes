# -*- coding: UTF-8 -*-
# Keycubes - built-in action: fetch a web page and extract its title / links /
# image URLs / plain text.
#
# The page is read with a real parser. Regular expressions that search a whole page take
# minutes on some input, and Python cannot switch threads during a search, so NVDA itself
# would stop responding. For the same reason a page is handled in small pieces throughout:
# every single call into re or str is kept to a limited amount of text.

from __future__ import annotations

import re
import urllib.parse
from html import unescape
from html.parser import HTMLParser
from typing import Callable

from ..base import Field, KeycubesAction
from ..registry import register
from ...translation import _
from ._util import empty_field, unknown_choice
from ._web import fetch, request_timeout, timeout_field, too_large

MODES = [
	# Translators: web-page mode: the page title.
	("title", _("Page title")),
	# Translators: web-page mode: the meta description.
	("description", _("Meta description")),
	# Translators: web-page mode: all link URLs.
	("links", _("Link URLs")),
	# Translators: web-page mode: all image URLs.
	("images", _("Image URLs")),
	# Translators: web-page mode: the visible text (tags stripped).
	("text", _("Plain text")),
]

# Elements whose content is not text of the page.
_HIDDEN = {"script", "style", "noscript", "template", "title"}
# Elements that continue the line they are in. All others start a new one.
_INLINE = {
	"a", "abbr", "acronym", "b", "bdi", "bdo", "big", "button", "cite", "code", "data", "del", "dfn", "em",
	"font", "i", "img", "input", "ins", "kbd", "label", "mark", "meter", "output", "progress", "q", "rp",
	"rt", "ruby", "s", "samp", "small", "span", "strike", "strong", "sub", "sup", "time", "tt", "u", "var",
	"wbr",
}  # fmt: skip
# Cells of one table row stay on one line, separated by a space.
_CELLS = {"td", "th"}
_FEED_SIZE = 16384
# A tag, comment or declaration longer than this is skipped. The parser reads an unfinished
# one from its start again whenever more text arrives. Real pages only have tags of this
# size to embed a picture in its own address.
_MAX_MARKUP = 65536
# Longer than any character reference or the start of any end tag.
_MAX_TAIL = 40
# Where character references count: normal content, and these elements of plain text.
_WITH_REFERENCES = {None, "textarea", "title"}
# No server accepts an address of this length. As the base of many short links it would
# fill the memory.
_MAX_BASE_URL = 2048
# The links of a page are longer than in its source once they are complete addresses.
_MAX_ADDRESSES_SIZE = 10 * 1024 * 1024

# The addresses worth collecting. Others, such as those of files and of programs that Windows starts for a
# "search-ms:" address, are of no use outside of the page, and it could be harmful to open them.
_LINK_SCHEMES = ("http", "https", "mailto")
_IMAGE_SCHEMES = ("http", "https", "data")

_TAG_STOP_RE = re.compile("[>=]")
_COMMENT_END_RE = re.compile("--!?>")
_SPACE_RE = re.compile(r"\s+")


class _Page(HTMLParser):
	"""Collects everything the action can return from a page."""

	def __init__(self, url: str) -> None:
		super().__init__(convert_charrefs=True)
		self.title = ""
		self.description = ""
		self._base = url
		self._links: dict[str, None] = {}  # used as an ordered set
		self._images: dict[str, None] = {}
		self._addresses_size = 0
		self._text: list[str] = []  # finished text
		self._new_text: list[str] = []  # not yet added to it
		self._new_text_size = 0
		self._hidden = ""  # the hidden element being read
		self._title_done = False

	# -- results -----------------------------------------------------------
	@property
	def links(self) -> str:
		return "\n".join(self._links)

	@property
	def images(self) -> str:
		return "\n".join(self._images)

	@property
	def text(self) -> str:
		self._finish_text()
		return "".join(self._text).strip()

	# -- feeding -----------------------------------------------------------
	def read(self, text: str, check_cancelled: Callable[[], None]) -> None:
		"""Parse a whole page. ``check_cancelled`` is called all the time, and may raise."""
		position = 0
		while position < len(text):
			check_cancelled()
			self.feed(text[position : position + _FEED_SIZE])
			position = min(position + _FEED_SIZE, len(text))
			if len(self.rawdata) > _MAX_MARKUP:
				position = self._skip(text, position - len(self.rawdata), check_cancelled)
		self.close()

	def feed(self, data):
		# As in earlier Python versions. Later ones may hold text back outside of rawdata,
		# where read() would not see it.
		self.rawdata += data
		self.goahead(0)

	def _skip(self, text: str, start: int, check_cancelled: Callable[[], None]) -> int:
		"""Drop what the parser cannot finish, which begins at ``start``. Returns where to
		continue."""
		pending, self.rawdata = self.rawdata, ""
		if self.cdata_elem or not pending.startswith("<"):
			# Long text, such as a script. The last characters may be the start of its end
			# tag or of a character reference.
			tail = len(pending) - _MAX_TAIL
			end = max(pending.rfind("<", tail), pending.rfind("&", tail))
			if end > 0:
				pending = pending[:end]
			self.handle_data(unescape(pending) if self.cdata_elem in _WITH_REFERENCES else pending)
			return start + len(pending)
		if pending.startswith("<!--"):
			return _find(_COMMENT_END_RE, text, start + 4, check_cancelled, overlap=3)
		if pending.startswith("<![CDATA["):
			end = text.find("]]>", start)
			return len(text) if end < 0 else end + 3
		if pending.startswith(("<!", "<?")):
			return text.find(">", start) + 1 or len(text)
		while True:
			start = _find(_TAG_STOP_RE, text, start, check_cancelled)
			if start == len(text) or text[start - 1] == ">":
				return start
			# After "=", a value in quotes may contain ">".
			while text[start : start + 1].isspace():
				start += 1
			if (quote := text[start : start + 1]) in ('"', "'"):
				start = text.find(quote, start + 1) + 1 or len(text)

	# -- parser events -----------------------------------------------------
	def handle_starttag(self, tag, attrs):
		values = {name: value or "" for name, value in reversed(attrs)}  # the first one counts
		if tag == "base" and values.get("href"):
			base = self._resolve(values["href"])
			if base and len(base) <= _MAX_BASE_URL:
				self._base = base
		elif tag == "meta" and values.get("name", "").strip().lower() == "description":
			self.description = self.description or " ".join(values.get("content", "").split())
		elif tag in ("a", "area"):
			self._add(self._links, values.get("href", ""), _LINK_SCHEMES)
		elif tag == "img":
			self._add(self._images, values.get("src", ""), _IMAGE_SCHEMES)
		if not self._hidden and tag in _HIDDEN:
			self._hidden = tag
		self._separate(tag)

	def handle_startendtag(self, tag, attrs):
		self.handle_starttag(tag, attrs)  # "<p/>" is only a start tag in HTML

	def handle_endtag(self, tag):
		if tag == self._hidden:
			self._hidden = ""
			self._title_done = self._title_done or tag == "title"
		self._separate(tag)

	def handle_data(self, data):
		if not self._hidden:
			# A line break in the source is only a space.
			self._add_text(data.replace("\n", " "))
		elif self._hidden == "title" and not self._title_done and len(self.title) < _MAX_MARKUP:
			self.title += data

	# -- helpers -----------------------------------------------------------
	def _separate(self, tag: str) -> None:
		if tag in _CELLS:
			self._add_text(" ")
		elif tag not in _INLINE and tag not in _HIDDEN:
			self._add_text("\n")

	def _add_text(self, text: str) -> None:
		self._new_text.append(text)
		self._new_text_size += len(text)
		if self._new_text_size > _MAX_MARKUP:
			self._finish_text()

	def _finish_text(self) -> None:
		"""Reduce every run of white space in the new text to one line break or space."""
		text = "".join(self._new_text)
		text = _SPACE_RE.sub(lambda match: "\n" if "\n" in match.group() else " ", text)
		# White space at the end may continue in the text that follows.
		end = text[-1:] if text[-1:].isspace() else ""
		self._text.append(text[: len(text) - len(end)])
		self._new_text, self._new_text_size = [end], len(end)

	def _resolve(self, address: str) -> str:
		try:
			return urllib.parse.urljoin(self._base, address.strip())
		except ValueError:
			return ""

	def _add(self, found: dict, address: str, schemes: tuple) -> None:
		"""Record an address in full, so a later action can open it, if it has one of ``schemes``. Links
		within the page lead nowhere outside of it."""
		if address.strip() and not address.lstrip().startswith("#"):
			address = self._resolve(address)
			if address.partition(":")[0].lower() in schemes and address not in found:
				found[address] = None
				self._addresses_size += len(address)
				if self._addresses_size > _MAX_ADDRESSES_SIZE:
					raise too_large(_MAX_ADDRESSES_SIZE)


def plain_text(html: str) -> str:
	"""The text of a page, with one line for each block or row of a table."""
	page = _Page("")
	page.read(html, lambda: None)
	return page.text


def _find(pattern: re.Pattern, text: str, start: int, check_cancelled, overlap: int = 0) -> int:
	"""The end of the next match of ``pattern``, or of the text. ``overlap`` is the length of
	the longest match minus one."""
	while start < len(text):
		check_cancelled()
		match = pattern.search(text, start, start + _MAX_MARKUP)
		if match:
			return match.end()
		start += _MAX_MARKUP - overlap
	return len(text)


class WebPageAction(KeycubesAction):
	id = "webPage"
	# Translators: the action-picker category for web actions.
	category = _("Web")
	# Translators: display name of the web-page extraction action.
	displayName = _("Get from web page")
	consumesInput = True
	producesOutput = True
	mainField = "url"
	fields = [
		# Translators: the URL field of the web-page action.
		Field("url", _("&URL"), "text", optional=False),
		# Translators: the mode field of the web-page action.
		Field("mode", _("&Mode"), "choice", choices=MODES, default="title", optional=False),
		timeout_field(),
	]
	summaryTemplate = "{url}"

	def run(self, ctx, params, input):
		url = (input if input else ctx.interpolate(params.get("url", ""))).strip()
		if not url:
			raise empty_field(self, "url")
		mode = params.get("mode", "title")
		if mode not in dict(MODES):
			raise unknown_choice(mode)
		response = fetch(ctx, url, timeout=request_timeout(ctx, params), private=[input])
		page = _Page(response.url)
		page.read(response.text(), ctx.check_cancelled)
		return " ".join(page.title.split()) if mode == "title" else getattr(page, mode)


register(WebPageAction)
