# -*- coding: UTF-8 -*-
# Keycubes - what the window of "Ask AI" shows, without wx: the texts of a conversation as HTML and as plain
# text, and the empty page they are added to.
#
# SECURITY: questions, answers and documents are untrusted. They get into the page only as a Piece, whose
# HTML has been cleaned by without_loaded_content(). The script of the page is ours, and the only one.

from __future__ import annotations

import json
from dataclasses import dataclass
from html import escape

from .actions.builtins._ai import question_text, turn_texts
from .actions.builtins._html import (
	document_language,
	for_page,
	looks_like_html,
	markdown_to_html,
	without_loaded_content,
)
from .actions.builtins._html_layout import quick_text
from .actions.builtins.web_page import plain_text

# A longer question is not a heading that anyone wants to hear. It begins the heading, and follows it in full.
_MAX_HEADING = 100


@dataclass(frozen=True)
class Piece:
	"""A part of a conversation, ready to be shown: a question with its answer, or the text it is about."""

	#: For the page. Safe to show.
	html: str
	#: What to read in the text field.
	text: str
	#: What stands above it in the text field.
	above: str = ""


def _block(html: str, language: str = "") -> str:
	lang = ' lang="%s"' % escape(language) if language else ""
	return "<div%s>%s</div>" % (lang, html)


def turn_piece(question: str, answer: str) -> Piece:
	"""A question as a heading, and the answer. Takes time: call it outside of the main thread."""
	above, below = turn_texts(question, answer)
	question = quick_text(question_text(question))
	heading = question.partition("\n")[0].strip()
	if len(heading) > _MAX_HEADING:
		heading = heading[:_MAX_HEADING].rpartition(" ")[0] or heading[:_MAX_HEADING]
	shortened = heading != question
	html = "<h1>%s</h1>" % escape(heading + ("…" if shortened else ""))
	if shortened:
		html += "<blockquote>%s</blockquote>" % escape(question).replace("\n", "<br>")
	# The headings of the answer are below the question, so the key 1 goes from question to question.
	html = for_page(html) + for_page(
		_block(without_loaded_content(markdown_to_html(answer, keep_lines=True))), lower_headings=True
	)
	return Piece(html, below, above)


def text_to_read(text: str) -> tuple[str, Piece]:
	"""What the model gets of a text that a conversation is about, and what the user gets.

	Both get the same. HTML goes to the model as HTML, because the structure of a table is lost in plain text,
	but only what the user sees: without comments and scripts. Takes time: call it outside of the main thread."""
	if looks_like_html(text):
		html = without_loaded_content(text)
		return html, Piece(for_page(_block(html, document_language(text))), plain_text(html))
	html = without_loaded_content(markdown_to_html(text, keep_lines=True))
	return text, Piece(for_page(_block(html)), text.strip())


def clean_piece(content: str, is_html: bool) -> Piece:
	"""A text, or HTML from without_loaded_content(), as it is."""
	if is_html:
		return Piece(for_page(_block(content)), plain_text(content))
	return Piece(for_page("<pre>%s</pre>" % escape(content)), content)


# The page is loaded once, and without any content. addPiece() then adds to it. NVDA notices the change, reads
# only the new part into its copy of the page, and leaves the reading position where it is. Loading the page
# again would lose the position, and NVDA would begin to read it from the start.
# The browser is Internet Explorer in the mode of version 8, as in NVDA's own windows, so the script is old-fashioned.
# Colours are those of the system. With a high contrast theme, Windows replaces them by itself.
_PAGE = """<!doctype html>
<html>
<head>
<meta http-equiv="X-UA-Compatible" content="IE=edge">
<meta charset="utf-8">
<title>{title}</title>
<style>
html {{ background: window; color: windowtext; }}
body {{ margin: 0.75em 1em; font-family: "Segoe UI", Tahoma, sans-serif; line-height: 1.5; word-wrap: break-word; }}
h1, h2, h3, h4, h5, h6 {{ margin: 1em 0 0.4em; line-height: 1.3; }}
h1 {{ font-size: 1.35em; }}
h2 {{ font-size: 1.2em; }}
h3 {{ font-size: 1.1em; }}
h4, h5, h6 {{ font-size: 1em; }}
p, ul, ol, dl, pre, blockquote, table {{ margin: 0 0 0.75em; }}
ul, ol {{ padding: 0 2em; }}
li p {{ margin-bottom: 0.25em; }}
blockquote {{ margin-left: 0; margin-right: 0; padding: 0 0.75em; border: solid graytext; border-width: 0 0.2em; }}
pre, code {{ font-family: Consolas, monospace; }}
pre {{ white-space: pre-wrap; padding: 0.5em 0.75em; border: 1px solid graytext; }}
table {{ border-collapse: collapse; }}
th, td {{ border: 1px solid graytext; padding: 0.25em 0.6em; vertical-align: top; }}
a:focus {{ outline: 2px solid highlight; background: highlight; color: highlighttext; }}
.piece *:first-child {{ margin-top: 0; }}
.next {{ margin-top: 1.25em; padding-top: 0.75em; border-top: 1px solid graytext; }}
</style>
<script>
var pieces = 0;
function addPiece(html, reveal) {{
	var piece = document.createElement("div");
	piece.className = pieces++ ? "piece next" : "piece";
	piece.innerHTML = html;
	document.body.appendChild(piece);
	if (reveal) piece.scrollIntoView(true);
}}
</script>
</head>
<body>
<script>document.body.style.fontSize = {size} * screen.logicalXDPI / screen.deviceXDPI + "px";</script>
</body>
</html>"""


def empty_page(title: str, font_size: int) -> str:
	"""The page before anything is in it. ``font_size`` is in pixels of the screen."""
	return _PAGE.format(title=escape(title), size=font_size)


def script_to_add(piece: Piece, reveal: bool) -> str:
	"""The script that adds a piece at the end of the page. ``reveal`` scrolls to its start."""
	return "addPiece(%s, %s)" % (json.dumps(piece.html), json.dumps(reveal))
