# -*- coding: UTF-8 -*-
# Keycubes - what the languages of the "Run a script" action have in common, most of it about
# the Command Prompt and PowerShell. Not itself an action.
#
# A substituted value often comes from a web page, the clipboard or a selection. Inside a
# command, some characters would let it start another command. Quoting cannot prevent that
# reliably (cmd has no complete quoting rules, and the user may have added quotes of their
# own), so a value with such a character is refused. Text of any kind can be passed safely
# on standard input. What the user typed in the command itself is never restricted.
#
# A backslash at the end of a value needs care too. Most programs read \" as a quotation
# mark that belongs to the text, so in  tool "{folder}" "{name}"  a folder such as "C:\My
# files\" would swallow the closing quote, and the name would be split into arguments of its
# own. Such a backslash is doubled, which these programs read as one. cmd's own commands and
# PowerShell's cmdlets do not need that and would see both, so it is only done in a command
# that may start another program.
#
# Outside quotes, a value can be more than a text:  Remove-Item {n}  with "a.txt, C:\Users" or "-Recurse", and
# $name = {n}  with "calc". Each language knows best where its quotes are and what is harmless outside of them, so
# such a value is only marked here, and the language refuses it if it is not inside quotes in the complete script.

from __future__ import annotations

import re
from typing import Callable, Iterable

from ...translation import _
from ._process import ProcessResult
from ._util import redact


#: Stands for a backslash at the end of an inserted value until the command is complete. The
#: code point is reserved for internal use like this.
END_BACKSLASH = "\ufdd0"
#: Stands in front of an inserted value that could do harm outside quotes.
NEEDS_QUOTES = "\ufdd2"
# These, and other code points for internal use, belong in no text. In a value they could pass for ours.
_INTERNAL = re.compile("[\ufdd0-\ufdef]")
#: A number is harmless everywhere. A minus sign cannot make an option of it.
NUMBER = re.compile(r"[-+]?[0-9]+(?:\.[0-9]+)?")

#: For the pattern of characters to refuse: programs that do not use Unicode read these as a quotation
#: mark or a backslash.
READ_AS_QUOTE_OR_BACKSLASH = "\u02ba\u030e\u201f\u2033\u2036\u301d\u301e\uff02\u2216\uff3c"


def require_script(script: str) -> None:
	"""Raise if there is nothing to run."""
	if not script.strip():
		# Translators: error when the Run a script action has no script.
		raise ValueError(_("There is no script to run."))


def without_internal(script: str) -> str:
	"""What the user typed as a script, without characters that would pass for the marks of this module."""
	return _INTERNAL.sub("", script)


def guard(special: re.Pattern, used: list[str], is_harmless: Callable[[str], bool]) -> Callable[[str], str]:
	"""Make an ``interpolate`` transform that refuses values matching ``special``. The
	values it lets through are added to ``used``, to be kept out of error messages.
	Backslashes at the end of a value become END_BACKSLASH, and NEEDS_QUOTES stands in front of a value
	that is not ``is_harmless`` outside quotes, for check_quotes()."""

	def _check(value: str) -> str:
		if special.search(value) or _INTERNAL.search(value):
			raise ValueError(
				_(
					# Translators: error when a placeholder's value could change the meaning of a
					# command. "Input from" is the name of an option in the action editor, where it
					# belongs to "More options".
					"A value inserted in the script contains characters that have a special "
					"meaning there, such as quotes, symbols or line breaks. Use \"Input from\" "
					"under \"More options\" instead, which sends the text to the standard input."
				)
			)
		used.append(value)
		text = value.rstrip("\\")
		mark = "" if is_harmless(value) else NEEDS_QUOTES
		return mark + text + END_BACKSLASH * (len(value) - len(text))

	return _check


def check_quotes(script: str, outside_quotes: Iterable[str]) -> str:
	"""Raise if a value that needs quotes is in ``outside_quotes``, the parts of ``script`` that are not inside
	quotes. Returns the script without the marks."""
	if any(NEEDS_QUOTES in part for part in outside_quotes):
		raise needs_quotes()
	return script.replace(NEEDS_QUOTES, "")


def needs_quotes() -> ValueError:
	return ValueError(
		_(
			# Translators: error when a value inserted in a script is not between quotation marks, and could be taken
			# for something else than a text. The text in quotation marks is an example.
			"A value inserted in the script could be taken for a command, an option or several arguments. Put "
			'quotation marks around the placeholder, for example "{name}".'
		)
	)


def keep_end_backslashes(command: str, before: str) -> str:
	"""Turn every END_BACKSLASH into a backslash, except where the pattern ``before``
	follows: there a program could read it as an escape, so the caller has to decide."""
	return re.sub(
		# Possessive, and tried once per run: a value may consist of a million backslashes.
		r"(?<!{0}){0}++(?![{0}\\]*+(?:{1}))".format(END_BACKSLASH, before),
		lambda match: "\\" * len(match.group()),
		command,
	)


def output_or_error(result: ProcessResult, detail: str, private: Iterable[str]) -> str:
	"""The command's output, or an error if its exit code reports a failure. ``detail`` is
	the command's own explanation; ``private`` values are removed from it."""
	if not result.returncode:  # None: a program with a window was left running
		return result.stdout.rstrip("\n")
	detail = redact(detail, private)
	if not detail:
		# Translators: error when a command reports a failure without saying why.
		raise RuntimeError(_("The command failed with exit code {code}.").format(code=result.returncode))
	raise RuntimeError(
		# Translators: error when a command reports a failure. {detail} is its own message.
		_("The command failed with exit code {code}: {detail}").format(
			code=result.returncode, detail=detail
		)
	)
