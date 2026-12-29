# -*- coding: UTF-8 -*-
# Keycubes - the web client behind every action that makes an HTTP request. Not itself
# an action.
#
# Actions call fetch() for text and fetch_to_file() for downloads. Both run the transfer in
# a helper thread, so a slow server can neither outlast the timeout nor delay "stop all
# workflows". Every failure is raised as a full sentence that names neither the address nor
# the headers, because either can hold a key and errors are spoken and logged.

from __future__ import annotations

import base64
import codecs
import contextlib
import ctypes
import http.client
import json
import re
import socket
import ssl
import urllib.error
import urllib.parse
import urllib.request
import zlib
from ctypes import wintypes
from html.parser import HTMLParser
from typing import Callable, Iterable, Iterator, NamedTuple, Optional

from ..base import Field
from ...translation import _
from ._util import (
	call_in_thread,
	detect_bom,
	has_control_characters,
	open_temp_beside,
	os_error_text,
	redact,
	remove_temp,
	replace_by_temp,
)

#: Used when neither the action nor its saved envelope has a timeout.
DEFAULT_TIMEOUT_S = 30
#: A download may take long; it only fails sooner if no data arrives for this long.
_STALL_TIMEOUT_S = 60
_MEGABYTE = 1024 * 1024
_MAX_TEXT_BYTES = 10 * _MEGABYTE
_MAX_FILE_BYTES = 4096 * _MEGABYTE
_MAX_ERROR_BYTES = 64 * 1024
_CHUNK = 65536
# A compressed body may consist of several parts, each a complete gzip file. An empty part
# takes 20 bytes, so a small response could otherwise hold hundreds of thousands.
_MAX_GZIP_MEMBERS = 100
# How long Windows may take to download a root certificate.
_ROOT_CERTIFICATE_TIMEOUT_S = 15
_ZEROS_RE = re.compile(rb"\0*")

# Some sites refuse Python's default user agent.
_USER_AGENT = "Mozilla/5.0 (Keycubes)"
# The only headers that follow a redirect to another host. A list of headers to remove
# would miss the names that services invent for their API keys.
_HEADERS_FOR_OTHER_HOSTS = {"accept", "accept-language", "accept-encoding", "user-agent"}
# Headers whose values are not worth hiding in an error message.
_PUBLIC_HEADERS = _HEADERS_FOR_OTHER_HOSTS | {"content-type"}
# Headers this module or http.client has to set, whatever a pasted command says.
_MANAGED_HEADERS = {"content-length", "transfer-encoding", "accept-encoding", "connection"}

_HEADER_NAME_RE = re.compile(r"[!#$%&'*+.^_`|~0-9A-Za-z-]+")
# A percent sign that does not start an escape is itself escaped.
_STRAY_PERCENT_RE = re.compile(r"%(?![0-9A-Fa-f]{2})")
# The character sets that a web page can have, by the names that Python uses. Python has more codecs, and some
# of them need seconds for a short text, in which no other thread can go on.
_CHARSETS = {
	"utf-8", "utf-8-sig", "utf-16-le", "utf-16-be", "utf-32-le", "utf-32-be",
	*("cp%d" % number for number in (437, 850, 852, 855, 862, 864, 866, 874, 932, 949, 950, *range(1250, 1259))),
	*("iso8859-%d" % number for number in (*range(2, 12), *range(13, 17))),
	"tis-620", "koi8-r", "koi8-u", "mac-roman", "mac-cyrillic", "gb2312", "gbk", "gb18030", "hz", "big5", "big5hkscs",
	"shift_jis", "euc_jp", "iso2022_jp", "iso2022_kr", "euc_kr",
}  # fmt: skip
_META_CHARSET_RE = re.compile(rb"<meta\b[^>]{0,400}?charset\s{0,9}=\s{0,9}[\"']?\s{0,9}([\w.:-]{1,40})", re.I)


class WebError(RuntimeError):
	"""A request failed. The message is meant to be spoken.

	If the server answered with an error, ``status`` is its number, such as 404, and ``detail``
	the server's own words, without private values."""

	def __init__(self, message: str, status: int = 0, detail: str = "") -> None:
		super().__init__(message)
		self.status = status
		self.detail = detail


# ---------------------------------------------------------------------------
# The timeout field shared by the web actions
# ---------------------------------------------------------------------------
def timeout_field(default: int = DEFAULT_TIMEOUT_S) -> Field:
	"""The editor field that request_timeout() reads. The common option for this
	does not fit actions whose whole point is their result."""
	# Translators: the timeout field of the web and AI actions.
	return Field("timeout", _("&Timeout in seconds"), "int", default=default, more=True)


def request_timeout(ctx, params: dict, default: int = DEFAULT_TIMEOUT_S) -> float:
	"""The timeout to use: the common timeout that a workflow saved without this field may have,
	else the action's field, else the default. The editor removes the common one."""
	try:
		seconds = int(params.get("timeout") or 0)
	except (TypeError, ValueError):
		seconds = 0
	return ctx.timeout_seconds() or (seconds if seconds > 0 else default)


# ---------------------------------------------------------------------------
# Addresses and headers
# ---------------------------------------------------------------------------
def normalize_url(url: str) -> tuple[str, str]:
	"""Turn an address as people write it into one that can be sent: non-ASCII characters
	and spaces are encoded (existing escapes are kept), and the host name is converted to
	its ASCII form. Returns the address and "user:password" if it contained that."""
	url = url.strip()
	if has_control_characters(url):
		# urlsplit would drop some of them, so "good.example<line break>.evil.example" would be another
		# address than the user sees.
		raise WebError(
			# Translators: error when a web address has a line break or a similar character in it.
			_("The web address contains a line break or another control character.")
		)
	try:
		parts = urllib.parse.urlsplit(url)
		host = parts.hostname or ""
		port = parts.port
		if parts.scheme.lower() not in ("http", "https"):
			# Translators: error when a web address is not an http or https address.
			raise WebError(_("The address must start with http:// or https://."))
		if not host or re.search(r"[\s\x00-\x1f\"%<>\\^`{|}]", host):
			raise ValueError
		host = "[%s]" % host if ":" in host else host.encode("idna").decode("ascii")
	except ValueError:  # includes UnicodeError, for host names that cannot exist
		# Translators: error when a web address is not valid.
		raise WebError(_("The web address is not valid.")) from None
	credentials = ""
	if parts.username is not None:
		credentials = "%s:%s" % (
			urllib.parse.unquote(parts.username),
			urllib.parse.unquote(parts.password or ""),
		)
	path = urllib.parse.quote(_STRAY_PERCENT_RE.sub("%25", parts.path or "/"), safe="/%:@!$&'()*+,;=~")
	query = urllib.parse.quote(_STRAY_PERCENT_RE.sub("%25", parts.query), safe="/%:@!$&'()*+,;=~?[]")
	netloc = host if port is None else "%s:%d" % (host, port)
	return urllib.parse.urlunsplit((parts.scheme.lower(), netloc, path, query, "")), credentials


def parse_headers(ctx, template: str) -> dict:
	"""Read the "Name: value" lines of a headers field, and expand their placeholders."""
	headers: dict = {}
	for number, line in enumerate((template or "").splitlines(), 1):
		if ":" in re.sub(r"\{[^{}]*\}", "", line):
			# Expanded line by line, so a line break in a value cannot add a header.
			lines = [ctx.interpolate(line).strip()]
		else:
			lines = ctx.interpolate(line).splitlines()  # a placeholder may hold whole lines
		for text in filter(str.strip, lines):
			name, colon, value = text.partition(":")
			if not colon:
				# Translators: error when a line of the headers field is not a header.
				raise ValueError(_("Header line {number} is not in the form Name: value.").format(number=number))
			headers[name.strip()] = value.strip()
	return headers


def basic_auth(credentials: str) -> str:
	"""The Authorization header value for "user:password"."""
	return "Basic " + base64.b64encode(credentials.encode("utf-8", "replace")).decode("ascii")


def has_header(headers: dict, name: str) -> bool:
	return any(key.lower() == name.lower() for key in headers)


def _checked_headers(headers: dict) -> dict:
	"""Validate headers here: http.client would quote a bad value in its error."""
	checked = {}
	for name, value in headers.items():
		if not _HEADER_NAME_RE.fullmatch(name):
			# Translators: error when the name of an HTTP header is not valid.
			raise WebError(_("A header name contains characters that are not allowed."))
		if re.search(r"[\x00-\x08\x0a-\x1f\x7f]", value):
			# Translators: error when the value of an HTTP header is not valid.
			raise WebError(_("A header value contains a line break or another control character."))
		if name.lower() not in _MANAGED_HEADERS:
			# http.client writes headers as Latin-1; this makes the bytes sent UTF-8.
			checked[name] = value.encode("utf-8", "replace").decode("latin-1")
	return checked


# ---------------------------------------------------------------------------
# Redirects
# ---------------------------------------------------------------------------
def _same_host(old: str, new: str) -> bool:
	"""Whether headers and body may follow a redirect: same scheme, host and port, or the
	usual move of a whole site from http to https."""
	a, b = urllib.parse.urlsplit(old), urllib.parse.urlsplit(new)
	if a.hostname != b.hostname:
		return False
	default = {"http": 80, "https": 443}
	port_a, port_b = a.port or default.get(a.scheme), b.port or default.get(b.scheme)
	return (a.scheme, port_a) == (b.scheme, port_b) or (
		(a.scheme, port_a, b.scheme, port_b) == ("http", 80, "https", 443)
	)


def _connection(base: type, abandoned) -> type:
	"""A variant of an http.client connection that sends nothing once the action has given
	up. Connecting can take long, and the user may have stopped the workflow meanwhile."""

	class Connection(base):
		def connect(self):
			super().connect()
			if abandoned.is_set():
				self.close()
				raise TimeoutError

	return Connection


class _HTTPHandler(urllib.request.HTTPHandler):
	def __init__(self, abandoned) -> None:
		super().__init__()
		self._abandoned = abandoned

	def http_open(self, req):
		return self.do_open(_connection(http.client.HTTPConnection, self._abandoned), req)


class _RedirectHandler(urllib.request.HTTPRedirectHandler):
	def redirect_request(self, req, fp, code, msg, headers, newurl):
		# The caller reads the rest of the redirect's own body, however long it is. Nothing
		# is left to read once it is closed.
		fp.close()
		newurl, _credentials = normalize_url(newurl)
		same_host = _same_host(req.full_url, newurl)
		if code in (307, 308) and req.data is not None:
			# These codes ask for the same request again, which urllib refuses. The body goes
			# to the same host only.
			if not same_host:
				return super().redirect_request(req, fp, code, msg, headers, newurl)
			new = urllib.request.Request(
				newurl,
				data=req.data,
				headers=dict(req.headers),
				origin_req_host=req.origin_req_host,
				unverifiable=True,
				method=req.get_method(),
			)
		else:
			new = super().redirect_request(req, fp, code, msg, headers, newurl)
		if new is not None and not same_host:
			for name in list(new.headers):
				if name.lower() not in _HEADERS_FOR_OTHER_HOSTS:
					del new.headers[name]
		return new


class _CertificateReceived(Exception):
	"""Ends a connection that was only made to see the server's certificate."""

	def __init__(self, certificate: bytes) -> None:
		super().__init__()
		self.certificate = certificate


class _CertificateConnection(http.client.HTTPSConnection):
	def connect(self):
		super().connect()
		# Raised before the request is sent: this server has not been verified.
		raise _CertificateReceived(self.sock.getpeercert(True))


class _HTTPSHandler(urllib.request.HTTPSHandler):
	"""Lets Windows download a missing root certificate, and then tries once more.

	Windows ships with few root certificates and fetches others when one of its own programs
	needs them. Python only reads those already there (python/cpython#65115). NVDA works
	around this for its update check, but only for its own server (updateCheck.py).
	"""

	def __init__(self, abandoned) -> None:
		super().__init__()
		self._abandoned = abandoned

	def https_open(self, req):
		try:
			return self._send(req, self._context)
		except urllib.error.URLError as e:
			if not isinstance(e.reason, ssl.SSLCertVerificationError):
				raise
			try:
				self._update_root_certificates(req)
			except Exception:
				raise e from None
			# A new context, because the certificates are read when it is made.
			return self._send(req, urllib.request.HTTPSHandler()._context)

	def _send(self, req, context):
		return self.do_open(_connection(http.client.HTTPSConnection, self._abandoned), req, context=context)

	def _update_root_certificates(self, req) -> None:
		unverified = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
		unverified.check_hostname = False
		unverified.verify_mode = ssl.CERT_NONE
		try:
			self.do_open(_CertificateConnection, req, context=unverified)
		except _CertificateReceived as e:
			if not self._abandoned.is_set():
				# Leave time for the request itself.
				_build_certificate_chain(e.certificate, min(req.timeout / 2, _ROOT_CERTIFICATE_TIMEOUT_S))


def _opener(abandoned) -> urllib.request.OpenerDirector:
	# Not build_opener(): it adds handlers for file:, ftp: and data: addresses.
	opener = urllib.request.OpenerDirector()
	for handler in (
		urllib.request.ProxyHandler(),
		_HTTPHandler(abandoned),
		_HTTPSHandler(abandoned),
		urllib.request.HTTPDefaultErrorHandler(),
		_RedirectHandler(),
		urllib.request.HTTPErrorProcessor(),
	):
		opener.add_handler(handler)
	return opener


# ---------------------------------------------------------------------------
# Root certificates
# ---------------------------------------------------------------------------
class _CertEnhKeyUsage(ctypes.Structure):
	_fields_ = [("cUsageIdentifier", wintypes.DWORD), ("rgpszUsageIdentifier", ctypes.c_void_p)]


# Not winBindings.crypt32 of NVDA: it leaves out the structure in the middle, which moves the
# later fields on 64-bit Windows, and CertGetCertificateChain then reads invalid memory.
class _CertUsageMatch(ctypes.Structure):
	_fields_ = [("dwType", wintypes.DWORD), ("Usage", _CertEnhKeyUsage)]


class _CertChainPara(ctypes.Structure):
	_fields_ = [
		("cbSize", wintypes.DWORD),
		("RequestedUsage", _CertUsageMatch),
		("RequestedIssuancePolicy", _CertUsageMatch),
		("dwUrlRetrievalTimeout", wintypes.DWORD),
		("fCheckRevocationFreshnessTime", wintypes.BOOL),
		("dwRevocationFreshnessTime", wintypes.DWORD),
		("pftCacheResync", ctypes.c_void_p),
		("pStrongSignPara", ctypes.c_void_p),
		("dwStrongSignFlags", wintypes.DWORD),
	]


_X509_ASN_ENCODING = 1
# A private library object, for the same reason as in _process.py.
_crypt32 = ctypes.WinDLL("crypt32", use_last_error=True)
_crypt32.CertCreateCertificateContext.argtypes = (wintypes.DWORD, ctypes.c_char_p, wintypes.DWORD)
_crypt32.CertCreateCertificateContext.restype = ctypes.c_void_p
_crypt32.CertGetCertificateChain.argtypes = (
	ctypes.c_void_p,
	ctypes.c_void_p,
	ctypes.c_void_p,
	ctypes.c_void_p,
	ctypes.POINTER(_CertChainPara),
	wintypes.DWORD,
	ctypes.c_void_p,
	ctypes.POINTER(ctypes.c_void_p),
)
_crypt32.CertGetCertificateChain.restype = wintypes.BOOL
_crypt32.CertFreeCertificateChain.argtypes = (ctypes.c_void_p,)
_crypt32.CertFreeCertificateChain.restype = None
_crypt32.CertFreeCertificateContext.argtypes = (ctypes.c_void_p,)
_crypt32.CertFreeCertificateContext.restype = wintypes.BOOL


def _build_certificate_chain(certificate: bytes, timeout: float) -> None:
	"""Have Windows find the root of a certificate, which makes it download and install that
	root if Microsoft trusts it. Whether the certificate is valid is not decided here."""
	context = _crypt32.CertCreateCertificateContext(_X509_ASN_ENCODING, certificate, len(certificate))
	if not context:
		raise ctypes.WinError(ctypes.get_last_error())
	try:
		chain = ctypes.c_void_p()
		options = _CertChainPara(
			cbSize=ctypes.sizeof(_CertChainPara), dwUrlRetrievalTimeout=int(timeout * 1000)
		)
		if not _crypt32.CertGetCertificateChain(
			None, context, None, None, ctypes.byref(options), 0, None, ctypes.byref(chain)
		):
			raise ctypes.WinError(ctypes.get_last_error())
		_crypt32.CertFreeCertificateChain(chain)
	finally:
		_crypt32.CertFreeCertificateContext(context)


# ---------------------------------------------------------------------------
# Transfer
# ---------------------------------------------------------------------------
class Response(NamedTuple):
	#: The address of the document, after any redirects.
	url: str
	status: int
	reason: str
	headers: http.client.HTTPMessage
	body: bytes

	def text(self) -> str:
		return decode_body(self.body, self.headers)


def _iter_body(response, limit: int, abandoned) -> Iterator[bytes]:
	"""Read a response in pieces, and check its size and completeness."""
	size = 0
	# read1 returns what has arrived; read would wait for a full chunk, so a server that
	# sends one byte at a time would keep the loop from seeing `abandoned`.
	while chunk := response.read1(_CHUNK):
		if abandoned.is_set():
			raise TimeoutError
		size += len(chunk)
		if size > limit:
			raise too_large(limit)
		yield chunk
	if response.length:
		# Translators: error when a server closed the connection too early.
		raise WebError(_("The connection was lost before the transfer was complete."))


def too_large(limit: int) -> WebError:
	return WebError(
		# Translators: error when a web page or file is larger than the add-on accepts.
		_("The answer is larger than the limit of {size} megabytes.").format(size=limit // _MEGABYTE)
	)


def _damaged() -> WebError:
	# Translators: error when a compressed response is damaged.
	return WebError(_("The server sent a damaged answer."))


def _inflate(data: bytes, encoding: str, limit: int, abandoned) -> bytes:
	"""Undo the Content-Encoding of a body, whose real size may not exceed ``limit``."""
	encoding = encoding.strip().lower()
	if encoding in ("", "identity") or not data:
		return data
	if encoding not in ("gzip", "x-gzip", "deflate"):
		# Translators: error when a server compressed its response in an unknown way.
		raise WebError(_("The server used a compression format that is not supported."))
	try:
		return _inflate_members(data, 47, limit, abandoned)  # gzip or zlib
	except zlib.error:
		pass
	try:
		return _inflate_members(data, -15, limit, abandoned)  # what some servers call "deflate"
	except zlib.error:
		raise _damaged() from None


def _inflate_members(data: bytes, window: int, limit: int, abandoned) -> bytes:
	"""Decompress a body of one or more parts. Garbage after a complete part is ignored.
	Raises zlib.error if the first part is not in the format that ``window`` stands for."""
	view = memoryview(data)
	output: list[bytes] = []
	size = position = members = 0
	while position < len(data):
		if members == _MAX_GZIP_MEMBERS:
			raise _damaged()
		inflater = zlib.decompressobj(window)
		while position < len(data) and not inflater.eof:
			if abandoned.is_set():
				raise TimeoutError
			# In pieces: what follows the end of a part is copied into unused_data.
			piece = view[position : position + _CHUNK]
			try:
				output.append(inflater.decompress(piece, limit + 1 - size))
			except zlib.error:
				if members:
					return b"".join(output)
				raise
			size += len(output[-1])
			if size > limit:
				raise too_large(limit)
			position += len(piece) - len(inflater.unused_data)
		members += 1
		if window < 0:
			break
		position = _ZEROS_RE.match(data, position).end()  # padding
	return b"".join(output)


def _transfer(request: urllib.request.Request, timeout: float, private: list[str], abandoned, receive):
	"""Make a request and return ``receive(response, abandoned)``. Turns every failure into
	a WebError, except TimeoutError. Runs in the helper thread."""
	try:
		with _opener(abandoned).open(request, timeout=timeout) as response:
			return receive(response, abandoned)
	except urllib.error.HTTPError as e:
		try:
			raise _status_error(e, private, abandoned) from None
		finally:
			e.close()
	except urllib.error.URLError as e:
		raise _connection_error(e.reason) from None
	except (OSError, http.client.HTTPException, ValueError) as e:
		raise _connection_error(e) from None


def _connection_error(reason) -> Exception:
	if isinstance(reason, WebError):
		return reason
	if isinstance(reason, TimeoutError):
		return TimeoutError()
	if isinstance(reason, ssl.SSLCertVerificationError):
		# Translators: error when a server's security certificate is not valid.
		return WebError(_("The server's security certificate could not be verified."))
	if isinstance(reason, ssl.SSLError):
		# Translators: error when no encrypted connection could be made.
		return WebError(_("A secure connection to the server could not be made."))
	if isinstance(reason, socket.gaierror):
		# Translators: error when a host name does not exist or there is no internet connection.
		return WebError(_("The server could not be found. Check the address and your connection."))
	if isinstance(reason, ConnectionRefusedError):
		# Translators: error when nothing accepts connections at an address.
		return WebError(_("The server refused the connection."))
	detail = os_error_text(reason) if isinstance(reason, OSError) else type(reason).__name__
	# Translators: error when a web request failed. {detail} is a technical description.
	return WebError(_("The connection failed: {detail}.").format(detail=detail))


def _status_error(error: urllib.error.HTTPError, private: list[str], abandoned) -> WebError:
	# The standard name of the status, not the text the server sent with it.
	status = ("%d %s" % (error.code, http.client.responses.get(error.code, ""))).strip()
	detail = ""
	try:
		data = b""
		while len(data) < _MAX_ERROR_BYTES and not abandoned.is_set():
			chunk = error.fp.read1(_CHUNK)
			if not chunk:
				break
			data += chunk
		data = _inflate(data, error.headers.get("Content-Encoding", ""), _MEGABYTE, abandoned)
		detail = redact(server_message(decode_body(data, error.headers)), private)
	except Exception:
		pass  # the status alone is still a useful answer
	if detail.lower() not in status.lower():
		# Translators: error when a server rejects a request. {status} is for example
		# "404 Not Found"; {detail} is the server's own message.
		message = _("The server answered {status}: {detail}").format(status=status, detail=detail)
		return WebError(message, error.code, detail)
	# Translators: error when a server rejects a request. {status} is for example "404 Not Found".
	return WebError(_("The server answered {status}.").format(status=status), error.code)


class _TitleParser(HTMLParser):
	"""Collects the title of an error page."""

	def __init__(self) -> None:
		super().__init__()
		self._inside = False
		self.title = ""

	def handle_starttag(self, tag, attrs):
		self._inside = tag == "title" and not self.title

	def handle_endtag(self, tag):
		self._inside = False

	def handle_data(self, data):
		if self._inside:
			self.title += data


def server_message(text: str) -> str:
	"""The human-readable part of an error response: the message in a JSON document in one
	of the usual forms, the title of an HTML page, or else the text itself."""
	try:
		data = json.loads(text)
	except (ValueError, RecursionError):
		if not text.lstrip().startswith("<"):
			return text
		parser = _TitleParser()
		# The title comes first. An unclosed tag of many megabytes would block all threads.
		parser.feed(text[:_MAX_ERROR_BYTES])
		return parser.title
	for _depth in range(3):
		if isinstance(data, list) and data:
			data = data[0]
		if not isinstance(data, dict):
			break
		data = next(
			(
				data[key]
				for key in ("error", "message", "detail", "error_description", "title", "reason", "data")
				if data.get(key) and data[key] is not True  # some services say {"error": true, "reason": "..."}
			),
			"",
		)
	return data if isinstance(data, str) else ""


def decode_body(data: bytes, headers) -> str:
	"""Decode a response: by the charset in its header, else by a byte order mark, else by
	the page's own meta tag, else as UTF-8."""
	encoding, skip = detect_bom(data)
	candidates = [headers.get_content_charset(), encoding]
	meta = _META_CHARSET_RE.search(data[:4096])
	if meta:
		candidates.append(meta.group(1).decode("ascii", "replace"))
	for name in [*filter(None, candidates), "utf-8"]:
		try:
			codec = codecs.lookup(name)
		except (LookupError, ValueError):
			continue
		if codec.name in ("iso8859-1", "ascii"):
			codec = codecs.lookup("cp1252")  # which is what these names mean on the web
		elif codec.name in ("utf-16", "utf-32"):
			codec = codecs.lookup(encoding or codec.name + "-le")  # these need the byte order mark
		if codec.name not in _CHARSETS:
			continue
		# In pieces, so that other threads can go on in between.
		decoder = codec.incrementaldecoder("replace")
		pieces = [decoder.decode(data[start : start + _CHUNK]) for start in range(skip, len(data), _CHUNK)]
		return "".join([*pieces, decoder.decode(b"", True)])
	return ""


def _prepare(url: str, headers: Optional[dict], private: Iterable[str]) -> tuple[str, dict, list[str]]:
	"""Normalize the address and headers, and list the values to keep out of messages."""
	url, credentials = normalize_url(url)
	sent = _checked_headers(headers or {})
	if credentials and not has_header(sent, "Authorization"):
		sent["Authorization"] = basic_auth(credentials)
	hidden = list(private) + credentials.split(":")
	for name, value in (headers or {}).items():
		if name.lower() not in _PUBLIC_HEADERS:
			# Also in parts: a server may repeat the key without the "Bearer" in front of it.
			hidden += [value, *(part for part in re.split(r"[\s;,=]+", value) if len(part) > 3)]
	parts = urllib.parse.urlsplit(url)
	hidden += [value for _name, value in urllib.parse.parse_qsl(parts.query)]
	hidden += [part for part in parts.path.split("/") if len(part) >= 16]  # some keys are in the path
	if not has_header(sent, "User-Agent"):
		sent["User-Agent"] = _USER_AGENT
	return url, sent, hidden


def _run(ctx, transfer, timeout: float, discard=None):
	try:
		return call_in_thread(ctx, transfer, timeout, discard)
	except TimeoutError:
		if not getattr(ctx, "_has_timeout_field", False):
			# Translators: error when a web request took too long, and nobody can change how long it may take.
			raise WebError(_("The server did not finish answering in time.")) from None
		raise WebError(
			# Translators: error when a web request took too long.
			_("The server did not finish answering in time. You can set a longer timeout in the action.")
		) from None


def fetch(
	ctx,
	url: str,
	*,
	timeout: float = DEFAULT_TIMEOUT_S,
	method: str = "GET",
	headers: Optional[dict] = None,
	body: Optional[bytes] = None,
	private: Iterable[str] = (),
) -> Response:
	"""Make a request and return the complete response.

	Raises WebError if that is not possible within ``timeout`` seconds, or if the server
	reports an error. ``private`` lists values besides the headers (such as the input) that
	must not appear in the message if the server repeats them.

	``ctx`` is an ActionContext or a Task. Not on the main thread, which would have to wait. This
	function is public, with Response and WebError: see API.md.
	"""
	url, headers, hidden = _prepare(url, headers, private)
	headers["Accept-Encoding"] = "gzip, deflate"

	def _receive(response, abandoned):
		data = b"".join(_iter_body(response, _MAX_TEXT_BYTES, abandoned))
		data = _inflate(data, response.headers.get("Content-Encoding", ""), _MAX_TEXT_BYTES, abandoned)
		return Response(response.url, response.status, response.reason, response.headers, data)

	request = urllib.request.Request(url, data=body, headers=headers, method=method)
	return _run(ctx, lambda abandoned: _transfer(request, timeout, hidden, abandoned, _receive), timeout)


@contextlib.contextmanager
def _saving() -> Iterator[None]:
	"""Report a failure to write the file as that, not as a connection failure."""
	try:
		yield
	except OSError as e:
		raise WebError(
			# Translators: error when a downloaded file could not be saved. {reason} comes
			# from Windows.
			_("The file could not be saved: {reason}.").format(reason=os_error_text(e))
		) from None


def fetch_to_file(
	ctx, url: str, path: str, *, timeout: float, on_percent: Callable[[float], None] = lambda percent: None
) -> None:
	"""Download to ``path``. An existing file is replaced only by a complete download. ``on_percent`` is told how much
	has arrived, on another thread, if the server says how large the file is."""
	url, headers, hidden = _prepare(url, None, ())
	headers["Accept-Encoding"] = "identity"

	def _receive(response, abandoned) -> str:
		temp = ""
		size, received = response.length, 0
		try:
			with _saving():
				out, temp = open_temp_beside(path)
			with out:
				for chunk in _iter_body(response, _MAX_FILE_BYTES, abandoned):
					with _saving():
						out.write(chunk)
					received += len(chunk)
					if size:
						on_percent(100 * received / size)
			return temp
		except BaseException:
			if temp:
				remove_temp(temp)
			raise

	request = urllib.request.Request(url, headers=headers)
	stall_timeout = min(timeout, _STALL_TIMEOUT_S)
	temp = _run(
		ctx,
		lambda abandoned: _transfer(request, stall_timeout, hidden, abandoned, _receive),
		timeout,
		discard=remove_temp,
	)
	try:
		with _saving():
			replace_by_temp(path, temp)
	except WebError:
		remove_temp(temp)
		raise
