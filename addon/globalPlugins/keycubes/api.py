# -*- coding: UTF-8 -*-
# Keycubes - the public interface for other add-ons.
#
# This is the only module that other add-ons import. The modules behind it can change in any
# release. These names, and what API.md says about them, stay the same for one API_VERSION.
# docs/developer-guide.md shows how to use them.

from __future__ import annotations

from .actions import engine as _engine
from .actions.base import Field, FormState, KeycubesAction
from .actions.builtins._web import WebError, fetch
from .actions.engine import ActionContext
from .actions.registry import all_actions, get as get_action, register as register_action, unregister as unregister_action
from .config import get_store
from .model import Workflow
from .services import CHAT, Capability, ServiceKind, register_service_kind, service_field, unregister_service_kind
from .setup_needed import SetupNeeded

#: Changes only when this interface changes in an incompatible way. Additions do not change it.
API_VERSION = 1

__all__ = [
	"API_VERSION",
	"KeycubesAction",
	"Field",
	"FormState",
	"ActionContext",
	"register_action",
	"unregister_action",
	"get_action",
	"all_actions",
	"get_store",
	"run_workflow",
	"ServiceKind",
	"Capability",
	"CHAT",
	"register_service_kind",
	"unregister_service_kind",
	"service_field",
	"fetch",
	"WebError",
	"SetupNeeded",
]


def run_workflow(workflow: Workflow, *, automatic: bool = False) -> None:
	"""Start a workflow from ``get_store()`` in the background, and return at once. Main thread only.

	Pass ``automatic=True`` if the user did not start it. It then never asks the user to set up
	what an action lacks.

	If the workflow is recording from the microphone, starting it again ends the recording instead, unless
	``automatic`` is set.
	"""
	_engine.run_workflow(workflow, automatic=automatic)
