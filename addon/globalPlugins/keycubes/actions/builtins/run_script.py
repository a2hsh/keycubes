# -*- coding: UTF-8 -*-
# Keycubes - built-in action: run a script in one of several languages.
#
# SECURITY: the script has no part in the rule that a blank main field means the previous
# result. Code only ever comes from the workflow itself.

from __future__ import annotations

import re

from ..base import Field, FormState, KeycubesAction
from ..registry import register
from ...translation import _
from ._util import unknown_choice
from ._script_command import run_command_script
from ._script_nvda_python import run_nvda_python_script
from ._script_powershell import run_powershell_script
from ._script_python import run_python_script

COMMAND, POWERSHELL, PYTHON, NVDA_PYTHON = "command", "powerShell", "python", "nvdaPython"

LANGUAGES = [
	# Translators: a language of the Run a script action: that of the Command Prompt of Windows (cmd).
	(COMMAND, _("Command Prompt")),
	# Translators: a language of the Run a script action.
	(POWERSHELL, _("PowerShell")),
	# Translators: a language of the Run a script action.
	(PYTHON, _("Python")),
	# Translators: a language of the Run a script action: Python code that can use NVDA itself, like in
	# the Python console that NVDA opens with NVDA+Control+Z.
	(NVDA_PYTHON, _("Python as in NVDA's Python console")),
]

_RUNNERS = {
	COMMAND: run_command_script,
	POWERSHELL: run_powershell_script,
	PYTHON: run_python_script,
	NVDA_PYTHON: run_nvda_python_script,
}

#: A line that is a comment, by language. The group holds its text.
_HASH_COMMENT = re.compile(r"#+(.*)")
_COMMENTS = {
	COMMAND: re.compile(r"[@\s]*(?:rem(?!\S)|::+)(.*)", re.I),
	# "#Requires" is an instruction to PowerShell.
	POWERSHELL: re.compile(r"(?!#requires\s)#+(.*)", re.I),
	PYTHON: _HASH_COMMENT,
	NVDA_PYTHON: _HASH_COMMENT,
}
#: Comments for programs instead of people: "#!/usr/bin/env python" and "# -*- coding: utf-8 -*-".
_NOT_FOR_PEOPLE = re.compile(r"#!|#\s*-\*-|#\s*coding[:=]\s*\S+$")


def script_title(language: str, script: str) -> str:
	"""What the tree shows of a script: the comment at its start, which usually says what the script does,
	or else the code. A comment can say anything, so it is marked as one."""
	comment = _COMMENTS.get(language)
	lines = list(filter(None, map(str.strip, script.splitlines())))
	for number, line in enumerate(lines):
		found = comment.fullmatch(line) if comment else None
		if not found:
			return "\n".join(lines[number:])
		text = found[1].strip()
		# Lines such as "#" and "#####" only frame a comment.
		if text.strip("#:-=* ") and not _NOT_FOR_PEOPLE.match(line):
			# Translators: shown in the tree for a script that starts with a comment, as in "Run a script: Python,
			# comment: Count the words".
			return _("comment: {text}").format(text=text)
	return script


class RunScriptAction(KeycubesAction):
	id = "runScript"
	# Translators: display name of the action that runs a script.
	displayName = _("Run a script")
	# Translators: the action-picker category for run/execute actions.
	category = _("Run")
	fields = [
		# Translators: the field of the Run a script action for the language of the script.
		Field("language", _("&Language"), "choice", choices=LANGUAGES, default=COMMAND, optional=False),
		# Translators: the field of the Run a script action for the script itself.
		Field("script", _("&Script"), "multiline", optional=False),
	]
	supportsWait = supportsTimeout = True
	consumesInput = True
	producesOutput = True
	summaryTemplate = "{language}, {script}"

	def summarize(self, params):
		from ...outline import unknown_option

		language = params.get("language", COMMAND)
		return super().summarize(
			{
				"language": dict(LANGUAGES).get(language) or unknown_option(language),
				"script": script_title(language, str(params.get("script", ""))),
			}
		)

	def form_state(self, values):
		if values.get("language") in (PYTHON, NVDA_PYTHON):
			# Python runs inside NVDA. It reads variables by itself, and braces are part of the language.
			return FormState(disabled={"waitUntilFinished", "timeout"}, literal={"script"})
		if not values.get("waitUntilFinished", True):
			# A program that is not waited for cannot receive input.
			return FormState(disabled={"inputFrom"})
		return FormState()

	def run(self, ctx, params, input):
		language = params.get("language", COMMAND)
		if language not in _RUNNERS:
			raise unknown_choice(language)
		return _RUNNERS[language](ctx, params.get("script", ""), input)


register(RunScriptAction)
