"""What the page of a conversation shows: cleaned HTML, Markdown as people write it, directions, and long questions."""

import json
import re
import time

import pytest
from keycubes_helpers import at_most

pytest.importorskip("nh3")
pytest.importorskip("markdown")


@pytest.fixture
def html(engine):
	from keycubes.actions.builtins import _html

	return _html


@pytest.fixture
def page(engine):
	from keycubes import conversation_page

	return conversation_page


def _flat(html):
	return re.sub(r"\s*\n\s*", "", html)


@pytest.mark.parametrize(
	("text", "expected"),
	[
		("Here:\n- a\n- b\n  - c", "<p>Here:</p><ul><li>a</li><li>b<ul><li>c</li></ul></li></ul>"),
		("*   a\n    *   b", "<ul><li>a<ul><li>b</li></ul></li></ul>"),
		("1. a\n   - b\n2) c", "<ol><li>a<ul><li>b</li></ul></li><li>c</li></ol>"),
		("- a\n1. b", "<ul><li>a</li></ul><ol><li>b</li></ol>"),
		("- a\n\nend\n- b", "<ul><li>a</li></ul><p>end</p><ul><li>b</li></ul>"),
		("x\n|a|b|\n|-|:-:|\n|1|2|", "<p>x</p><table>"),
		("1. a\n   ```sh\n   - b\n     c\n   ```\n2. d", "<pre><code>- b\n  c\n</code></pre>"),
		("x\n```\n- b\n    c\n```\ny", "<pre><code>- b\n    c\n</code></pre>"),
		("a\n\n* * *\nb", "<p>a</p><hr /><p>b</p>"),
		("5 - 3\n-x", "<p>5 - 3\n-x</p>"),
	],
)
def test_markdown_as_people_write_it(html, text, expected):
	result = html.markdown_to_html(text)
	assert expected in (result if "\n" in expected else _flat(result))


def test_line_breaks(html):
	assert "<br" in html.markdown_to_html("a\nb", keep_lines=True)
	assert "<br" not in html.markdown_to_html("a\nb")


@pytest.mark.parametrize("piece", ["[", "![", "[a](", "[x][", "[](<", "`", "``a", "<a ", "<!--", "~~~a\n", "```\n", "> ", "- ", "\n- a", "*a ", "|"])
def test_no_text_takes_long(html, piece):
	"""Python-Markdown needs minutes for some of these."""
	start = time.perf_counter()
	result = html.markdown_to_html(piece * (30000 // len(piece)), keep_lines=True)
	assert result and time.perf_counter() - start < at_most(5)


def test_what_cannot_be_converted_is_shown_as_it_is(html):
	assert html.markdown_to_html("<b>\n" + "[" * 2000).startswith("<p>&lt;b&gt;<br>\n[[")


@pytest.mark.parametrize(
	("text", "expected"),
	[
		("<p>x</p>", True), ("\ufeff <!DOCTYPE html><html></html>", True), ("<!-- a --><p>x</p>", True), ("<br>x", False),
		("a <b>b</b>", False), ("<https://a.example/> </p>", False), ("# Title", False), ("<3 </p>", False), ("", False),
	],
)  # fmt: skip
def test_what_looks_like_html(html, text, expected):
	assert html.looks_like_html(text) == expected


def test_the_language_of_a_page(html):
	for text, expected in (("<!doctype html><html dir=rtl lang='ar-SA'>", "ar-SA"), ("<html lang=en>", "en"), ('<html lang="">', ""), ('<html data-lang="x">', ""), ("<p lang=fr>", "")):
		assert html.document_language(text) == expected


def test_directions(html):
	clean = html.without_loaded_content("<ul><li>1</li><li>سلام x</li><li>&amp; Hi سلام</li></ul><table><tr><td>5<td>a</table>")
	assert _flat(html.for_page(clean)) == (
		'<ul dir="rtl"><li>1</li><li dir="rtl">سلام x</li><li dir="ltr">&amp; Hi سلام</li></ul>'
		'<table dir="ltr"><tbody><tr><td>5</td><td dir="ltr">a</td></tr></tbody></table>'
	)


def test_elements_that_the_browser_does_not_know(html):
	clean = html.without_loaded_content('<section><article lang="ar"><h6>1</h6><time>2</time></article></section>')
	assert html.for_page(clean, lower_headings=True) == '<div lang="ar"><h6>1</h6><span>2</span></div>'


def test_the_title_of_a_page_is_not_in_its_text(html):
	assert html.without_loaded_content("<html><head><title>T</title></head><body><p>x</p>") == "<p>x</p>"


def test_a_question_and_its_answer(page):
	piece = page.turn_piece("What <b>is</b> it?", "# Cat\n**Black**\n- a")
	assert _flat(piece.html) == (
		'<h1 dir="ltr">What &lt;b&gt;is&lt;/b&gt; it?</h1><div dir="ltr"><h2 dir="ltr">Cat</h2>'
		'<p dir="ltr"><strong>Black</strong></p><ul dir="ltr"><li dir="ltr">a</li></ul></div>'
	)
	assert (piece.above, piece.text) == ("Question:\nWhat <b>is</b> it?", "Answer:\n# Cat\n**Black**\n- a")
	assert "<h1>(only attachments)</h1>".replace("<h1>", '<h1 dir="ltr">') in page.turn_piece("", "x").html


@pytest.mark.parametrize(("question", "heading"), [("word " * 50, "word…"), ("x" * 300, "x…"), ("One\nTwo", "One…")])
def test_a_long_question_is_not_a_heading(page, question, heading):
	html = page.turn_piece(question, "y").html
	shown = html.partition("<h1")[2].partition(">")[2].partition("</h1>")[0]
	assert shown.endswith(heading) and len(shown) < 110
	assert question.strip().replace("\n", "<br>") in html.partition("<blockquote")[2]


@pytest.mark.parametrize(
	"text",
	[
		"<script>alert(1)</script>", "<img src=https://x.example/a.png onerror=alert(1)>", "[x](javascript:alert(1))",
		"[x](file:///C:/a.exe)", "![x](https://x.example/a.png)", "<iframe src=https://x.example></iframe>",
		"<p style='background:url(https://x.example)' onclick=alert(1)>x</p>", "<style>@import 'https://x.example'</style>",
	],
)  # fmt: skip
def test_nothing_untrusted_gets_through(page, text):
	for piece in (page.turn_piece(text, text), page.text_to_read(text)[1], page.text_to_read("<p>a</p>" + text)[1]):
		tags = "".join(re.findall("<[^<>]*>", piece.html))
		assert not re.search("script|img|iframe|style|onerror|onclick|example|file:", tags), tags


def test_a_text_to_read(page):
	source = '<html lang="ar"><head><title>T</title></head><body><!-- hidden --><h1>خطة</h1><table><tr><th>a<th>b</table></body></html>'
	model, piece = page.text_to_read(source)
	assert "<h1>خطة</h1>" in model and "<th>a</th>" in model and "hidden" not in model and "T<" not in model
	assert piece.html.startswith('<div lang="ar" dir="rtl"><h1 dir="rtl">') and piece.above == ""
	assert piece.text == "خطة\na b"
	model, piece = page.text_to_read("# Plan\nLine\nLine")
	assert model == piece.text == "# Plan\nLine\nLine" and "<h1" in piece.html and "<br" in piece.html


def test_the_page_and_its_script(page):
	empty = page.empty_page("A </title><script>", 16)
	assert "<title>A &lt;/title&gt;&lt;script&gt;</title>" in empty and "{{" not in empty and empty.count("<script>") == 2
	script = page.script_to_add(page.Piece('"\u2028</script>سلام😀\\', ""), True)
	assert script.isascii() and script.endswith(", true)")
	assert json.loads("[" + script[len("addPiece(") : -1] + "]")[0] == '"\u2028</script>سلام😀\\'
