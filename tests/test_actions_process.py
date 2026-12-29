"""Actions that start programs or run code."""

import os
import re
import subprocess
import sys
import tempfile
import threading
import time
import types

import pytest

from keycubes_helpers import action, at_most


@pytest.fixture
def act(engine):
	"""Run one action directly; returns its output, raising its errors."""
	from keycubes.actions import registry

	def _act(type_, input="", variables=None, timeoutMs=None, wait=True, run=None, **params):
		state = engine._RunState({}, run)
		state.variables.update(variables or {})
		saved = action(type_, **params)
		saved.timeoutMs, saved.waitUntilFinished = timeoutMs, wait
		_act.variables = state.variables
		return registry.get(type_).run(engine.ActionContext(state, saved, input, 0), params, input)

	return _act


def _alive(pid: int) -> bool:
	listing = subprocess.run(["tasklist", "/FI", "PID eq %d" % pid], capture_output=True, text=True)
	return str(pid) in listing.stdout


# A program whose child holds the output pipes and writes both process ids to a file.
_TREE = (
	"import subprocess, sys, os, time\n"
	"child = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(30)'])\n"
	"open(sys.argv[1], 'w').write('%d %d' % (os.getpid(), child.pid))\n"
	"print('started', flush=True)\n"
	"time.sleep(float(sys.argv[2]))\n"
)


@pytest.fixture
def tree(tmp_path):
	script, pids = tmp_path / "tree.py", tmp_path / "pids"
	script.write_text(_TREE)

	def _command(seconds):
		return '"%s" "%s" "%s" %s' % (sys.executable, script, pids, seconds)

	_command.pids = lambda: [int(pid) for pid in pids.read_text().split()]
	return _command


# -- substitution into commands ----------------------------------------------
_HOSTILE = ['x" & echo INJECTED & rem "', "a|b", "a>b", "a<b", "%USERNAME%", "a^b", "a\nb", "a\rb", "a!b", "a\0b"]


@pytest.mark.parametrize("value", _HOSTILE)
@pytest.mark.parametrize("command", ["echo {v}", 'echo "{v}"'])
def test_command_refuses_special_characters(act, value, command):
	with pytest.raises(ValueError, match="Input from") as error:
		act("runScript", language="command", script=command, variables={"v": value})
	assert value not in str(error.value)


@pytest.mark.parametrize("command", ['echo "{v}"', 'if 1==1 (echo "{v}")', 'echo ^"{v}^"'])
def test_command_accepts_ordinary_paths(act, command):
	path = r"C:\Program Files (x86)\ملف، 1.txt"
	assert path in act("runScript", language="command", script=command, variables={"v": path})


def test_command_writes_the_names_of_files_in_any_language(act, tmp_path):
	"""The code page of an English Windows has no Arabic, so this printed question marks there."""
	(tmp_path / "ملف 日本.txt").write_text("x")
	script = 'dir /b "{v}"'
	assert act("runScript", language="command", script=script, variables={"v": str(tmp_path)}) == "ملف 日本.txt"


@pytest.mark.parametrize("line", ['echo a^&b "c^d" !e! !KEYCUBES_COMMAND!', 'echo "&" ^"&echo f'])
def test_a_line_is_interpreted_once(act, line):
	expected = {"echo a": 'a&b "c^d" !e! !KEYCUBES_COMMAND!', 'echo "': '"&" "\nf'}[line[:6]]
	assert act("runScript", language="command", script=line) == expected


def test_programs_do_not_get_the_line_in_their_environment(act):
	script = 'set KEYCUBES & cmd /c "set KEYCUBES" & echo {v}'
	try:
		output = act("runScript", language="command", script=script, variables={"v": "private"})
	except RuntimeError as error:
		output = str(error)
	assert "KEYCUBES_COMMAND=" not in output


def test_command_parenthesis_cannot_end_a_group(act):
	with pytest.raises(ValueError, match="Input from"):
		act("runScript", language="command", script="if 1==2 (echo {v})", variables={"v": "a) else (echo INJECTED"})


@pytest.mark.parametrize("value", ["a.txt b.txt", "a.txt,b.txt", "a.txt;b.txt", "a.txt=b.txt", "a.txt\tb.txt", "a\u00a0b"])
@pytest.mark.parametrize(
	("language", "script"),
	[
		("command", 'cd /d "{folder}" & del {v}'),
		("command", 'cd /d "{folder}"\ndel "x" {v}'),
		("command", 'cd /d "{folder}" & del "x\\" {v}'),
		("powerShell", "Set-Location -LiteralPath '{folder}'; Remove-Item {v}"),
	],
)
def test_a_value_outside_quotes_is_one_argument(act, tmp_path, language, script, value):
	for name in ("a.txt", "b.txt"):
		(tmp_path / name).write_text("x")
	with pytest.raises(ValueError, match="quotation marks|Input from") as error:
		act("runScript", language=language, script=script, variables={"v": value, "folder": str(tmp_path)})
	assert value not in str(error.value)
	assert sorted(os.listdir(tmp_path)) == ["a.txt", "b.txt"]


def test_a_value_outside_quotes_can_be_an_ordinary_word(act):
	assert act("runScript", language="command", script="echo {v}", variables={"v": r"C:\x\ملف(1).txt"}) == r"C:\x\ملف(1).txt"
	for number in ("-5", "17", "1.25"):
		for language in ("command", "powerShell"):
			assert act("runScript", language=language, script="echo {v}", variables={"v": number}) == number


@pytest.mark.parametrize(
	("script", "value"),
	[
		("$name = {v}\nWrite-Output \"got: $name\"", "hostname"),
		("$a = \"x\"# don't\n$name = {v}\nWrite-Output \"got: $name\"", "hostname"),
		('if ({v} -eq "a") {"yes"}', "hostname"),
		("Remove-Item {v}", "-Recurse"),
		("Remove-Item {v}", "*"),
		("Remove-Item {v}", "a.txt"),
		("Remove-Item {v}", ""),
		("Remove-Item -Path a{v}", "*"),
		("echo {v}", "0x10"),
		("echo {v}", "\u0665"),
	],
)
def test_powershell_takes_only_numbers_outside_quotes(act, script, value):
	"""The first three ran the program and used its output."""
	with pytest.raises(ValueError, match='Put quotation marks around the placeholder, for example "{name}"'):
		act("runScript", language="powerShell", script=script, variables={"v": value})


@pytest.mark.parametrize(("script", "value"), [
	("$passwordX = 'SECRET'; $p = 'c'; \"value: $p{v}\"", "asswordX"), ('"value: $env:{v}"', "OS"), ('"value: $env{v}"', ":OS"),
	('"value: ${v}"', "PID"), ('@"\nvalue: $env:{v}.\n"@', "OS"), ('Write-Output a="$env:{v}"', "OS"), ('"$(\'a\' + "$env:{v}")"', "OS"),
	('"value: $script:{v} b"', "PID x"), ('"\U0001f600 $p{v}"', "ID"), ("$env:{v}", "OS"),
])  # fmt: skip
def test_a_value_cannot_complete_the_name_of_a_variable(act, script, value):
	for wait in (True, False):
		with pytest.raises(ValueError, match=re.escape('Put the variable in parentheses: "$($price){name}".')):
			act("runScript", language="powerShell", script=script, wait=wait, variables={"v": value})


@pytest.mark.parametrize(("script", "value", "expected"), [
	('$p = "c"; "value: $($p){v}"', "ID", "value: cID"), ('$p = "c"; "value: ${{p}}{v}"', "ID", "value: cID"), ('$p = "c"; "value: $p {v}"', "ID", "value: c ID"),
	('$p = "c"; "value: $p{v}"', "", "value: c"), ('$p = "c"; "value: $p{v}"', "-ID", "value: c-ID"), ('$p = "c"; "$p.{v}"', "x", "c.x"),
	('$p = "c"; "{v}$p"', "x", "xc"), ("'value: $env:{v}'", "OS", "value: $env:OS"), ('"value: `$env:{v}"', "OS", "value: $env:OS"),
	('"a" # $env:{v}', "OS", "a"),
])  # fmt: skip
def test_a_value_beside_a_variable(act, script, value, expected):
	assert act("runScript", language="powerShell", script=script, variables={"v": value}) == expected


def test_an_empty_value_cannot_move_the_end_of_a_string(act):
	"""Blank at the start of a line, {none} lets the string end where no one expects it."""
	script = '$a = @"\n{none}"@ + "x"\n{v}\n#"@'
	with pytest.raises(ValueError, match="Put quotation marks"):
		act("runScript", language="powerShell", script=script, variables={"none": "", "v": "hostname"})


def test_a_script_that_nobody_waits_for_is_checked_first(act, tmp_path):
	for script in ("$a = \"x\"# don't\nSet-Content -LiteralPath '{f}' -Value {v}", "Set-Content -LiteralPath '{f}' -Value {v}"):
		with pytest.raises(ValueError, match="Put quotation marks"):
			act("runScript", language="powerShell", script=script, wait=False, variables={"f": str(tmp_path / "x"), "v": "word"})
	assert not os.listdir(tmp_path)


def test_the_program_does_not_run_with_quotes(act):
	assert act("runScript", language="powerShell", script='$name = "{v}"; "got: $name"', variables={"v": "hostname"}) == "got: hostname"
	assert act("runScript", language="command", script='echo "{v}"', variables={"v": "/q"}) == '"/q"'


@pytest.mark.parametrize(
	("script", "value"),
	[
		("del {v}", "/q"), ("del {v}", "-r"), ("del {v}", "*"), ("del C:\\none\\{v}", "a?.txt"), ("del {v}", "*.*"), ("del \"x\" {v}", "/s"),
		("{v}", "hostname"), ("  @{v} x", "hostname"), ("echo a & {v}", "hostname"), ("echo a|{v}", "hostname"), ("echo a\n{v}", "hostname"),
		('echo "a" & {v}', "hostname"), ("echo {v}", "--help"),
		("dir /b {v}", "folder/s"), ("echo {v}", "a/b"), ("if 1==1 {v}", "hostname"), ("if /i not a==b {v}", "hostname"),
		("if 1==1 ({v})", "hostname"), ('if "a b" == "a b" @{v}', "hostname"), ("if not exist x {v}", "hostname"),
		("if 1 equ 1 ({v}) else echo", "hostname"), ("if 1==2 (echo a) else {v}", "hostname"), ("if 1==1 if 1==1 {v}", "hostname"),
		("if exist {none} echo {v}", "hostname"), ("if {v} exist x echo", "not"), ("call {v}", "hostname"),
		("CALL @{v}", "hostname"), ("for %i in (1) do {v}", "hostname"), ("for %i in (1) do @{v}", "hostname"),
		("for /f \"tokens=1 delims=(\" %i in ('echo a^)') do ({v})", "hostname"), ("for /f %i in ('{v}') do @echo %i", "hostname"),
		("for /f %i in ({v}) do @echo %i", "'hostname'"), ("for %i in (1) do if 1==1 call {v}", "hostname"),
		(">nul {v}", "hostname"), ("(\n{v}\n)", "hostname"), ("^{v}", "hostname"), ("echo a&&{v}", "hostname"), ("{none}{v}", "hostname"),
		("if 1==1 (\necho a\n) else {v}", "hostname"), ("for %%i in (\n1\n) do {v}", "hostname"),
		# What "for /f" runs is a command for another cmd, which sees it without the carets.
		("for /f %i in ('type nul ^| {v}') do @echo %i", "hostname"), ("for /f %i in ('type nul ^& {v}') do @echo %i", "hostname"),
		("for /f %i in ('if 1==1 {v}') do @echo %i", "hostname"), ("for /f %i in ('if exist C:\\ {v}') do @echo %i", "hostname"), ("for /f %i in (,'echo \"a\" ^|{v}' ) do @echo %i", "hostname"),
		("for /f \"usebackq\" %i in (`type nul ^| {v}`) do @echo %i", "hostname"), ("for /f delims^=^\" %i in ('call {v}') do @echo %i", "hostname"),
		("for /f %%i in (\n'type nul ^|\n {v}'\n) do @echo %%i", "hostname"), ("for /f %i in ('echo ^& for %a in ^(1^) do {v}') do @echo %i", "hostname"),
		("for /f %i in ('for /f %a in ^(^'echo 1 ^^^& {v}^'^) do echo %a') do @echo %i", "hostname"),
		# Lists of several lines.
		("for %%i in (a\nb) do {v}", "hostname"), ("for %%i in (a\nb\n) do @call {v}", "hostname"), ("for %%i in (\"a\nb) do {v}", "hostname"),
		("for %%i in (a\nb), do {v}", "hostname"), ("for %%i in (a ^\nb) ^\ndo {v}", "hostname"), ("if 1==1 for %%i in (a\nb) do (\necho a\n{v})", "hostname"),
		("for %%i in (a) do echo a\n{v}", "hostname"), ("for %i do echo\n{v}", "hostname"),
		# After these carets, the next line is a command.
		("rem a b ^\n{v}", "hostname"), (":: a ^\n{v}", "hostname"), ("echo \"a ^\n{v}", "hostname"), ("echo a ^^\n{v}", "hostname"),
		("echo a ^\n\n{v}", "hostname"), ("echo a ^ \n{v}", "hostname"), ("echo a & ^\n{v}", "hostname"), ("if 1==1 ^\n{v}", "hostname"),
		("echo a ^\n& echo b & {v}", "hostname"), ("^\n{v}", "hostname"), ("echo a & r^em b c ^\n{v}", "hostname"), ("2>&1rem b c ^\n{v}", "hostname"), (">nul :a ^\n{v}", "hostname"), (">^\nnul ^\n:a ^\n{v}", "hostname"),
		("call for %%i in (a\n{v}\n) do echo", "hostname"), ("echo a | 2>&1b^\n{v}", "hostname"), ("echo (a) else for %%i in (a\n{v}\n) do echo", "hostname"),
		('^" & {v}', "hostname"), ('^"{v}', "hostname"), ('echo a& ^"{v}^"', "hostname"), ('if 1==1 (^"{v})', "hostname"),
		("echo a & ^\nre^\nm b c ^\n{v}", "hostname"), ("echo a & ^\n ^\n:b ^\n{v}", "hostname"), ("if 1==1 ( ^\n:b ^\n{v}\n)", "hostname"),
		# The first quotation mark is only a character.
		("2>&1{v}", "hostname"), ("echo a | >& 2{v}", "hostname"),
		("if 1==2 (echo ^{none}\"{v}\")", "a) else hostname "), ("if 1==2 (echo ^{none}\n\"{v}\")", "a"),
	],
)  # fmt: skip
def test_a_value_outside_quotes_is_no_option_wildcard_or_command(act, script, value):
	with pytest.raises(ValueError, match='Put quotation marks around the placeholder, for example "{name}"'):
		act("runScript", language="command", script=script, variables={"v": value})


@pytest.mark.parametrize("script", ["for %i in ({v}) do @echo %i", "echo {v}", "echo a & echo {v}", 'echo "&" {v}', "if {v}==word echo word", "set x={v}& echo word",
	"if 1==1 echo {v}", "if /i not {v} == a (echo {v}) else echo", "if a==word (echo a) else echo {v}", "if not exist {v} echo word",
	"for %i in (1) do @echo {v}", "call echo {v}", "echo what to do: {v}", "echo (a) {v}", "echo if {v}", "echo a>nul & echo {v}", "@echo ({v})",
	"echo first ^\n{v}", "echo first ^\n  second ^\n  {v}", "echo firm ^\na:b ^\nremark ^\n{v}", "echo a & echo remark ^\n{v}", "if 1==1 ^\necho {v}", "@echo off\nfor %%i in (\n{v}\nb) do echo %%i",
	"for /f %i in ('echo a ^& echo {v}') do @echo %i", "for /f \"tokens=1*\" %i in ('echo {v} ^| findstr /r w') do @echo %i",
	"for /f %i in ('if exist C:\\ echo {v}') do @echo %i", "@for %%i in (a\nb) do echo {v}", "for %i in ('a') do @echo {v}", "@for %%i in (a) do echo %%i\necho {v}",
	"for /f %%i in ('echo a') do (\n  echo a ^| b\n  echo {v}\n)", "for /f \"usebackq\" %i in ('it is {v}') do @echo %i {v}",
	"rem\n@echo off\nfor %%i in (1) do (\n  if defined PATH (\n    echo {v}\n  )\n)", "echo.{v}", "echo it's {v}", 'if "{v}"=="word" echo {v}'])
def test_a_word_can_stand_in_the_other_places(act, script):
	assert "word" in act("runScript", language="command", script=script, variables={"v": "word"})


# Each side of a pipe is read by another cmd, which has nothing of the carets. So the
# value would run there, or name a file. The check is stricter where cmd is hard to predict.
@pytest.mark.parametrize("script", [
	"echo Tom ^& {v} | findstr x", "echo Tom ^&{v}|sort", "echo a | findstr a ^& {v}", "(echo Tom ^| {v}) | findstr x", "echo a | (echo b ^& {v})",
	"echo Tom ^&^& {v} | sort", "if 1==1 echo x ^& {v} | sort", "for %%i in (a) do echo x ^& {v} | sort\necho b", "echo a ^& ^({v}^) | sort",
	"echo a ^&;={v} | sort", "echo a ^& call {v} | sort", "echo a ^& if 1==1 {v} | sort", "echo a ^& ^>nul {v} | sort", "echo a ^& 2^>^&1{v} | sort",
	# Between quotation marks too, or as a part of a word.
	'echo Tom ^& "{v}" | sort', 'echo "a" ^& "C:\\a b\\{v}" | sort', "echo a ^& C:\\{v} | sort", 'echo a ^& call "{v}" | sort',
	# Files.
	"echo a^> {v} | sort", "echo a 1^>^>{v} | sort", 'echo a^<"{v}" | sort', "echo a ^> C:\\{v} | sort",
	# The pipe is on another line.
	"(\necho Tom ^& {v}\n) | sort", "(\n:: a )\necho Tom ^& {v}\n) | sort", "(\nrem a )\necho Tom ^& {v}\n) | sort", "echo Tom ^& {v} ^\n | sort",
	"echo rem a ^& {v} ^\n | sort", "echo a\necho b\necho Tom ^& {v} | sort\necho c",
	"(\n>nul :a )\necho Tom ^& {v}\n) | sort", "echo a ^& ^(for %%i in (a\necho a ^& == {v} b | sort) do echo",
	# Three and more of them.
	"echo a ^| echo b ^^^& {v} | sort", "echo a | (echo b | echo Tom ^^^& {v})", "echo a | (echo Tom ^^^& {v} | sort)", "echo a | if 1==1 echo b & echo x ^& {v}",
	"for /f %i in ('echo a ^^^& {v} ^| sort') do echo %i",
	# The strings of the next cmd are not those of this one.
	'echo ^" | echo Tom ^& {v}', 'echo ^^" & {v} " | sort', '(echo "\necho "& {v}" ) | sort', '(echo ^"\necho "^& {v}^" ) | sort', 'echo ^" ^& "C:\\a b\\{v}" | sort',
])  # fmt: skip
def test_a_value_that_the_other_cmd_of_a_pipe_would_run(engine, script):
	with pytest.raises(ValueError, match=re.escape('Put the whole text in quotation marks, for example "Tom & {name}".')):
		_substituted(script, "hostname")


@pytest.mark.parametrize("script", [
	"echo Tom ^& {v}", 'echo "Tom ^& {v}" | findstr T', 'echo "Tom & {v}" | findstr T', "echo Tom ^^^& {v} | findstr T", "echo a | sort | findstr a & echo ^^^& {v} | sort | findstr T",
	"echo Tom ^& {v}\necho b | sort", "echo a | sort\necho Tom ^> {v}", "(\necho a | sort\n)\necho Tom ^& {v}", "rem a (b | c)\necho Tom ^& {v}", "echo Tom ^& {v} || echo b",
	"echo {v} | findstr w", "echo R^&D {v} | findstr w", "type a.txt | findstr {v} > {v}", 'type a.txt | findstr ^"{v}^"', 'type a.txt | findstr ^"a^" > {v}', 'dir "{v}" | find "{v}" & "{v}"',
	"for /f %i in ('type a.txt ^| find \"{v}\"') do echo %i | sort", "(\n  echo {v}\n  echo a ^& b\n) | sort > {v}", "echo a>&2{v}", "2>&1 echo {v} | sort", "tool a^&b={v} | sort", 'echo "^|" "^^^&" {v} | sort',
])  # fmt: skip
def test_ordinary_scripts_with_pipes_and_carets(engine, script):
	assert _substituted(script, "word") == script.replace("{v}", "word").split("\n")


def _substituted(script, value):
	"""The lines that cmd would get. Nothing runs."""
	from keycubes.actions.builtins import _script_command

	ctx = types.SimpleNamespace(interpolate=lambda text, transform: re.sub(r"\{v\}", lambda _match: transform(value), text))
	return _script_command._substitute(ctx, script, [])


@pytest.mark.parametrize("language", ["command", "powerShell"])
def test_marks_of_the_add_on_in_a_value_or_script(act, language):
	for mark in "\ufdd0\ufdd1\ufdd2\ufdd3\ufdd4\ufdd5":
		with pytest.raises(ValueError, match="Input from"):
			act("runScript", language=language, script='echo "{v}"', variables={"v": "a" + mark})
		assert act("runScript", language=language, script="echo 'a%sb'" % mark).strip("'") == "ab"


@pytest.mark.parametrize(
	("script", "quoted"),
	[
		("x {v}", False), ("'{v}'", True), ("'it''s {v}'", True), ("'a' {v} 'b'", False), ('"{v}"', True),
		('"a""b {v}"', True), ('"a`"b {v}"', True), ('"a`" {v}" {v}', False), ("`' {v}", False), ("`\" {v}", False),
		('"$(del {v})"', False), ('"$(del \'{v}\') {v}"', True), ('"$((1)) {v}"', True), ('"(" {v}', False),
		('"a $(x "b" {v}) c"', False), ("\u201c{v}\u201d", True), ("\u2018{v}\u2019 {v}", False),
		("@'\nit's {v}\n'@", True), ("@'\nx\n'@ {v}", False), ('@"\n"a" {v}\n"@', True), ('@"\r\nx\r\n"@ {v}', False),
		('@"\n$(del {v})\n"@', False), ("# don't\ndel {v}", False), ("# {v}\nx", True), ("<# ' {v} #> x", True),
		("<# ' #> {v}", False), ("a#b '{v}'", True), ("$x='#'; del {v}", False), ('"me@"\ndel {v}', False), ("f ({v})", False),
		("$a = \"x\"# don't\ndel {v}", False), ("$a = $b[0]# don't\ndel {v}", False), ("$a=5# it's\n{v}", False),
		("$a = \"x\"# don't\n$b = '{v}'", True), ("[int]# '\ndel {v} #'", False), ("$a = {v}", False),
		('git --author="{v} x" y', True), ("git --a='b' --c='{v}'", True), ('git a="b"{v}', False), ("git a{v}", False), ("git -c'{v}'", True),
		('git --a="b""{v}"', True), ("git a`'{v}`'", False), ('git a="$(x {v})"', False), ('x -Path:"{v}"', True), ("x -Path:{v}", False),
		('"$a\\{v}"', True), ('"${a}{v}"', True), ('"${a{v}}"', False), ('"${env:{v}}"', False), ('"$a $({v})"', False), ('@{a="{v}"; b={ {v} }}', False), ('$a."{v}"', True), ("x > '{v}'", True), ("x > {v}", False),
		("{v}", False), ("'{v}'", True), ("\U0001f600'\U0001f600{v}'", True), ("'\U0001f600' {v}", False), ("param($a='{v}') $a", True),
		("function f($a='{v}'){ del '{v}' }", True), ("function f($a='x'){ del {v} }", False), ("[ValidateSet('{v}')]$a='{v}'", True),
		('del "$(x \'a\'# don\'t\n{v})"', False), ('"$(x \'{v}\')"', True), ("trap { '{v}' }; try { '{v}' } finally { x {v} }", False),
	],
)  # fmt: skip
def test_quotes_of_powershell(engine, monkeypatch, script, quoted):
	from keycubes.actions.builtins import _script_powershell

	class Run:
		wait_until_finished, cancelled, inserted_values = True, False, []
		interpolate = staticmethod(lambda text, transform: text.replace("{v}", transform("word")))
		check_cancelled = staticmethod(lambda: None)
		timeout_seconds = staticmethod(lambda: 40)
		sleep = staticmethod(time.sleep)

	monkeypatch.setenv("KEYCUBES_CHECK", "1")  # nothing of the script runs
	if quoted:
		_script_powershell.run_powershell_script(Run, script, "")
	else:  # or it is no script at all, such as  'a' word
		with pytest.raises((ValueError, RuntimeError), match="Put quotation marks|Put the variable|Unexpected token"):
			_script_powershell.run_powershell_script(Run, script, "")


@pytest.mark.parametrize("quote", "\uff02\u2033\u02ba")
@pytest.mark.parametrize(("language", "script"), [("command", 'echo "{v}"'), ("powerShell", "'{v}'")])
def test_characters_that_become_quotes_in_old_programs_are_refused(act, language, script, quote):
	with pytest.raises(ValueError, match="Input from"):
		act("runScript", language=language, script=script, variables={"v": "a%s --exec calc" % quote})


def test_typed_command_is_not_restricted(act):
	assert act("runScript", language="command", script='echo "a|b" & echo %OS%').splitlines() == ['"a|b" ', "Windows_NT"]


@pytest.fixture
def temp_folder(tmp_path, monkeypatch):
	"""The folder for temporary files; returns what the action left in it. The name has
	characters that cmd acts on, as a user name may have."""
	folder = tmp_path / "R&D (x) ملف"
	folder.mkdir()
	monkeypatch.setattr(tempfile, "tempdir", str(folder))
	return lambda: os.listdir(folder)


@pytest.mark.parametrize(
	("command", "expected"),
	[
		("echo one\r\n\r\necho two", ["one", "two"]),
		("rem greet\n:: greet\necho hello", ["hello"]),
		("set LLX=5\necho [%LLX%]", ["[5]"]),
		("if 1==1 (\n echo yes\n) else (\n echo no\n)", ["yes"]),
		("echo one ^\ntwo", ["one two"]),
		("for %%i in (1 2) do echo %%i", None),
		("rem\nfor %%i in (1 2) do echo %%i", ["1", "2"]),
		('set X=سلام\necho [%X%] "{v}"', ['[سلام] "C:\\Program Files (x86)\\ملف"']),
		("goto end\necho skipped\n:end\necho نهاية", ["نهاية"]),
	],
)
def test_command_of_several_lines(act, temp_folder, command, expected):
	values = {"v": "C:\\Program Files (x86)\\ملف"}
	if expected is None:  # a single line is not a batch file
		with pytest.raises(RuntimeError):
			act("runScript", language="command", script=command)
	else:
		assert act("runScript", language="command", script=command, variables=values).splitlines() == expected
	assert temp_folder() == []


def test_script_file_is_removed_after_failure_and_timeout(act, temp_folder, monkeypatch):
	from keycubes.actions.builtins import _process, _script_command

	with pytest.raises(RuntimeError, match="exit code 4"):
		act("runScript", language="command", script="rem\nexit 4")
	with pytest.raises(TimeoutError):
		act("runScript", language="command", script="rem\nping -n 20 127.0.0.1", timeoutMs=500)
	assert temp_folder() == []

	def fail(*_args, **_options):
		raise OSError(2, "gone")

	monkeypatch.setattr(_process.subprocess, "Popen", fail)
	for wait in (True, False):
		with pytest.raises(RuntimeError, match="could not be started"):
			act("runScript", language="command", script="rem\necho", wait=wait)
	assert temp_folder() == []
	left = tempfile.mkdtemp(prefix=_script_command._FOLDER_PREFIX)
	recent = tempfile.mkdtemp(prefix=_script_command._FOLDER_PREFIX)
	os.utime(left, (0, 0))
	_script_command._remove_leftovers()
	assert temp_folder() == [os.path.basename(recent)]


@pytest.mark.parametrize("command", ["{v}\necho", "echo %{v}", 'echo "{v}"\necho', "rem ^\n{v}"])
@pytest.mark.parametrize("value", ["%1", "%~dp0", "a%%b", "a&b", "a\nb"])
def test_batch_file_refuses_special_characters(act, temp_folder, command, value):
	with pytest.raises(ValueError, match="Input from"):
		act("runScript", language="command", script=command, variables={"v": value})
	assert temp_folder() == []


@pytest.mark.parametrize("script", ['if 1==2 (echo ^"{v}^")', 'if 1==2 (echo ^\n"{v}")'])
def test_command_escaped_quotes_do_not_hide_a_group(act, script):
	with pytest.raises(ValueError, match="Input from"):
		act("runScript", language="command", script=script, variables={"v": "a) else echo INJECTED "})


def test_a_backslash_in_a_command_of_several_lines(act):
	assert act("runScript", language="command", script="@echo first ^\n{v}", variables={"v": "C:\\x\\"}) == "first C:\\x\\"


def test_long_scripts_are_checked_quickly(engine):
	"""A million characters, in the texts that take the longest."""
	from keycubes.actions.builtins import _script_command

	for script in ("echo a ^\n" * 3000 + "b", "('" * 200_000, "for %i in ('" * 50_000, "for " * 250_000, "(" * 500_000, '"' * 500_001,
		"for %i in (" + "a\n" * 300_000 + ") do echo a", ") do" * 200_000, "if " * 300_000, "^" * 500_000, "echo a & " * 100_000):  # fmt: skip
		started = time.monotonic()
		_script_command._check_places(script)
		assert time.monotonic() - started < at_most(5), script[:20]


# -- a backslash at the end of a value ---------------------------------------
_NEXT = {"next": " --exec calc.exe "}


@pytest.fixture
def show_arguments(tmp_path):
	"""The command that prints the arguments a program receives."""
	script = tmp_path / "arguments.py"
	script.write_text("import sys; print(ascii(sys.argv[1:]))")
	return '"%s" "%s"' % (sys.executable, script)


@pytest.mark.parametrize(
	("arguments", "folder", "expected"),
	[
		('--title "{f}" --file "{next}"', "x\\", ["--title", "x\\", "--file", " --exec calc.exe "]),
		('"{f}" "{next}"', "C:\\my dir\\\\", ["C:\\my dir\\\\", " --exec calc.exe "]),
		('"{f}{none}" "{next}"', "x\\", ["x\\", " --exec calc.exe "]),
		('"{\\"a\\": \\"{f}\\"}" "{next}"', "x\\", ['{"a": "x\\"}', " --exec calc.exe "]),
		('{f} "{next}"', "x\\", ["x\\", " --exec calc.exe "]),
	],
)
def test_command_end_backslash_adds_no_arguments(act, show_arguments, arguments, folder, expected):
	for prefix in ("", "rem\n"):
		command = prefix + show_arguments + " " + arguments
		assert act("runScript", language="command", script=command, variables={"f": folder, **_NEXT}) == ascii(expected)


def test_command_end_backslash_in_folder_paths(act, tmp_path):
	folder = tmp_path / "my dir"
	folder.mkdir()
	(folder / "a.txt").touch()
	values = {"f": str(folder) + "\\"}
	assert act("runScript", language="command", script='echo "{f}"', variables=values) == '"%s\\"' % folder
	assert act("runScript", language="command", script='dir /b "{f}"', variables=values) == "a.txt"
	assert act("runScript", language="command", script='cd /d "{f}"\nif exist "{f}" cd', variables=values) == str(folder)


@pytest.mark.parametrize(
	("script", "folder", "expected"),
	[
		("& %s --title '{f}' --file '{next}'", "a b\\", ["--title", "a b\\", "--file", " --exec calc.exe "]),
		("$f = \"{f}\"; & %s \"$f\" '{next}'", "a b\\", ["a b\\", " --exec calc.exe "]),
		("$f = @'\r\n{f}\r\n'@\r\n& %s $f '{next}'", "a b\\", ["a b\\", " --exec calc.exe "]),
		("$x = \"my {f}\"; & %s $x '{next}'", "b\\", ["my b\\", " --exec calc.exe "]),
	],
)
def test_powershell_end_backslash_adds_no_arguments(act, show_arguments, script, folder, expected):
	script = script % show_arguments
	assert act("runScript", language="powerShell", script=script, variables={"f": folder, **_NEXT}) == ascii(expected)


def test_powershell_end_backslash_is_kept_as_it_is_for_cmdlets(act):
	script = "Write-Output '{f}'; if ((gi '{f}').Name -eq 'Program Files') {'found'}; '{f}'.Length"
	folder = "C:\\Program Files\\"
	assert act("runScript", language="powerShell", script=script, variables={"f": folder}).splitlines() == [folder, "found", "17"]


def test_a_million_backslashes(engine):
	from keycubes.actions.builtins import _shell

	started = time.monotonic()
	value = _shell.guard(re.compile("x"), [], lambda _value: True)("\\" * 1_000_000)
	assert _shell.keep_end_backslashes(value + "a", '"') == "\\" * 1_000_000 + "a"
	assert time.monotonic() - started < at_most(1)


@pytest.mark.parametrize(
	"value",
	['"; "INJ', "'", "$(1+1)", "`n", "a;b", "a|b", "a&b", "(1)", "{1}", "\u2019", "\u201d", "\u201e", "a\nb", "@x"],
)
def test_powershell_refuses_special_characters(act, value):
	with pytest.raises(ValueError, match="Input from") as error:
		act("runScript", language="powerShell", script="Write-Output '{v}'", variables={"v": "SECRET" + value})
	assert "SECRET" not in str(error.value)


# -- input and output --------------------------------------------------------
def test_powershell_unicode_both_ways(act):
	assert act("runScript", language="powerShell", input="سلام\nb", script='$input; "مرحبا"') == "سلام\nb\nمرحبا"
	assert act("runScript", language="powerShell", input="سلام", script="$input | findstr /r .") == "سلام"
	assert act("runScript", language="powerShell", script="'{v}'", variables={"v": "C:\\ملف 1.txt"}) == "C:\\ملف 1.txt"


@pytest.mark.parametrize(
	("script", "expected"),
	[("'a'; exit 3", "exit code 3"), ("throw 'why'", "why"), ("'a' +", "'\\+' operator"), ("Get-Item C:\\nope", "nope")],
)
def test_powershell_failures(act, script, expected):
	with pytest.raises(RuntimeError, match=expected) as error:
		act("runScript", language="powerShell", script=script)
	assert "char:" not in str(error.value)


def test_powershell_error_hides_secrets(act, monkeypatch):
	from keycubes import secret_store

	# Not set_secret(): that writes to the Credential Manager of whoever runs the tests.
	monkeypatch.setattr(secret_store, "get_secret", lambda name: "SECRET123")
	with pytest.raises(RuntimeError) as error:
		act("runScript", language="powerShell", script="Get-Item 'C:\\none\\{secret:tok}'")
	assert "SECRET123" not in str(error.value)


def test_command_error_hides_input_and_values(act):
	command = "more 1>&2 & echo bad {v} 1>&2 & exit 4"
	with pytest.raises(RuntimeError, match="exit code 4: .*bad") as error:
		act("runScript", language="command", input="private text", script=command, variables={"v": "SECRET123"})
	assert "private" not in str(error.value) and "SECRET123" not in str(error.value)


def test_large_input_and_output_do_not_deadlock(act):
	text = "x" * 79 + "\n"
	assert len(act("runScript", language="command", input=text * 20000, script="findstr x")) == 80 * 20000 - 1


def test_input_that_is_never_read(act):
	assert act("runScript", language="command", input="x" * 1000000, script="echo done") == "done"


def test_console_code_page_fallback(engine):
	from keycubes.actions.builtins import _process, _util

	assert _process._to_text("سلام\r\n".encode()) == "سلام\n"
	assert _util.decode_text("سلام".encode("cp720"), "cp720") == "سلام"
	assert _util.decode_text("سلام".encode("utf-16"), "cp720") == "سلام"


# -- ending programs ---------------------------------------------------------
def test_timeout_ends_the_whole_tree(act, tree):
	started = time.monotonic()
	with pytest.raises(TimeoutError, match="1.5 seconds"):
		act("runScript", language="command", script=tree(30), timeoutMs=1500)
	assert time.monotonic() - started < at_most(4)
	assert not any(_alive(pid) for pid in tree.pids())


def test_default_timeout(act, monkeypatch):
	from keycubes.actions.builtins import _process

	assert _process.DEFAULT_TIMEOUT_S == 60
	monkeypatch.setattr(_process, "DEFAULT_TIMEOUT_S", 0.5)
	with pytest.raises(TimeoutError):
		act("runScript", language="command", script="ping -n 20 127.0.0.1")


def test_stopping_the_workflow_ends_the_tree(act, engine, tree, tmp_path):
	run = engine._Run("x")
	threading.Timer(1.5, run.cancelled.set).start()
	started = time.monotonic()
	with pytest.raises(engine.WorkflowCancelled):
		act("runScript", language="command", script=tree(30), run=run)
	assert time.monotonic() - started < at_most(4)
	assert not any(_alive(pid) for pid in tree.pids())


@pytest.fixture
def window(monkeypatch):
	"""Pretend that a program shows a window: the child in ``tree``."""
	from keycubes.actions.builtins import _process

	asked = []

	def fake(process_ids):
		asked.append(process_ids)
		return True

	monkeypatch.setattr(_process, "_has_visible_window", fake)
	return asked


def _end(pids):
	for pid in pids:
		subprocess.run(["taskkill", "/F", "/T", "/PID", str(pid)], capture_output=True)


def test_default_timeout_leaves_a_program_with_a_window(act, tree, window, temp_folder, monkeypatch):
	from keycubes.actions.builtins import _process

	monkeypatch.setattr(_process, "DEFAULT_TIMEOUT_S", 2.0)
	assert act("runScript", language="command", script="rem\n" + tree(30)) == "started"
	pids = tree.pids()
	try:
		assert all(map(_alive, pids))
		assert set(pids) <= window[0]
		assert len(temp_folder()) == 1  # cmd has not read the rest of the file yet
	finally:
		_end(pids)
	deadline = time.monotonic() + 5
	while temp_folder():
		assert time.monotonic() < deadline
		time.sleep(0.05)


def test_stopping_the_workflow_leaves_a_program_with_a_window(act, engine, tree, window):
	run = engine._Run("x")
	threading.Timer(1.5, run.cancelled.set).start()
	with pytest.raises(engine.WorkflowCancelled):
		act("runScript", language="command", script=tree(30), run=run)
	try:
		assert all(map(_alive, tree.pids()))
	finally:
		_end(tree.pids())


def test_a_timeout_the_user_set_ends_a_program_with_a_window(act, tree, window):
	with pytest.raises(TimeoutError):
		act("runScript", language="command", script=tree(30), timeoutMs=1500)
	assert not any(map(_alive, tree.pids()))


def test_programs_outlive_the_job(engine):
	"""Windows closes the job when NVDA exits or crashes."""
	from keycubes.actions.builtins import _process

	job = _process._Job()
	proc = _process._start_in_job(job, ["ping", "-n", "20", "127.0.0.1"], False, None, False)
	try:
		assert job.process_ids() == {proc.pid}
		assert not _process._has_visible_window(job.process_ids())
		job.close()
		with pytest.raises(subprocess.TimeoutExpired):
			proc.wait(0.5)
	finally:
		proc.kill()


def test_program_left_running_does_not_hold_the_workflow(act, tree):
	started = time.monotonic()
	assert act("runScript", language="command", script=tree(0)) == "started"
	assert time.monotonic() - started < at_most(5)
	_parent, child = tree.pids()
	try:
		assert _alive(child)  # like "start notepad", it was meant to stay
	finally:
		subprocess.run(["taskkill", "/F", "/PID", str(child)], capture_output=True)


def test_not_waiting(act, tmp_path):
	target = tmp_path / "out.txt"
	assert act("runScript", language="command", script='echo x>"%s"' % target, wait=False) is None
	assert act("runScript", language="powerShell", script="'y' > '%s.ps'" % target, wait=False) is None
	deadline = time.monotonic() + 15
	while not (target.exists() and os.path.exists("%s.ps" % target)):
		assert time.monotonic() < deadline
		time.sleep(0.05)


def test_timeout_is_not_logged_with_the_command(nvda, engine, run, monkeypatch):
	import traceback

	records = []
	nvda.log.__class__.error = lambda self, m, exc_info=False: records.append(m + traceback.format_exc())
	try:
		failing = action("runScript", language="command", script="ping -n 9 127.0.0.1 & rem SECRET123")
		failing.timeoutMs = 300
		spoken = run([failing, action("calculate", expression="SECRET123")])
		other = run([action("calculate", expression="SECRET123")])
	finally:
		del nvda.log.__class__.error
	assert len(records) == 2
	assert "SECRET123" not in "".join(records + spoken + other)


# -- Python scripts ----------------------------------------------------------
def test_python_output(act):
	assert act("runScript", language="python", input="a", script="print(input)\nprint('b', end='')") == "a\nb"
	assert act("runScript", language="python", input="a", script="print('x')\nresult = input * 2") == "aa"


def test_python_sys_exit_ends_only_the_script(act, run):
	assert act("runScript", language="python", script="import sys\nprint('x')\nsys.exit()") == "x"
	with pytest.raises(RuntimeError, match="exit code 3"):
		act("runScript", language="python", script="import sys; sys.exit(3)")
	with pytest.raises(RuntimeError, match="no rows"):
		act("runScript", language="python", script="import sys; sys.exit('no rows')")
	assert "after" in run([action("runScript", language="python", script="raise SystemExit"), action("announce", message="after")])


def test_python_errors_name_the_line_but_not_the_data(act):
	with pytest.raises(RuntimeError, match="line 2, ValueError") as error:
		act("runScript", language="python", input="SECRET123", script="x = 1\nint(input)")
	assert "SECRET123" not in str(error.value) and error.value.__suppress_context__
	with pytest.raises(RuntimeError, match="line 1, NameError: name 'nope'"):
		act("runScript", language="python", script="nope")
	with pytest.raises(RuntimeError, match="line 2, SyntaxError"):
		act("runScript", language="python", script="x = 1\nif")


def test_nvda_python_errors_name_the_line_but_not_the_data(nvda, run):
	api = sys.modules["api"]
	for name in ("FocusAncestors", "FocusDifferenceLevel", "NavigatorObject", "CaretObject", "ReviewPosition", "MouseObject"):
		setattr(api, "get" + name, list)
	spoken = run([action("runScript", language="nvdaPython", script="x = 1\nint('SECRET123')")])
	assert spoken[-1].endswith("The Python script failed: line 2, ValueError.")
	assert "SECRET123" not in "".join(spoken + [message for _level, message in nvda.log.records])
	nvda.spoken.clear()
	code = "import sys\nvariables['n'] = 5\nprint('out')\nsys.exit()"
	saved = action("runScript", language="nvdaPython", script=code)
	saved.outputTo = "var:o"
	assert "5 out" in run([saved, action("announce", message="{n} {o}")])


@pytest.mark.parametrize(
	"loop",
	[
		"while True:\n\tseen.append(1)",
		"while True:\n\ttry:\n\t\tseen.append(1)\n\t\ttime.sleep(0.01)\n\texcept Exception:\n\t\tpass",
		"try:\n\twhile True: seen.append(1)\nexcept BaseException:\n\tpass\nwhile True: seen.append(1)",
	],
)
def test_stopping_a_python_script(nvda, engine, monkeypatch, loop):
	from keycubes.model import Workflow

	seen = []
	monkeypatch.setitem(sys.modules, "llSeen", types.SimpleNamespace(seen=seen))
	code = "import time\nfrom llSeen import seen\n" + loop
	workflow = Workflow(name="T", enabled=True, actions=[action("runScript", language="python", script=code), action("announce", message="x")])
	engine.run_workflow(workflow)
	nvda.pump_until(lambda: seen)
	engine.cancel_all()
	nvda.pump_until(lambda: not engine.is_running(workflow.id), timeout=3)
	count = len(seen)
	time.sleep(0.1)
	assert len(seen) == count
	assert nvda.spoken == ["Running T"]
	assert not any(thread.name == "Keycubes-script" for thread in threading.enumerate())
	assert not [record for record in nvda.log.records if record[0] in ("error", "warning")]


def test_stopping_a_python_script_that_is_ending(engine):
	"""The exception must neither escape from the script's thread nor stay behind in it."""
	from keycubes.actions.builtins._script_python import _ScriptThread

	escaped = []
	hook, threading.excepthook = threading.excepthook, escaped.append
	try:
		for i in range(500):
			thread = _ScriptThread(lambda: None)
			thread.start()
			for _spin in range(i % 50):
				pass
			thread.stop()
			assert thread.done.wait(5)
			thread.join()
			thread.stop()  # has no effect any more
	finally:
		threading.excepthook = hook
	assert not escaped


def test_python_overlapping_scripts_leave_stdout_alone(act):
	before, results = sys.stdout, {}

	def _script(name, seconds):
		code = "import time\nprint(%r)\ntime.sleep(%s)\nprint(%r)" % (name, seconds, name)
		results[name] = act("runScript", language="python", script=code)

	threads = [threading.Thread(target=_script, args=args) for args in (("a", 0.2), ("b", 0.4))]
	for thread in threads:
		thread.start()
		time.sleep(0.05)
	assert sys.stdout is before
	for thread in threads:
		thread.join()
	assert sys.stdout is before
	assert results == {"a": "a\na", "b": "b\nb"}


def test_python_variables_become_text(act):
	act("runScript", language="python", script="variables['n'] = 5\nvariables['e'] = None")
	assert act.variables == {"n": "5", "e": ""}





@pytest.mark.parametrize(
	("command", "value", "expected"),
	[
		('echo Room {v}>"{f}"', "2", "Room 2"),
		('echo {v}{v}>"{f}"', "2", "22"),
		('echo "{v}>" > "{f}"', "2", '"2>"'),
	],
)
def test_a_digit_before_a_redirection_stays_text(act, tmp_path, command, value, expected):
	path = tmp_path / "out.txt"
	act("runScript", language="command", script=command, variables={"v": value, "f": str(path)})
	assert path.read_text().strip() == expected
