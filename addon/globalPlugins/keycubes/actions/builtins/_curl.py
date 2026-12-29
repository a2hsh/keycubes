# -*- coding: UTF-8 -*-
# Keycubes - reads the cURL commands that browsers and API guides offer for copying.
# Not itself an action.
#
# Two notations are understood: bash (single quotes, $'...', "\" at the end of a line) and
# the Windows command prompt (every special character after a "^"). An option that is not
# supported is an error that names the option: ignoring it would send a different request.

from __future__ import annotations

import re
import urllib.parse
import uuid
from dataclasses import dataclass, field
from typing import Callable, Optional

from ...translation import _
from ..json_values import forms
from ._util import interpolate_json
from ._web import basic_auth, has_header

# Short options and the long names they stand for.
_SHORT = {
	"X": "request", "H": "header", "d": "data", "u": "user", "b": "cookie", "A": "user-agent",
	"e": "referer", "F": "form", "G": "get", "I": "head", "L": "location", "k": "insecure",
	"o": "output", "O": "remote-name", "T": "upload-file", "x": "proxy", "m": "max-time",
	"s": "silent", "S": "show-error", "f": "fail", "v": "verbose", "N": "no-buffer",
	"g": "globoff", "#": "progress-bar", "K": "config", "w": "write-out",
}  # fmt: skip
_WITH_VALUE = {
	"request", "header", "data", "data-ascii", "data-raw", "data-binary", "data-urlencode", "json", "user",
	"cookie", "user-agent", "referer", "form", "form-string", "url", "max-time",
}  # fmt: skip
# These change what curl prints or how it connects, not the request or its result here.
# Redirects are always followed, as in the browser the command was copied from.
_NO_EFFECT = {
	"location", "compressed", "silent", "show-error", "fail", "verbose", "no-buffer", "globoff",
	"progress-bar", "no-progress-meter", "http1.1", "http2",
}  # fmt: skip

_ANSI_BYTES_RE = re.compile(r"(?:\\x[0-9A-Fa-f]{1,2}|\\[0-7]{1,3})+")
_ANSI_UNITS_RE = re.compile(r"(?:\\u[0-9A-Fa-f]{1,4}|\\U[0-9A-Fa-f]{1,8})+")
_ANSI_SIMPLE = {
	"n": "\n", "r": "\r", "t": "\t", "a": "\a", "b": "\b", "e": "\x1b", "E": "\x1b", "f": "\f", "v": "\v",
	"\\": "\\", "'": "'", '"': '"', "?": "?",
}  # fmt: skip
_PLACEHOLDER_RE = re.compile(r"\{[^{}\r\n'\"]+\}")


def _unfinished() -> ValueError:
	# Translators: error when a pasted cURL command ends inside quotes.
	return ValueError(_("The cURL command is incomplete: a quotation mark is missing."))


# ---------------------------------------------------------------------------
# Splitting the command into arguments
# ---------------------------------------------------------------------------
def _ansi_escape(text: str, i: int) -> tuple[str, int]:
	"""Decode the escape sequence at ``i`` in a $'...' string; returns text and end."""
	match = _ANSI_BYTES_RE.match(text, i)
	if match:
		numbers = re.findall(r"\\(?:x([0-9A-Fa-f]+)|([0-7]+))", match.group())
		data = bytes((int(h, 16) if h else int(o, 8)) & 0xFF for h, o in numbers)
		try:
			return data.decode("utf-8"), match.end()
		except UnicodeDecodeError:
			return data.decode("latin-1"), match.end()  # Firefox writes \xe9 for the character é
	match = _ANSI_UNITS_RE.match(text, i)
	if match:
		# Browsers write characters beyond U+FFFF as two escapes, which belong together.
		codes = [int(code, 16) for code in re.findall(r"[uU]([0-9A-Fa-f]+)", match.group())]
		joined = "".join(chr(code) for code in codes if code <= 0x10FFFF)
		return joined.encode("utf-16-le", "surrogatepass").decode("utf-16-le", "replace"), match.end()
	following = text[i + 1 : i + 2]
	return _ANSI_SIMPLE.get(following, "\\" + following), i + 2


def _split_bash(text: str) -> list[str]:
	args: list[str] = []
	current: Optional[str] = None
	i = 0
	while i < len(text):
		c = text[i]
		if c.isspace():
			if current is not None:
				args.append(current)
				current = None
			i += 1
			continue
		if c == "\\":
			line_end = re.compile(r"\\[ \t]*(?:\r?\n|$)").match(text, i)
			if line_end:  # spaces after the backslash are a common copying mistake
				i = line_end.end()
				continue
			current = (current or "") + text[i + 1]
			i += 2
			continue
		current = current or ""
		if c == "'":
			end = text.find("'", i + 1)
			if end < 0:
				raise _unfinished()
			current += text[i + 1 : end]
			i = end + 1
		elif text.startswith("$'", i):
			i += 2
			while text[i : i + 1] != "'":
				if i >= len(text):
					raise _unfinished()
				if text[i] == "\\":
					piece, i = _ansi_escape(text, i)
				else:
					piece, i = text[i], i + 1
				current += piece
			i += 1
		elif c == '"':
			i += 1
			while text[i : i + 1] != '"':
				if i >= len(text):
					raise _unfinished()
				if text[i] == "\\" and text[i + 1 : i + 2] in ("\\", '"', "$", "`"):
					i += 1
				elif text[i] == "\\" and (line_end := re.compile(r"\\\r?\n").match(text, i)):
					i = line_end.end()
					continue
				current += text[i]
				i += 1
			i += 1
		else:
			placeholder = _PLACEHOLDER_RE.match(text, i)  # its name may contain a space
			piece = placeholder.group() if placeholder else c
			current += piece
			i += len(piece)
	if current is not None:
		args.append(current)
	return args


def _remove_carets(text: str) -> str:
	"""Do what cmd does before it starts a program."""
	output = []
	quoted = False
	i = 0
	while i < len(text):
		c = text[i]
		following = text[i + 1 : i + 2]
		if c == '"':
			quoted = not quoted
		# Older browsers also put carets inside plain quotes, where cmd keeps them. They are
		# dropped there as well, except before letters and digits, where nobody adds them.
		if c == "^" and following and not (quoted and following.isalnum()):
			if following in "\r\n":
				i = re.compile(r"\^\r?\n?").match(text, i).end()
				line_break = re.compile(r"\r?\n").match(text, i)
				if line_break:  # an escaped line break: the first one only carries the escape
					output.append("\n")
					i = line_break.end()
				continue
			output.append(following)
			i += 2
			continue
		output.append(c)
		i += 1
	return "".join(output)


def _split_cmd(text: str) -> list[str]:
	# Browsers start every argument with ^" and double each backslash in it. Windows
	# programs only undo that doubling in front of a quote, so it is undone here.
	from_browser = '^"' in text
	text = _remove_carets(text)
	args: list[str] = []
	current: Optional[str] = None
	quoted = False
	i = 0
	while i < len(text):
		c = text[i]
		if c.isspace() and not quoted:
			if current is not None:
				args.append(current)
				current = None
			i += 1
			continue
		current = current or ""
		if c == "\\":
			run = re.compile(r"\\+").match(text, i).end() - i
			i += run
			if text[i : i + 1] == '"':
				current += "\\" * (run // 2)
				if run % 2:
					current += '"'
					i += 1
			else:
				current += "\\" * ((run + 1) // 2 if from_browser and quoted else run)
		elif c == '"':
			if quoted and text[i + 1 : i + 2] == '"':
				current += '"'
				i += 2
			else:
				quoted = not quoted
				i += 1
		else:
			current += c
			i += 1
	if quoted:
		raise _unfinished()
	if current is not None:
		args.append(current)
	return args


def split_command(text: str) -> list[str]:
	"""Split a cURL command into its arguments, without the leading "curl"."""
	text = text.strip()
	is_cmd = re.search(r'\^"|\^[ \t]*\r?\n', text)
	args = _split_cmd(text) if is_cmd else _split_bash(text)
	if args and args[0] == "$":  # the prompt in many guides
		args = args[1:]
	if args and args[0].lower() in ("curl", "curl.exe"):
		args = args[1:]
	return args


# ---------------------------------------------------------------------------
# Reading the arguments
# ---------------------------------------------------------------------------
@dataclass
class CurlRequest:
	url: str = ""
	method: str = "GET"
	headers: dict = field(default_factory=dict)
	body: Optional[bytes] = None
	max_time: Optional[float] = None
	#: Values that must not appear in error messages, besides the headers.
	private: list[str] = field(default_factory=list)


def _options(args: list[str]):
	"""Yield ``(long name, value, option as written)``; the name is "" for an address."""
	pending = iter(args)

	def _value(option: str) -> str:
		value = next(pending, None)
		if value is None:
			# Translators: error when an option at the end of a cURL command has no value.
			raise ValueError(_("The cURL option {option} needs a value.").format(option=option))
		return value

	for arg in pending:
		if arg.startswith("--") and len(arg) > 2:
			# curl itself does not accept --name=value, but the meaning is clear. The value is
			# never part of an error message: it may be a password.
			option, equals, attached = arg.partition("=")
			name = option[2:]
			if name not in _WITH_VALUE:
				yield name, None, option
			else:
				yield name, attached if equals else _value(option), option
		elif arg.startswith("-") and len(arg) > 1 and arg != "--":
			# Short options can be joined, and the last one can have its value attached.
			for i, letter in enumerate(arg[1:], 2):
				option = "-" + letter
				name = _SHORT.get(letter, "")
				if name in _WITH_VALUE:
					yield name, arg[i:] or _value(option), option
					break
				yield name or option, None, option
				if name not in _NO_EFFECT and name not in ("get", "head"):
					break  # the caller refuses it; what follows may be its value
		elif arg != "--":
			yield "", arg, ""


def _refuse(name: str, option: str) -> ValueError:
	if name in ("insecure", "proxy-insecure"):
		return ValueError(
			_(
				# Translators: error for the cURL option -k. {option} is the option as written.
				"The cURL option {option} turns off the check of the server's identity, which is not "
				"supported. Remove it from the command."
			).format(option=option)
		)
	if name in ("output", "remote-name", "output-dir"):
		return ValueError(
			_(
				# Translators: error for the cURL options that save to a file. {option} is the option.
				"The cURL option {option} is not supported. To save the answer, use the action's "
				"output or the Download file action."
			).format(option=option)
		)
	# Translators: error for other cURL options. {option} is the option as written, such as --proxy.
	return ValueError(_("The cURL option {option} is not supported.").format(option=option))


def _refuse_file(option: str) -> ValueError:
	return ValueError(
		# Translators: error when a cURL command would read a file. {option} is the option.
		_("The cURL option {option} reads a file here, which is not supported.").format(option=option)
	)


def _multipart(parts: list[tuple[str, str, str]]) -> tuple[bytes, str]:
	"""Build a multipart/form-data body; returns it and its content type."""
	boundary = "Keycubes" + uuid.uuid4().hex
	output = b""
	for name, value, content_type in parts:
		quoted = name.replace("\\", "\\\\").replace('"', "%22").replace("\r", "%0D").replace("\n", "%0A")
		head = '--%s\r\nContent-Disposition: form-data; name="%s"\r\n' % (boundary, quoted)
		if content_type:
			head += "Content-Type: %s\r\n" % content_type
		output += ("%s\r\n%s\r\n" % (head, value)).encode("utf-8", "replace")
	output += ("--%s--\r\n" % boundary).encode("ascii")
	return output, "multipart/form-data; boundary=" + boundary


def _form_part(option: str, text: str, expand: Callable[[str], str]) -> tuple[str, str, str]:
	"""Read the value of -F: name=text, optionally followed by ;type=..."""
	name, equals, value = text.partition("=")
	if not equals:
		# Translators: error when a form field in a cURL command has no name or value.
		raise ValueError(_("The cURL option {option} must have the form name=value.").format(option=option))
	if value.startswith(("@", "<")):
		raise _refuse_file(option)
	value, content_type = _form_value(value)
	return expand(name), expand(value), re.sub(r"[\r\n]", "", expand(content_type))


def _form_value(text: str) -> tuple[str, str]:
	"""Split the text after "name=" in -F into the value, without its quotes, and the type."""
	value, _separator, content_type = text.partition(";type=")
	if len(value) > 1 and value[0] == value[-1] == '"':
		value = re.sub(r'\\(["\\])', r"\1", value[1:-1])
	return value, content_type


def _url_encoded(option: str, text: str, expand: Callable[[str], str]) -> str:
	"""Read the value of --data-urlencode: text, =text or name=text."""
	name, equals, value = text.partition("=")
	if "@" in name:
		raise _refuse_file(option)
	if not equals:
		return urllib.parse.quote(expand(text), safe="")
	encoded = urllib.parse.quote(expand(value), safe="")
	return "%s=%s" % (expand(name), encoded) if name else encoded


def _set_header(headers: dict, name: str, value: Optional[str]) -> None:
	"""Set a header, replacing one that differs only in case; None removes it."""
	for existing in [key for key in headers if key.lower() == name.lower()]:
		del headers[existing]
	if value is not None:
		headers[name] = value


def placeholder_texts(command: str) -> list[str]:
	"""The texts of ``command`` in which ``parse_curl`` expands placeholders, as they are
	without quotes and escapes. For a command it would refuse, the command itself."""
	texts: list[str] = []
	try:
		for name, value, _option in _options(split_command(command)):
			if value is None:
				continue
			if name == "form" and "=" in value:
				name, _equals, value = value.partition("=")
				texts += [name, *_form_value(value)]
			else:
				texts.append(value)
	except ValueError:
		return [command]
	return texts


class _Recorder:
	"""Expands placeholders like ``ctx``, and keeps every value it puts in, so that none of
	them can appear in an error message."""

	def __init__(self, ctx, used: list[str]) -> None:
		self._ctx = ctx
		self._used = used

	def interpolate(self, text: str, transform: Optional[Callable[[str], str]] = None) -> str:
		def _keep(value: str) -> str:
			self._used += forms(value)
			return transform(value) if transform else value

		return self._ctx.interpolate(text, transform=_keep)


def parse_curl(command: str, ctx=None) -> CurlRequest:
	"""Read a cURL command. With ``ctx``, placeholders in it are expanded.

	That happens after the command was split, so a value cannot add options to it.
	"""
	request = CurlRequest()
	if ctx is not None:
		# Each value by itself: a server may repeat a token, but not the text around it.
		ctx = _Recorder(ctx, request.private)
	command = command.strip()
	if ctx is not None and re.fullmatch(r"\{[^{}]+\}", command):
		# The whole command comes from elsewhere, such as {clipboard}.
		command, ctx = ctx.interpolate(command), None

	def expand(text: str) -> str:
		return ctx.interpolate(text) if ctx is not None else text

	def expand_body(text: str) -> str:
		return interpolate_json(ctx, text) if ctx is not None else text

	method = ""
	headers: dict = {}
	defaults: dict = {}  # headers that options imply, unless -H sets them
	cookies: list[str] = []
	data: Optional[str] = None
	form: list[tuple[str, str, str]] = []
	use_query = head = False

	for name, value, option in _options(split_command(command)):
		if name in ("", "url"):
			if value in ("|", "||", "&", "&&", ";", ">", ">>", "2>&1") or request.url:
				raise ValueError(
					# Translators: error when the pasted text holds more than one cURL command.
					_("Only a single cURL command with one address is supported.")
				)
			# Chrome puts a backslash in front of characters that curl gives a meaning.
			request.url = re.sub(r"\\([\[\]{}])", r"\1", expand(value))
		elif name == "request":
			method = expand(value).strip().upper()
			if not re.fullmatch(r"[A-Z][A-Z-]*", method):
				# Translators: error when the method in a cURL command is not valid.
				raise ValueError(_("The request method in the cURL command is not valid."))
		elif name == "header":
			if value.startswith("@"):
				raise _refuse_file(option)
			text = expand(value)
			key, colon, content = text.partition(":")
			if colon:
				_set_header(headers, key.strip(), content.strip() or None)
			elif text.endswith(";"):
				_set_header(headers, text[:-1].strip(), "")
		elif name in ("data", "data-ascii", "data-raw", "data-binary", "data-urlencode", "json"):
			if name == "data-urlencode":
				piece = _url_encoded(option, value, expand)
			elif value.startswith("@") and name != "data-raw":
				raise _refuse_file(option)
			else:
				piece = expand_body(value)
			if name == "json":
				defaults.update({"Content-Type": "application/json", "Accept": "application/json"})
			data = piece if data is None else data + ("" if name == "json" else "&") + piece
		elif name in ("form", "form-string"):
			if name == "form":
				form.append(_form_part(option, value, expand))
			else:
				key, _equals, content = value.partition("=")
				form.append((expand(key), expand(content), ""))
		elif name == "user":
			credentials = expand(value)
			defaults["Authorization"] = basic_auth(credentials if ":" in credentials else credentials + ":")
			request.private += credentials.split(":", 1)
		elif name == "cookie":
			if "=" not in value and "{" not in value:
				raise _refuse_file(option)
			cookies.append(expand(value))
		elif name == "user-agent":
			defaults["User-Agent"] = expand(value)
		elif name == "referer":
			defaults["Referer"] = expand(value).removesuffix(";auto")
		elif name == "max-time":
			try:
				seconds = float(value)
				request.max_time = seconds if 0 < seconds < 86400 else None  # 0 means no limit
			except ValueError:
				# Translators: error when the value of a cURL option is not a number.
				raise ValueError(_("The cURL option {option} needs a number.").format(option=option)) from None
		elif name == "get":
			use_query = True
		elif name == "head":
			head = True
		elif name not in _NO_EFFECT:
			raise _refuse(name, option)

	if not request.url:
		# Translators: error spoken when a cURL command contains no address.
		raise ValueError(_("The cURL command has no address."))
	if "://" not in request.url:
		request.url = "http://" + request.url  # curl's own default
	if form and data is not None:
		# Translators: error when a cURL command mixes two ways of sending a body.
		raise ValueError(_("A cURL command cannot use both -F and -d."))
	if cookies:
		defaults["Cookie"] = "; ".join(cookies)
	if form:
		request.body, content_type = _multipart(form)
		_set_header(headers, "Content-Type", content_type)
	elif data is not None and use_query:
		base, hash_mark, fragment = request.url.partition("#")
		request.url = base + ("&" if "?" in base else "?") + data + hash_mark + fragment
	elif data is not None:
		request.body = data.encode("utf-8", "replace")
		defaults.setdefault("Content-Type", "application/x-www-form-urlencoded")
	for key, content in defaults.items():
		if not has_header(headers, key):
			headers[key] = content
	request.headers = headers
	request.method = method or ("HEAD" if head else "POST" if request.body is not None else "GET")
	request.private += [data or "", *(content for _name, content, _type in form)]
	return request
