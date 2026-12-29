# -*- coding: UTF-8 -*-
# Keycubes - parts of the user guide for the Help button and F1, without wx.
#
# They come from the help page that the build makes of the guide, readme.html, in the language of NVDA or in
# English. So nothing is written twice, and a link leads to the same place in the whole page. The page is read when
# somebody asks for a part of it for the first time, not when NVDA starts.

from __future__ import annotations

import re
from dataclasses import dataclass
from functools import lru_cache
from html import escape, unescape
from pathlib import Path
from typing import Optional
from urllib.parse import quote

from logHandler import log

from . import temp_files
from .actions.builtins._html import for_page, markdown_to_html, without_loaded_content
from .actions.builtins._util import open_with_windows
from .actions.builtins.web_page import plain_text
from .actions.registry import is_built_in
from .conversation_page import Piece
from .translation import _, language

#: The chapters and sections that explain something other than an action, by the anchors of the English guide.
#: Translations have the same ones.
CATEGORY_SETTINGS = "category-settings"
WORKFLOW_SETTINGS = "workflow-settings"
WORKFLOW_INPUT = "workflow-input"

#: What the address of a link to another place in the guide begins with, before the anchor. Internet Explorer opens
#: no links to files from a page like that of the window, and does not even say that somebody pressed one.
LINK = "guide:"

# The folder doc of the add-on. This is right after dev.sh too. In the scratchpad there is none.
_DOC = Path(__file__).parents[2] / "doc"
_PAGE_NAME = "readme.html"
_ACTION_LEVEL = 4

_HTML_TAG_RE = re.compile(r'<html lang="([\w-]+)" dir="(\w+)">')
_HEADING_RE = re.compile(r'<h([1-6]) id="([^"]+)">(.*?)</h\1>')
_ANY_HEADING_RE = re.compile(r"(</?h)([1-6])")
_TAG_RE = re.compile(r"<[^<>]+>")


@dataclass(frozen=True)
class Section:
	"""A part of the guide, or what an action of another add-on says about itself."""

	title: str
	content: Piece
	#: The place in the whole guide, for open_in_browser(), or "".
	anchor: str = ""


@dataclass(frozen=True)
class _Heading:
	level: int
	anchor: str
	title: str
	start: int
	end: int


class _Guide:
	"""The help page in one language."""

	def __init__(self, path: Path) -> None:
		self._html = path.read_text(encoding="utf-8")
		self.address = path.as_uri()
		self._headings = [
			_Heading(int(found[1]), found[2], unescape(_TAG_RE.sub("", found[3])), found.start(), found.end())
			for found in _HEADING_RE.finditer(self._html)
		]
		page = _HTML_TAG_RE.search(self._html)
		self._language, self._direction = page.groups() if page else ("en", "ltr")

	def at(self, anchor: str) -> Optional[Section]:
		return next((self._section(heading) for heading in self._headings if heading.anchor == anchor), None)

	def about(self, name: str) -> Optional[Section]:
		"""The section of the action with this name. If the program is translated and the guide is not, its headings
		are the English names. What is not in the catalogue, such as an Arabic heading, stays the same in ``_``."""
		for heading in self._headings:
			if heading.level == _ACTION_LEVEL and name in (heading.title, _(heading.title)):
				return self._section(heading)
		return None

	def _section(self, heading: _Heading) -> Section:
		after = self._headings[self._headings.index(heading) + 1 :]
		end = next((other.start for other in after if other.level <= heading.level), self._html.rfind("</body>"))
		# The title of the window is the heading itself, so what is below it starts at level 1.
		html = _ANY_HEADING_RE.sub(
			lambda found: "%s%d" % (found[1], int(found[2]) - heading.level), self._html[heading.end : end].strip()
		)
		html = html.replace('href="#', 'href="' + LINK).replace("<pre>", '<pre dir="ltr">')
		return Section(
			heading.title,
			Piece('<div lang="%s" dir="%s">%s</div>' % (self._language, self._direction, html), plain_text(html)),
			heading.anchor,
		)


@lru_cache(maxsize=1)
def _load(path: Path, _modified: float) -> _Guide:
	return _Guide(path)


def _guide() -> Optional[_Guide]:
	name = language()
	for folder in (name, name.partition("_")[0], "en"):
		path = _DOC / folder / _PAGE_NAME
		try:
			return _load(path, path.stat().st_mtime)
		except OSError:
			continue
	return None


def section_at(anchor: str) -> Optional[Section]:
	"""The chapter or section of the guide with this anchor, or None if there is no guide."""
	guide = _guide()
	return guide.at(anchor) if guide else None


def about_workflow(description: str) -> Optional[Section]:
	"""The settings of a workflow, below its ``description`` if it has one. That can be by a stranger, so it is plain text
	in a quotation, where it cannot pass for a part of the guide."""
	section = section_at(WORKFLOW_SETTINGS)
	if not description:
		return section
	# Translators: a heading in the window that explains a workflow: what its author wrote about it. Below it, there is
	# the general help.
	heading = _("Description of this workflow")
	html = "<h1>%s</h1><blockquote>%s</blockquote>" % (escape(heading), escape(description).replace("\n", "<br>"))
	html, text = for_page(html), heading + "\n" + re.sub("^(?=.)", "> ", description, flags=re.MULTILINE)
	if section is None:
		return Section(heading, Piece(html, text))
	html += for_page("<h1>%s</h1>" % escape(section.title)) + section.content.html
	return Section(section.title, Piece(html, "\n\n".join((text, section.title, section.content.text))), section.anchor)


def about_action(action_type, holder=None) -> Optional[Section]:
	"""What there is to know about a kind of action, or None: its section of the guide, or the ``description`` of an
	action of another add-on. ``holder`` is the kind that stands in if there is nothing, for the items of actions such
	as Ask several questions. Both can be None, for an action whose add-on is missing."""
	return _about(action_type) or _about(holder)


def _about(action_type) -> Optional[Section]:
	if is_built_in(action_type):
		guide = _guide()
		return guide.about(action_type.displayName) if guide else None
	try:
		description = str(getattr(action_type, "description", "") or "").strip()
		if not description:
			return None
		html = without_loaded_content(markdown_to_html(description))
	except Exception:
		log.error("Keycubes: the description of %r failed" % action_type.id, exc_info=True)
		return None
	return Section(action_type.displayName, Piece(for_page(html), plain_text(html)))


def open_in_browser(anchor: str = "") -> None:
	"""Open the whole guide at the place that a Section, or a link in one, leads to, or at its beginning. Raises
	RuntimeError with a message for the user."""
	guide = _guide()
	if guide is None:  # in the scratchpad, or if its file has gone
		log.error("Keycubes: there is no user guide in %s" % _DOC)
		raise RuntimeError(_failed())
	# Windows drops the part after "#" when it opens a file, so a small page leads there, as in the help of NVDA.
	page = '<!doctype html><meta charset="utf-8"><title>Keycubes</title><meta http-equiv="refresh" content="0;url=%s">'
	try:
		path = temp_files.new_path(".html", temp_files.PAGE)
		Path(path).write_text(page % (guide.address + ("#" + quote(anchor) if anchor else "")), encoding="utf-8")
	except OSError:
		log.error("Keycubes: could not open the guide", exc_info=True)
		raise RuntimeError(_failed()) from None
	open_with_windows(path)


def _failed() -> str:
	# Translators: error when the user guide could not be opened in the browser.
	return _("The user guide could not be opened. The NVDA log has the details.")
