"""What would end or stall NVDA when Internet Explorer lays out a text. tests/dialogs/check_layout.py shows the same shapes to
Internet Explorer itself."""

import re
import time

import pytest
from keycubes_helpers import at_most

pytest.importorskip("nh3")
pytest.importorskip("markdown")


@pytest.fixture
def clean(engine):
	from keycubes.actions.builtins._html import without_loaded_content

	return without_loaded_content


@pytest.fixture
def layout(engine):
	from keycubes.actions.builtins import _html_layout

	return _html_layout


def _depth(html):
	deepest = depth = 0
	for slash, name in re.findall(r"<(/?)([a-z][a-z0-9]*)", html):
		if name not in ("area", "br", "col", "hr", "img", "wbr"):
			depth += -1 if slash else 1
			deepest = max(deepest, depth)
	assert depth == 0, "every element is closed"
	return deepest


NESTED = {
	"div": ("<div>", "</div>"),
	"not closed": ("<div>x", ""),
	"bold": ("<b><i>", "</i></b>"),
	"list": ("<ul><li>", "</li></ul>"),
	"definitions": ("<dl><dd>", "</dd></dl>"),
	"table": ("<table><tr><td>", "</td></tr></table>"),
	"quote": ("<blockquote><p>x</p>", "</blockquote>"),
	"direction": ('<bdo dir="rtl">', "</bdo>"),
	"links": ('<a href="https://a.example/">x', ""),
	"mixed": ("<div><ul><li><b><table><td>", ""),
	"other end tags": ("<div><table><td></div></table>", ""),
}


@pytest.mark.parametrize("shape", NESTED)
@pytest.mark.parametrize("count", [30, 100, 240, 600, 50_000])
def test_deep_nesting(clean, shape, count):
	"""600 <div>, 7 kilobytes, ended NVDA."""
	start, end = NESTED[shape]
	html = clean("<p>before</p>" + start * count + "the end" + end * count + "<p>after</p>")
	assert _depth(html) <= 53
	assert "before" in html and "the end" in html and "after" in html


def test_every_window_has_the_limit(engine):
	from keycubes.conversation_page import text_to_read, turn_piece

	nested = "<div>" * 600 + "end" + "</div>" * 600
	assert _depth(turn_piece("q", "hello\n\n" + nested).html) <= 55
	assert _depth(text_to_read(nested)[1].html) <= 55
	assert _depth(text_to_read("hello\n\n" + nested)[1].html) <= 55
	assert _depth(turn_piece("q", "".join("  " * n + "- a\n" for n in range(400))).html) <= 55
	assert _depth(turn_piece("q", "> " * 400 + "a").html) <= 55


@pytest.mark.parametrize(
	"html",
	[
		"<ul><li>a" * 12 + "</li></ul>" * 12,
		"<table><tbody><tr><td>a" * 8 + "</td></tr></tbody></table>" * 8,
		"<blockquote><div><p>a</p>" * 15 + "</div></blockquote>" * 15,
		'<table><tbody><tr><th colspan="3">a</th></tr><tr><td rowspan="2">b</td><td>c</td></tr></tbody></table>',
		"<p>a</p>" * 3000,
	],
)
def test_real_documents_stay_as_they_are(clean, html):
	assert clean(html) == html


def test_words_do_not_run_together_where_tags_are_left_out(clean):
	html = clean("<div>" * 60 + "<p>one</p><table><tr><td>two</td><td>three</td></tr><tr><td>four</td></tr></table>")
	text = re.sub("<br>", "\n", html)
	assert re.sub(r"<[^>]*>", "", text).split() == ["one", "two", "three", "four"]
	assert re.search(r"three\s*\n\s*four", re.sub(r"<[^>]*>", "", text))


@pytest.mark.parametrize(
	"table",
	[
		'<tr><td rowspan="1000" colspan="1000">a</td></tr>' * 1000,  # endless
		"<tr>" + '<td colspan="1000">a</td>' * 100 + "</tr>",  # 23 seconds
		"<tr>" + '<td colspan="1000">a</td>' * 5 + "</tr>" + "<tr><td>a</td></tr>" * 1000,
		"<tr>" + "<td>a</td>" * 5000 + "</tr>" + "<tr><td>a</td></tr>" * 5000,  # more than a minute
		"<tr>" + '<td rowspan="65534">a</td>' * 3000 + "</tr>" + "<tr><td>a</td></tr>" * 3000,
		'<tr><td rowspan="+1000" colspan="999999999">a</td></tr>' * 1000,
	],
)
def test_tables_that_are_nearly_all_empty(clean, table):
	html = clean("<table>%s</table><table><tr><td>b</td></tr></table>" % table)
	assert html.count("<table") == 1 and html.endswith("<td>b</td></tr></tbody></table>")
	assert html.count("a") >= table.count(">a<") and not re.search("span=", html)


def test_the_limit_is_for_all_tables_together(clean):
	table = "<table><tr>" + '<td rowspan="300">a</td>' * 300 + "</tr>" + "<tr><td>a</td></tr>" * 300 + "</table>"
	assert 5 <= clean(table * 100).count("<table") <= 20


def test_large_tables_stay(clean):
	assert clean("<table>" + "<tr>%s</tr>" % ("<td>a</td>" * 20) * 10_000 + "</table>").count("<td>") == 200_000


def test_direction_marks_in_each_other(layout, clean):
	"""300,000 characters with 1,500 marks took more than a minute."""
	rle, end = "\u202b", "\u202c"
	assert layout.quick_text((rle + "a") * 1000 + end * 1000) == (rle + "a") * 5 + "a" * 995 + end * 5
	# What a line or a paragraph leaves open is closed there, so it does not add up.
	assert layout.quick_text((rle + "a\r\n") * 3 + "b") == (rle + "a" + end + "\r\n") * 3 + "b"
	assert clean("<p>%sa</p>" % rle * 2) == "<p>%sa%s</p>" % (rle, end) * 2
	assert clean("&#x202b;a<br>b") == "%sa%s<br>b" % (rle, end)
	balanced = "%sab%s c %sd%se%s%s" % (rle, end, rle, rle, end, end)
	assert layout.quick_text(balanced) == balanced
	assert layout.quick_text((rle + "a" + end + "\n") * 50_000).count(rle) == 10_000


def test_many_marks_on_one_letter(layout):
	assert layout.quick_text("a" + "\u0301" * 30_000 + "b") == "a" + "\u0301" * 20 + "b"
	assert layout.quick_text("a" + "\u200d\u0301" * 30_000 + "b") == "a" + "\u200d\u0301" * 10 + "b"
	for usual in ("بِسْمِ اللَّهِ", "─" * 200, "👨‍👩‍👧‍👦" * 50, "=" * 100, "🏴\U000e0067\U000e0062\U000e0065\U000e006e\U000e0067\U000e007f" * 9):
		assert layout.quick_text(usual) == usual


@pytest.mark.parametrize("tag", ["pre", "p", "div><pre"])
def test_directions_of_elements_in_each_other(clean, tag):
	"""46 <bdo> around a thousand words took 16 seconds."""
	html = clean("<%s>%s" % (tag, '<bdo dir="rtl">a' * 46 + "word" + "</bdo>" * 46))
	assert html.count("<bdo") == html.count("</bdo>") == 2 and html.count("a") >= 46 and "word" in html
	assert clean('<bdo dir="rtl">a</bdo> ' * 20_000).count("<bdo") == 10_000
	usual = '<p><bdo dir="rtl">a <bdo dir="ltr">b</bdo></bdo> <bdo dir="rtl">c</bdo></p>'
	assert clean(usual) == usual


def test_many_tabs_in_a_row(layout, clean):
	"""5,000 tabs stalled NVDA for more than 45 seconds."""
	assert layout.quick_text("\t" * 5000 + "x") == "\t" * 20 + "x"
	assert clean("<pre>a%sx</pre>" % ("\t" * 5000)) == "<pre>a%sx</pre>" % ("\t" * 20)
	for between in (" ", "\u200b", "\u00a0", "\u2060 "):
		assert layout.quick_text(("\t" + between) * 5000 + "x").count("\t") == 20
		assert clean("<pre>%sx</pre>" % (("\t" + between) * 5000)).count("\t") == 20
	# Other spaces, and what nh3 writes as "&nbsp;".
	for between in ("\u2003", "\u3000", "\x0c", "\u2028", "\u00a0\u2003 "):
		assert layout.quick_text(("\t" + between) * 5000 + "x").count("\t") == 20
		assert clean("<pre>%sx</pre>" % (("\t" * 20 + between) * 500)).count("\t") == 20
	for between in ("<b></b>", "<i> </i>", '<a title="x y"></a>', "&nbsp;", "&#160;<b>&ensp;</b>"):
		assert clean("<pre>%sx</pre>" % (("\t" + between) * 5000)).count("\t") == 20
	for usual in ("\t\tif x:\n" * 5000, "a\tb\t" * 5000, ("\t" * 20 + "\n") * 100, ("\t" * 20 + "x") * 100):
		assert layout.quick_text(usual) == usual
		assert clean("<pre>x%s</pre>" % usual) == "<pre>x%s</pre>" % usual
	for usual in ("\t\ta&nbsp;b&nbsp;\t" * 1000, "\t&amp;nbsp;" * 1000, "\t&amp;" * 1000, "&nbsp;\n\t" * 1000):
		assert clean("<pre>x%s</pre>" % usual) == "<pre>x%s</pre>" % usual


def test_long_words_in_scripts_that_are_slow(layout, clean):
	"""4,000 letters of N'Ko without a space took 16 seconds. Those of most scripts take no time."""
	word = "\u07ca" * 1000
	broken = "\n".join(["\u07ca" * 50] * 20)
	assert layout.quick_text(word) == broken
	assert clean("<pre>%s</pre>" % word) == "<pre>%s</pre>" % broken
	for between in ("a", "\u200b", "\u00a0", "<b>"):  # nowhere there a line has to end
		text = layout.quick_text(("\u07ca" * 50 + between) * 20)
		assert text.replace("\n", "") == ("\u07ca" * 50 + between) * 20
		assert max(line.count("\u07ca") for line in text.split("\n")) <= 50
	html = clean("<p>%s</p>" % (("\u07ca" * 60 + '<a title="b c">d</a>') * 20))
	assert max(line.count("\u07ca") for line in html.split("<br>")) <= 50 and "\n" not in html
	hidden = layout.quick_text("<a " + word + ">")
	assert max(line.count("\u07ca") for line in hidden.split("\n")) <= 50
	# A mark stays with its letter.
	assert "\n\u07eb" not in layout.quick_text("\u07ca" * 50 + "\u07eb" + word)


def test_tibetan_can_end_a_line_after_each_syllable(layout, clean):
	"""100,000 letters took more than a minute. An invisible space after each mark changes nothing for the reader."""
	syllable = "\u0f56\u0f7c\u0f51\u0f0b"
	text = layout.quick_text(syllable * 1000)
	assert text == (syllable + "\u200b") * 999 + syllable
	assert layout.quick_text(text) == text
	assert clean("<p>%s</p>" % (syllable * 1000)) == "<p>%s</p>" % text


def test_letters_whose_form_depends_on_others_have_a_common_limit(layout, clean):
	"""10,000 letters of Mongolian took 2 seconds, however short the words were."""
	word = "\u1823" * 7 + " "
	text = layout.quick_text("before " + word * 20_000 + "after")
	assert text.count("\u1823") == 30_000 and text.count("\u2026") == 1
	assert text.startswith("before " + word * 4285) and text.endswith("after")
	assert layout.quick_text(word * 4000) == word * 4000
	assert clean("<p>%s</p>" % (word * 20_000)).count("\u1823") == 30_000


def test_overrides_and_marks_of_the_direction_do_not_stand_together(clean):
	html = clean("<p>" + ('<bdo dir="rtl">\u202bword\u202c</bdo>') * 100 + "</p>")
	assert html == "<p>" + '<bdo dir="rtl">word</bdo>' * 100 + "</p>"


@pytest.mark.parametrize("letter", "a\u0451\u05d0\u0628\u0915\u0e01\u4e00\u3042\uac00=\u2500\U0001f600")
def test_long_words_in_other_scripts_stay(layout, letter):
	assert layout.quick_text(letter * 5000) == letter * 5000


@pytest.mark.parametrize("words", ["\u07ca\u07eb\u07ca\u07eb ", "ti\u1ebfng Vi\u1ec7t ", "\u1f00\u03c1\u03c7\u1f74 ", "\u1797\u17b6\u179f\u17b6" * 20, "\u1019\u103c\u1014\u103a" * 20])
def test_usual_texts_in_scripts_that_are_slow(layout, clean, words):
	assert layout.quick_text(words * 500) == words * 500
	assert clean("<p>%s</p>" % (words * 500)) == "<p>%s</p>" % (words * 500)


def test_the_size_of_a_line_is_left_out(clean):
	assert clean('a<hr size="99999999" width="99999999">b') == "a<hr>b"


def test_descriptions_of_pictures_that_are_long_together(clean):
	"""Each one was short enough, but 2 million "&" in one text took 25 seconds."""
	start = time.perf_counter()
	html = clean("<p>before</p>" + ('<img alt="' + "&" * 99_000 + '">') * 20 + "<p>after</p>")
	assert time.perf_counter() - start < at_most(8)
	assert html.count("&amp;") == 20 * 99_000 and "before" in html and "after" in html


def test_a_plain_text_in_a_window(engine, monkeypatch):
	import types

	from keycubes.actions.builtins import show_document

	shown = []
	ctx = types.SimpleNamespace(
		interpolate=lambda text: text, wait_until_finished=False, call_on_main=lambda fn, *args: shown.append(args)
	)
	show_document.ShowDocumentAction().run(ctx, {"content": "\u202ba" * 1000 + "<div>"}, "")
	assert shown[0][0].count("\u202b") == 5 and shown[0][0].endswith("a\u202c\u202c\u202c\u202c\u202c<div>")


@pytest.mark.parametrize("piece", ["<div>", "<b title=x>", "&", "\u00a0", "a\u00ad", "<div></b>", "<ul><li>", "<table><td>", "<", "<a ", "<!--"])
def test_cleaning_does_not_take_long(clean, piece):
	"""nh3 needed 24 seconds for a million "&", and hours for a million <div>."""
	start = time.perf_counter()
	clean(piece * (1_000_000 // len(piece)))
	assert time.perf_counter() - start < at_most(15)
