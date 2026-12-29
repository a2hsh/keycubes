"""Reading pasted cURL commands."""

import json
import re
import types

import pytest

TRICKY = 'it\'s "a\\b"\\n 100%TEMP% {x} ^&|<> !\nline 2 é سلام 😀\\'


@pytest.fixture
def parse(engine):
	from keycubes.actions.builtins._curl import parse_curl

	def _parse(command, **variables):
		state = engine._RunState({})
		state.variables.update(variables)
		return parse_curl(command, engine.ActionContext(state, None, "", 0))

	return _parse


# The quoting functions of the browsers' "Copy as cURL", rewritten from their sources.
def _chrome_bash(text):
	if re.search(r"[\0-\x1f\x7f-\x9f!]|'", text):
		text = text.replace("\\", "\\\\").replace("'", "\\'").replace("\n", "\\n").replace("\r", "\\r")
		return "$'%s'" % re.sub(r"[\0-\x1f\x7f-\x9f!]", lambda m: "\\u%04x" % ord(m[0]), text)
	return "'%s'" % text


def _firefox_bash(text):
	if re.search(r"[^\x20-\x7e]|!|'", text):
		text = text.replace("\\", "\\\\").replace("'", "\\'").replace("\n", "\\n").replace("!", "\\041")

		def escape(match):
			units = match[0].encode("utf-16-be")
			codes = [units[i] * 256 + units[i + 1] for i in range(0, len(units), 2)]
			return "".join("\\x%02x" % c if c < 256 else "\\u%04x" % c for c in codes)

		return "$'%s'" % re.sub(r"[^\x20-\x7e]", escape, text)
	return "'%s'" % text


def _windows(text, quote):
	text = text.replace("\\", "\\\\").replace('"', quote)
	text = re.sub(r"[^a-zA-Z0-9\s_\-:=+~'/.,?;*]", r"^\g<0>", text)
	text = re.sub(r"%(?=[a-zA-Z0-9_])", "%^", text)
	return '^"%s^"' % text.replace("\n", "^\n\n")


_STYLES = {
	"chrome bash": (_chrome_bash, " \\\n  "),
	"firefox bash": (_firefox_bash, " \\\n  "),
	"chrome cmd": (lambda t: _windows(t, '""'), " ^\n  "),
	"firefox cmd": (lambda t: _windows(t, '\\"'), " ^\n  "),
	"chrome cmd, CRLF": (lambda t: _windows(t, '""').replace("\n", "\r\n"), " ^\r\n  "),
}


@pytest.mark.parametrize("style", _STYLES)
def test_browser_commands(parse, style):
	quote, line_break = _STYLES[style]
	# Bodies are JSON in practice; the header and the cookie test the other characters.
	command = line_break.join([
		"curl --url " + quote("https://x.com/a%20b?q=\\[1\\]&r=2"),
		"-X " + quote("PUT"),
		"-H " + quote("accept: */*"),
		"-H " + quote('sec-ch-ua: "Chromium";v="130"'),
		"-H " + quote("x-empty;"),
		"-b " + quote("a=b; c=%d"),
		"--data-raw " + quote(TRICKY),
		"--compressed",
	])
	request = parse(command)
	assert request.url == "https://x.com/a%20b?q=[1]&r=2"
	assert request.method == "PUT"
	assert request.headers["accept"] == "*/*"
	assert request.headers["sec-ch-ua"] == '"Chromium";v="130"'
	assert request.headers["x-empty"] == ""
	assert request.headers["Cookie"] == "a=b; c=%d"
	assert request.body.decode() == TRICKY.replace("{x}", "")


def test_older_windows_format(parse):
	request = parse(
		'curl "https://x.com/?a=1^&b=2" ^\r\n  -H "ua: ^\\^"Chromium^\\^"" ^\r\n  --data-raw "^{^\\^"a^\\^":1^}"'
	)
	assert request.url == "https://x.com/?a=1&b=2"
	assert request.headers["ua"] == '"Chromium"'
	assert request.body == b'{"a":1}'


@pytest.mark.parametrize(
	("command", "method", "body"),
	[
		("curl x.com", "GET", None),
		("curl.exe -XPOST x.com", "POST", None),
		("$ curl -sSLX DELETE x.com", "DELETE", None),
		("curl x.com -d a=1 -d b=2 --data-urlencode 'c=x y&ز'", "POST", b"a=1&b=2&c=x%20y%26%D8%B2"),
		("curl x.com -da=1", "POST", b"a=1"),
		("curl x.com --data-raw @literal", "POST", b"@literal"),
		("curl x.com --json '{\"a\":' --json '1}'", "POST", b'{"a":1}'),
		("curl x.com -d ''", "POST", b""),
		("curl -I x.com", "HEAD", None),
		('curl x.com -d "a\\"b\\\nc"', "POST", b'a"bc'),
		("curl \\ \n x.com", "GET", None),
	],
)
def test_requests(parse, command, method, body):
	request = parse(command)
	assert (request.url, request.method, request.body) == ("http://x.com", method, body)


def test_get_puts_data_in_the_address(parse):
	request = parse("curl -G 'https://x.com/?z=0#f' -d a=1 --data-urlencode 'q=a b'")
	assert (request.method, request.url, request.body) == ("GET", "https://x.com/?z=0&a=1&q=a%20b#f", None)


def test_headers_from_options(parse):
	request = parse("curl x.com -u me:p:w -A agent -e https://r.com -b a=1 -b c=2 -m 2.5 --json 1")
	assert request.headers == {
		"Authorization": "Basic bWU6cDp3",
		"User-Agent": "agent",
		"Referer": "https://r.com",
		"Cookie": "a=1; c=2",
		"Content-Type": "application/json",
		"Accept": "application/json",
	}
	assert request.max_time == 2.5
	assert parse("curl x.com -d 1 -H 'content-type: text/x'").headers == {"content-type": "text/x"}


def test_form(parse):
	request = parse("curl x.com -F 'name=سلام' -F 'j={\"a\":1};type=application/json' --form-string 'at=@x'")
	boundary = request.headers["Content-Type"].partition("boundary=")[2]
	assert request.body.decode().split("--" + boundary) == [
		"",
		'\r\nContent-Disposition: form-data; name="name"\r\n\r\nسلام\r\n',
		'\r\nContent-Disposition: form-data; name="j"\r\nContent-Type: application/json\r\n\r\n{"a":1}\r\n',
		'\r\nContent-Disposition: form-data; name="at"\r\n\r\n@x\r\n',
		"--\r\n",
	]


@pytest.mark.parametrize(
	("command", "message"),
	[
		("curl -k x.com", "-k turns off"),
		("curl --insecure x.com", "--insecure turns off"),
		("curl -o SECRET x.com", "-o is not supported. To save"),
		("curl -sO x.com", "-O is not supported"),
		("curl -T SECRET x.com", "-T is not supported"),
		("curl --proxy SECRET x.com", "--proxy is not supported"),
		("curl --oauth2-bearer=SECRET x.com", "--oauth2-bearer is not supported"),
		("curl -Z x.com", "-Z is not supported"),
		("curl -d @SECRET x.com", "-d reads a file"),
		("curl -F f=@SECRET x.com", "-F reads a file"),
		("curl -b SECRET x.com", "-b reads a file"),
		("curl x.com -H", "-H needs a value"),
		("curl x.com -m SECRET", "-m needs a number"),
		("curl 'x.com", "quotation mark"),
		("curl ^\"x.com", "quotation mark"),
		("curl x.com | jq .", "single cURL command"),
		("curl 'x.com' ;\ncurl 'y.com'", "single cURL command"),
		("curl ^\"x.com^\" &\r\ncurl ^\"y.com^\"", "single cURL command"),
		("curl", "has no address"),
	],
)
def test_errors(parse, command, message):
	with pytest.raises(ValueError, match=re.escape(message)) as error:
		parse(command)
	assert "SECRET" not in str(error.value)


def test_placeholders_cannot_add_options(parse):
	request = parse(
		"curl {u} -H 'X: {my var}' -d '{\"t\":\"{v}\"}'",
		u="https://x.com/ -k", v='a"\nb', **{"my var": "1' -k '"},
	)
	assert request.url == "https://x.com/ -k"
	assert request.headers["X"] == "1' -k '"
	assert json.loads(request.body) == {"t": 'a"\nb'}


def test_whole_command_from_a_placeholder(parse):
	request = parse("{cmd}", cmd="curl https://x.com -d '{\"a\":\"{cmd}\"}'")
	assert request.body == b'{"a":"{cmd}"}'  # text from elsewhere is not expanded again


def test_action_sends_the_request(engine, monkeypatch):
	from keycubes.actions import registry
	from keycubes.actions.builtins import web_request

	seen = {}

	def fetch(ctx, url, **options):
		seen.update(options, url=url)
		return types.SimpleNamespace(status=200, reason="OK", headers={"A": "b"}, text=lambda: "body")

	monkeypatch.setattr(web_request, "fetch", fetch)
	ctx = engine.ActionContext(engine._RunState({}), types.SimpleNamespace(timeoutMs=None), "", 0)
	run = registry.get("webRequest").run
	assert run(ctx, {"how": "curl", "command": "curl -u me:SECRET x.com"}, "") == "body"
	assert (seen["url"], seen["timeout"]) == ("http://x.com", 30)
	assert "SECRET" in seen["private"]
	assert run(ctx, {"how": "curl", "command": "curl -I x.com"}, "") == "200 OK\nA: b"


def test_every_inserted_value_is_kept_out_of_error_messages(parse):
	request = parse(
		"curl {host} -H 'X: a {h}' -d '{\"t\": \"{t}\", \"q\": \"{q}\"}' -A {a}",
		host="https://x.com", h="head", t="tok\"en", q="abc", a="agent",
	)  # fmt: skip
	assert {"tok\"en", "abc", "head", "agent"} <= set(request.private)
	request = parse("curl x.com -F 'a=x {f}'", f="abc")
	assert "abc" in request.private


@pytest.mark.parametrize(
	("command", "texts"),
	[
		("curl x.com -F 'q=\"{secret:a\\\"b}\";type=text/x'", ["x.com", "q", '{secret:a"b}', "text/x"]),
		("curl x.com -sFq=1 -I", ["x.com", "q", "1", ""]),
		('curl ^"x.com^" -H ^"A: ^{secret:my^-key^}^"', ["x.com", "A: {secret:my-key}"]),
		("curl 'unfinished", ["curl 'unfinished"]),
	],
)
def test_the_texts_that_placeholders_are_looked_for_in(nvda, command, texts):
	from keycubes.actions.builtins._curl import placeholder_texts

	assert placeholder_texts(command) == texts


def test_values_from_a_json_text(parse):
	"""A list is JSON outside of quotation marks. In a message, it is private in both forms."""
	answer = '{"ids": ["key-1", 2], "to": "x.com"}'
	request = parse("""curl https://{a.to}/p --json '{"ids": {a.ids}, "to": "{a.to}"}'""", a=answer)
	assert request.url == "https://x.com/p" and json.loads(request.body) == {"ids": ["key-1", 2], "to": "x.com"}
	assert {"x.com", "key-1\n2", '["key-1", 2]'} <= set(request.private)
