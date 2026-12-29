# -*- coding: UTF-8 -*-
# Keycubes - runs a Python script like the Python console of NVDA (NVDA+control+z), for
# "Run a script". Not itself an action.
#
# Unlike _script_python.py, which uses a thread of its own, this runs on NVDA's MAIN thread
# with the names of the Python console (focus, nav, fg, review, mouse, api, ...), so scripts
# can inspect and drive NVDA directly. A slow script freezes NVDA.

from __future__ import annotations

import contextlib
import io
import threading

from ._script_python import script_errors, variables_to_text
from ._shell import require_script

_FILENAME = "<keycubes-nvda>"


def _snapshot_namespace(input_str, previous, variables) -> dict:
	"""Build the NVDA-console-style namespace. MUST run on the main thread."""
	import api

	ns = {
		"api": api,
		# The same names as in _script_python.py.
		"input": input_str,
		"previous": previous,
		"variables": variables,
	}
	# The same snapshot variables NVDA's Python console exposes.
	getters = {
		"focus": api.getFocusObject,
		"focusAnc": lambda: list(api.getFocusAncestors()),
		"fdl": api.getFocusDifferenceLevel,
		"fg": api.getForegroundObject,
		"nav": api.getNavigatorObject,
		"caretObj": api.getCaretObject,
		"review": api.getReviewPosition,
		"mouse": api.getMouseObject,
	}
	for name, getter in getters.items():
		try:
			ns[name] = getter()
		except Exception:
			ns[name] = None
	return ns


def run_nvda_python_script(ctx, code: str, input: str) -> str:
	"""Run Python code on the main thread. Its output is ``result``, or else what it prints."""
	require_script(code)
	result = {"value": None, "error": None}
	done = threading.Event()

	def _exec():
		buf = io.StringIO()
		try:
			ctx.check_cancelled()  # NVDA may have been busy for a while
			ns = _snapshot_namespace(input, ctx.previous, ctx.variables)
			with script_errors(_FILENAME), contextlib.redirect_stdout(buf):
				exec(compile(code, _FILENAME, "exec"), ns)  # noqa: S102
				if ns.get("result") is not None:
					result["value"] = str(ns["result"])
			if result["value"] is None:
				result["value"] = buf.getvalue().rstrip("\r\n")
		except BaseException as e:
			result["error"] = e  # raised in the worker thread; here it would reach NVDA
		finally:
			done.set()

	# Run on the main thread (NVDA objects are main-thread only); block this
	# worker thread until it finishes, then surface the result or the error.
	ctx.run_on_main(_exec)
	try:
		ctx.wait_for(done)
	finally:
		variables_to_text(ctx.variables)
	if result["error"] is not None:
		raise result["error"]
	return result["value"]
