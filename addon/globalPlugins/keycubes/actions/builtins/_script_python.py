# -*- coding: UTF-8 -*-
# Keycubes - runs a Python script on a thread of its own for "Run a script". Not itself an
# action.
#
# The script gets its own print(), which collects the action's output. sys.stdout is not
# touched: it belongs to all of NVDA, and two scripts running at once would restore it in
# the wrong order and leave it replaced.
#
# It also gets its own thread. A script that never ends can only be stopped by raising an
# exception in the thread it runs in, and Python raises it a moment later, wherever that
# thread is by then. In the workflow's own thread, that could be in the middle of the engine.

from __future__ import annotations

import builtins
import contextlib
import ctypes
import io
import threading
import traceback
from typing import Callable, Iterator

from logHandler import log

from ...translation import _
from ..engine import StopWorkflow
from ._shell import require_script

_FILENAME = "<keycubes>"
# Exceptions whose message Python writes from the code, not from the data it works on.
_SAFE_MESSAGES = (NameError, ImportError, ZeroDivisionError)
# How often a script is told to stop, and how long it gets each time. The first exception
# may end up in an "except" of the script's own.
_STOP_ATTEMPTS = 4
_STOP_WAIT_S = 0.5

# A function object of its own: the attributes of ctypes.pythonapi are shared with NVDA.
_set_async_exc = ctypes.PYFUNCTYPE(ctypes.c_int, ctypes.c_ulong, ctypes.py_object)(
	("PyThreadState_SetAsyncExc", ctypes.pythonapi)
)


class _ScriptStopped(BaseException):
	"""Raised inside a script when the user stops the workflow. Not an Exception, so that
	"except Exception" in the script does not catch it."""


def _describe(error: BaseException, filename: str) -> str:
	"""What went wrong and where, without data: a message such as "invalid literal for
	int(): '...'" repeats the input, and errors are spoken and logged."""
	name = type(error).__name__
	if isinstance(error, SyntaxError) and error.filename == filename:
		detail, line = error.msg, error.lineno
	else:
		detail = str(error) if isinstance(error, _SAFE_MESSAGES) else ""
		lines = [f.lineno for f in traceback.extract_tb(error.__traceback__) if f.filename == filename]
		line = lines[-1] if lines else None
	if detail:
		name = "%s: %s" % (name, detail)
	if line is None:
		return name
	# Translators: where a Python script failed. {error} is Python's description of the error.
	return _("line {line}, {error}").format(line=line, error=name)


@contextlib.contextmanager
def script_errors(filename: str) -> Iterator[None]:
	"""Turn the failure of a script compiled as ``filename`` into an error that says what
	went wrong and where, but repeats no data."""
	try:
		yield
	except (StopWorkflow, _ScriptStopped):
		raise
	except SystemExit as e:
		# sys.exit() ends the script, not the workflow. As on a command line, a text or a
		# code other than 0 reports a failure.
		if isinstance(e.code, str):
			raise RuntimeError(e.code) from None
		if e.code:
			raise RuntimeError(
				# Translators: error when a Python script ended with sys.exit and an error code.
				_("The Python script ended with exit code {code}.").format(code=e.code)
			) from None
	except BaseException as e:
		raise RuntimeError(
			# Translators: error when a Python script failed. {detail} says where and why.
			_("The Python script failed: {detail}.").format(detail=_describe(e, filename))
		) from None


def variables_to_text(variables: dict) -> None:
	"""Make the variables a script stored text. That is what they are everywhere else, so a
	number must not break a later action."""
	for name, value in list(variables.items()):
		if not isinstance(value, str):
			variables[name] = "" if value is None else str(value)


class _ScriptThread(threading.Thread):
	"""Runs ``script`` and keeps the exception it raised, if any."""

	def __init__(self, script: Callable[[], None]) -> None:
		super().__init__(name="Keycubes-script", daemon=True)
		self._script = script
		self._lock = threading.Lock()
		self._running = True
		self.error: BaseException | None = None
		self.done = threading.Event()

	def run(self) -> None:
		# _ScriptStopped can also arrive after the script has ended, on any line until
		# _running is False. It must not keep the last lines from running.
		try:
			try:
				self._script()
			except BaseException as e:
				self.error = e
		except _ScriptStopped:
			pass
		while self._running:
			try:
				with self._lock:
					self._running = False
					_set_async_exc(self.ident, ctypes.py_object())  # cancels one on its way
			except _ScriptStopped:
				pass
		self.done.set()

	def stop(self) -> None:
		"""Raise _ScriptStopped in the script, unless it has ended. It takes effect at the
		script's next step in Python; a call into Windows or a library is not interrupted."""
		with self._lock:
			# Thread ids are reused, so never address a thread that may be gone.
			if self._running:
				_set_async_exc(self.ident, _ScriptStopped)


def _run_script(ctx, script: Callable[[], None]) -> None:
	"""Run a script to its end, or until the user stops the workflow."""
	thread = _ScriptThread(script)
	thread.start()
	try:
		ctx.wait_for(thread.done)
	except StopWorkflow:
		for _attempt in range(_STOP_ATTEMPTS):
			thread.stop()
			if thread.done.wait(_STOP_WAIT_S):
				break
		else:
			log.warning("Keycubes: a Python script did not stop when asked to")
		raise
	if thread.error is not None:
		raise thread.error


def run_python_script(ctx, code: str, input: str) -> str:
	"""Run Python code. Its output is ``result``, or else what it prints."""
	require_script(code)
	output = io.StringIO()

	def _print(*values, file=None, **options):
		builtins.print(*values, file=output if file is None else file, **options)

	variables = ctx.variables
	ns = {
		"__name__": "__main__",
		"input": input,
		"variables": variables,
		"previous": ctx.previous,
		"print": _print,
	}

	def _script():
		with script_errors(_FILENAME):
			exec(compile(code, _FILENAME, "exec"), ns)  # noqa: S102
			if ns.get("result") is not None:
				ns["result"] = str(ns["result"])

	try:
		_run_script(ctx, _script)
	finally:
		variables_to_text(variables)
	result = ns.get("result")
	return output.getvalue().rstrip("\r\n") if result is None else result
