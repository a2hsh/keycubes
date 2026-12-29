"""File, table, JSON, address and calculation actions."""

import os
import re
import sys
import threading
import time

import pytest
from keycubes_helpers import action


@pytest.fixture
def act(engine):
	"""Run one action directly; returns its output, raising its errors."""
	from keycubes.actions import registry

	def _act(type_, input="", variables=None, **params):
		state = engine._RunState({})
		state.variables.update(variables or {})
		ctx = engine.ActionContext(state, action(type_, **params), input, 0)
		return registry.get(type_).run(ctx, params, input)

	return _act


# -- files -------------------------------------------------------------------
@pytest.fixture
def file(act, tmp_path):
	path = tmp_path / "ملف.txt"

	def _file(operation, content="", **options):
		return act("fileOperation", operation=operation, path=str(path), content=content, **options)

	_file.path = path
	return _file


@pytest.mark.parametrize("text", ["a\r\nb\n", "سلام\r\n", "", "\n"])
def test_text_round_trips(file, text):
	file("write", text)
	assert file.path.read_bytes() == text.encode()
	assert file("read") == text


@pytest.mark.parametrize("encoding", ["utf-8", "utf-8-sig", "utf-16"])
def test_read_encodings(file, encoding):
	file.path.write_bytes("سلام\r\n".encode(encoding))
	assert file("read") == "سلام\r\n"


@pytest.mark.parametrize(
	("before", "added", "after"),
	[
		(None, "one", "one"),
		("one", "two", "one\r\ntwo"),
		("a\nb", "c", "a\nb\nc"),
		("a\r\nb", "c", "a\r\nb\r\nc"),
		("a\n", "b", "a\nb"),
		("a", "\nb", "a\nb"),
	],
)
def test_append_starts_a_new_line(file, before, added, after):
	if before is not None:
		file.path.write_bytes(before.encode())
	file("append", added)
	assert file.path.read_bytes().decode() == after


@pytest.mark.parametrize("length", [1, 4095, 4096, 4097, 9999])
def test_append_to_utf16(file, length):
	file.path.write_bytes(("س" * length).encode("utf-16"))
	file("append", "ب")
	assert file.path.read_bytes().decode("utf-16") == "س" * length + "\r\nب"


def test_failed_write_keeps_the_file(file, monkeypatch, tmp_path):
	file("write", "old")

	def fail(*args):
		raise OSError(28, "No space left on device")

	monkeypatch.setattr(os, "replace", fail)
	with pytest.raises(RuntimeError, match="not enough space"):
		file("write", "new")
	assert file("read") == "old"
	assert list(tmp_path.iterdir()) == [file.path]


def test_write_to_a_file_that_is_open(file):
	file("write", "old")
	with open(file.path):  # Python's open() lets others write, but not replace
		file("write", "new")
	assert file("read") == "new"


def test_file_errors_do_not_name_the_file(act, tmp_path):
	for operation in ("read", "write", "append"):
		with pytest.raises(RuntimeError, match="does not exist") as error:
			act("fileOperation", operation=operation, path=str(tmp_path / "SECRET" / "f"), content="x")
		assert "SECRET" not in str(error.value)
	with pytest.raises(RuntimeError, match="folder"):
		act("fileOperation", operation="write", path=str(tmp_path), content="x")
	with pytest.raises(RuntimeError, match="invalid characters"):
		act("fileOperation", operation="read", path="a\0b")


def test_creating_a_folder(act, tmp_path):
	def create(path):
		return act("fileOperation", operation="createFolder", path=path)

	folder = tmp_path / "صور" / "2026"
	assert create('"%s"' % folder) == str(folder)
	(folder / "a.txt").write_text("kept")
	assert create(str(folder)) == str(folder)
	assert (folder / "a.txt").read_text() == "kept"
	with pytest.raises(RuntimeError, match="already a file"):
		create(str(folder / "a.txt"))
	with pytest.raises(RuntimeError, match="full path"):
		create("Images")
	with pytest.raises(ValueError, match='"Path" is empty'):
		create("")


# -- tables ------------------------------------------------------------------
@pytest.mark.parametrize(
	("params", "expected"),
	[
		({"data": "a\tb\nc\td", "mode": "row", "delimiter": "\\t", "row": 1}, "c\td"),
		({"data": '"a,b",c', "mode": "row"}, '"a,b",c'),
		({"data": "\ufeffa,b", "mode": "cell"}, "a"),
		({"data": "a,1\r\nb\r\nc,3\r\n", "mode": "column", "col": 1}, "1\n\n3"),
		({"data": "a,b", "mode": "column", "col": -1}, ""),
		({"data": "a,b", "mode": "column", "col": 9}, ""),
		({"data": "a\r\n\r\nb\r", "mode": "count"}, "2"),
		({"data": "", "mode": "count"}, "0"),
		({"data": "", "mode": "markdown"}, ""),
		({"data": 'س,h\n"x|y","l1\nl2"', "mode": "markdown"}, "| س | h |\n| --- | --- |\n| x\\|y | l1 l2 |"),
	],
)
def test_csv(act, params, expected):
	assert act("csvTool", **params) == expected


@pytest.mark.parametrize("params", [{"data": "x" * (17 * 1024 * 1024)}, {"data": "a", "delimiter": '"'}])
def test_unreadable_table(act, params):
	with pytest.raises(ValueError, match="could not be read as a table"):
		act("csvTool", mode="cell", **params)


# -- JSON --------------------------------------------------------------------
def test_json(act):
	text = '\ufeff{"س": [1, null]}'
	assert act("transformText", text, operation="formatJson") == '{\n  "س": [\n    1,\n    null\n  ]\n}'
	assert act("transformText", text, operation="compactJson") == '{"س":[1,null]}'
	assert act("transformText", "", operation="formatJson") == ""
	# A placeholder cannot break the text that the user has typed around it.
	typed = {"operation": "compactJson", "variables": {"x": 'a "b"\n{1}'}}
	assert act("transformText", text='{"a": "{x}"}', **typed) == r'{"a":"a \"b\"\n{1}"}'


@pytest.mark.parametrize(
	"number", ["1.50", "1e3", "-0", "-0.0", "1E400", "0.1234567890123456789", "9" * 5000, "12345678901234567890"]
)
def test_json_numbers_stay_as_they_are_written(act, number):
	text = '{ "a" : [%s, {}, [ ], "1.50"], "b": %s }' % (number, number)
	assert act("transformText", text, operation="compactJson") == '{"a":[%s,{},[],"1.50"],"b":%s}' % (number, number)
	lines = ["{", '  "a": [', "    %s," % number, "    {},", "    [],", '    "1.50"', "  ],", '  "b": %s' % number, "}"]
	assert act("transformText", text, operation="formatJson") == "\n".join(lines)
	assert act("transformText", " %s " % number, operation="formatJson") == number


@pytest.mark.parametrize("text", ['{"k": SECRET}', "[" * 200000])
def test_bad_json(act, text):
	with pytest.raises(ValueError, match="Invalid JSON at line 1, column|nested") as error:
		act("transformText", text, operation="formatJson")
	assert "SECRET" not in str(error.value) and error.value.__suppress_context__


# -- addresses ---------------------------------------------------------------
@pytest.mark.parametrize(
	("url", "params", "expected"),
	[
		("https://u:p@h.com:8080/x", {"mode": "host"}, "h.com:8080"),
		("example.com/x?a=1", {"mode": "host"}, "example.com"),
		("example.com:80/x", {"mode": "host"}, "example.com:80"),
		("example.com/x?a=1", {"mode": "setQuery", "name": "a", "value": "س"}, "example.com/x?a=%D8%B3"),
		("https://x/?a=1#f", {"mode": "removeQuery", "name": "a"}, "https://x/#f"),
		("/path?q=%D8%B3", {"mode": "getQuery", "name": "q"}, "س"),
		("mailto:a@b.c?subject=x", {"mode": "getQuery", "name": "subject"}, "x"),
	],
)
def test_url_tool(act, url, params, expected):
	assert act("urlTool", url=url, **params) == expected


def test_url_tool_errors(act):
	with pytest.raises(ValueError, match='"Parameter name" is empty'):
		act("urlTool", url="https://x/", mode="getQuery")
	with pytest.raises(ValueError, match="not valid") as error:
		act("urlTool", url="https://[SECRET/", mode="host")
	assert "SECRET" not in str(error.value)


# -- calculation -------------------------------------------------------------
@pytest.mark.parametrize(
	("expression", "expected"),
	[
		("2 * (3 + 4) / 7", "2"), ("0.5 + 1", "1.5"), ("2 ** 10", "1024"), ("7 // 2 % 2", "1"),
		("٣ + ٤", "7"), ("١٢٫٥ × ٢", "25"), ("1,234,567 + 1", "1234568"), ("-5", "-5"),
		# Decimal numbers, as people calculate.
		("100 * 1.15", "115"), ("0.1 + 0.2", "0.3"), ("1 / 3", "0.333333333333333"), ("1 / 3 * 3", "1"),
		("-7 // 2", "-4"), ("-7 % 3", "2"), ("-7.5 // 2", "-4"), ("-7.5 % 3", "1.5"), ("2 ** -1", "0.5"),
		("9" * 40 + " + 1", "1" + "0" * 40), ("9" * 40 + " / 3", "3" * 40), ("16 ** 0.5", "4"),
		# Text that is only a number, in any notation.
		("١٬٥٠٠", "1500"), (" 007 ", "7"), ("1e6", "1000000"), (".5", "0.5"), ("9" * 40, "9" * 40), ("09 * 60 + 05", "545"),
		# Functions
		("round(2.675, 2)", "2.68"), ("Round(2.5)", "3"), ("max(5,100)", "100"), ("min(5، 100, 7)", "5"), ("min(5)", "5"),
		("abs(3 - 10) * 1,000", "7000"), ("min(max(20, 1), 10)", "10"), ("(1,000 + max(1, 2))", "1002"),
	],
)  # fmt: skip
def test_calculate(act, expression, expected):
	assert act("calculate", expression=expression) == expected


def test_what_a_placeholder_stands_for_is_one_number(act):
	def value(expression, x):
		return act("calculate", expression=expression, variables={"x": x})

	assert value("max({x}, 2)", "1,500") == value("max({x}, 2)", "١٬٥٠٠") == "1500"
	assert value("{x} ** 2", "-5") == "25" and value("10 - {x}", " -5\n") == "15"
	assert value("{x} + 1", "") == "1" and value("{x}", "2 * 3") == "6"


@pytest.mark.parametrize(
	("result", "number", "expected"),
	[
		("separators", "12345678901234567890", "12,345,678,901,234,567,890"),
		("separators", "1234.5", "1,234.5"),
		("rounded", "2.675", "2.68"),
		("rounded", "10 / 3", "3.33"),
		("rounded", "1500", "1500"),
		("rounded", "-0.001", "0"),
		("hexadecimal", "255", "ff"),
		("binary", "5.9", "101"),
		("octal", "8", "10"),
		("duration", "7500", "2 hours, 5 minutes"),
		("duration", "3661.9", "1 hour, 1 minute, 1 second"),
		("duration", "-90", "1 minute, 30 seconds"),
		("duration", "٣٦٠٠", "1 hour"),
		("duration", "0", "0 seconds"),
	],
)
def test_how_the_result_is_given(act, result, number, expected):
	assert act("calculate", number, result=result) == expected


def test_rounding(act):
	assert act("calculate", "9" * 40 + ".5", result="rounded", decimals=0) == "1" + "0" * 40
	assert act("calculate", "2.5", result="rounded", decimals="") == "2.5"
	with pytest.raises(ValueError, match="unknown option: roman"):
		act("calculate", "1", result="roman")


def test_nothing_to_calculate(act):
	with pytest.raises(ValueError, match="is empty"):
		act("calculate", expression="{nothing} ")


@pytest.mark.parametrize(
	"expression",
	["SECRET", "50%", "1,23", "abc", "nan", "inf", "1e1999999", "9" * 5000, "max()", "abs(1, 2)", "round(1, x)", "maxi", "pow(2, 3)", "min(1, key=2)", "9.5**999*9.5**999", "2(3)", "1 if 1 else 2", "(9**999)**999", "9**999*9**999*9**999*9**999*9**999", "(-8)**0.5", "1e1001", "__import__('os')", "(" * 5000],
)
def test_calculate_errors(act, expression):
	with pytest.raises(ValueError, match="could not be calculated|too long") as error:
		act("calculate", expression=expression)
	assert expression not in str(error.value) and error.value.__suppress_context__


def test_division_by_zero(act):
	with pytest.raises(ValueError, match="divides by zero"):
		act("calculate", expression="1/0")


# -- text in a window --------------------------------------------------------
@pytest.fixture
def shown_html(act, monkeypatch):
	"""What the HTML window gets. Needs nh3, which NVDA comes with: add ``--with nh3``."""
	pytest.importorskip("nh3")

	def _show(content):
		windows = []

		def browseable(message, title, is_html, sanitizeHtmlFunc, **_options):
			assert is_html
			windows.append(sanitizeHtmlFunc(message))

		monkeypatch.setattr(sys.modules["ui"], "browseableMessage", browseable, raising=False)
		act("showDocument", content=content, isHtml=True)
		return windows[0]

	return _show


@pytest.mark.parametrize(
	"content",
	[
		'<img src="http://e.example/p.png">', '<IMG SRCSET="http://e.example/p 2x">', '<img src="http://e.example/p"',
		"<p style=\"background: url('http://e.example/p')\">x</p>", "<style>@import url(http://e.example/c)</style>",
		'<table background="http://e.example/p"><tr><td>x</table>', '<input type="image" src="http://e.example/p">',
		'<svg><image href="http://e.example/p"/></svg>', '<video poster="http://e.example/p"></video>',
		'<picture><source srcset="http://e.example/p"><img src="http://e.example/p"></picture>',
		'<link rel="stylesheet" href="http://e.example/c">', '<iframe src="http://e.example/"></iframe>',
		'<audio src="http://e.example/a" autoplay></audio>', '<object data="http://e.example/o"></object>',
		"<img alt='<img src=http://e.example/p>'>", "<p title='<img alt=' lang='><img src=http://e.example/p>'>x",
		'<base href="http://e.example/">', '<meta http-equiv="refresh" content="0;url=http://e.example/">',
	],
)  # fmt: skip
def test_an_html_window_loads_nothing(shown_html, content):
	shown = shown_html(content)
	tags = re.findall(r"<[^/][^>]*>", re.sub(r'="[^"]*"', "", shown))
	assert not [tag for tag in tags if not re.fullmatch(r"<(p|table|tbody|tr|td)( title| lang)*>", tag)], shown


def test_pictures_become_their_alternative_text(shown_html):
	html = '<h1>Menu</h1><a href="https://a.example/"><img src="x.png" alt="Fish &amp; <b> &quot;chips&quot;"></a><img src="y.png">'
	shown = shown_html(html)
	assert "<h1>Menu</h1>" in shown
	assert re.search(r'<a href="https://a.example/"[^>]*>Fish &amp; &lt;b&gt; "chips"</a>$', shown), shown


def test_links_of_an_html_window(shown_html):
	kept = ["https://a.example/?a=1", "HTTP://a.example/", "mailto:a@a.example"]
	for address in [*kept, "/Windows/System32/calc.exe", "file:///C:/x.exe", "//a.example/x.exe", "search-ms:x", "x.exe", "ssh:x"]:
		assert ("href" in shown_html('<a href="%s">x</a>' % address)) == (address in kept), address


@pytest.mark.parametrize("is_html", [False, True])
def test_no_window_without_a_text(act, is_html):
	with pytest.raises(ValueError, match="no text to show"):
		act("showDocument", content=" \n", isHtml=is_html)


# -- a message box --------------------------------------------------------------------
@pytest.fixture
def message(run, dialogs, monkeypatch):
	"""Runs Show text in a window and an action after it. Returns the texts of the window and what was spoken."""
	monkeypatch.setattr(sys.modules["ui"], "browseableMessage", lambda *_args, **_options: pytest.fail("no page"), raising=False)

	def _message(content, **params):
		show = action("showDocument", content=content, **{"showAs": "message", "title": "T"} | params)
		spoken = run([show, action("announce", message="after")], onStart=[], onFinish=[])
		return dialogs.texts, spoken

	return _message


def test_a_message_box(message, dialogs):
	assert message(" One & two\n<b>\n") == (("One & two\n<b>", "T"), ["after"])
	assert dialogs.events == ["pre", "shown", "post", "destroyed"]
	assert message("x", title="", isHtml=True)[0] == ("x", "Keycubes")  # a message box shows no HTML
	assert message("\n".join("x" * 15))[0][0].count("x") == 15


@pytest.mark.parametrize("text", ["x" * 1001, "\n".join("x" * 16)])
def test_a_long_text_does_not_fit_in_a_message_box(message, text):
	"""The workflow waits for the page in the same way."""
	pytest.importorskip("nh3")
	(piece, title), spoken = message(text)
	assert piece.text == text and "<pre" in piece.html and title == "T" and spoken == ["after"]


def test_stopping_closes_a_message_box(engine, nvda, dialogs):
	from keycubes import running
	from keycubes.model import Workflow

	dialogs.answer = None
	show = action("showDocument", content="x", showAs="message")
	workflow = Workflow(name="W", actions=[show, action("announce", message="never")], onStart=[])
	reports = []

	def stop():
		while dialogs.open is None and engine.is_running(workflow.id):
			time.sleep(0.002)
		reports.append(running.report())
		engine.cancel_all()

	engine.run_workflow(workflow)
	threading.Thread(target=stop).start()
	nvda.pump_until(lambda: not engine.is_running(workflow.id))
	nvda.pump_until(lambda: "destroyed" in dialogs.events)
	assert "W: waiting until the window is closed" in reports[0] and nvda.spoken == []


def test_what_the_editor_offers_for_a_text(engine):
	from keycubes.actions.registry import get

	form_state = get("showDocument").form_state
	assert form_state({"showAs": "page"}).disabled == set()
	assert form_state({"showAs": "message"}).disabled == {"isHtml", "waitUntilFinished"}


@pytest.mark.parametrize("is_html", [False, True])
def test_waiting_until_a_page_is_closed(run, dialogs, is_html):
	"""In a window of our own, because NVDA's does not say when it is closed. What it shows is as clean."""
	pytest.importorskip("nh3")
	show = action("showDocument", content='<h1>One</h1><img src="http://e.example/" alt="two">', title="T", isHtml=is_html)
	show.waitUntilFinished = True
	assert run([show, action("announce", message="after")], onStart=[], onFinish=[]) == ["after"]
	piece, title = dialogs.texts
	assert title == "T" and dialogs.events == ["pre", "shown", "post", "destroyed"] and "<img" not in piece.html
	assert ("<h1" in piece.html, "<h1>" in piece.text) == (is_html, not is_html)


def test_plain_text_needs_no_cleaning(act, monkeypatch):
	windows = []
	monkeypatch.setattr(sys.modules["ui"], "browseableMessage", lambda *args, **_options: windows.append(args), raising=False)
	act("showDocument", content="1 < 2 <img>", title="T")
	assert windows == [("1 < 2 <img>", "T", False)]
