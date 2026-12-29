# -*- coding: UTF-8 -*-
# Keycubes - the pure data model (the workflow tree).
#
# This module deliberately imports NOTHING from NVDA and nothing else in the
# package, so it can be imported anywhere without circular-import risk. It defines
# only the data: the Category > Workflow > Action tree, the services, and their JSON
# serialization. Action *behaviour* and *editor metadata* live in the actions
# package (actions/base.py + actions/builtins/*), keyed by Action.type.

from __future__ import annotations

import re
import uuid
from dataclasses import asdict, dataclass, field
from typing import Any, Optional

SCHEMA_VERSION = 2  # see migration.py


def _new_id() -> str:
	return uuid.uuid4().hex


# ---------------------------------------------------------------------------
# Coercion helpers. Stores are hand-edited and packs are imported from strangers,
# so a wrongly typed value degrades to a default instead of raising: one bad entry
# must not cost the user every other workflow.
# ---------------------------------------------------------------------------
def _text(value) -> str:
	return value if isinstance(value, str) else ""


#: The longest description of a workflow. Enough for a page of text, and never a burden for a dialog.
MAX_DESCRIPTION = 2000
# Control characters but the tab, and those that show a text in another order than it has.
_UNSEEN_RE = re.compile("[\x00-\x08\x0e-\x1b\x1f\x7f-\x84\x86-\x9f\u202a-\u202e\u2066-\u2069]")


def clean_description(text: str) -> str:
	"""The description of a workflow as plain text, whoever wrote it: every line break is one of ours, there is at most
	one blank line in a row, and nothing changes the order in which the text is shown. Does not limit the length."""
	lines = (line.rstrip() for line in _UNSEEN_RE.sub("", text).splitlines())
	return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()


def limited_description(text: str) -> str:
	"""A description that nobody has checked, such as one from a file: clean, and cut if it is too long."""
	text = clean_description(text)
	return text if len(text) <= MAX_DESCRIPTION else text[: MAX_DESCRIPTION - 1].rstrip() + "…"


def _mapping(value) -> dict:
	return dict(value) if isinstance(value, dict) else {}


def _dicts(value) -> list:
	"""The dict entries of a list; anything else is dropped."""
	return [x for x in value if isinstance(x, dict)] if isinstance(value, list) else []


# ---------------------------------------------------------------------------
# Per-action I/O envelope option values (the "pipe" + variables).
# `inputFrom`:  "none" | "previous" | "clipboard" | "var:<name>"
# `outputTo`:   "none" | "clipboard" | "var:<name>"   (previous is always set implicitly)
# `onError`:    "stop" | "continue"
# ---------------------------------------------------------------------------
ON_ERROR_STOP = "stop"
ON_ERROR_CONTINUE = "continue"

# Feedback modes: what a workflow does when it STARTS and when it FINISHES.
# `onStart` / `onFinish` each hold any subset of these; an empty list means silent.
FINISH_SPEAK = "speak"  # speak "Running <name>" / "<name> done"
FINISH_BEEP = "beep"  # play a short tone
_FINISH_MODES = (FINISH_SPEAK, FINISH_BEEP)


def _clean_finish(raw) -> list:
	"""Normalize a saved onStart/onFinish value. Absent/invalid -> the default
	(speak only); a real list is filtered to known modes (an explicit empty list
	stays silent)."""
	if not isinstance(raw, list):
		return [FINISH_SPEAK]
	return [m for m in raw if m in _FINISH_MODES]


# Workflow input (the "Shortcut Input" of Apple Shortcuts): the workflow's initial pipe
# value, read at run start from an ordered chain of these sources: the first that has
# something the workflow accepts wins. Seeds `previous` and the {shortcutInput} placeholder.
INPUT_SELECTION = "selection"
INPUT_CLIPBOARD = "clipboard"
_INPUT_SOURCES = (INPUT_SELECTION, INPUT_CLIPBOARD)

# What a workflow accepts as its input, any of these. Text alone is the default.
ACCEPT_TEXT = "text"
ACCEPT_FILES = "files"
ACCEPT_FOLDERS = "folders"
_ACCEPTABLE = (ACCEPT_TEXT, ACCEPT_FILES, ACCEPT_FOLDERS)


def _known(raw, known: tuple) -> list:
	"""The entries of a saved list that are in ``known``, in order, each once."""
	return list(dict.fromkeys(x for x in raw if x in known)) if isinstance(raw, list) else []


# Everything that a file name on Windows cannot have, and spaces: they separate the entries.
_EXTENSION_RE = re.compile(r"(?:\*?\.)?([^\s.\\/:*?\"<>|]+(?:\.[^\s.\\/:*?\"<>|]+)*)")


def clean_extension(text: str) -> str:
	"""An extension in the form that is stored: "pdf" for "*.PDF". "" if it cannot be one."""
	match = _EXTENSION_RE.fullmatch(text.strip())
	return match[1].lower() if match and match[1].isprintable() else ""


def _clean_extensions(raw) -> list:
	"""Normalize saved inputExtensions. What cannot be an extension is dropped."""
	if not isinstance(raw, list):
		return []
	return list(dict.fromkeys(filter(None, (clean_extension(_text(x)) for x in raw))))


# How a workflow runs. "manual" = only from the leader menu / shortcut / gesture
# (the default). The others fire automatically; see triggers.TriggerManager.
#   startup           - shortly after NVDA (the add-on) starts.
#   profileActivation - when an NVDA config profile activates (triggerParams:
#                       {"profile": "<name>"}; blank = any activation).
#   interval          - every N minutes (triggerParams: {"minutes": <int>}).
#   idle              - after N minutes with no input, once per idle stretch, only
#                       within an optional time window (triggerParams:
#                       {"minutes": <int>, "from": "HH:MM", "to": "HH:MM",
#                       "days": "Sun-Thu"}).
#   timeOfDay         - at a time of day (triggerParams: {"time": "HH:MM",
#                       "days": "Sun-Thu"}; blank days = every day).
#   clipboard         - when the user copies text.
TRIGGER_MANUAL = "manual"
TRIGGER_STARTUP = "startup"
TRIGGER_PROFILE = "profileActivation"
TRIGGER_INTERVAL = "interval"
TRIGGER_IDLE = "idle"
TRIGGER_TIME = "timeOfDay"
TRIGGER_CLIPBOARD = "clipboard"
_TRIGGER_TYPES = (
	TRIGGER_MANUAL,
	TRIGGER_STARTUP,
	TRIGGER_PROFILE,
	TRIGGER_INTERVAL,
	TRIGGER_IDLE,
	TRIGGER_TIME,
	TRIGGER_CLIPBOARD,
)


def _clean_trigger_type(raw) -> str:
	return raw if raw in _TRIGGER_TYPES else TRIGGER_MANUAL


@dataclass
class Action:
	type: str  # an action id registered in the actions registry
	params: dict[str, Any] = field(default_factory=dict)
	# Whether the workflow waits until it is done. None is what the type does by itself, see base.waits().
	waitUntilFinished: Optional[bool] = None
	onError: str = ON_ERROR_STOP
	timeoutMs: Optional[int] = None
	inputFrom: str = "none"
	outputTo: str = "none"
	# Action output: a name under which this action's output is captured, so any
	# LATER action can reference it as {outputName} even after `previous` has moved on.
	outputName: str = ""
	# Inline blocks: child action-lists this action runs itself, keyed by slot id
	# (e.g. "then"/"else" for If, "body" for Repeat/While). Empty for leaf actions.
	children: dict[str, list["Action"]] = field(default_factory=dict)
	id: str = field(default_factory=_new_id)


def _action_from_dict(a: dict) -> "Action":
	"""Build an Action from JSON, recursing into inline block children."""
	children: dict[str, list[Action]] = {}
	raw = a.get("children")
	if isinstance(raw, dict):
		for slot, acts in raw.items():
			if isinstance(acts, list):
				children[str(slot)] = [_action_from_dict(x) for x in _dicts(acts)]
	return Action(
		type=_text(a.get("type")),
		params=_mapping(a.get("params")),
		waitUntilFinished=None if a.get("waitUntilFinished") is None else bool(a["waitUntilFinished"]),
		onError=ON_ERROR_CONTINUE if a.get("onError") == ON_ERROR_CONTINUE else ON_ERROR_STOP,
		timeoutMs=a.get("timeoutMs"),
		inputFrom=_text(a.get("inputFrom")) or "none",
		outputTo=_text(a.get("outputTo")) or "none",
		outputName=_text(a.get("outputName")),
		children=children,
		id=_text(a.get("id")) or _new_id(),
	)


@dataclass
class Workflow:
	name: str = ""
	# What it does and needs, for people. Often by a stranger: show it as plain text, and as theirs.
	description: str = ""
	enabled: bool = False
	shortcut: Optional[str] = None  # leader-menu direct key; kept even when disabled
	gesture: Optional[str] = None  # a normalized NVDA gesture id (e.g. "kb:control+alt+e")
	# Feedback when the workflow starts / finishes (any subset of _FINISH_MODES; [] = silent).
	onStart: list[str] = field(default_factory=lambda: [FINISH_SPEAK])
	onFinish: list[str] = field(default_factory=lambda: [FINISH_SPEAK])
	# Workflow input: ordered chain of _INPUT_SOURCES ([] = none), and which of _ACCEPTABLE it
	# takes from them. inputExtensions limits the files ([] = all); see clean_extension. If
	# inputRequired and there is nothing suitable, the workflow does not run.
	inputChain: list[str] = field(default_factory=list)
	inputAccepts: list[str] = field(default_factory=lambda: [ACCEPT_TEXT])
	inputExtensions: list[str] = field(default_factory=list)
	inputRequired: bool = False
	# Id of the workflow to run if this one fails; "" = none. See engine._run_failure_workflow.
	onFailure: str = ""
	# Automatic trigger (default "manual" = leader/shortcut/gesture only).
	triggerType: str = TRIGGER_MANUAL
	triggerParams: dict[str, Any] = field(default_factory=dict)
	actions: list[Action] = field(default_factory=list)
	id: str = field(default_factory=_new_id)


@dataclass
class Category:
	name: str = ""
	# App filter for context-sensitivity: app names and/or window-title substrings.
	# Empty = a global category (shown in the leader menu everywhere).
	apps: list[str] = field(default_factory=list)
	workflows: list[Workflow] = field(default_factory=list)
	id: str = field(default_factory=_new_id)


def category_matches(category: "Category", app_name: str, window_title: str) -> bool:
	"""Whether a category should appear in the leader menu for the current focus.

	A category with no `apps` filter is global (always shown). Otherwise it matches
	when any filter entry equals the focused app name (case-insensitive, an optional
	".exe" is ignored) or appears as a substring of the foreground window title.
	"""
	apps = getattr(category, "apps", None) or []
	if not apps:
		return True
	app = (app_name or "").lower()
	title = (window_title or "").lower()
	for entry in apps:
		entry = (entry or "").strip().lower()
		if not entry:
			continue
		if _app_key(entry) == app or (title and entry in title):
			return True
	return False


def _app_key(entry: str) -> str:
	"""An app filter entry in the form used for comparison: "WinWord.exe" -> "winword"."""
	return entry.strip().lower().removesuffix(".exe")


def categories_compete(a: "Category", b: "Category") -> bool:
	"""Whether the same shortcut key in both categories is a clash.

	It is within one category, between two global categories, and between categories for
	the same app. A global and an app-specific category do not clash: in that app, the
	specific one wins (see layer.LeaderMenu.open). Window-title filters are only compared
	as written, since which titles will match is unknown.
	"""
	if a is b or (not a.apps and not b.apps):
		return True
	return not {_app_key(e) for e in a.apps}.isdisjoint(_app_key(e) for e in b.apps)


def _clean_apps(raw) -> list:
	"""Normalize a saved app filter to non-empty strings."""
	if not isinstance(raw, list):
		return []
	return [str(a).strip() for a in raw if a is not None and str(a).strip()]


@dataclass
class Service:
	"""A web service that the user has set up. services.py knows what its kind can do."""

	name: str = ""
	kind: str = ""
	address: str = ""  # without the part that says what is asked for, such as /models
	key: str = ""  # the name of a secret, never the key itself; "" if the service needs none
	models: dict[str, str] = field(default_factory=dict)  # capability -> the default model for it
	id: str = field(default_factory=_new_id)
	# As it was in the file. A later version or another add-on may have stored more than this one
	# understands, and must find it again.
	raw: dict[str, Any] = field(default_factory=dict, repr=False, compare=False)

	def to_dict(self) -> dict[str, Any]:
		"""What was in the file, with only the changes made to it since."""
		read = _service_fields(self.raw)
		return {**self.raw, **{name: getattr(self, name) for name, old in read.items() if getattr(self, name) != old}}


def _texts(value) -> dict[str, str]:
	"""The entries of a dict that map a text to a text."""
	return {k: v for k, v in _mapping(value).items() if isinstance(k, str) and isinstance(v, str)}


def _service_fields(raw: dict) -> dict:
	fields: dict = {name: _text(raw.get(name)) for name in ("name", "kind", "address", "key", "id")}
	fields["models"] = _texts(raw.get("models"))
	return fields


def _services_from(raw) -> list[Service]:
	"""The saved services. Two never have the same id: an action could not tell them apart."""
	services: dict[str, Service] = {}
	for item in _dicts(raw):
		fields = _service_fields(item)
		if not fields["id"] or fields["id"] in services:
			fields["id"] = _new_id()
		services[fields["id"]] = Service(**fields, raw=item)
	return list(services.values())


@dataclass
class Store:
	schemaVersion: int = SCHEMA_VERSION
	categories: list[Category] = field(default_factory=list)
	services: list[Service] = field(default_factory=list)
	# What a service can do -> the id of the one to use for it. See services.default_service.
	defaultServices: dict[str, str] = field(default_factory=dict)

	# -- serialization -----------------------------------------------------
	def to_dict(self) -> dict[str, Any]:
		data = asdict(self)
		data["services"] = [service.to_dict() for service in self.services]
		return data

	@classmethod
	def from_dict(cls, data: dict[str, Any]) -> "Store":
		cats: list[Category] = []
		for c in _dicts(data.get("categories")):
			wfs: list[Workflow] = []
			for w in _dicts(c.get("workflows")):
				acts = [_action_from_dict(a) for a in _dicts(w.get("actions"))]
				wfs.append(
					Workflow(
						name=_text(w.get("name")),
						description=limited_description(_text(w.get("description"))),
						enabled=bool(w.get("enabled", False)),
						shortcut=_text(w.get("shortcut")) or None,
						gesture=_text(w.get("gesture")) or None,
						onStart=_clean_finish(w.get("onStart")),
						onFinish=_clean_finish(w.get("onFinish")),
						inputChain=_known(w.get("inputChain"), _INPUT_SOURCES),
						inputAccepts=_known(w.get("inputAccepts"), _ACCEPTABLE) or [ACCEPT_TEXT],
						inputExtensions=_clean_extensions(w.get("inputExtensions")),
						inputRequired=bool(w.get("inputRequired", False)),
						onFailure=_text(w.get("onFailure")),
						triggerType=_clean_trigger_type(w.get("triggerType")),
						triggerParams=_mapping(w.get("triggerParams")),
						actions=acts,
						id=_text(w.get("id")) or _new_id(),
					)
				)
			cats.append(
				Category(
					name=_text(c.get("name")),
					# Coerce to non-empty strings so a hand-edited/imported pack with a
					# non-string or blank entry can't crash the leader menu on open.
					apps=_clean_apps(c.get("apps")),
					workflows=wfs,
					id=_text(c.get("id")) or _new_id(),
				)
			)
		return cls(
			categories=cats,
			services=_services_from(data.get("services")),
			defaultServices=_texts(data.get("defaultServices")),
		)

	# -- lookup helpers ----------------------------------------------------
	def iter_workflows(self):
		for cat in self.categories:
			for wf in cat.workflows:
				yield cat, wf

	def find_workflow(self, workflow_id: str) -> Optional[Workflow]:
		for _cat, wf in self.iter_workflows():
			if wf.id == workflow_id:
				return wf
		return None

	def shortcut_owners(self, workflow: Workflow, shortcut: str) -> list[tuple[Category, Workflow]]:
		"""Every other enabled workflow whose use of ``shortcut`` clashes with
		``workflow`` (which must be in this store), with its category.

		There can be several: "a" may be free to repeat in a Word and an Excel category,
		and still clash with both in a category for the two apps.
		"""
		home = next((cat for cat, wf in self.iter_workflows() if wf is workflow), None)
		return [
			(cat, wf)
			for cat, wf in self.iter_workflows()
			if wf is not workflow
			and wf.enabled
			and wf.shortcut == shortcut
			and (home is None or categories_compete(home, cat))
		]
