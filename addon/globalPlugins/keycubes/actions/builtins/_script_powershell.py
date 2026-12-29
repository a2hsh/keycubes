# -*- coding: UTF-8 -*-
# Keycubes - runs a PowerShell script for "Run a script". Not itself an action.

from __future__ import annotations

import os
import re

from ...translation import _
from ._process import ProcessResult, run_process, start_process
from ._shell import (
	END_BACKSLASH,
	NEEDS_QUOTES,
	NUMBER,
	READ_AS_QUOTE_OR_BACKSLASH,
	guard,
	keep_end_backslashes,
	needs_quotes,
	output_or_error,
	require_script,
	without_internal,
)

# Characters with a meaning in PowerShell inside or outside quotes. It also accepts
# typographic quotes (U+2018 to U+201E) as quotes.
_SPECIAL = re.compile("[\"'\u2018-\u201e`$;|&<>(){}@#\x00-\x08\x0a-\x1f%s]" % READ_AS_QUOTE_OR_BACKSLASH)

# A quotation mark, possibly escaped, or the end of a here-string.
_QUOTE = "`*[\"'\u2018-\u201e]|\r?\n[\"'\u2018-\u201e]@"

# Stands behind every value that has NEEDS_QUOTES in front, until the script is complete: a code point like that one.
_END_VALUE = "\ufdd4"

_SCRIPT_VARIABLE, _PLACES_VARIABLE = "KEYCUBES_SCRIPT", "KEYCUBES_PLACES"
# If it is set, the script is only checked.
_CHECK_VARIABLE = "KEYCUBES_CHECK"
_ERROR_MARK = "[Keycubes error]"
# Instead of a message: a value stands outside quotes.
_OUTSIDE_QUOTES = "outside quotes"
# Instead of a message: PowerShell reads the start of a value as a part of the name before it, as in "$price{v}".
_IN_NAME = "in the name of a variable"

# What PowerShell really runs. It takes the user's script from an environment variable: as
# an argument it would have to be quoted for two parsers, and other programs could read it
# in the process list. The rest is about errors. PowerShell's own error text quotes the
# line of the script that failed, secrets included, so only the message of the last error
# is reported, after _ERROR_MARK. As with "powershell -Command", the script fails if its
# last statement failed.
#
# KFplaces is where values from outside are in the script, and the script does not run unless each of them is in a
# string or a comment. Only PowerShell itself knows for certain where those begin and end, so its own parser decides,
# and it looks at the very text that runs. The innermost part around a value has to be a string. An argument
# such as --name="a b" is one part with quotes in it. A value has no quotes, so it is enough that the text before it
# opens one more than it closes, and has nothing else that could be misunderstood. In a string too, a value must not
# decide which variable is read: "$env:{v}" would give away any variable of the environment.
#
# KFstarts tells whether a part of the script may start another program (see _shell.py on
# backslashes). Windows PowerShell puts quotes around an argument with a space in it, but
# does not escape a backslash in front of the closing one. Names it does not know count too.
#
# This text stands inside double quotes, so it must contain none.
_SINGLE, _DOUBLE = r"\x27\u2018-\u201b", r"\x22\u201c-\u201e"
_OPENS_QUOTE = "^(?>[^{0}{1}{2}]+|[{0}][^{0}{1}{2}]*[{0}]|[{1}][^{0}{1}{2}]*[{1}])*[{0}{1}][^{0}{1}{2}]*$".format(
	_SINGLE, _DOUBLE, r"\x60(){}"
)
_BOOTSTRAP = (
	"$ProgressPreference='SilentlyContinue';"
	# UTF-8 without a byte order mark, which would end up in front of the input.
	"$OutputEncoding=[Console]::InputEncoding=New-Object Text.UTF8Encoding $false;"
	"$KFscript=$env:" + _SCRIPT_VARIABLE + ";$env:" + _SCRIPT_VARIABLE + "=$KFerrors=$KFtokens=$null;"
	"$KFplaces=-split$env:" + _PLACES_VARIABLE + "|Where-Object{$_};$env:" + _PLACES_VARIABLE + "=$null;"
	"function KFreport($m){[Console]::Error.WriteLine('" + _ERROR_MARK + "'+$m)}"
	"$KFast=[Management.Automation.Language.Parser]::ParseInput($KFscript,[ref]$KFtokens,[ref]$KFerrors);"
	"if($KFerrors){KFreport $KFerrors[0].Message;exit 1}"
	"foreach($KFplace in $KFplaces){"
	"[int]$KFfrom,[int]$KFto=$KFplace -split '-';"
	"if($KFast.Find({param($a)$a -is [Management.Automation.Language.VariableExpressionAst] -and "
	"$a.Extent.StartOffset -lt $KFfrom -and $a.Extent.EndOffset -gt $KFfrom},$true)){KFreport '" + _IN_NAME + "';exit 1}"
	# What is found last is the innermost part. Only the block around the whole script comes after its parameters.
	"$KFpart=$KFast.FindAll({param($a)$a -isnot [Management.Automation.Language.NamedBlockAst] -and "
	"$a.Extent.StartOffset -lt $KFfrom -and $a.Extent.EndOffset -gt $KFto},$true)|Select-Object -Last 1;"
	"$KFinside=switch($KFpart.StringConstantType){"
	"$null{$false}"
	"'BareWord'{$KFscript.Substring($KFpart.Extent.StartOffset,$KFfrom-$KFpart.Extent.StartOffset) -match '" + _OPENS_QUOTE + "'}"
	"default{$true}};"
	"if(-not $KFinside -and -not($KFtokens|Where-Object{$_.Kind -eq 'Comment' -and"
	" $_.Extent.StartOffset -lt $KFfrom -and $_.Extent.EndOffset -ge $KFto})){KFreport '" + _OUTSIDE_QUOTES + "';exit 1}}"
	"if($env:" + _CHECK_VARIABLE + "){exit 0}"
	"$KFmark=[string][char]" + str(ord(END_BACKSLASH)) + ";if($KFscript.Contains($KFmark)){"
	"$KFstarts={param($a)"
	"if($a -is [Management.Automation.Language.InvokeMemberExpressionAst]){"
	"return $a.Member.Extent.Text -match '^(Start|Run|Exec|ShellExecute|Create)$'}"
	"if($a -isnot [Management.Automation.Language.CommandAst]){return $false}"
	"$n=$a.GetCommandName();if(-not $n){return $true}"
	"$c=$ExecutionContext.InvokeCommand.GetCommand($n,'All');"
	# Not ResolvedCommand, which is empty until the module of the command is loaded.
	"while($c.CommandType -eq 'Alias'){$c=$ExecutionContext.InvokeCommand.GetCommand($c.Definition,'All')}"
	"$c.CommandType -notin 'Cmdlet','Function' -or"
	" $c.Name -in 'Start-Process','Start-Job','Invoke-Command','Invoke-Expression'};"
	"$KFscript=$KFscript.Replace($KFmark,$(if($KFast.Find($KFstarts,$true)){'\\\\'}else{'\\'}))}"
	"$KFscript=[scriptblock]::Create($KFscript+[char]10+'if(-not $?){exit 1}');"
	"$Error.Clear();"
	"try{$input|&$KFscript}catch{exit 1}"
	"finally{if($Error.Count){KFreport $Error[0].Exception.Message}}"
)


def _powershell_path() -> str:
	path = os.path.join(
		os.environ.get("SystemRoot", r"C:\Windows"), r"System32\WindowsPowerShell\v1.0\powershell.exe"
	)
	return path if os.path.isfile(path) else "powershell.exe"


def _places(script: str) -> tuple[str, str]:
	"""The script without NEEDS_QUOTES, and where the values with this mark are in it, as PowerShell counts: "4-12 20-20"."""
	first, *others = script.split(NEEDS_QUOTES)
	places = []
	position = _length(first)
	for part in others:
		value, _mark, text = part.partition(_END_VALUE)
		places.append("%d-%d" % (position, position + _length(value)))
		position += _length(value + text)
	return script.replace(NEEDS_QUOTES, "").replace(_END_VALUE, ""), " ".join(places)


def _length(text: str) -> int:
	return len(text.encode("utf-16-le", "surrogatepass")) // 2


# PowerShell picks the encoding of its input from the console before it runs anything, so
# the (hidden) console is switched to UTF-8 first.
def _command_line() -> str:
	return 'chcp 65001>nul & "%s" -NoProfile -NonInteractive -Command "%s"' % (_powershell_path(), _BOOTSTRAP)


def _is_harmless(value: str) -> bool:
	"""Whether a value can stand outside quotes. Any word there can be the name of a program, as in  $name = {x},
	or an option, and PowerShell reads * in most paths."""
	return NUMBER.fullmatch(value) is not None


def _checked(result: ProcessResult) -> tuple[str, str]:
	"""_ERROR_MARK and the message of PowerShell after it, or blank texts. Raises if a value was outside quotes or in the
	name of a variable."""
	_before, mark, message = result.stderr.rpartition(_ERROR_MARK)
	if mark and message.strip() == _IN_NAME:
		raise ValueError(
			_(
				# Translators: error when a value inserted in a PowerShell script directly follows the name of a variable,
				# so that both together would be the name of another one. The texts in quotation marks are examples.
				'A value inserted in the script would become a part of the name of a variable, as in "$price{name}". '
				'Put the variable in parentheses: "$($price){name}".'
			)
		)
	if mark and message.strip() == _OUTSIDE_QUOTES:
		raise needs_quotes()
	return mark, message


def run_powershell_script(ctx, template: str, input: str) -> str | None:
	"""Run a PowerShell script. ``input`` is piped to its standard input."""
	used: list[str] = []
	check = guard(_SPECIAL, used, _is_harmless)

	def marked(value: str) -> str:
		value = check(value)
		return value + _END_VALUE if value.startswith(NEEDS_QUOTES) else value

	script, places = _places(ctx.interpolate(without_internal(template), transform=marked))
	require_script(script)
	script = keep_end_backslashes(script, _QUOTE)
	env = {**os.environ, _SCRIPT_VARIABLE: script, _PLACES_VARIABLE: places}
	if not ctx.wait_until_finished:
		if places:  # nobody would hear about it from the script itself
			_checked(run_process(ctx, _command_line(), shell=True, env={**env, _CHECK_VARIABLE: "1"}))
		start_process(_command_line(), shell=True, env=env)
		return None
	result = run_process(ctx, _command_line(), shell=True, input=input, env=env)
	mark, message = _checked(result)
	return output_or_error(
		result, message if mark else result.stderr, [script.replace(END_BACKSLASH, "\\"), input, *used]
	)
