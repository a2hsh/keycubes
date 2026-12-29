"""Web actions, against a server on this computer."""

import gzip
import json
import os
import ssl
import threading
import time
import types
import zlib

import pytest
from keycubes_helpers import at_most


PAGE = """<!doctype html><html><head><title> A &amp; B
</title><meta content="It's nice &amp; short" name="Description"><style>p{}</style></head>
<body><h1>Head</h1><p>Hello <b>big</b>
world</p><p>Second &lt;p&gt;</p><script>if (a < b) "<p>no</p>"</script>
<ul><li>one</li><li>two</li></ul><table><tr><td>c1</td><td>c2</td></tr></table>x<br>y
<svg><title>icon</title></svg>
<a href="/a?x=1&amp;y=2">l</a><a href="#top">t</a><a href='it"s'>q</a><a href="/a?x=1&amp;y=2">again</a>
<img src=pic.png></body></html>"""


# Made for these tests only: a certificate for localhost, signed by itself.
_CERTIFICATE = """\
-----BEGIN PRIVATE KEY-----
MIGHAgEAMBMGByqGSM49AgEGCCqGSM49AwEHBG0wawIBAQQgIJQ83t9SzzLI9jRz
Kb1SIPm1kool4AkAzhQS+JzZTzuhRANCAAQmi/JxWNyrJtfFg+TYHlMAiw8g1g6m
uZQRdgdvLGEbGuf9ZkOop0Xx+IUOiarhfZw4cSGq5es7vSlXq42BlENX
-----END PRIVATE KEY-----
-----BEGIN CERTIFICATE-----
MIIBmzCCAUGgAwIBAgIUFxosoP224ktfUeOke3y/iP7KKSQwCgYIKoZIzj0EAwIw
FDESMBAGA1UEAwwJbG9jYWxob3N0MCAXDTI2MTIyNzIxMDIxNVoYDzIxMjYxMjAz
MjEwMjE1WjAUMRIwEAYDVQQDDAlsb2NhbGhvc3QwWTATBgcqhkjOPQIBBggqhkjO
PQMBBwNCAAQmi/JxWNyrJtfFg+TYHlMAiw8g1g6muZQRdgdvLGEbGuf9ZkOop0Xx
+IUOiarhfZw4cSGq5es7vSlXq42BlENXo28wbTAdBgNVHQ4EFgQUv1D91Viua3qk
iHsutEFVkPCrAUswHwYDVR0jBBgwFoAUv1D91Viua3qkiHsutEFVkPCrAUswDwYD
VR0TAQH/BAUwAwEB/zAaBgNVHREEEzARgglsb2NhbGhvc3SHBH8AAAEwCgYIKoZI
zj0EAwIDSAAwRQIgMMy5kTQ9csTTzSa7EuTgW3Q44jA5lRGyodafKIOtK7YCIQDo
ZxzIubOGuHInHrBSdk8DrJcgF4gjNqYNp97p+AcotQ==
-----END CERTIFICATE-----
"""


@pytest.fixture
def https(server, tmp_path):
	"""Turn the server into an HTTPS server, whose root certificate Windows does not have.
	Returns the path of the certificate."""
	path = tmp_path / "localhost.pem"
	path.write_text(_CERTIFICATE)
	context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
	context.load_cert_chain(path)
	server.httpd.handle_error = lambda *_args: None  # refused handshakes, as intended
	server.httpd.socket = context.wrap_socket(server.httpd.socket, server_side=True)
	server.url = "https://127.0.0.1:%d" % server.port
	return path


# -- addresses ---------------------------------------------------------------
@pytest.mark.parametrize(
	("url", "expected"),
	[
		("http://x.com", "http://x.com/"),
		("HTTP://x.com/ويكي?q=سلام b", "http://x.com/%D9%88%D9%8A%D9%83%D9%8A?q=%D8%B3%D9%84%D8%A7%D9%85%20b"),
		("http://x.com/%D9%88/ك%", "http://x.com/%D9%88/%D9%83%25"),
		("https://مثال.com:8443/#part", "https://xn--mgbh0fb.com:8443/"),
		("http://[::1]:80/a[1]?b[]=1", "http://[::1]:80/a%5B1%5D?b[]=1"),
	],
)
def test_normalize_url(engine, url, expected):
	from keycubes.actions.builtins._web import normalize_url

	assert normalize_url(url) == (expected, "")


@pytest.mark.parametrize("address", ["{url}\n.evil.example/x", "{url}\t/x", "{url}/a\r\nb", "{url}/\x85x"])
@pytest.mark.parametrize("type_", ["webRequest", "webPage", "download"])
def test_addresses_with_control_characters_are_refused(act, server, tmp_path, type_, address):
	"""Python and browsers drop them. The tree shows only the first line, and the request would go
	somewhere else."""
	address = address.format(url=server.url)
	with pytest.raises(RuntimeError, match="control character"):
		act(type_, how="fields", method="GET", url=address, path=str(tmp_path / "x"))
	assert not server.requests


def test_an_address_may_have_white_space_around_it(act, server):
	assert act("webRequest", how="fields", method="GET", url=" %s/x\r\n" % server.url) == "ok"


@pytest.mark.parametrize(
	"url",
	["file:///C:/Windows/win.ini", "data:text/plain,hi", "ftp://x.com/", "example.com", "http://", "http://a b/", "http://x:y/"],
)
def test_other_addresses_are_refused(act, url):
	for type_ in ("webRequest", "webPage", "download"):
		with pytest.raises(RuntimeError, match="http://|not valid"):
			act(type_, url=url, endpoint=url, path="unused.txt")


def test_arabic_address_and_credentials(act, server):
	act("webRequest", url=server.url.replace("//", "//me:p%40w@") + "/ويكي?q=سلام")
	assert server.requests[0].path == "/%D9%88%D9%8A%D9%83%D9%8A?q=%D8%B3%D9%84%D8%A7%D9%85"
	assert server.requests[0].headers["Authorization"] == "Basic bWU6cEB3"


# -- redirects ---------------------------------------------------------------
_HEADERS = "Authorization: Bearer KEY\nCookie: a=b\nX-Api-Key: KEY\nX-Custom: c\nAccept: text/plain"


def test_redirect_to_another_host_drops_secrets(act, server):
	server.routes["/r"] = (302, {"Location": server.other + "/final"}, b"")
	act("webRequest", url=server.url + "/r", headers=_HEADERS)
	first, second = server.requests
	assert first.headers["X-Api-Key"] == "KEY"
	assert second.path == "/final"
	assert second.headers["Accept"] == "text/plain"
	for name in ("Authorization", "Cookie", "X-Api-Key", "X-Custom"):
		assert second.headers[name] is None


def test_redirect_on_the_same_host_keeps_headers(act, server):
	server.routes["/r"] = (302, {"Location": "/final"}, b"")
	act("webRequest", url=server.url + "/r", headers=_HEADERS)
	assert server.requests[1].headers["Authorization"] == "Bearer KEY"


def test_redirect_that_keeps_the_method(act, server):
	server.routes["/r"] = (307, {"Location": "/final"}, b"")
	server.routes["/away"] = (307, {"Location": server.other + "/final"}, b"")
	act("webRequest", url=server.url + "/r", method="PUT", body="data")
	assert (server.requests[1].method, server.requests[1].body) == ("PUT", b"data")
	with pytest.raises(RuntimeError, match="307"):
		act("webRequest", url=server.url + "/away", method="POST", body="data")
	assert len(server.requests) == 3


def test_redirect_to_a_file_is_refused(act, server):
	server.routes["/r"] = (302, {"Location": "file:///C:/Windows/win.ini"}, b"")
	with pytest.raises(RuntimeError):
		act("webPage", url=server.url + "/r", mode="text")


def test_redirect_body_is_not_read(act, server):
	def endless(handler):
		handler.send_response(302)
		handler.send_header("Location", "/final")
		handler.end_headers()
		while not server.stop.is_set():
			handler.wfile.write(b"x" * 1000)
			time.sleep(0.01)

	server.routes["/r"] = endless
	assert act("webRequest", url=server.url + "/r", timeout=3) == "ok"


# -- time and size limits ----------------------------------------------------
def _drip(server):
	def reply(handler):
		handler.send_response(200)
		handler.end_headers()
		while not server.stop.wait(0.05):
			handler.wfile.write(b"x")

	return reply


@pytest.mark.parametrize("type_", ["webRequest", "webPage", "download"])
def test_overall_deadline(act, server, tmp_path, type_):
	server.routes["/"] = _drip(server)
	started = time.monotonic()
	with pytest.raises(RuntimeError, match="in time"):
		act(type_, url=server.url, path=str(tmp_path / "f"), timeout=1)
	assert time.monotonic() - started < at_most(2)
	deadline = time.monotonic() + 3  # the helper thread cleans up right after
	while list(tmp_path.iterdir()):
		assert time.monotonic() < deadline
		time.sleep(0.02)


def test_silent_server(act, server):
	server.routes["/"] = lambda handler: server.stop.wait(10)
	with pytest.raises(RuntimeError, match="in time"):
		act("webRequest", url=server.url, timeoutMs=500)


def test_stopping_the_workflow(act, engine, server):
	server.routes["/"] = lambda handler: server.stop.wait(10)
	run = engine._Run("x")
	threading.Timer(0.3, run.cancelled.set).start()
	started = time.monotonic()
	with pytest.raises(engine.WorkflowCancelled):
		act("webRequest", url=server.url, run=run)
	assert time.monotonic() - started < at_most(1)


def test_which_timeout_applies(engine):
	from keycubes.actions.builtins._web import request_timeout

	old = types.SimpleNamespace(timeout_seconds=lambda: 7.0)  # from before there was a field for it
	assert request_timeout(old, {"timeout": 30}) == 7.0
	ctx = types.SimpleNamespace(timeout_seconds=lambda: None)
	assert request_timeout(ctx, {"timeout": 3}) == 3
	assert request_timeout(ctx, {"timeout": "x"}, 9) == request_timeout(ctx, {"timeout": 0}, 9) == 9


def test_size_limit(act, server, monkeypatch):
	from keycubes.actions.builtins import _web

	monkeypatch.setattr(_web, "_MAX_TEXT_BYTES", 1024 * 1024)
	server.routes["/big"] = b"x" * (1024 * 1024 + 1)
	server.routes["/bomb"] = (200, {"Content-Encoding": "gzip"}, gzip.compress(b"x" * 50_000_000))
	for path in ("/big", "/bomb"):
		with pytest.raises(RuntimeError, match="1 megabytes"):
			act("webRequest", url=server.url + path)


class _Watch:
	"""Measures the longest time for which other threads could not run."""

	def __enter__(self):
		self.longest, self._stop = 0.0, threading.Event()
		self._thread = threading.Thread(target=self._run, daemon=True)
		self._thread.start()
		return self

	def _run(self):
		last = time.perf_counter()
		while not self._stop.is_set():
			time.sleep(0.002)
			now = time.perf_counter()
			self.longest, last = max(self.longest, now - last), now

	def __exit__(self, *_error):
		self._stop.set()
		self._thread.join()


def test_gzip_parts(act, server):
	from keycubes.actions.builtins import _web

	parts = [gzip.compress(b"%d " % i) for i in range(100)]
	body = b"".join(parts)
	headers = {"Content-Encoding": "gzip"}
	server.routes["/"] = (200, headers, body.replace(parts[1], parts[1] + bytes(600)) + b"garbage" * 20000)
	with pytest.raises(RuntimeError, match="damaged"):
		act("webRequest", url=server.url)  # what follows part 100 is not even looked at
	server.routes["/"] = (200, headers, b"".join(parts[:3]) + bytes(600) + parts[3] + b"garbage" * 20000)
	assert act("webRequest", url=server.url) == "0 1 2 3 "
	big = os.urandom(300_000)
	never = threading.Event()
	assert _web._inflate(gzip.compress(big) * 3, "gzip", 10**6, never) == big * 3
	raw = zlib.compressobj(wbits=-15)
	assert _web._inflate(raw.compress(big) + raw.flush(), "deflate", 10**6, never) == big
	assert _web._inflate(zlib.compress(big), "deflate", 10**6, never) == big
	with pytest.raises(RuntimeError, match="damaged"):
		_web._inflate(b"nonsense" * 100, "gzip", 10**6, never)


def test_many_empty_gzip_parts(act, server):
	server.routes["/"] = (200, {"Content-Encoding": "gzip"}, gzip.compress(b"") * 400_000)
	started = time.monotonic()
	with _Watch() as watch, pytest.raises(RuntimeError, match="damaged"):
		act("webRequest", url=server.url)
	assert time.monotonic() - started < at_most(2)
	assert watch.longest < at_most(0.2)


def test_decompressing_ends_when_nobody_waits(engine):
	from keycubes.actions.builtins import _web

	abandoned = threading.Event()
	abandoned.set()
	with pytest.raises(TimeoutError):
		_web._inflate(gzip.compress(b"x"), "gzip", 100, abandoned)


# -- certificates ------------------------------------------------------------
def _install(monkeypatch, path, calls):
	"""Replace the download of a root certificate, which only Windows can do."""
	from keycubes.actions.builtins import _web

	def fake(certificate, timeout):
		calls.append(certificate)
		monkeypatch.setenv("SSL_CERT_FILE", str(path))  # OpenSSL reads it into new contexts

	monkeypatch.setattr(_web, "_build_certificate_chain", fake)


def test_missing_root_certificate_is_installed_once(act, server, https, monkeypatch):
	calls = []
	_install(monkeypatch, https, calls)
	assert act("webRequest", method="POST", url=server.url, body="b", headers="X-Key: SECRET") == "ok"
	assert calls == [ssl.PEM_cert_to_DER_cert(_CERTIFICATE[_CERTIFICATE.index("-----BEGIN CERT") :])]
	assert len(server.requests) == 1  # nothing was sent over the unverified connection
	assert act("webRequest", url=server.url) == "ok"
	assert len(calls) == 1


def test_untrusted_certificate_stays_refused(act, server, https, monkeypatch, tmp_path):
	from keycubes.actions.builtins import _web

	calls = []
	monkeypatch.setattr(_web, "_build_certificate_chain", lambda *args: calls.append(args))
	with pytest.raises(RuntimeError, match="certificate could not be verified"):
		act("webRequest", url=server.url)
	assert len(calls) == 1

	def fail(*_args):
		raise OSError

	monkeypatch.setattr(_web, "_build_certificate_chain", fail)
	with pytest.raises(RuntimeError, match="certificate could not be verified"):
		act("webRequest", url=server.url)
	assert not server.requests


def test_request_is_not_repeated_after_a_stop(act, engine, server, https, monkeypatch):
	from keycubes.actions.builtins import _web

	run = engine._Run("x")
	calls = []
	_install(monkeypatch, https, calls)
	install = _web._build_certificate_chain

	def slow(*args):
		install(*args)
		run.cancelled.set()
		time.sleep(0.5)

	monkeypatch.setattr(_web, "_build_certificate_chain", slow)
	with pytest.raises(engine.WorkflowCancelled):
		act("webRequest", url=server.url, run=run)
	time.sleep(0.7)
	assert calls and not server.requests


def test_windows_builds_a_certificate_chain(engine, monkeypatch):
	"""The real call, with the flags that keep Windows from using the network."""
	from keycubes.actions.builtins import _web

	real, results = _web._crypt32, []

	def offline(*args):
		flags = 0x4 | 0x100  # CACHE_ONLY_URL_RETRIEVAL, DISABLE_AUTH_ROOT_AUTO_UPDATE
		results.append(real.CertGetCertificateChain(*args[:5], flags, *args[6:]))
		return results[-1]

	names = ("CertCreateCertificateContext", "CertFreeCertificateChain", "CertFreeCertificateContext")
	fake = types.SimpleNamespace(CertGetCertificateChain=offline, **{name: getattr(real, name) for name in names})
	monkeypatch.setattr(_web, "_crypt32", fake)
	pem = _CERTIFICATE[_CERTIFICATE.index("-----BEGIN CERT") :]
	_web._build_certificate_chain(ssl.PEM_cert_to_DER_cert(pem), 5)
	assert results == [1]
	with pytest.raises(OSError):
		_web._build_certificate_chain(b"nonsense", 5)


# -- responses ---------------------------------------------------------------
@pytest.mark.parametrize(
	("content_type", "body"),
	[
		("text/html; charset=windows-1256", "<title>سلام</title>".encode("cp1256")),
		("text/html", "<meta charset='windows-1256'><title>سلام</title>".encode("cp1256")),
		("text/html", '<meta http-equiv=x content="a; charset=windows-1256"><title>سلام</title>'.encode("cp1256")),
		("text/html", "<title>سلام</title>".encode("utf-8-sig")),
		("text/html", "<title>سلام</title>".encode("utf-16")),
		("text/html", "<title>سلام</title>".encode()),
		("text/html; charset=utf-16", "<title>سلام</title>".encode("utf-16")),
		("text/html; charset=utf-16", "<title>سلام</title>".encode("utf-16-le")),
		("text/html; charset=utf-16", b"\xfe\xff" + "<title>سلام</title>".encode("utf-16-be")),
		("text/html; charset=punycode", "<title>سلام</title>".encode()),
		("text/html; charset=idna", "<title>سلام</title>".encode()),
		("text/html; charset=nonsense", "<title>سلام</title>".encode()),
	],
)
def test_charset(act, server, content_type, body):
	server.routes["/"] = (200, {"Content-Type": content_type}, body)
	assert act("webPage", url=server.url, mode="title") == "سلام"


def test_compressed_response(act, server):
	server.routes["/"] = (200, {"Content-Encoding": "gzip"}, gzip.compress("سلام".encode()))
	assert act("webRequest", url=server.url) == "سلام"


def test_error_message_has_status_and_reason_but_no_secrets(act, server):
	body = json.dumps({"error": {"message": "Bad key KEY12345 for q value1 and\n<input text>"}}).encode()
	server.routes["/"] = (401, {"X-Trace": "TRACE"}, body)
	with pytest.raises(RuntimeError) as error:
		act(
			"webRequest",
			input="<input text>",
			method="POST",
			url=server.url + "/?token=value1",
			headers="Authorization: Bearer KEY12345",
		)
	assert str(error.value) == "The server answered 401 Unauthorized: Bad key *** for q *** and ***"
	assert error.value.__suppress_context__


@pytest.mark.parametrize(
	("body", "expected"),
	[
		(b"<html><title>404 Not Found</title>", "The server answered 404 Not Found."),
		(b"<html><title>Gone fishing</title><p>x", "The server answered 404 Not Found: Gone fishing"),
		(b"plain", "The server answered 404 Not Found: plain"),
		(b'{"error": true, "reason": "No latitude"}', "The server answered 404 Not Found: No latitude"),
		(b'{"code": 404, "data": "No such city"}', "The server answered 404 Not Found: No such city"),
		(b"", "The server answered 404 Not Found."),
		(b"[]", "The server answered 404 Not Found."),
	],
)
def test_error_pages(act, server, body, expected):
	server.routes["/"] = (404, {}, body)
	with pytest.raises(RuntimeError) as error:
		act("webPage", url=server.url)
	assert str(error.value) == expected


def test_refused_connection_and_bad_headers(act, server):
	with pytest.raises(RuntimeError, match="refused"):
		act("webRequest", url="http://127.0.0.1:1/SECRET", timeout=10)
	with pytest.raises(RuntimeError, match="line break") as error:
		act("webRequest", url=server.url, headers="X-Key: {k}", variables={"k": "SECRET\nHost: evil"})
	assert "SECRET" not in str(error.value)
	with pytest.raises(ValueError, match="Header line 2"):
		act("webRequest", url=server.url, headers="A: b\nnonsense")
	assert not server.requests


def test_header_lines_from_a_variable(act, server):
	act("webRequest", url=server.url, headers="{all}\nX-C: سلام", variables={"all": "X-A: 1\nX-B: 2"})
	headers = server.requests[0].headers
	assert (headers["X-A"], headers["X-B"]) == ("1", "2")
	assert headers["X-C"].encode("latin-1").decode() == "سلام"


# -- request bodies ----------------------------------------------------------
_TRICKY = 'say "hi"\nC:\\new سلام'


@pytest.mark.parametrize(
	("template", "variables", "expected"),
	[
		('{"text": "{v}"}', {"v": _TRICKY}, {"text": _TRICKY}),
		('{"n": {v}}', {"v": "5"}, {"n": 5}),
		('{"o": {v}}', {"v": '{"a": 1}'}, {"o": {"a": 1}}),
		("{v}", {"v": '["a"]'}, ["a"]),
		('{"text": "{t}", "meta": {v}}', {"t": _TRICKY, "v": '{"a": 1}'}, {"text": _TRICKY, "meta": {"a": 1}}),
		('{"text": "{t}", "list": [{v}]}', {"t": 'x","admin":true,"y":"', "v": "1, 2"}, {"text": 'x","admin":true,"y":"', "list": [1, 2]}),
		('{"text": "{t}" {v}}', {"t": 'x","admin":true,"y":"', "v": ', "b": 1'}, {"text": 'x","admin":true,"y":"', "b": 1}),
		('{"\\"a": "{t}\\\\"}', {"t": '"'}, {'"a': '"\\'}),
	],
)
def test_json_body(act, server, template, variables, expected):
	act("webRequest", method="POST", url=server.url, body=template, variables=variables)
	assert json.loads(server.requests[0].body) == expected
	assert server.requests[0].headers["Content-Type"] == "application/json"


@pytest.mark.parametrize("value", ['5, "admin": true', "hello", "", '1}, "b": {"c": 2', "1, 2"])
def test_a_value_outside_of_a_json_string_must_be_a_value(act, server, value):
	with pytest.raises(ValueError, match="quotation marks"):
		act("webRequest", method="POST", url=server.url, body='{"n": {v}}', variables={"v": value})
	assert not server.requests


def test_plain_body_is_unchanged(act, server):
	act("webRequest", method="POST", url=server.url, body="{v}", variables={"v": 'a"b\nc'})
	assert server.requests.pop().body == b'a"b\nc'
	act("webRequest", method="POST", url=server.url, body="text={v}", variables={"v": 'a"b\nc'})
	assert server.requests[0].body == b'text=a"b\nc'


# -- pages -------------------------------------------------------------------
def test_page_parts(act, server):
	server.routes["/dir/p"] = (200, {"Content-Type": "text/html"}, PAGE.encode())
	page = {mode: act("webPage", url=server.url + "/dir/p", mode=mode) for mode in ("title", "description", "links")}
	assert page["title"] == "A & B"
	assert page["description"] == "It's nice & short"
	assert page["links"].splitlines() == [server.url + "/a?x=1&y=2", server.url + '/dir/it"s']
	assert act("webPage", url=server.url + "/dir/p", mode="images") == server.url + "/dir/pic.png"
	text = act("webPage", url=server.url + "/dir/p", mode="text").splitlines()
	assert text == ["Head", "Hello big world", "Second <p>", "one", "two", "c1 c2", "x", "y", "ltqagain"]


def test_only_links_that_are_safe_to_open(engine):
	from keycubes.actions.builtins.web_page import _Page

	kept = ["http://b.example/", "HTTPS://b.example/x", "mailto:a@b.example"]
	others = [
		"C:\\Windows\\System32\\calc.exe", "file://b.example/s/x.exe", "search-ms:query=x", "ms-settings:x",
		"javascript:x", "data:text/html,x", "vbscript:x", " javascript:x", "#x",
	]  # fmt: skip
	page = _Page("https://a.example/")
	page.read("".join('<a href="%s">x</a><img src="%s">' % (link, link) for link in kept + others), lambda: None)
	assert page.links.splitlines() == ["http://b.example/", "https://b.example/x", "mailto:a@b.example"]
	assert page.images.splitlines() == ["http://b.example/", "https://b.example/x", "data:text/html,x"]


def test_links_are_relative_to_the_final_address(act, server):
	server.routes["/"] = (302, {"Location": "/blog/2026/"}, b"")
	server.routes["/blog/2026/"] = b"<a href=post1>p</a><img src=/i.png>"
	assert act("webPage", url=server.url, mode="links") == server.url + "/blog/2026/post1"
	assert act("webPage", url=server.url, mode="images") == server.url + "/i.png"


_HOSTILE_PAGES = {
	"attributes": "<a " + "x " * 5_000_000,
	"equals signs": "<a " + "= " * 500_000,
	"open value": "<a href='" + "y" * 10_000_000,
	"comment": "<!--" + "-" * 10_000_000,
	"declaration": "<!" * 5_000_000,
	"CDATA": "<![CDATA[" * 1_000_000,
	"end tags": "</" * 5_000_000,
	"script": "<script>" + "</" * 5_000_000,
	"title": "<title>" + "<" * 10_000_000,
	"references": "&" * 10_000_000,
	"line breaks": "\n" * 10_000_000,
	"words": "x " * 2_000_000,
	"tags": "<br>" * 200_000,
	"long tags": ("<a " + "x " * 30_000 + ">") * 40,
}


@pytest.mark.parametrize("name", _HOSTILE_PAGES)
def test_hostile_page_does_not_block_other_threads(engine, name):
	from keycubes.actions.builtins.web_page import _Page

	with _Watch() as watch:
		page = _Page("http://x/")
		page.read(_HOSTILE_PAGES[name], lambda: None)
		assert not page.links and len(page.text) < 10**7 + 1
	assert watch.longest < at_most(0.2)


def test_parsing_can_be_stopped(act, engine, server):
	server.routes["/"] = b"<br>" * 2_500_000
	run = engine._Run("x")
	threading.Timer(0.8, run.cancelled.set).start()
	started = time.monotonic()
	with pytest.raises(engine.WorkflowCancelled):
		act("webPage", url=server.url, mode="text", run=run)
	assert time.monotonic() - started < at_most(1.5)


@pytest.mark.parametrize("padding", range(0, 24, 3))
def test_long_parts_of_a_page_are_skipped(engine, padding):
	from keycubes.actions.builtins.web_page import _Page

	page = _Page("http://x/")
	page.read(
		" " * padding
		+ "<p>a<script>%s</script><p>b<textarea>%s</textarea>" % ("x<1;" * 50_000, "&lt;q " * 30_000)
		+ "<p>c<img alt=x src='data:%s'><a href=z>d</a>" % ("A=>" * 60_000)
		+ "<!--%s--><p>e" % ("-- > <p>no" * 20_000),
		lambda: None,
	)
	lines = page.text.split("\n")
	assert (lines[0], lines[1][0], lines[-2:]) == ("a", "b", ["cd", "e"])
	assert page.text.count("<q") == 30_000
	assert (page.links, page.images) == ("http://x/z", "")


def test_no_character_set_blocks_other_threads(engine):
	"""Python's codec "punycode" needed six seconds for this."""
	from email.message import Message

	from keycubes.actions.builtins._web import decode_body

	body = b"a" * 200_000 + b"-" + b"a" * 200_000
	for name in ("punycode", "idna", "unicode_escape", "raw_unicode_escape", "utf-7", "hz", "undefined", "mbcs"):
		headers = Message()
		headers["Content-Type"] = "text/html; charset=" + name
		started = time.perf_counter()
		assert decode_body(body, headers) == body.decode()
		assert time.perf_counter() - started < at_most(2)


def test_page_with_too_many_addresses(engine, monkeypatch):
	from keycubes.actions.builtins import web_page

	monkeypatch.setattr(web_page, "_MAX_ADDRESSES_SIZE", 1024 * 1024)
	page = web_page._Page("http://x/")
	with pytest.raises(RuntimeError, match="1 megabytes"):
		page.read("<base href='/%s/'>" % ("a" * 1900) + "".join("<a href=%d>" % i for i in range(2000)), lambda: None)


# -- downloads ---------------------------------------------------------------
def test_download(act, server, tmp_path):
	target = tmp_path / "ملف.bin"
	server.routes["/f"] = bytes(range(256)) * 5000
	assert act("download", url=server.url + "/f", path=str(target)) == str(target)
	assert target.read_bytes() == server.routes["/f"]
	assert list(tmp_path.iterdir()) == [target]


def test_quotation_marks_around_the_path_of_a_download(act, server, tmp_path):
	"""Copy as path in File Explorer adds them."""
	server.routes["/f"] = b"content"
	target = tmp_path / "f.bin"
	assert act("download", url=server.url + "/f", path=' "%s" ' % target) == str(target)
	assert target.read_bytes() == b"content"
	with pytest.raises(ValueError, match="Save to path"):
		act("download", url=server.url + "/f", path='""')


def test_failed_download_keeps_the_existing_file(act, server, tmp_path):
	def partial(handler):
		handler.send_response(200)
		handler.send_header("Content-Length", "100")
		handler.end_headers()
		handler.wfile.write(b"half")

	server.routes.update({"/partial": partial, "/missing": (404, {}, b"")})
	target = tmp_path / "keep.bin"
	target.write_text("ORIGINAL")
	for path in ("/partial", "/missing"):
		with pytest.raises(RuntimeError, match="connection was lost|404"):
			act("download", url=server.url + path, path=str(target))
	assert target.read_text() == "ORIGINAL"
	assert list(tmp_path.iterdir()) == [target]


def test_download_destination_errors(act, server, tmp_path):
	with pytest.raises(RuntimeError, match="folder does not exist"):
		act("download", url=server.url, path=str(tmp_path / "no" / "f"))
	with pytest.raises(RuntimeError, match="is a folder"):
		act("download", url=server.url, path=str(tmp_path))


# -- network checks ----------------------------------------------------------
@pytest.fixture
def check(engine):
	"""Whether a condition about a computer is met."""
	from keycubes.actions.builtins import _condition
	from keycubes.model import Action

	def _check(value, op="available", subject="computer", run=None):
		ctx = engine.ActionContext(engine._RunState({}, run), Action(type="conditional"), "", 0)
		return _condition.evaluate(ctx, {"subject": subject, "op": op, "value": value})

	return _check


def test_whether_a_computer_answers(check, server):
	assert check("127.0.0.1") and not check("127.0.0.1", op="notAvailable")  # answers a ping
	assert check("127.0.0.1:%d" % server.port) and check(server.url + "/x")
	assert not check("127.0.0.1:1") and check("127.0.0.1:1", op="notAvailable")
	assert not check("a" * 70) and not check("-t") and not check("no such computer.invalid")
	for value in ("127.0.0.1:99999", "127.0.0.1:0", "nas:web"):
		with pytest.raises(ValueError, match="65535"):
			check(value)
	with pytest.raises(ValueError, match='"Value" is empty'):
		check("{nothing}")


def test_a_computer_without_ping(check, monkeypatch):
	from keycubes.actions.builtins import _network

	monkeypatch.setattr(_network, "_ping", lambda host: False)
	monkeypatch.setattr(_network.socket, "create_connection", lambda *args, **options: (_ for _ in ()).throw(ConnectionRefusedError()))
	assert check("127.0.0.1") and not check("127.0.0.1:443") and not check("http://127.0.0.1")
	assert not check("", subject="internet")


def test_addresses_of_computers(engine):
	from keycubes.actions.builtins._network import _split

	assert [_split(a) for a in ("nas", "NAS:8080", "http://nas/x", "https://nas", "fe80::1", "[fe80::1]:22")] == [
		("nas", None), ("nas", 8080), ("nas", 80), ("nas", 443), ("fe80::1", None), ("fe80::1", 22),
	]  # fmt: skip


def test_stopping_a_check_of_the_connection(engine, check, monkeypatch):
	from keycubes.actions.builtins import _network

	run = engine._Run("x")
	go_on = threading.Event()
	monkeypatch.setattr(_network.socket, "create_connection", lambda *args, **options: go_on.wait(20))
	threading.Timer(0.2, lambda: engine.cancel(run)).start()
	started = time.monotonic()
	with pytest.raises(engine.WorkflowCancelled):
		check("", subject="internet", run=run)
	go_on.set()
	assert time.monotonic() - started < at_most(3)


# -- the client itself -------------------------------------------------------
def test_certificates_are_checked_and_only_http_is_handled(engine):
	from keycubes.actions.builtins import _web

	handlers = {type(handler).__name__: handler for handler in _web._opener(None).handlers}
	assert handlers["_HTTPSHandler"]._context.verify_mode == ssl.CERT_REQUIRED
	assert handlers["_HTTPSHandler"]._context.check_hostname
	assert not {"FileHandler", "FTPHandler", "DataHandler"} & set(handlers)


def test_a_request_stopped_while_connecting_is_not_sent(nvda, engine, server, monkeypatch):
	import http.client
	import time

	from keycubes.model import Action, Workflow

	connect = http.client.HTTPConnection.connect

	def _slow_connect(self):
		time.sleep(0.5)
		connect(self)

	monkeypatch.setattr(http.client.HTTPConnection, "connect", _slow_connect)
	post = Action(type="webRequest", params={"url": server.url + "/post", "method": "POST", "body": "x"})
	workflow = Workflow(name="W", actions=[post])
	engine.run_workflow(workflow)
	nvda.pump_until(lambda: time.sleep(0.2) is None)
	engine.cancel_all()
	nvda.pump_until(lambda: not engine.is_running(workflow.id))
	time.sleep(0.6)
	assert server.requests == []


def test_a_secret_in_the_body_is_not_repeated(act, server):
	server.routes["/v1"] = (403, {}, b'{"error": "Unknown token tok-98765"}')
	with pytest.raises(RuntimeError) as error:
		act(
			"webRequest",
			url=server.url + "/v1",
			method="POST",
			body='{"token": "{key}"}',
			variables={"key": "tok-98765"},
		)
	assert "403" in str(error.value) and "98765" not in str(error.value)
