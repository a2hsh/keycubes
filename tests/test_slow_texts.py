"""No text from a page, a file or the clipboard takes much longer than its length deserves.

Regular expressions of Python cannot be interrupted, and they stop all threads of NVDA. An expression such as ``\\w*\\(`` takes
quadratic time: 80,000 letters without a parenthesis took 15 seconds. So all expressions of the add-on, and the functions that
read texts of others, get long texts that repeat something or nearly match."""

import ast
import datetime
import importlib
import inspect
import os
import pkgutil
import re
import time
import types

import pytest

pytest.importorskip("nh3")
pytest.importorskip("markdown")

# For a text of 60,000 characters. Quadratic time would be minutes, so there is room for the shared computers that run the
# tests of the repository. Some of them are several times slower, and all are busy with other tests.
LONGEST_S = 10 if os.environ.get("CI") else 2.5

REPEATED = (
	"a", "1", "_", " ", "\n", "\r\n", "\t", '"', "'", "\\", '\\"', '"\\', "\\\n", "{", "{a", "{{a", "{global:", "{global:{a}", "{secret:a}",
	"(", "a (", "()", "[", "[a](", "[1,", '{"a":', "<", "<a ", '<a="', "</", "<!--", "<div>", "&", "&a", "&#65;", "%", "%41", "-", "a-", "a.", "a,",
	"1,", "1,111", "1.", "00", "1:", "=", "a=", "=\n", ":", "/", "//", "://a:", "http://a.", "a@", "token", "token:", "-u a:", "Bearer ", "data:a;base64,",
	"\u200d", "\U0001f600\u200d", "a\u0301\u0316", "\u0301", "\u0316\u0301", "\u202b", "\x00", "\ufdd0\\", "\ufdd2", "`", "``a", "$(", "$'", '@"\n', "\n'@", "#", "#a\n", "<#",
	"|", "| ", "a|", "*", "**a", "> ", "- ", "~~~a\n", "!", "^", '^"', "if ", "if a==a ", "for ", "for (", "for in ('", "^\n", "a ^\n", "file:", "call ", ") else ", "\u07ca", "\\u0041", "\\x41", "rem", "@ ", "^& ", "a|", "|a ^& ", "|^^", "(|", "|(^&", "|^&for (", "|^> ", '|^"', ':|"', "|if ^", ">nul :a ^\n", ">a ^\n", "|(>a :", '|"" ^&', '|"^|"^&', "A" * 60 + "\n",
)  # fmt: skip

# Expressions that are only used with match() or fullmatch(), at one place in the text.
AT_ONE_PLACE = {
	"actions.builtins._html._HTML_START_RE": "match",
	"actions.builtins._html._TABLE_LINE_RE": "fullmatch",
	# Each match begins where the last one has ended. "command" below tests them together.
	"actions.builtins._script_command._BEFORE_COMMAND": "match",
	"actions.builtins._script_command._TO_NEXT_COMMAND": "match",
	"actions.builtins._script_command._COMMAND_IN_LIST": "match",
	"actions.builtins._script_command._COMMAND": "match",
	"actions.builtins._script_command._COMMAND_WITH_VALUE": "match",
	"actions.builtins.open_item._ADDRESS_RE": "match",
	"actions.builtins.run_script._COMMENTS": "fullmatch",
	"actions.builtins.url_tool.run": "match",
	"outline._COMPLETED_PATH_RE": "match",
	"outline._NETWORK_PATH_RE": "match",
	"outline._ONLY_SLASHES_RE": "fullmatch",
	"outline._WEB_ADDRESS_RE": "match",
	"services._FOREIGN_ID_RE": "fullmatch",
}


def _texts(size):
	for piece in REPEATED:
		for before, after in (("", ""), ("x", "!\x01")):
			yield before + piece * (size // len(piece)) + after


def _names_in(tree):
	"""The calls of the module re with a fixed expression, and the function or constant they are in."""
	for item in ast.walk(tree):
		if not isinstance(item, (ast.FunctionDef, ast.Assign)):
			continue
		name = item.name if isinstance(item, ast.FunctionDef) else getattr(item.targets[0], "id", "")
		for call in ast.walk(item):
			if isinstance(call, ast.Call) and isinstance(call.func, ast.Attribute) and call.args:
				of_re = isinstance(call.func.value, ast.Name) and call.func.value.id == "re"
				if of_re and isinstance(call.args[0], ast.Constant):
					yield name, call.args[0].value


@pytest.fixture
def expressions(engine):
	"""``{expression: where it is}``, also of those that are compiled within a function."""
	import keycubes
	import keycubes.actions  # noqa: F401

	found = {}
	for info in pkgutil.walk_packages(keycubes.__path__, "keycubes."):
		try:
			module = importlib.import_module(info.name)
		except Exception:
			continue  # a window
		place = info.name.removeprefix("keycubes.")
		for name, value in vars(module).items():
			values = value.values() if isinstance(value, dict) else value if isinstance(value, (list, tuple)) else [value]
			for expression in values:
				if isinstance(expression, re.Pattern):
					found.setdefault(expression, "%s.%s" % (place, name))
		for name, pattern in _names_in(ast.parse(inspect.getsource(module))):
			found.setdefault(re.compile(pattern), "%s.%s" % (place, name))
	assert len(found) > 100
	return found


def test_all_expressions(expressions):
	def seconds(use, text):
		start = time.thread_time()
		for _match in use(text) or ():
			pass
		return time.thread_time() - start

	slow = set()
	for expression, place in expressions.items():
		method = AT_ONE_PLACE.get(place)
		use = expression.finditer if method is None else lambda text, method=getattr(expression, method): method(text) and None
		for text in _texts(20_000):
			text = text.encode("utf-8", "replace") if isinstance(expression.pattern, bytes) else text
			# Usually some milliseconds, and in quadratic time more than 300. Twice, because the computer may be busy.
			if seconds(use, text) > 0.15 and seconds(use, text) > 0.15:
				slow.add((place, text[:20]))
	assert not slow


def _functions():
	from keycubes import form_checks, outline, private_values, secret_store, services, transfer
	from keycubes.actions import json_values
	from keycubes.actions.builtins import (
		_ai,
		_controls,
		_curl,
		_expression,
		_file_list,
		_html,
		_html_layout,
		_numbers,
		_post_length,
		_replacement_list,
		_script_command,
		_script_powershell,
		_shell,
		_util,
		_web,
		csv_tool,
		datetime_tool,
		run_script,
		transform_text,
		web_page,
	)

	ctx = types.SimpleNamespace(
		interpolate=lambda text, transform=None: re.sub(r"\{x\}", lambda _match: transform("b") if transform else "b", text)
	)
	private = private_values.PrivateValues({"a-private-value": "%%q1%%", "another one 1234": "%%q2%%"})

	def in_script(module, before):
		return lambda text: _shell.keep_end_backslashes(_shell.guard(module._SPECIAL, [], module._is_harmless)(text), before)

	return {
		"calculate": _expression.evaluate,
		"operand": _expression.operand,
		"number": _numbers.first_number,
		"clean html": _html.without_loaded_content,
		"page": lambda text: _html.for_page(_html.without_loaded_content(text)),
		"markdown": _html._for_python_markdown,
		"language": _html.document_language,
		"looks like html": _html.looks_like_html,
		"quick text": _html_layout.quick_text,
		"web page": web_page.plain_text,
		"curl": lambda text: _curl.parse_curl("curl " + text),
		"curl value": lambda text: _curl.placeholder_texts("curl 'http://a/' -H \"" + text + '"'),
		"powershell": _script_powershell._places,
		"powershell value": in_script(_script_powershell, _script_powershell._QUOTE),
		"command": lambda text: _script_command._substitute(ctx, text, []),
		"command value": in_script(_script_command, r'[\^\\]*+"'),
		"json body": lambda text: _util.interpolate_json(ctx, text),
		"json": lambda text: json_values.entries('{"a":' + text),
		"error message": lambda text: _util.redact(text, ["a-private-value", text]),
		"server message": _web.server_message,
		"address": _web.normalize_url,
		"headers": lambda text: _web.parse_headers(ctx, text),
		"items": _file_list.items_in_text,
		"path": lambda text: _file_list.path_parts("C:\\" + text),
		"replace by a list": lambda text: _replacement_list.replace_by_list(text, "a = b\na a, 1 1 = c", str),
		"list to replace by": lambda text: _replacement_list.replace_by_list("a", text, str),
		"entry to replace by": lambda text: _replacement_list.replace_by_list(text, text.replace("\n", " ") + " = b", str),
		"words": transform_text._words,
		"diacritics": transform_text._strip_diacritics,
		"table": lambda text: csv_tool._markdown(csv_tool._rows(text, ",")),
		"date": lambda text: datetime_tool._parse(text, datetime.datetime.now()),
		"name of a control": _controls.comparable,
		"length of a post": _post_length.post_length,
		"question": _ai.question_text,
		"private values": lambda text: (private.occur_in([text]), private.replace(text)),
		"credentials": lambda text: list(transfer._credentials(text)),
		"address of a service": services.clean_address,
		"name of a service": services.clean_name,
		"name of a secret": secret_store.clean_name,
		"days": form_checks.check_days,
		"extensions": form_checks.check_extensions,
		"field name": outline.field_name,
		"label": outline.shorten,
		"title of a script": lambda text: [run_script.script_title(language, text) for language in run_script._COMMENTS],
	}


FUNCTIONS = [
	"calculate", "operand", "number", "clean html", "page", "markdown", "language", "looks like html", "quick text", "web page", "curl",
	"curl value", "powershell", "powershell value", "command", "command value", "json body", "json", "error message", "server message", "address",
	"headers", "items", "path", "replace by a list", "list to replace by", "entry to replace by", "words", "diacritics", "table", "date",
	"name of a control", "length of a post", "question",
	"private values", "credentials", "address of a service", "name of a service", "name of a secret", "days", "extensions", "field name", "label",
	"title of a script",
]  # fmt: skip


@pytest.mark.parametrize("name", FUNCTIONS)
def test_functions_that_read_texts_of_others(engine, name):
	function = _functions()[name]
	for text in _texts(60_000):
		start = time.thread_time()
		try:
			function(text)
		except Exception:  # most of these texts mean nothing
			pass
		assert time.thread_time() - start < LONGEST_S, repr(text[:20])


def test_no_function_is_forgotten(engine):
	assert list(_functions()) == FUNCTIONS


# -- Calculate ------------------------------------------------------------------------
def test_an_expression_has_a_longest_length(act):
	for text in ("a" * 80_000, "1+" * 800 + "1", "(" * 100_000):
		with pytest.raises(ValueError, match="too long. It can have up to 1500 characters"):
			act("calculate", input=text)
	assert act("calculate", input=" " * 100_000 + "2 * 3") == "6"
	assert act("calculate", input="+".join(["10"] * 400)) == "4000"
	longest = "9" + ",999" * 333  # with 1,000 digits
	assert act("calculate", input=longest) == longest.replace(",", "")


# -- Unicode normalization -------------------------------------------------------------
def test_marks_are_in_order_before_python_sorts_them(engine, monkeypatch):
	"""The Python of NVDA 2026.1 sorts them in quadratic time."""
	from unicodedata import combining, normalize

	from keycubes import normalization

	seen = []
	monkeypatch.setattr(normalization, "normalize", lambda form, text: seen.append(text) or normalize(form, text))
	text = "a" + "\u0301" * 2000 + "\u0316" * 2000 + "b\u0327\u0301é"
	for form in ("NFC", "NFD", "NFKC", "NFKD"):
		assert normalization.normalized(form, text) == normalize(form, text)
	for given in seen:
		assert given.startswith("a" + "\u0316" * 2000 + "\u0301" * 2000 + "b")
	assert combining("\u0316") < combining("\u0301")
