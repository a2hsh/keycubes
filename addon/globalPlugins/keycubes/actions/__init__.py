# -*- coding: UTF-8 -*-
# Keycubes - actions package.
#
# Re-exports the engine entry point and registry API, and loads the built-in
# actions so they register themselves. `layer.py` calls `actions.run_workflow`;
# the manager reads `actions.all_actions()`; the public `api.py` re-exports the rest.

from __future__ import annotations

from .engine import ActionContext, cancel_all, is_running, last_finished, run_workflow, running, shut_down
from .registry import all_actions, get, register, registry, unregister


def load_builtins() -> None:
	"""Import the built-in action modules so each registers its class."""
	from . import builtins  # noqa: F401 - imported for its registration side effects


load_builtins()

__all__ = [
	"run_workflow",
	"cancel_all",
	"is_running",
	"last_finished",
	"running",
	"shut_down",
	"ActionContext",
	"register",
	"unregister",
	"get",
	"all_actions",
	"registry",
	"load_builtins",
]
