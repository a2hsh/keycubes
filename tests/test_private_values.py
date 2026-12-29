"""Values that must not reach an exported file, in whatever way they are written there."""

import base64
import html
import json
import time
import urllib.parse

import pytest
from keycubes_helpers import at_most


@pytest.fixture
def private(nvda):
	from keycubes.private_values import PrivateValues

	return lambda *values: PrivateValues({value: "%%" + str(i) + "%%" for i, value in enumerate(values)})


def _base64(text, encoding="utf-8"):
	return base64.b64encode(text.encode(encoding)).decode()


VALUE = 'ab+cd/ef gh=="\'&<é>\\n'


@pytest.mark.parametrize(
	"write",
	[
		urllib.parse.quote,
		lambda v: urllib.parse.quote(v, safe=""),
		urllib.parse.quote_plus,
		lambda v: urllib.parse.quote(v, safe="").replace("%2B", "%2b").replace("%2F", "%2f").replace("%3D", "%3d")
		.replace("%3C", "%3c").replace("%3E", "%3e").replace("%C3%A9", "%c3%a9").replace("%5C", "%5c"),
		lambda v: json.dumps(v)[1:-1],
		lambda v: json.dumps(v, ensure_ascii=False)[1:-1].replace("/", "\\/"),
		lambda v: json.dumps(json.dumps(v))[3:-3],
		html.escape,
		lambda v: html.escape(v).replace("&#x27;", "&#39;"),
		lambda v: html.escape(v, quote=False),
		_base64,
		lambda v: base64.urlsafe_b64encode(v.encode()).decode().rstrip("="),
	],
)  # fmt: skip
def test_usual_spellings_are_replaced(private, write):
	assert private(VALUE).replace("a " + write(VALUE) + " b") == "a %%0%% b"


@pytest.mark.parametrize(
	"write",
	[
		lambda v: _base64("user:" + v),
		lambda v: "https://e.com/x/" + _base64(v + "more"),
		lambda v: _base64(v, "utf-16-le"),  # powershell -EncodedCommand
		lambda v: base64.encodebytes(("x" * 50 + v).encode()).decode(),
		lambda v: urllib.parse.quote(_base64(json.dumps({"k": v}))),
		lambda v: urllib.parse.quote(urllib.parse.quote_plus(html.escape(v))),
		lambda v: json.dumps(json.dumps(json.dumps(v))),
		lambda v: "".join("&#%d;" % ord(c) for c in v),
		lambda v: "".join("%%%02X" % b for b in v.encode()),
		lambda v: "".join("\\u%04x" % ord(c) for c in v),
		lambda v: "".join("^" + c for c in v),
	],
)
def test_other_encodings_are_found(private, write):
	text = "a " + write(VALUE) + " b"
	assert private(VALUE).occur_in(["x", text])
	assert not private(VALUE + "!").occur_in(["x", text])


def test_base64_is_replaced_only_as_a_whole(private):
	"""A question cannot stand for a part of it, so such an export is refused instead."""
	text = _base64("abcdef" + "more")
	assert private("abcdef").replace(text) == text
	assert private("abcdef").occur_in([text])


def test_ordinary_text_raises_no_alarm(private):
	text = "Authorization and configuration, 50% off & more: C:\\temp\\new?x=1+1 " * 50 + _base64("hello world " * 50)
	assert not private("s3cr", "m", "a\\b", "x" * 30).occur_in([text])


def test_values_do_not_join_across_texts(private):
	assert not private("abcdef").occur_in(["abc", "def"])


@pytest.mark.parametrize(
	"text",
	[
		"The quick brown fox, authorization \\n 50% & <b>" * 80000,
		_base64("\u0001\u00ff\u1234 random " * 120000),
		"a" * 1000000,
		"\\" * 2000000,
		"%25" * 1000000,
		"x" * 60 + "\n" + "x" * 3000000,
	],
	ids=["prose", "base64", "one letter", "backslashes", "percent", "lines"],
)
def test_megabytes_are_fast(private, text):
	values = private(*("sk-%030d" % i for i in range(100)), "a" * 1000 + "b", "short")
	start = time.perf_counter()
	assert values.replace(text) == text
	assert not values.occur_in([text])
	# About 2 seconds; the limit only has to catch a search that grows with the square.
	assert time.perf_counter() - start < at_most(20)
