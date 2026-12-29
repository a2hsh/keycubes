# -*- coding: UTF-8 -*-
# Keycubes - runs a script of the Command Prompt for "Run a script". Not itself an action.
#
# One line is given to cmd as it is, see _IN_UTF8. Several lines are a batch file, and only run correctly
# as one: joined into a single line, "rem" would hide everything after it and %X% would be
# read before "set X=..." ran.

from __future__ import annotations

import glob
import os
import re
import shutil
import tempfile
import time
from typing import Callable, Iterator

from ...translation import _
from ._process import run_process, start_process
from ._shell import (
	END_BACKSLASH,
	NUMBER,
	READ_AS_QUOTE_OR_BACKSLASH,
	check_quotes,
	guard,
	keep_end_backslashes,
	needs_quotes,
	output_or_error,
	require_script,
	without_internal,
)

# Characters that cmd acts on, some of them even inside quotes. In a batch file "%" also
# starts an argument such as %1. Tab is the one control character that is only a separator.
_ALWAYS_SPECIAL = r'&|<>^"%!\x00-\x08\x0a-\x1f' + READ_AS_QUOTE_OR_BACKSLASH
_SPECIAL = re.compile("[%s]" % _ALWAYS_SPECIAL)
# Outside quotes, parentheses matter too if the command itself groups commands with them.
# They are refused in that case alone, because paths such as "C:\Program Files (x86)" are
# common.
_SPECIAL_IN_GROUP = re.compile("[()%s]" % _ALWAYS_SPECIAL)

# Commands of cmd itself that take a backslash as it is. Those that can start a program,
# such as "if" and "for", are left out.
_OWN_COMMANDS = {
	"cd", "chdir", "copy", "del", "dir", "echo", "erase", "exit", "md", "mkdir", "move", "popd", "pushd",
	"rd", "rem", "ren", "rename", "rmdir", "set", "title", "type",
}  # fmt: skip

# Stands for the end of a value that ends in a digit until the command is complete. Like
# END_BACKSLASH, a code point reserved for internal use.
_END_DIGIT = "\ufdd1"

# Stands in front of every value outside quotes until the command is complete: one more code point like these.
_START = "\ufdd3"
# The same in front of every value inside quotes.
_START_IN_QUOTES = "\ufdd4"
# Stands behind an operator that cmd only takes for one when it reads the command again, see _check_pipes().
_REVEALED = "\ufdd5"
# What makes several arguments of a value, or all the files in a folder. An option can follow a name without a space,
# as in  dir folder/s .
_NOT_ONE_ARGUMENT = re.compile(r"[\s,;=*?/]")
# At its start, a minus sign makes an option of a value, and the others a command of it in the list of "for /f".
_NO_START = ("-", "'", "`")

# For the patterns below. A string in quotes ends with the line at the latest.
_STRING = r"""(?:"[^"\n]*+(?:"|(?=\n)|\Z))"""
_SPACE = r"[^\S\n]"
# What can stand in front of a command: separators, "@" and "(", a redirection, and "call", "if" and "for". Then the
# next word is a command. One of the operands of a condition:
_OPERAND = r"""(?:[^\s",;=()&|<>]|%s)++""" % _STRING
_CONDITION = (
	r"(?:(?:exist|defined|errorlevel|cmdextversion){0}+{1}|{1}{0}*=={0}*{1}|{1}{0}+(?:equ|neq|lss|leq|gtr|geq){0}+{1})"
).format(_SPACE, _OPERAND)
# The list of "for" can have several lines.
_BEFORE_COMMAND = re.compile(
	r"""(?:[\s,;=@({revealed}]|\^(?!"))++|\)[\s,;=^]*+do\b|\d?(?:[<>]{revealed}?){{1,2}}(?:&{revealed}?{space}*+\d|&?{revealed}?{space}*+{operand})|call\b(?![\s,;=@(]*+for\b)"""
	r"""|if\b(?:{space}*/i\b|{space}+not\b)*+{space}*{condition}"""
	r"""|for\b(?:[^"(\n^]|\^.|{string})*+\((?P<list>(?:[^")^]|\^.?|{string})*+)\)[\s,;=^]*+do\b""".format(
		space=_SPACE, operand=_OPERAND, condition=_CONDITION, string=_STRING, revealed=_REVEALED
	),
	re.IGNORECASE,
)
# A value as a command. A quotation mark with a caret is a character of its name, and is lost.
_COMMAND = re.compile(r'(?:\^")*+' + _START)
# One of the above that is written in a way this module does not know, so that the command could be anywhere.
_UNCLEAR = re.compile(r"(?:if|for)\b(?P<line>.*)", re.IGNORECASE)
_DO = re.compile(r"\)\s*do\b", re.IGNORECASE)
# The rest of a command, up to where the next one begins.
_TO_NEXT_COMMAND = re.compile(
	r"(?:[^\"&|)^\n]|\^.?|{string}|\)(?!{space}*else\b))*+(?:[&|\n]|\){space}*else\b)".format(string=_STRING, space=_SPACE),
	re.IGNORECASE,
)
# "for /f" runs what is in single quotes, or in grave accents. It is a command of its own, for another cmd.
_IN_LIST = re.compile(r"\(\s*['`][\s@(]*" + _START)
_COMMAND_IN_LIST = re.compile(r"[\s,;=]*+['`](.*)", re.DOTALL)
_ESCAPED = re.compile(r"(%s)|\^(.)" % _STRING)

# What decides where a statement ends, and whether it has a pipe.
_STRUCTURE = re.compile(r"%s|(?P<comment>(?:\b|(?<=\d))rem\b|\^?:)|(?s:\^.)|\|\||[&|()<>\n]" % _STRING, re.IGNORECASE)
_OPERATORS = "&|<>"
_OPERATOR = re.compile("([%s])" % _OPERATORS)
# A word with a value in it, also between quotation marks.
_WORD_WITH_VALUE = r"""(?:[^\s,;=&|<>"{marks}]++|"[^"\n{marks}]*+")*+(?:"[^"\n{marks}]*+)?[{marks}]""".format(
	marks=_START + _START_IN_QUOTES
)
_COMMAND_WITH_VALUE = re.compile(_WORD_WITH_VALUE)
# A command or a file directly behind a revealed operator, wherever that is. Not if a caret is still in front of it.
_VALUE_AFTER_REVEALED = re.compile(r"(?<!\^)(?:\^\^)*+[&|<>]{0}(?:&{0})?[\s,;=@(^]*+{1}".format(_REVEALED, _WORD_WITH_VALUE))
_STRING_WITHOUT_OPERATORS = re.compile(r'"([^"\n&|<>]*+)"')
# Only with one of these can a pipe be inside another one.
_CAN_NEST = re.compile(r"\(|\b(?:if|for)\b", re.IGNORECASE)

# A caret at the end of a line takes away the line break and the meaning of the next character. Not if that is another
# line break, and not in quotes or after another caret, which the first two parts of the pattern are for.
_CONTINUED = re.compile(r"%s|\^[^\n]|(?P<caret>\^)\n[^\n]" % _STRING)
_SEPARATORS = " \t\x0b\x0c\xa0,;=@("
# Nor is it certain in a comment: after "rem a b ^", the next line is a command.
_COMMENT = re.compile(r"(?:\b|(?<=\d))rem\b|(?:^|[&|])[\s,;=@(]*+:|(?<![\s,;=@(])[\s,;=@]*+\([\s,;=@(]*+:", re.IGNORECASE)
# The same after a redirection, as in  >nul :a b ^ . In doubt, a colon anywhere behind one begins a comment. And after
# 2>&1name^ , the next line is a command too.
_COMMENT_AFTER_REDIRECTION = re.compile(r"[\s,;=@(]:|&\s*+\d[^\s&|<>]")

# A quotation mark for the commands of cmd, and for most programs, for which \" belongs to the text.
_QUOTE, _PROGRAM_QUOTE = re.compile('"'), re.compile(r'(?<!\\)(?:\\\\)*+"')

_LINE_BREAK = re.compile(r"\r\n|\r|\n")

_COMMAND_VARIABLE = "KEYCUBES_COMMAND"
# Runs one line in UTF-8. cmd writes the names of files in the code page of its console, which has no Arabic on an
# English Windows, and it does not notice a chcp in the line that it is running. So this cmd sets the code page, and the
# next one runs the line.
# The line comes from an environment variable. "!" inserts it when this cmd has already read its command, so only the
# next cmd interprets it, and the checks of the values stay true. That one first deletes the variable, because the
# programs in the line would get it, with every private value.
# "/d" is for this cmd alone: the AutoRun commands of the user belong to the next one.
_IN_UTF8 = '"%s" /d /v:on /c "chcp 65001>nul & "%%ComSpec%%" /c "set "{0}="&!{0}!""'.format(_COMMAND_VARIABLE)

_FOLDER_PREFIX = "keycubes-cmd-"
# A folder older than this was left behind because NVDA ended before the script did. The
# script may have gone on running, so this allows for a long one.
_LEFTOVER_S = 7 * 24 * 60 * 60
# The folders of scripts started in this session, however long they run.
_active_folders: set[str] = set()
# Shorter lines, such as ")", are not worth hiding in an error message.
_MIN_PRIVATE_LINE = 4


def _may_start_program(command: str) -> bool:
	"""Whether anything but _OWN_COMMANDS may run. Quotes are not considered, so in doubt
	the answer is yes."""
	parts = filter(str.strip, re.split(r"[&|\n]+", _joined(command)))
	return any(re.match(r"[\s@(]*(\w*)", part)[1].lower() not in _OWN_COMMANDS for part in parts)


def _mark_start(check: Callable[[str], str], mark: str) -> Callable[[str], str]:
	"""Extend a guard: put a mark in front of a value. An empty one is nothing at all, so something else is there."""
	return lambda value: mark * bool(value) + check(value)


def _mark_ends(check: Callable[[str], str]) -> Callable[[str], str]:
	"""Extend a guard: mark the start of a value, and its end if that is a digit. In  echo {room}>file
	a room "2" would otherwise become  2>file , which redirects something else."""

	marked = _mark_start(check, _START)
	return lambda value: marked(value) + (_END_DIGIT if value[-1:].isdigit() else "")


def _is_harmless(value: str) -> bool:
	"""Whether a value can stand outside quotes, where it must not be an option such as /q or -r."""
	return NUMBER.fullmatch(value) is not None or not (value.startswith(_NO_START) or _NOT_ONE_ARGUMENT.search(value))


def _outside_quotes(command: str) -> Iterator[str]:
	"""The parts of a command that are not inside quotes."""
	quote = _PROGRAM_QUOTE if _may_start_program(command) else _QUOTE
	for line in command.split("\n"):
		yield from quote.split(line)[::2]


def _joined(command: str) -> str:
	"""A command in which every line that goes on in the next one is one with it."""
	parts = []
	line = ""  # what matters for _COMMENT of the line so far, without the carets
	is_redirected = False  # whether the line so far has a redirection
	position = 0
	for match in _CONTINUED.finditer(command):
		if match["caret"]:
			parts.append(command[position : match.end("caret")])
			_before, line_break, end = parts[-1].rpartition("\n")
			line = end.replace("^", "") if line_break else line + end.replace("^", "")
			is_redirected = is_redirected and not line_break or "<" in line or ">" in line
			is_comment = _COMMENT.search(line) or is_redirected and _COMMENT_AFTER_REDIRECTION.search(line)
			position = match.end("caret") + (not is_comment)
			# Not all of it, which would take quadratic time: a comment can only begin in the separators at its end, or
			# in its last letters.
			before = line.rstrip(_SEPARATORS)
			is_start = not before or before[-1] in "&|" or "(" in line[len(before) :]
			line = "&" if is_start else line[-4:]
	return "".join([*parts, command[position:]])


def _check(command: str, error: Callable[[], Exception]) -> None:
	"""Raise if a value stands where cmd expects the name of a command, or may do so. ``command`` is from _joined(),
	and ``error`` makes the exception."""
	_check_commands(command, error)
	_check_pipes(command)


def _check_commands(command: str, error: Callable[[], Exception]) -> None:
	"""Do this for the values that cmd finds when it reads the command for the first time."""
	if _IN_LIST.search(command):
		raise error()
	position = 0
	is_after_else = False
	while True:
		is_revealed = command.startswith(_REVEALED, position)
		while before := _BEFORE_COMMAND.match(command, position):
			position = before.end()
			if before["list"] and (inner := _COMMAND_IN_LIST.match(before["list"])):
				# The cmd that gets it takes a line break for a space, and has nothing of the carets.
				_check(_ESCAPED.sub(lambda found: found[1] or found[2], inner[1]).replace("\n", " "), error)
			if before["list"] and is_after_else and _START in before["list"].partition("\n")[2]:
				raise error()  # if ") else" is only a text, there is no list, and its lines are commands
		# Whoever types a path with a value in it as a command wants that. Behind a revealed operator, nobody does.
		if _COMMAND.match(command, position) or is_revealed and _COMMAND_WITH_VALUE.match(command, position):
			raise error()
		if unclear := _UNCLEAR.match(command, position):
			# Its command is on the same line, unless the list of a "for" goes on.
			ends_here = unclear[0][0] in "iI" or ('"' not in unclear["line"] and _DO.search(unclear["line"]))
			if _START in (unclear["line"] if ends_here else command[position:]):
				raise error()
			position = unclear.end()
		rest = _TO_NEXT_COMMAND.match(command, position)
		if not rest:
			return
		position = rest.end()
		is_after_else = rest[0][-1] in "eE"


def _check_pipes(command: str) -> None:
	"""Do this for the values that cmd finds when it reads a part of the command again.

	It gives each side of a pipe to another cmd, without the carets that have done their work. So the second one runs
	the value in  echo Tom ^& {name} | sort , and writes to it in  echo Tom ^> {name} | sort . With a pipe inside
	another, there is a third one, and so on. A caret for each of them, as in ^^^&, is right."""
	for statement, pipes in _statements_with_pipe(command):
		if '^"' in statement or "\n" in statement and any(line.count('"') % 2 for line in statement.split("\n")):
			# The next cmd has its strings in other places, also because it gets all lines as one. So this looks for a
			# value behind any operator that is only a character for this cmd, whether in quotes or not.
			text = _ESCAPED.sub(lambda found: _OPERATOR.sub(r"\1" + _REVEALED, found[0]), statement)
			text = _STRING_WITHOUT_OPERATORS.sub(lambda found: re.sub(r"\s", "_", found[1]), text)
			_check_revealed(re.sub(r'["^]', "", text))
			continue
		levels = pipes if _CAN_NEST.search(statement) else 1
		while levels and (revealed := _ESCAPED.sub(_reveal, statement)) != statement:
			_check_revealed(revealed)
			levels += revealed.count("|" + _REVEALED) - statement.count("|" + _REVEALED) - 1
			statement = revealed


def _check_revealed(command: str) -> None:
	if _VALUE_AFTER_REVEALED.search(command):
		raise _misread_in_pipe()
	_check_commands(command, _misread_in_pipe)


def _reveal(found: re.Match) -> str:
	"""What the next cmd gets for a match of _ESCAPED."""
	return found[1] or found[2] + _REVEALED * (found[2] in _OPERATORS)


def _statements_with_pipe(command: str) -> Iterator[tuple[str, int]]:
	"""The statements of a command that have a pipe, and how many. A statement ends with its line, or with the line on
	which its last group ends. In doubt, it is longer: a parenthesis may only be a character."""
	start = depth = pipes = last = 0
	# How many groups are open at the start of a comment. No parenthesis in it ends one of them.
	least = 0
	is_start = True  # whether a command begins here, which a colon makes a comment
	is_redirected = False  # whether the command so far has a redirection, which can be in front of the colon
	for token in _STRUCTURE.finditer(command):
		is_start = is_start and not command[last : token.start()].strip(_SEPARATORS)
		last = token.end()
		if token[0] == "\n":
			if not depth:
				if pipes:
					yield command[start:last], pipes
				start, pipes = last, 0
			least = 0
			is_redirected = False
		elif token[0] in "<>":
			is_redirected = True
		elif token[0] == "(":
			depth += 1
		elif token[0] == ")":
			depth = max(least, depth - 1)
		elif token["comment"]:
			if is_start or token[0][-1] != ":" or is_redirected and command[token.start() - 1] in _SEPARATORS + "0123456789":
				least = depth
		pipes += token[0] == "|"
		is_start = token[0] in ("\n", "(", "&", "|", "||")
	if pipes:
		yield command[start:], pipes


def _misread_in_pipe() -> ValueError:
	return ValueError(
		_(
			# Translators: error when a script of the Command Prompt has a pipe (|), and a placeholder after an
			# operator with a caret, such as ^&. The text in quotation marks at the end is an example.
			"In a command with a pipe (|), Command Prompt reads ^&, ^|, ^< and ^> twice, the second time without "
			"the caret. A value after them could then be taken for a command or a file. Put the whole text in "
			'quotation marks, for example "Tom & {name}".'
		)
	)


def _check_places(command: str) -> str:
	"""Raise if a value stands where it could do more than a text. Returns the command without the marks for this."""
	_check(_joined(command), needs_quotes)
	command = check_quotes(command, _outside_quotes(command))
	return command.replace(_START, "").replace(_START_IN_QUOTES, "")


def _escaped_quotes(lines: list[str]) -> list[bool]:
	"""For each line, whether a quotation mark in it is only a character for cmd, because a caret is before it."""
	return [
		'^"' in line or (line.startswith('"') and before.endswith("^")) for before, line in zip(["", *lines], lines)
	]


def _substitute(ctx, template: str, used: list[str]) -> list[str]:
	"""Expand the placeholders in a command, and return its lines."""
	# Splitting at the quotes puts the text inside them at the odd positions. That does not
	# hold for a line with an escaped quote, so all of it counts as outside.
	typed = _LINE_BREAK.split(without_internal(template))
	escaped = _escaped_quotes(typed)
	lines = [[line] if is_escaped else line.split('"') for line, is_escaped in zip(typed, escaped)]
	groups = any("(" in part for parts in lines for part in parts[::2])
	bare = _mark_ends(guard(_SPECIAL_IN_GROUP if groups else _SPECIAL, used, _is_harmless))
	quoted = _mark_start(guard(_SPECIAL, used, _is_harmless), _START_IN_QUOTES)
	command = "\n".join(
		'"'.join(ctx.interpolate(part, transform=quoted if i % 2 else bare) for i, part in enumerate(parts))
		for parts in lines
	)
	command = _check_places(command)
	if _escaped_quotes(command.split("\n")) != escaped:  # a value between a caret and a quote is blank
		raise needs_quotes()
	command = re.sub(_END_DIGIT + "(?=[<>])", " ", command).replace(_END_DIGIT, "")
	command = keep_end_backslashes(command, r'[\^\\]*+"')
	command = command.replace(END_BACKSLASH, r"\\" if _may_start_program(command) else "\\")
	return command.split("\n")


def _remove_folder(path: str) -> None:
	for _attempt in range(10):
		shutil.rmtree(path, ignore_errors=True)
		if not os.path.exists(path):
			return
		time.sleep(0.1)  # a program that was just ended may still hold a file


def _remove_leftovers() -> None:
	for path in glob.glob(os.path.join(glob.escape(tempfile.gettempdir()), _FOLDER_PREFIX + "*")):
		try:
			if path not in _active_folders and time.time() - os.path.getmtime(path) > _LEFTOVER_S:
				shutil.rmtree(path, ignore_errors=True)
		except OSError:
			pass


def _write_script(lines: list[str]) -> tuple[str, str]:
	"""Save the lines as a batch file; returns its folder and its path. Only
	the user can read the folder: the lines may contain secrets."""
	folder = tempfile.mkdtemp(prefix=_FOLDER_PREFIX)
	path = os.path.join(folder, "script.cmd")
	try:
		with open(path, "w", encoding="utf-8", errors="replace", newline="\r\n") as file:
			# cmd reads every line in the code page that is active by then.
			file.write("\n".join(["@echo off", "chcp 65001>nul", *lines, ""]))
	except BaseException:
		_remove_folder(folder)
		raise
	return folder, path


def _command_processor() -> str:
	default = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), r"System32\cmd.exe")
	return os.environ.get("ComSpec", default)


def run_command_script(ctx, template: str, input: str) -> str | None:
	"""Run a script of cmd. ``input`` is piped to its standard input."""
	used: list[str] = []
	lines = _substitute(ctx, template, used)
	require_script("".join(lines))
	env = on_ended = None
	# Decided by what the user typed: "for" needs %i in one form and %%i in the other.
	if sum(map(bool, map(str.strip, _LINE_BREAK.split(template)))) == 1:
		env = {**os.environ, _COMMAND_VARIABLE: "".join(lines).strip()}
		command = _IN_UTF8 % _command_processor()
	else:
		_remove_leftovers()
		folder, path = _write_script(lines)
		command = '"%s" /c ""%s""' % (_command_processor(), path)
		_active_folders.add(folder)

		def on_ended():
			_remove_folder(folder)
			_active_folders.discard(folder)

	if not ctx.wait_until_finished:
		start_process(command, env=env, on_ended=on_ended)
		return None
	result = run_process(ctx, command, input=input, env=env, on_ended=on_ended)
	private = [line for line in lines if len(line.strip()) >= _MIN_PRIVATE_LINE]
	return output_or_error(result, result.stderr.strip() or result.stdout, [*private, input, *used])
