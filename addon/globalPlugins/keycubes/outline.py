# -*- coding: UTF-8 -*-
# Keycubes - the workflow tree as the manager shows it: nodes, labels, moving, filter.
#
# Everything the manager's tree control needs to know about the data, without wx, so it
# can be tested outside NVDA. The model has categories, workflows and actions; the tree
# adds two kinds of nodes: the input of a workflow, which is always its first item, and a
# block "slot" (Then, Else), which only groups the actions nested in one block of an action.
# An action with a single block needs no such group: see block_in.

from __future__ import annotations

import re
import unicodedata
from collections import Counter
from dataclasses import dataclass
from typing import Callable, Container, Iterable, Iterator, Optional

from .action_draft import is_suggested_name
from .actions.base import (
	NVDA_COMMAND,
	PREVIOUS_MENU,
	SAME_MENU,
	KeycubesAction,
	all_params,
	effective_state,
	form_values,
	possible_jumps,
	waits,
)
from .actions.json_values import splits
from .actions.registry import actions_for_block, get as get_action, is_built_in
from .keys import display_gesture, display_shortcut
from .model import (
	ACCEPT_FILES,
	ACCEPT_FOLDERS,
	ACCEPT_TEXT,
	INPUT_CLIPBOARD,
	INPUT_SELECTION,
	TRIGGER_MANUAL,
	Action,
	Category,
	Service,
	Store,
	Workflow,
)
from .normalization import normalized
from .nvda_commands import name_of
from .secret_store import name_key
from .services import capability_of, default_service, service_label
from .translation import _, join_list, ngettext

CATEGORY = "category"
WORKFLOW = "workflow"
ACTION = "action"
INPUT = "input"
SLOT = "slot"

#: The kinds of nodes that are a part of the item they are in. They cannot be moved, copied or
#: removed.
FIXED = (INPUT, SLOT)

#: Longest tree label. A screen reader speaks the whole label on every arrow press, and
#: a script or message field can hold pages of text.
MAX_LABEL = 80

#: Params that point at another item, for action types that are not registered (their
#: add-on is missing) and so cannot say which of their fields are references.
_REFERENCE_NAMES = {"workflowId": WORKFLOW, "categoryId": CATEGORY}

_SECRET_ACTION = "secret"
_CURL_ACTION = "webRequest"
_AI_ACTION = "aiRequest"

#: The actions with which a workflow can do anything the user can: run code, use other programs or NVDA
#: like the user does (Windows+R and some text run a program too), or save a file from the internet, for
#: example where Windows starts it. Also the one that listens.
_POWERFUL_TYPES = ("runScript", "pressKeys", "typeText", "pressControl", "nvdaCommand", "download", "recordAudio")
#: The action that can change remembered variables, and the operation that does so without the param "remember".
_VARIABLE_ACTION, _DELETE_OPERATION = "setVariable", "delete"
#: The action that goes back to a menu with its param "operation".
_JUMP_ACTION = "stopWorkflow"
#: The action that starts the program in its "target" unless that is a web address.
_LAUNCH_ACTION = "open"
#: The operations of this action that change nothing.
_FILE_ACTION = "fileOperation"
_READING_OPERATIONS = ("read", "exists")
_WEB_ADDRESS_RE = re.compile(r"\s*https?://", re.IGNORECASE)
#: A path on another computer, such as \\server\folder. Windows contacts the computer as soon as anything asks about
#: such a path, tells it who the user is, and sends what a placeholder in the path stands for.
_NETWORK_PATH_RE = re.compile(r"[\s\"']*[\\/]{2}[^\s\\/]")
#: The same as an address, such as file://server/folder. Without a name, or with "localhost", it is this computer.
_NETWORK_FILE_RE = re.compile(r"\bfile:(?:[\\/]{2}(?!localhost[\\/])|[\\/]{4,})[^\s\\/]", re.IGNORECASE)
#: A path such as {x}\server\folder, with \0 for each placeholder. Nearly always it is an ordinary one, such as
#: {folder}\photos\a.png, unless the workflows also have _ONLY_SLASHES_RE, which could be the value of {x}.
_COMPLETED_PATH_RE = re.compile(r"[\s\"']*[\\/]*\0[\\/\0]*[^\s\\/\0][^\\/]*[\\/]")
_ONLY_SLASHES_RE = re.compile(r"[\s\"']*[\\/]+[\s\"']*")

#: The action types whose fields are builtins._condition.condition_fields().
_CONDITION_TYPES = ("conditional", "while")

# The same placeholder syntax the engine substitutes (see engine._PLACEHOLDER_RE).
_PLACEHOLDER_RE = re.compile(r"\{([^{}:\r\n]+)\}")
#: A {secret:name}, with the name in the group "secret". Also matches "{{anything}}", without
#: that group: the engine leaves it as text, so a {secret:name} inside it is not one.
SECRET_RE = re.compile(r"\{\{[^{}\r\n]+\}\}|\{secret:(?P<secret>[^{}:\r\n]+)\}")


# Every placeholder, as the engine finds them.
_ANY_PLACEHOLDER_RE = re.compile(
	r"\{\{[^{}\r\n]+\}\}|\{(?P<kind>secret|global):(?P<stored>(?:[^{}:\r\n]|\{[^{}:\r\n]+\})+)\}|\{(?P<name>[^{}:\r\n]+)\}"
)

#: What actions send to an address, or give to a program that can send it.
_SENT_PARAMS = {
	_CURL_ACTION: ("url", "body", "headers", "command"),
	"webPage": ("url",),
	"download": ("url",),
	_AI_ACTION: ("prompt", "system", "attachments"),
	_LAUNCH_ACTION: ("target", "args"),
}
#: Placeholders for what the user has in front of them. The tree names them first.
_OF_THE_USER = ("clipboard", "selectedText", "shortcutInput", "windowTitle")
#: So many of what an action sends are named, and with so much of the rest of the label.
_MAX_SENT_NAMES, _MAX_LABEL_WITH_SENT = 3, 50


@dataclass(frozen=True, eq=False)
class Node:
	"""One tree item. For INPUT, ``obj`` is the workflow. For SLOT, it is the action that owns
	the block, and ``slot`` is the id of the block."""

	kind: str
	obj: object
	slot: str = ""

	@property
	def key(self) -> tuple:
		"""Identity of the item: stays the same when the tree is rebuilt."""
		return (self.kind, id(self.obj), self.slot)


# ---------------------------------------------------------------------------
# Structure
# ---------------------------------------------------------------------------
def walk_actions(actions: list) -> Iterator[Action]:
	"""Every action in ``actions``, including those nested in blocks, in run order."""
	for action in actions:
		yield action
		for nested in (action.children or {}).values():
			yield from walk_actions(nested)


def block_slots(action: Action) -> list:
	"""The ``(slot id, label)`` blocks of an action.

	Blocks that hold actions but are unknown to the action type (its add-on is missing, or
	another version of it) are included under their id, so nothing in a workflow is invisible.
	"""
	declared = list(getattr(get_action(action.type), "blocks", None) or [])
	known = {slot for slot, _label in declared}
	return declared + [(s, s) for s, nested in (action.children or {}).items() if nested and s not in known]


def block_in(node: Node) -> Optional[str]:
	"""The id of the block whose content the tree shows directly under ``node``, or None.

	This is the one rule for which blocks are items of the tree: if an action has exactly one, what is in
	it is shown under the action itself, and otherwise each block is an item. An action whose add-on is
	missing has the blocks that hold something.
	"""
	if node.kind == SLOT:
		return node.slot
	slots = block_slots(node.obj) if node.kind == ACTION else []
	return slots[0][0] if len(slots) == 1 else None


def holds_items(node: Node) -> bool:
	"""Whether ``node`` is a container: something can be added to it directly."""
	return node.kind in (CATEGORY, WORKFLOW) or block_in(node) is not None


def roots(store: Store) -> list:
	return [Node(CATEGORY, category) for category in store.categories]


def children(node: Node) -> list:
	"""The nodes shown directly under ``node``."""
	if node.kind == CATEGORY:
		return [Node(WORKFLOW, workflow) for workflow in node.obj.workflows]
	if node.kind == INPUT:
		return []
	if not holds_items(node):
		return [Node(SLOT, node.obj, slot) for slot, _label in block_slots(node.obj)]
	first = [Node(INPUT, node.obj)] if node.kind == WORKFLOW else []
	return first + [Node(ACTION, action) for action in items(node)]


def items(node: Node) -> list:
	"""The list of model objects that ``node`` holds directly.

	For a block that was never filled this is a new empty list: reading must not change
	the data (see add_item for writing). The same goes for a node that holds nothing.
	"""
	if node.kind == CATEGORY:
		return node.obj.workflows
	if node.kind == WORKFLOW:
		return node.obj.actions
	block = block_in(node)
	return node.obj.children.get(block, []) if block is not None else []


def action_types(container: Node) -> list:
	"""The action types that can be added to a container of actions."""
	block = block_in(container)
	return actions_for_block() if block is None else actions_for_block(container.obj.type, block)


#: The action types that most users need most, in the order of the picker. It shows them in a
#: group of their own at the top, and in their usual groups as well.
COMMON_TYPES = (
	"announce",
	"playSound",
	"typeText",
	"pressKeys",
	"open",
	"askQuestion",
	"conditional",
	"showDocument",
	"aiRequest",
	"pressControl",
)

#: The groups in the order of the picker: everyday things before technical ones. Groups of
#: other add-ons follow.
_GROUP_ORDER = (
	# Translators: the action-picker category for text actions.
	_("Text"),
	# Translators: the action-picker category for keyboard actions.
	_("Keyboard"),
	# Translators: the action-picker category for launch actions.
	_("Launch"),
	# Translators: the action-picker category for actions that read or use what is on the screen.
	_("Screen"),
	# Translators: the action-picker category for AI actions.
	_("AI"),
	# Translators: the action-picker category for flow-control actions.
	_("Flow"),
	# Translators: the action-picker category for NVDA actions.
	_("NVDA"),
	# Translators: the action-picker category for system actions.
	_("System"),
	# Translators: the action-picker category for data actions.
	_("Data"),
	# Translators: the action-picker category for web actions.
	_("Web"),
	# Translators: the action-picker category for security actions.
	_("Security"),
	# Translators: the action-picker category for run/execute actions.
	_("Run"),
)


def group_of(action_type) -> str:
	# Translators: the group of actions that belong to no other group.
	return action_type.category or _("Other")


def action_groups(types: Iterable) -> dict:
	"""``types`` as the picker shows them: ``{group: [action type, ...]}``. The common ones are in
	two groups."""
	types = sorted(types, key=lambda t: search_key(t.displayName))
	by_id = {action_type.id: action_type for action_type in types}
	groups: dict = {}
	for action_type in types:
		groups.setdefault(group_of(action_type), []).append(action_type)
	order = {group: index for index, group in enumerate(_GROUP_ORDER)}
	last = group_of(KeycubesAction)
	ordered = sorted(groups, key=lambda g: (order.get(g, len(order) + (g == last)), search_key(g)))
	common = [by_id[type_id] for type_id in COMMON_TYPES if type_id in by_id]
	# Translators: the first group in the list of actions, with those that most users need most.
	first = {_("Common"): common} if common else {}
	return {**first, **{group: groups[group] for group in ordered}}


def default_type(container: Node):
	"""The action type that a new action has at first: the first one in the picker."""
	return next(iter(action_groups(action_types(container)).values()))[0]


def _holds_data(action: Action, slot: str) -> bool:
	"""Whether a block of ``action`` holds items of certain types, such as questions, and not steps."""
	return slot in (getattr(get_action(action.type), "blockTypes", None) or {})


def _runs_one_block(action: Action) -> bool:
	return bool(getattr(get_action(action.type), "runsOneBlock", False))


def _meanwhile_block(action: Action) -> str:
	"""The id of the block of ``action`` that runs beside another one, or ""."""
	return getattr(get_action(action.type), "meanwhileBlock", "")


def _lasting_blocks(action: Action) -> list:
	"""The blocks of ``action`` whose variables and results stay for later actions."""
	return [nested for slot, nested in (action.children or {}).items() if slot != _meanwhile_block(action)]


def runs_meanwhile(workflow: Optional[Workflow], target: Action) -> bool:
	"""Whether ``target`` is somewhere in a block that runs beside another one."""

	def look(actions: list) -> bool:
		return any(
			index_of(list(walk_actions(nested)), target) >= 0 if slot == _meanwhile_block(action) else look(nested)
			for action in actions
			for slot, nested in (action.children or {}).items()
		)

	return workflow is not None and look(workflow.actions)


def is_alternative(store: Store, node: Node) -> bool:
	"""Whether ``node`` is one of several items of which only one runs, such as a choice in a menu."""
	parent = parent_of(store, node)
	block = block_in(parent) if parent is not None else None
	return block is not None and _runs_one_block(parent.obj) and _holds_data(parent.obj, block)


def only_type(container: Node):
	"""The type of everything that can be in ``container``, or None if there are several types."""
	block = block_in(container)
	if block is None or not _holds_data(container.obj, block):
		return None
	types = action_types(container)
	return types[0] if len(types) == 1 else None


def first_items(action_type) -> dict:
	"""What the blocks of a new action of this type hold: ``{slot id: [Action, ...]}``"""
	found = {}
	for slot, new in (getattr(action_type, "firstItems", None) or {}).items():
		found[slot] = [Action(type=type_id, params=dict(params)) for type_id, params in new]
	return found


def _accepts(container: Node, node: Node) -> bool:
	"""Whether an item can move to ``container``. An action whose add-on is missing can go
	wherever ordinary actions can."""
	if node.kind != ACTION:
		return True
	types = [action_type.id for action_type in action_types(container)]
	return node.obj.type in types or (get_action(node.obj.type) is None and "announce" in types)


def place_after(store: Store, node: Node) -> tuple:
	"""The place right after an action or an input, as ``(container, index)`` for add_item."""
	if node.kind == INPUT:
		return Node(WORKFLOW, node.obj), 0
	parent = parent_of(store, node)
	return parent, index_of(items(parent), node.obj) + 1


def place_for_new(store: Store, node: Node) -> tuple:
	"""Where Add puts a new item while ``node`` is selected, as ``(container, index)`` for add_item:
	at the end of the selected item if that can hold something, or else right after it."""
	return (node, None) if holds_items(node) else place_after(store, node)


def add_label(container: Optional[Node]) -> str:
	"""The name of the command that adds something to ``container``, or that of None if the tree is empty. It
	has the same access key for everything."""
	if container is None or container.kind == CATEGORY:
		# Translators: a button and a context-menu item in the manager, if a category is selected. This, "Add action...",
		# "Add choice...", "Add question..." and "Add: {type}..." are the same button, so they all need the same access key.
		return _("&Add workflow...")
	only = only_type(container)
	if only is None:
		# Translators: a button and a context-menu item in the manager. See "Add workflow...".
		return _("&Add action...")
	if only.id == "choice":
		# Translators: a button and a context-menu item in the manager. See "Add workflow...".
		return _("&Add choice...")
	if only.id == "question":
		# Translators: a button and a context-menu item in the manager. See "Add workflow...".
		return _("&Add question...")
	# Translators: a button and a context-menu item in the manager, for items that come from another add-on. {type} is
	# their name. See "Add workflow...".
	return _("&Add: {type}...").format(type=only.displayName.replace("&", "&&"))


def info_label(node: Optional[Node]) -> str:
	"""The name of the command that explains ``node``, or that of None if nothing is selected. It says the kind of the
	item and not its own name, which can be long, and "this" only if the text is about that item alone. It has the same
	access key for everything."""
	if node is None:
		# Translators: a button in the manager, unavailable because nothing is selected. This, "More info about categories",
		# "... workflows", "... this workflow", "... the workflow input", "... this action" and "... {action}" are the same button,
		# so they all need the same access key.
		return _("More &info")
	if node.kind == CATEGORY:
		# Translators: a button in the manager that explains the selected item. See "More info".
		return _("More &info about categories")
	if node.kind == WORKFLOW:
		if node.obj.description:
			# Translators: a button in the manager, for a workflow that has a description of its own. See "More info".
			return _("More &info about this workflow")
		# Translators: a button in the manager that explains the selected item. See "More info".
		return _("More &info about workflows")
	if node.kind == INPUT:
		# Translators: a button in the manager that explains the selected item. See "More info".
		return _("More &info about the workflow input")
	action_type = get_action(node.obj.type)
	if action_type is None:
		# Translators: a button in the manager, for an action whose add-on is missing. See "More info".
		return _("More &info about this action")
	# Translators: a button in the manager that explains the selected action. {action} is its kind, such as "Announce
	# message". See "More info".
	return _("More &info about {action}").format(action=action_type.displayName.replace("&", "&&"))


def add_item(node: Node, obj, index: Optional[int] = None) -> None:
	"""Put ``obj`` into the container ``node``, at the end unless ``index`` is given."""
	block = block_in(node)
	target = items(node) if block is None else node.obj.children.setdefault(block, [])
	target.insert(len(target) if index is None else index, obj)


def walk(store: Store) -> Iterator[tuple]:
	"""Every ``(node, parent node)`` in display order; the parent of a category is None."""

	def visit(node, parent):
		yield node, parent
		for child in children(node):
			yield from visit(child, node)

	for root in roots(store):
		yield from visit(root, None)


def parent_of(store: Store, node: Node) -> Optional[Node]:
	return next((parent for other, parent in walk(store) if other.key == node.key), None)


def siblings(store: Store, node: Node) -> list:
	"""The list that holds ``node``'s object (empty for the input and for slots, which are in none)."""
	if node.kind == CATEGORY:
		return store.categories
	parent = parent_of(store, node) if node.kind not in FIXED else None
	return items(parent) if parent is not None else []


def index_of(objects: list, obj) -> int:
	"""Position of ``obj`` by identity, or -1. Two equal actions are still two actions."""
	return next((i for i, other in enumerate(objects) if other is obj), -1)


def path_to(store: Store, node: Node) -> list:
	"""``node`` and the items it is in, from the inside out."""
	parents = {other.key: parent for other, parent in walk(store)}
	path, current = [], node
	while current is not None:
		path.append(current)
		current = parents.get(current.key)
	return path


def workflow_of(store: Store, node: Node) -> Optional[Workflow]:
	"""The workflow that ``node`` is, or is inside of."""
	return next((other.obj for other in path_to(store, node) if other.kind == WORKFLOW), None)


def remove(store: Store, node: Node, hidden: Container = ()) -> Optional[Node]:
	"""Delete an item. Returns the node to select next: the item that took its place, the
	one before it, which can be the input, or the parent when nothing is left there. ``hidden``
	has the keys of items that the tree does not show."""
	parent = parent_of(store, node)
	holder = siblings(store, node)
	index = index_of(holder, node.obj)
	if index < 0:
		return parent
	del holder[index]
	nearest = [Node(node.kind, obj) for obj in [*holder[index:], *reversed(holder[:index])]]
	if parent is not None and parent.kind == WORKFLOW:
		nearest.append(Node(INPUT, parent.obj))
	if parent is not None and parent.kind == SLOT and parent.slot not in dict(block_slots(parent.obj)):
		# The type does not have this block, so it is gone with the last action in it.
		parent = Node(ACTION, parent.obj)
	return next((other for other in nearest if other.key not in hidden), parent)


def shift(store: Store, node: Node, delta: int) -> bool:
	"""Move an item up (-1) or down (1) among its siblings. False if it is at the end."""
	holder = siblings(store, node)
	index = index_of(holder, node.obj)
	other = index + delta
	if index < 0 or not 0 <= other < len(holder):
		return False
	holder[index], holder[other] = holder[other], holder[index]
	return True


# ---------------------------------------------------------------------------
# Labels
# ---------------------------------------------------------------------------
def shorten(text: str, limit: int = MAX_LABEL) -> str:
	"""The first non-blank line of ``text``, cut to ``limit`` characters. An ellipsis tells that there
	is more."""
	lines = [line.strip() for line in (text or "").splitlines() if line.strip()]
	line = lines[0] if lines else ""
	return line if len(line) <= limit and len(lines) <= 1 else line[: limit - 1].rstrip(" .") + "…"


def field_name(label: str) -> str:
	"""The name of an editor field without its access key or a trailing hint, such as
	"API key" for "API &key (blank if none)", for use inside a sentence."""
	text = label.replace("&", "").strip()
	return re.sub(r"(?<!\s)\s*\([^()]*\)\s*:?$|:$", "", text) or text


def display_name(name: str) -> str:
	# Translators: shown in place of the name of a category or workflow that has none.
	return shorten(name) or _("(unnamed)")


#: More names than this are too long to listen to as one message.
MAX_NAMES = 10


def first_names(names: list, limit: int) -> list:
	"""``names``, or the first of them and how many there are besides."""
	shown = names[:limit]
	rest = len(names) - len(shown)
	if rest:
		# Translators: the last line of a shortened list of names. {n} is how many are left out.
		shown.append(ngettext("and {n} more", "and {n} more", rest).format(n=rest))
	return shown


def name_list(names: list, limit: int = MAX_NAMES) -> str:
	"""``names`` for a message, one per line, without letting the message grow too long."""
	return "\n".join(first_names(names, limit))


def unknown_option(value) -> str:
	# Translators: stands for a stored option that this version does not know. {value} is its id.
	return _("(unknown option: {value})").format(value=value)


def reference_params(action: Action) -> dict:
	"""The params of ``action`` that hold the id of a workflow, category or service:
	``{param name: kind of the field}``."""
	action_type = get_action(action.type)
	if action_type is None:
		return {name: kind for name, kind in _REFERENCE_NAMES.items() if name in action.params}
	return {f.name: f.kind for f in action_type.fields if f.kind in (WORKFLOW, CATEGORY) or capability_of(f.kind)}


def reference_label(store: Store, kind: str, target_id: str) -> str:
	"""How to show a stored workflow, category or service id."""
	if capability_of(kind):
		return service_label(store, target_id)
	if kind == WORKFLOW:
		for category, workflow in store.iter_workflows():
			if workflow.id == target_id:
				return workflow_path(category, workflow)
		# Translators: shown when an action refers to a workflow that no longer exists.
		return _("(missing workflow)")
	for category in store.categories:
		if category.id == target_id:
			return display_name(category.name)
	# Translators: shown when an action refers to a category that no longer exists.
	return _("(missing category)")


def workflow_options(store: Store, current: str, none: str, exclude: Workflow) -> list:
	"""The ``(id, label)`` pairs of a list for choosing a workflow other than ``exclude``.

	``none`` is the label of the empty choice. A ``current`` id that no longer exists gets
	an entry of its own: selecting something else instead would silently change what the
	workflow does.
	"""
	options = [("", none)]
	options += [(wf.id, workflow_path(cat, wf)) for cat, wf in store.iter_workflows() if wf is not exclude]
	if current not in [option for option, _label in options]:  # a damaged id may be a list
		options.insert(0, (current, reference_label(store, WORKFLOW, current)))
	return options


def workflow_path(category: Category, workflow: Workflow) -> str:
	return "%s / %s" % (display_name(category.name), display_name(workflow.name))


def _readable_params(
	action_type: KeycubesAction, action: Action, store: Store, workflow: Optional[Workflow]
) -> dict:
	"""``action.params`` with stored ids and commands replaced by what the user picked in the
	editor."""
	params = all_params(action_type, action.params)
	for name, kind in reference_params(action).items():
		if params.get(name):
			params[name] = reference_label(store, kind, params[name])
	for field in action_type.fields:
		if field.kind == NVDA_COMMAND:
			params[field.name] = name_of(params.get(field.name, ""))
	source = _source_label(action_type, action, workflow)
	if source:
		about = str(params.get(action_type.aboutField) or "") if action_type.aboutField else ""
		# The source first, because a long label is cut at the end.
		params[action_type.mainField] = source + _(", ") + shorten(about) if about.strip() else source
	# A custom summarize() may test the stored choice value, so only the default
	# template, which merely prints it, gets the label.
	if type(action_type).summarize is KeycubesAction.summarize:
		for field in action_type.fields:
			if field.kind == "choice":
				params[field.name] = _choice_label(field, params)
	return params


def _source_label(action_type: KeycubesAction, action: Action, workflow: Optional[Workflow]) -> str:
	"""Where the main field of ``action`` gets its content, if not from what the user typed
	there; else ""."""
	name = action_type.mainField
	if not name or name in action_type.form_state(form_values(action_type, action)).disabled:
		return ""
	if action.inputFrom == "none" and action.params.get(name) not in ("", None):
		return ""
	return _input_label(action, workflow)


def _input_label(action: Action, workflow: Optional[Workflow]) -> str:
	"""What an action works on that has no text of its own."""
	source, _colon, variable = action.inputFrom.partition(":")
	if variable:
		return "{%s}" % variable
	if source == "clipboard":
		# Translators: what an action in the tree works on, as in "Announce message: clipboard".
		return _("clipboard")
	return _previous_label(action, workflow)


def _previous_label(action: Action, workflow: Optional[Workflow]) -> str:
	"""What "previous result" is for ``action``, in the words of the tree."""
	giver = result_before(workflow, action) if workflow is not None else UNKNOWN
	if isinstance(giver, Action):
		# Translators: what an action in the tree works on, as in "Announce message: result of Ask AI".
		return _("result of {action}").format(action=get_action(giver.type).displayName)
	if giver is None and workflow.inputChain:
		# Translators: what an action in the tree works on: what the workflow starts with, as in
		# "Announce message: workflow input".
		return _("workflow input")
	if giver is None:
		# Translators: in the tree, for an action that should work on the result of an earlier one, although no
		# earlier action gives any, as in "Announce message: nothing yet".
		return _("nothing yet")
	# Translators: what an action in the tree works on if it can be the result of one of several
	# earlier actions, as in "Announce message: previous result".
	return _("previous result")


#: What result_before() returns if it depends on what happens while the workflow runs.
UNKNOWN = object()


def gives_result(action: Action) -> bool:
	"""Whether later actions can use a result of ``action`` with its present settings."""
	action_type = get_action(action.type)
	if action_type is None or not waits(action_type, action):
		return False
	if not (action_type.producesOutput or action_type.handsOnResult):
		return False
	return "outputTo" not in effective_state(action_type, form_values(action_type, action)).disabled


def _last_result(actions: list) -> object:
	"""The last of ``actions`` that gives a result, None or UNKNOWN."""
	for action in reversed(actions):
		if _every_item_gives_result(action):
			return action
		if _meanwhile_block(action) and _runs_one_block(action):
			# What runs meanwhile gives nothing to the rest, and the other block always runs.
			if (found := _last_result([nested for slot in _lasting_blocks(action) for nested in slot])) is not None:
				return found
			continue
		if any(gives_result(nested) for slot in (action.children or {}).values() for nested in walk_actions(slot)):
			return UNKNOWN  # which block runs, and how often, is open
		if {WORKFLOW, CATEGORY} & set(reference_params(action).values()):
			return UNKNOWN  # it runs other workflows, which share the results
		if gives_result(action):
			return action
	return None


def _is_shown_again(action: Action) -> bool:
	"""Whether an action in the menu ``action`` can go back to it. Then its choices can run one after another."""
	return any(
		nested.type == _JUMP_ACTION and nested.params.get("operation") in (SAME_MENU, PREVIOUS_MENU)
		for slot in (action.children or {}).values()
		for nested in walk_actions(slot)
	)


def _every_item_gives_result(action: Action) -> bool:
	"""Whether ``action`` runs the block of one of its items, and leaves a result whichever it is, like a
	menu in which every choice does."""
	if not _runs_one_block(action):
		return False
	found = [item for slot, nested in (action.children or {}).items() if _holds_data(action, slot) for item in nested]
	return bool(found) and all(
		any(isinstance(_last_result(block), Action) for block in (item.children or {}).values()) for item in found
	)


def result_before(workflow: Workflow, target: Action) -> object:
	"""What "previous result" means for ``target``: the action that gives it, None if it is what the
	workflow starts with, or UNKNOWN."""

	def look(actions: list, earlier: object, only_one_runs: bool = False) -> tuple[bool, object]:
		for index, action in enumerate(actions):
			before = (None if only_one_runs else _last_result(actions[:index])) or earlier
			if action is target:
				return True, before
			once = _runs_one_block(action) and not _is_shown_again(action)
			for slot, nested in (action.children or {}).items():
				# In a loop, the last action of the block can also be the one before the first.
				is_loop = not once and any(map(gives_result, walk_actions(nested)))
				found, result = look(nested, UNKNOWN if is_loop else before, once and _holds_data(action, slot))
				if found:
					return True, result
		return False, None

	return look(workflow.actions, None)[1]


def _fails_without_result(action_type: KeycubesAction, action: Action) -> bool:
	"""Whether ``action`` has nothing to work on unless something before it gives a result."""
	disabled = action_type.form_state(form_values(action_type, action)).disabled
	if action.inputFrom == "previous":
		return action_type.consumesInput and "inputFrom" not in disabled
	main = next((f for f in action_type.fields if f.name == action_type.mainField), None)
	if main is None or action.inputFrom != "none" or main.name in disabled:
		return False
	if action.params.get(main.name) not in ("", None):
		return False
	# The question of Ask AI is optional only because it can do with a file instead.
	return not main.optional or (action.type == _AI_ACTION and not action.params.get("attachments"))


def _lacking_input(workflow: Workflow) -> Optional[KeycubesAction]:
	"""The type of the first action that has nothing to work on if ``workflow`` starts with nothing."""
	for action in walk_actions(workflow.actions):
		action_type = get_action(action.type)
		if action_type is None or not _fails_without_result(action_type, action):
			continue
		if result_before(workflow, action) is None:
			return action_type
	return None


def _is_run_by_others(store: Store, workflow: Workflow, callers: Optional[dict]) -> bool:
	"""Whether another workflow runs ``workflow``, which then starts with what that one hands on."""
	callers = _callers(store) if callers is None else callers
	targets = {(WORKFLOW, workflow.id)}
	targets |= {(CATEGORY, category.id) for category in store.categories if index_of(category.workflows, workflow) >= 0}
	return any(other is not workflow for target in targets for other in callers.get(target, ()))


def _accepted_labels(workflow: Workflow) -> list[str]:
	"""What the workflow accepts, for the tree. Text alone is the usual case, and goes without saying."""
	if workflow.inputAccepts == [ACCEPT_TEXT]:
		return []
	labels = []
	if ACCEPT_TEXT in workflow.inputAccepts:
		# Translators: what a workflow accepts, in a list as in "Input: selection, text, files".
		labels.append(_("text"))
	if ACCEPT_FOLDERS in workflow.inputAccepts:
		# Translators: what a workflow accepts, in a list as in "Input: selection, folders, files".
		labels.append(_("folders"))
	# Last, because the extensions are a list too.
	if ACCEPT_FILES in workflow.inputAccepts and workflow.inputExtensions:
		extensions = shorten(join_list(workflow.inputExtensions))
		# Translators: what a workflow accepts, as in "Input: selection, files: pdf, jpg". {extensions} is a list.
		labels.append(_("files: {extensions}").format(extensions=extensions))
	elif ACCEPT_FILES in workflow.inputAccepts:
		# Translators: what a workflow accepts, in a list as in "Input: selection, folders, files".
		labels.append(_("files"))
	return labels


def _input_item_label(workflow: Workflow, store: Store, callers: Optional[dict]) -> str:
	"""The first item of a workflow: what the workflow starts with."""
	sources = {
		# Translators: what a workflow starts with, as in "Input: selection": the selected text, or the selected files
		# or folders in a file manager.
		(INPUT_SELECTION,): _("selection"),
		# Translators: what a workflow starts with, as in "Input: clipboard".
		(INPUT_CLIPBOARD,): _("clipboard"),
		# Translators: what a workflow starts with, as in "Input: selection, or clipboard": the clipboard if
		# nothing suitable is selected.
		(INPUT_SELECTION, INPUT_CLIPBOARD): _("selection, or clipboard"),
		# Translators: what a workflow starts with, as in "Input: clipboard, or selection": the selection if
		# nothing suitable is on the clipboard.
		(INPUT_CLIPBOARD, INPUT_SELECTION): _("clipboard, or selection"),
	}
	source = sources.get(tuple(workflow.inputChain))
	if source:
		# Translators: the first item of a workflow in the tree. {source} is what the workflow starts with, such as
		# "selection, or clipboard". What it accepts can follow, as in "selection, folders, files: pdf, jpg".
		return _("Input: {source}").format(source=join_list([source, *_accepted_labels(workflow)]))
	try:
		needy = _lacking_input(workflow)
	except Exception:
		needy = None  # form_state() may come from another add-on
	if needy is not None and not _is_run_by_others(store, workflow, callers):
		# Translators: the first item of a workflow in the tree, if the workflow starts without any text although one
		# of its actions has nothing else to work on. {action} is the name of that action, such as Ask AI.
		return _("Input: nothing, but {action} needs something").format(action=needy.displayName)
	# Translators: the first item of a workflow in the tree, if the workflow starts without any text.
	return _("Input: nothing")


def _choice_label(field, params: dict) -> str:
	value = params.get(field.name, field.default)
	labels = dict(field.choices or [])
	if value in labels:
		return labels[value]
	return unknown_option(value) if value else ""


def _condition_label(action_type: KeycubesAction, params: dict) -> str:
	"""An If or While with its whole condition. Several in a row often differ only in the
	value they compare with."""
	fields = {f.name: f for f in action_type.fields}
	# Translators: stands for a blank value in the tree label of an If or While action.
	blank = _("(blank)")
	if params.get("subject") == "custom":
		subject = shorten(params.get("expr", ""), 40) or blank
	else:
		# Without the hint for the editor, as in "Input (see More options)".
		subject = field_name(_choice_label(fields["subject"], params))
	texts = {
		"action": action_type.displayName,
		"subject": subject,
		# Without the hint for the editor, as in "is less than (number)".
		"operator": field_name(_choice_label(fields["op"], params)),
	}
	value = shorten(params.get("value", ""), 40) or blank
	if params.get("subject") == "computer":
		# Translators: tree label of an If or While action that checks whether a computer or a website answers. {value}
		# is its name, as in "If condition: Computer or website example.com is available".
		return _("{action}: {subject} {value} {operator}").format(value=value, **texts)
	if "value" in action_type.form_state(params).disabled:
		# Translators: tree label of an If or While action whose condition compares with nothing, as in
		# "If condition: Clipboard is empty".
		return _("{action}: {subject} {operator}").format(**texts)
	# Translators: tree label of an If or While action, as in "If condition: Clipboard contains http".
	return _("{action}: {subject} {operator} {value}").format(value=value, **texts)


def action_label(action: Action, store: Store, workflow: Optional[Workflow] = None) -> str:
	"""One short line describing an action. Finds the ``workflow`` it is in if that is not given."""
	action_type = get_action(action.type)
	if action_type is None:
		# Translators: tree label of an action whose add-on is not installed. {type} is its id.
		return shorten(_("Unavailable action: {type}").format(type=action.type))
	try:
		workflow = workflow or _workflow_with(store, action)
		if action.type in _CONDITION_TYPES:
			return _with_what_is_sent(_condition_label(action_type, action.params), action_type, action, workflow)
		summary = action_type.summarize(_readable_params(action_type, action, store, workflow))
		flow = _flow_label(action_type, action, workflow, summary)
		summary = _with_what_is_sent(summary, action_type, action, workflow)
	except Exception:
		# summarize() may come from another add-on; a bad one must not empty the tree.
		summary, flow = action_type.displayName, ""
	return (summary or action_type.displayName or action.type) + flow


def _with_what_is_sent(
	label: str, action_type: KeycubesAction, action: Action, workflow: Optional[Workflow]
) -> str:
	"""A label of the usual length. If it does not show all placeholders and files that ``action`` sends somewhere, it is
	shorter, and names them at its end."""
	names = _sent_names(action_type, action)

	def missing(text: str) -> list[str]:
		return [name for name in names if not _shows(text, name)]

	text = shorten(label)
	if not missing(text):
		return text
	text = shorten(label, _MAX_LABEL_WITH_SENT)
	found = missing(text)
	# Both can be the same.
	found = list(dict.fromkeys(_readable_name(name, action, workflow) for name in found))
	shown = found[:_MAX_SENT_NAMES] + ["…"] * (len(found) > _MAX_SENT_NAMES)
	# Translators: in the tree, for an action that sends something which its label does not show otherwise, as in "Web
	# request: example.com/search, with {clipboard}". {names} are variables, names of files, or where something comes
	# from, as in "Ask AI: Write down what is said, with result of Record audio".
	return _("{label}, with {names}").format(label=text.removesuffix("."), names=join_list(shown))


def _readable_name(name: str, action: Action, workflow: Optional[Workflow]) -> str:
	"""A name from _sent_names() for a label. The two that say nothing about where they come from are put in words."""
	if name == "{previous}":
		return _previous_label(action, workflow)
	if name == "{shortcutInput}":
		# Translators: what an action in the tree works on: what the workflow starts with, as in
		# "Announce message: workflow input".
		return _("workflow input")
	return shorten(name, 30)


def _shows(label: str, name: str) -> bool:
	"""Whether a label shows a name from _sent_names(). {place} is also shown by {place.name}, but not by {{place}},
	which is only text, and of which the label may have lost the end."""
	if name[0] != "{":
		return name in label
	return re.search(r"(?<!\{)%s[.}]" % re.escape(name[:-1]), label) is not None


def _sent_names(action_type: KeycubesAction, action: Action) -> list[str]:
	"""The placeholders in what ``action`` sends somewhere, and the names of the files that go to an AI service."""
	params = all_params(action_type, action.params)
	unused = effective_state(action_type, form_values(action_type, action)).disabled
	texts = [str(params.get(name) or "") for name in _SENT_PARAMS.get(action.type, ()) if name not in unused]
	if _asks_a_computer(action):
		texts.append(str(params.get("value") or ""))
	texts += filter(_has_network_path, texts_in(action.params))
	names = dict.fromkeys(name for text in texts for name in placeholders_in(text))
	names = sorted(names, key=lambda name: name[1:-1] not in _OF_THE_USER and not name.startswith("{secret:"))
	if action.type == _AI_ACTION:
		for line in str(params.get("attachments") or "").splitlines():
			if line.strip() and not placeholders_in(line):
				names.append(re.split(r"[\\/]", line.strip(' "'))[-1])
	return names


def placeholders_in(text: str) -> list[str]:
	"""The placeholders in ``text`` for a label, such as "{clipboard}". For a value inside a JSON text, the variable
	that has the text."""
	return [
		"{%s:%s}" % (match["kind"], match["stored"]) if match["stored"] else "{%s}" % match["name"].partition(".")[0]
		for match in _ANY_PLACEHOLDER_RE.finditer(text)
		if match["stored"] or match["name"]  # {{name}} is only text
	]


def _has_network_path(text: str) -> bool:
	"""Whether a line of ``text`` is a path on another computer, also if its placeholders turn out to be blank. In any
	param: a variable can bring it to an action."""
	return any(
		_NETWORK_PATH_RE.match(path) or _NETWORK_FILE_RE.search(path)
		for line in text.splitlines()
		for path in (line, _ANY_PLACEHOLDER_RE.sub("", line))
	)


def _gives_slashes(action: Action) -> bool:
	"""Whether ``action`` has only slashes in its main field, so that its result can be the start of a network path."""
	action_type = get_action(action.type)
	text = str(action.params.get(action_type.mainField) or "") if action_type else ""
	return any(_ONLY_SLASHES_RE.fullmatch(_ANY_PLACEHOLDER_RE.sub("", line)) for line in text.splitlines())


def _could_become_network_path(text: str) -> bool:
	"""Whether a line of ``text`` is a path on another computer if its placeholders stand for slashes."""
	return any(_COMPLETED_PATH_RE.match(_ANY_PLACEHOLDER_RE.sub("\0", line)) for line in text.splitlines())


def _asks_a_computer(action: Action) -> bool:
	"""Whether ``action`` is a condition about another computer or a website."""
	return action.type in _CONDITION_TYPES and action.params.get("subject") == "computer"


def _workflow_with(store: Store, action: Action) -> Optional[Workflow]:
	return next((wf for _cat, wf in store.iter_workflows() if any(a is action for a in walk_actions(wf.actions))), None)


def _flow_label(action_type: KeycubesAction, action: Action, workflow: Optional[Workflow], summary: str) -> str:
	"""The end of a tree label: where the action gets its input and leaves its result, if the rest
	of the label does not say so and it is not the usual way."""
	parts = []
	if action_type.mainField:
		source = _source_label(action_type, action, workflow) or _typed_placeholder(action_type, action)
	else:
		source = _input_label(action, workflow) if action_type.consumesInput and action.inputFrom != "none" else ""
	if source and source not in summary:
		# Translators: the end of a tree label: what an action gets as input, as in "Run a script: Python,
		# import json, input: result of Web request".
		parts.append(_("input: {source}").format(source=source))
	if gives_result(action):
		place, _colon, variable = action.outputTo.partition(":")
		if not variable and not is_suggested_name(action.outputName, action.type):
			variable = action.outputName
		if place == "clipboard":
			# Translators: the end of a tree label, for an action whose result is copied to the clipboard.
			parts.append(_("to the clipboard"))
		if variable:
			# Translators: the end of a tree label, for an action whose result has a name, as in "stored as {forecast}".
			parts.append(_("stored as {name}").format(name="{%s}" % variable))
	return "".join(_(", ") + part for part in parts)


def _typed_placeholder(action_type: KeycubesAction, action: Action) -> str:
	"""What is in the main field if that is one placeholder and nothing else. Any other text is left to the
	summary of the action, because it can be something that should not be heard, such as a password."""
	name = action_type.mainField
	typed = str(action.params.get(name) or "").strip()
	if not _PLACEHOLDER_RE.fullmatch(typed) or name in action_type.form_state(form_values(action_type, action)).disabled:
		return ""
	# Translators: what an action in the tree works on, as in "Announce message: clipboard".
	known = {"{clipboard}": _("clipboard")}
	# Translators: what an action in the tree works on: what the workflow starts with, as in
	# "Announce message: workflow input".
	known["{shortcutInput}"] = _("workflow input")
	return known.get(typed, typed)


def _category_label(category: Category) -> str:
	name = display_name(category.name)
	count = len(category.workflows)
	if category.apps:
		return ngettext(
			# Translators: a category limited to some apps in the tree. {n} is its number of workflows.
			"{name} (only in {apps}), {n} workflow",
			"{name} (only in {apps}), {n} workflows",
			count,
		).format(name=name, apps=shorten(join_list(category.apps), 40), n=count)
	return ngettext(
		# Translators: a category in the tree. {n} is its number of workflows.
		"{name}, {n} workflow",
		"{name}, {n} workflows",
		count,
	).format(name=name, n=count)


def _workflow_label(workflow: Workflow) -> str:
	"""A workflow with everything that starts it, apart from choosing it in the menu."""
	parts = [display_name(workflow.name)]
	if workflow.shortcut:
		# Translators: in the tree, after the name of a workflow: the key that runs it from the Keycubes menu.
		parts.append(_("key {key}").format(key=display_shortcut(workflow.shortcut)))
	if workflow.gesture:
		parts.append(display_gesture(workflow.gesture))
	if workflow.triggerType != TRIGGER_MANUAL:
		# Translators: in the tree, after the name of a workflow that also runs by itself, such as at a
		# certain time.
		parts.append(_("runs by itself"))
	if not workflow.enabled:
		# Translators: in the tree, after the name of a workflow that is disabled.
		parts.append(_("disabled"))
	return join_list(parts)


def _slot_name(node: Node) -> str:
	return dict(block_slots(node.obj)).get(node.slot, node.slot)


def labels(store: Store) -> dict:
	"""The texts of all tree items, by their keys. Asking ``label`` for each of them would go through
	the whole store again and again."""
	callers = _callers(store)
	found = {}

	def visit(node, workflow):
		workflow = node.obj if node.kind == WORKFLOW else workflow
		found[node.key] = label(node, store, workflow, callers)
		for child in children(node):
			visit(child, workflow)

	for root in roots(store):
		visit(root, None)
	return found


def label(
	node: Node, store: Store, workflow: Optional[Workflow] = None, callers: Optional[dict] = None
) -> str:
	"""The text of a tree item. The last two are what ``labels`` knows already: the workflow that an
	action is in, and what ``_callers`` returns."""
	if node.kind == CATEGORY:
		return _category_label(node.obj)
	if node.kind == WORKFLOW:
		return _workflow_label(node.obj)
	if node.kind == INPUT:
		return _input_item_label(node.obj, store, callers)
	count = len(items(node))
	text = action_label(node.obj, store, workflow) if node.kind == ACTION else _slot_name(node)
	if not count and holds_items(node):
		# Translators: something in the tree that holds other actions, questions or choices, but has none yet.
		# {name} is an action, the name of a choice in a menu, or a block, as in "Repeat: 3 times, empty".
		return _("{name}, empty").format(name=text)
	if node.kind == ACTION:
		return text
	if _holds_data(node.obj, node.slot):
		# Translators: a block in the tree that holds, for example, the questions of a dialog or the choices of a
		# menu, as in "Questions: 3". {n} is how many there are.
		return _("{name}: {n}").format(name=text, n=count)
	return ngettext(
		# Translators: a block of an action in the tree, such as Then. {n} is its number of actions.
		"{name}, {n} action",
		"{name}, {n} actions",
		count,
	).format(name=text, n=count)


def name(node: Node, store: Store, workflow: Optional[Workflow] = None) -> str:
	"""The plain name of an item, without counts or state. ``workflow`` is the one it is in, if known."""
	if node.kind == INPUT:
		return label(node, store)
	if node.kind == ACTION:
		return action_label(node.obj, store, workflow)
	if node.kind == SLOT:
		return _slot_name(node)
	return display_name(node.obj.name)


def place_name(container: Node, store: Store) -> str:
	"""How the title of the editor names the place of a new action: "" directly in a workflow. An action
	that is named after its type goes by the type alone, because a title should be short."""
	if container.kind not in (ACTION, SLOT):
		return ""
	text = name(container, store)
	action_type = get_action(container.obj.type) if container.kind == ACTION else None
	return action_type.displayName if action_type and text.startswith(action_type.displayName) else text


# ---------------------------------------------------------------------------
# Move to another container
# ---------------------------------------------------------------------------
def _places_for(store: Store, node: Node) -> Iterator[list]:
	"""The containers that could hold a workflow or action, each with the items it is in, from the
	outside in. Also the one that holds it, but none inside of it: moving an action into itself would
	detach it from the tree."""
	if node.kind not in (WORKFLOW, ACTION):
		return
	wanted = (CATEGORY,) if node.kind == WORKFLOW else (WORKFLOW, ACTION, SLOT)

	def visit(candidate, path):
		if candidate.key == node.key:
			return
		path = [*path, candidate]
		if candidate.kind in wanted and holds_items(candidate) and _accepts(candidate, node):
			yield path
		for child in children(candidate):
			yield from visit(child, path)

	for root in roots(store):
		yield from visit(root, [])


def can_move(store: Store, node: Node) -> bool:
	"""Whether there is any place that ``node`` can move to. Much faster than ``destinations``."""
	current = parent_of(store, node)
	return any(path[-1].key != current.key for path in _places_for(store, node))


def destinations(store: Store, node: Node) -> list:
	"""Where a workflow or action can move, as ``(container node, path label)`` pairs, without the
	container it is already in. Places with the same path are numbered in the order of the tree."""

	def path_label(path):
		workflow = next((item.obj for item in path if item.kind == WORKFLOW), None)
		return " / ".join(name(item, store, workflow) for item in path)

	places = [(path[-1], path_label(path)) for path in _places_for(store, node)]
	total = Counter(label for _container, label in places)
	seen: Counter = Counter()
	current = parent_of(store, node)
	found = []
	for container, label in places:
		seen[label] += 1
		if container.key == current.key:
			continue
		if total[label] > 1:
			# Translators: a place in the list of "Move to" if several have the same name, such as two Repeat
			# actions with the same settings. {n} is the number of this one: 1 is the first in the tree.
			label = _("{place} ({n})").format(place=label, n=seen[label])
		found.append((container, label))
	return found


def move_to(store: Store, node: Node, destination: Node) -> None:
	"""Move a workflow or action to the end of ``destination``."""
	holder = siblings(store, node)
	del holder[index_of(holder, node.obj)]
	add_item(destination, node.obj)


# ---------------------------------------------------------------------------
# Which workflows run which
# ---------------------------------------------------------------------------
def references(workflow: Workflow) -> set:
	"""What ``workflow`` can run, as ``(WORKFLOW or CATEGORY, id)`` pairs."""
	found = {
		(kind, action.params[param])
		for action in walk_actions(workflow.actions)
		for param, kind in reference_params(action).items()
		if kind in (WORKFLOW, CATEGORY) and isinstance(action.params.get(param), str)
	}
	found.add((WORKFLOW, workflow.onFailure))
	return found - {(WORKFLOW, ""), (CATEGORY, "")}


def _callers(store: Store) -> dict:
	"""``{(WORKFLOW or CATEGORY, id): [the workflows that run it]}``"""
	callers: dict = {}
	for _category, workflow in store.iter_workflows():
		for target in references(workflow):
			callers.setdefault(target, []).append(workflow)
	return callers


def run_by(store: Store, workflows: Iterable, open_categories: Iterable = ()) -> list:
	"""The workflows of ``store`` that ``workflows`` run, directly or through others, as
	``(category, workflow)`` pairs in the order of the store. ``workflows`` themselves are
	left out; they need not be in the store.

	``open_categories`` are ids of categories whose other workflows do not count.
	"""
	workflows = list(workflows)
	members: dict = {}  # (kind, id) -> workflows
	for category, workflow in store.iter_workflows():
		members.setdefault((WORKFLOW, workflow.id), []).append(workflow)
		members.setdefault((CATEGORY, category.id), []).append(workflow)
	followed = {(CATEGORY, category_id) for category_id in open_categories}
	given = {id(workflow) for workflow in workflows}
	seen = set(given)
	queue = list(workflows)
	while queue:
		for target in references(queue.pop()) - followed:
			followed.add(target)
			for workflow in members.get(target, []):
				if id(workflow) not in seen:
					seen.add(id(workflow))
					queue.append(workflow)
	return [(cat, wf) for cat, wf in store.iter_workflows() if id(wf) in seen and id(wf) not in given]


def _is_powerful(action: Action, has_slashes: bool) -> bool:
	"""Whether ``action`` can run code or a program, control programs, change files, contact a computer in a way that
	nobody would expect of it, or record. What comes of that cannot be told from the workflow. The same is true for an
	action of another add-on, also if it is not installed yet. ``has_slashes`` tells whether an action beside it
	_gives_slashes()."""
	action_type = get_action(action.type)
	if action_type is None or not is_built_in(action_type):
		return True
	if action.type in _POWERFUL_TYPES or _asks_a_computer(action):
		return True
	texts = list(texts_in(action.params))
	if any(map(_has_network_path, texts)) or (has_slashes and any(map(_could_become_network_path, texts))):
		return True
	if action.type == _FILE_ACTION:
		return all_params(action_type, action.params)["operation"] not in _READING_OPERATIONS
	target = action.params.get("target") if action.type == _LAUNCH_ACTION else None
	return bool(target) and not _WEB_ADDRESS_RE.match(str(target))


def powerful_workflows(store: Store) -> list:
	"""The workflows of ``store`` that run or control programs, change files, contact other computers, or record,
	themselves or through the workflows they run, as ``(category, workflow)`` pairs."""
	callers = _callers(store)
	homes: dict = {}  # id(workflow) -> its category
	queue = []
	# In any workflow: a variable can go from one to the other.
	has_slashes = any(_gives_slashes(action) for _cat, wf in store.iter_workflows() for action in walk_actions(wf.actions))
	for category, workflow in store.iter_workflows():
		homes[id(workflow)] = category
		if any(_is_powerful(action, has_slashes) for action in walk_actions(workflow.actions)):
			queue.append(workflow)
	found = {id(workflow) for workflow in queue}
	while queue:
		workflow = queue.pop()
		for target in ((WORKFLOW, workflow.id), (CATEGORY, homes[id(workflow)].id)):
			for caller in callers.pop(target, []):
				if id(caller) not in found:
					found.add(id(caller))
					queue.append(caller)
	return [(cat, wf) for cat, wf in store.iter_workflows() if id(wf) in found]


def users_of(store: Store, node: Node) -> list:
	"""The workflows that run ``node``, a workflow or category, or something in it, and
	would stay behind without it, as ``(category, workflow)`` pairs."""
	inside = node.obj.workflows if node.kind == CATEGORY else [node.obj]
	targets = {(node.kind, node.obj.id)} | {(WORKFLOW, workflow.id) for workflow in inside}
	return [
		(category, workflow)
		for category, workflow in store.iter_workflows()
		if index_of(inside, workflow) < 0 and targets & references(workflow)
	]


def services_used(workflows: Iterable) -> set:
	"""The services that ``workflows`` use, as ``(capability, id)`` pairs. The id is "" for the
	default service."""
	return {
		(capability_of(kind), action.params.get(param) or "")
		for workflow in workflows
		for action in walk_actions(workflow.actions)
		for param, kind in reference_params(action).items()
		if capability_of(kind) and isinstance(action.params.get(param) or "", str)
	}


def service_users(store: Store, service: Service) -> list:
	"""The workflows that use ``service``, also as the default service, as ``(category,
	workflow)`` pairs."""

	def uses(workflow: Workflow) -> bool:
		return any(
			(default_service(store, capability) is service) if not service_id else service_id == service.id
			for capability, service_id in services_used([workflow])
		)

	return [(category, workflow) for category, workflow in store.iter_workflows() if uses(workflow)]


def handles_failures(store: Store, workflow: Workflow) -> bool:
	"""Whether another workflow runs ``workflow`` when it fails."""
	return any(wf.onFailure == workflow.id for _cat, wf in store.iter_workflows() if wf is not workflow)


# ---------------------------------------------------------------------------
# Shortcut clashes after a workflow or an app filter has moved
# ---------------------------------------------------------------------------
def shortcut_clashes(store: Store, workflows: list) -> list:
	"""The ``workflows`` whose shortcut also belongs to workflows outside the list, as
	``(workflow, [(category, other workflow), ...])`` pairs."""
	clashes = []
	for workflow in workflows:
		if workflow.enabled and workflow.shortcut:
			owners = store.shortcut_owners(workflow, workflow.shortcut)
			others = [(cat, wf) for cat, wf in owners if index_of(workflows, wf) < 0]
			if others:
				clashes.append((workflow, others))
	return clashes


def settle_shortcuts(clashes: list, keep: bool) -> None:
	"""End ``clashes``: the workflows checked ``keep`` their shortcuts and the others lose
	them, or the other way round."""
	for workflow, others in clashes:
		for loser in [other for _category, other in others] if keep else [workflow]:
			loser.shortcut = None


# ---------------------------------------------------------------------------
# Filter
# ---------------------------------------------------------------------------
# Letters that Arabic writers use for each other, and the elongation mark.
_LOOSE_LETTERS = str.maketrans({"ى": "ي", "ة": "ه", "ـ": None})


def search_key(text: str) -> str:
	"""``text`` as searches compare it: without case, accents or vowel marks, and with one form
	of the letters that are often typed loosely, so that "اظهار" finds "إظهار"."""
	decomposed = normalized("NFKD", text.casefold())
	return "".join(ch for ch in decomposed if not unicodedata.combining(ch)).translate(_LOOSE_LETTERS)


def search_words(action_type) -> str:
	"""What the search in the picker finds an action by, besides its name and group: its own words for it, and
	the choices in its fields, such as the operations of Transform text."""
	choices = [label for field in action_type.fields for _value, label in field.choices or []]
	return "\n".join([getattr(action_type, "searchWords", ""), *choices])


def search_groups(groups: dict, words: list, more_words: Callable = lambda item: "") -> tuple[list, object]:
	"""Which of ``groups``, ``{group label: [(item label, item), ...]}``, have every word in the label of the
	item, in that of its group, or in ``more_words(item)``. ``words`` come from search_key().

	Returns what is left, as ``(group label, [(item label, item), ...])`` pairs, and the item that fits best:
	one with the words in its own label, or else in that of its group, and rather at the start of a word, so
	that "move" is not "Remove". An item in several groups is found once, in the last of them.
	"""
	found: list = []
	seen: set = set()  # ids of the items in later groups
	ranked: list = []
	starts = [re.compile(r"\b" + re.escape(word)) for word in words]
	for number, (group, items) in reversed(list(enumerate(groups.items()))):
		in_group = search_key(group)
		shown = []
		for index, (label, item) in enumerate(items):
			if words and id(item) in seen:
				continue
			places = [search_key(label), in_group, search_key(more_words(item)) if words else ""]
			rank = next((n for n in range(3) if all(any(w in p for p in places[: n + 1]) for w in words)), None)
			if rank is not None:
				shown.append((label, item))
				inside = not all(any(map(start.search, places[: rank + 1])) for start in starts)
				ranked.append(((rank, inside, number, index), item))
		seen.update(id(item) for _label, item in shown)
		if shown:
			found.insert(0, (group, shown))
	return found, min(ranked, key=lambda entry: entry[0])[1] if ranked else None


def search_texts(store: Store, labels: dict) -> dict:
	"""What ``matches`` compares with, by the keys of the items: the plain names of categories and
	workflows, and the ``labels`` of actions, with all details. Leaves out the inputs and blocks:
	every workflow has an input, and most of them say the same."""
	return {
		node.key: search_key(labels[node.key] if node.kind == ACTION else name(node, store))
		for node, _parent in walk(store)
		if node.kind not in FIXED
	}


@dataclass(frozen=True)
class Matches:
	"""What a filter leaves of the tree."""

	#: The items to leave out, as ``{key: node}``. The nodes keep the objects alive, so that no new
	#: object gets the id, and with it the key, of an old one.
	hidden: dict
	#: The keys of the items to open, because a match is further inside.
	opened: set
	#: The items that match, in the order of the tree, without what is in them.
	found: list
	#: How many workflows are shown.
	workflows: int


def matches(store: Store, words: list, texts: dict) -> Matches:
	"""The items that have all ``words``, themselves or together with the items they are in. A match
	is shown with everything in it, and without ``words`` that is the whole tree. ``texts`` is what
	``search_texts`` returns."""
	hidden: dict = {}
	opened: set = set()
	found: list = []
	count = 0

	def visit(node, words) -> bool:
		nonlocal count
		if node.kind not in FIXED:
			words = [word for word in words if word not in texts[node.key]]
			if not words:
				found.append(node)
				count += len(items(node)) if node.kind == CATEGORY else node.kind == WORKFLOW
				return True
		if not any([visit(child, words) for child in children(node)]):  # a list, to visit all of them
			hidden[node.key] = node
			return False
		opened.add(node.key)
		count += node.kind == WORKFLOW
		return True

	for root in roots(store):
		visit(root, words)
	return Matches(hidden, opened, found, count)


# ---------------------------------------------------------------------------
# Secrets: which workflows use which
# ---------------------------------------------------------------------------
def texts_in(value) -> Iterator[str]:
	"""Every text in decoded JSON, including the keys. An action of another add-on may store
	lists or dicts."""
	if isinstance(value, str):
		yield value
	elif isinstance(value, list):
		for item in value:
			yield from texts_in(item)
	elif isinstance(value, dict):
		for key, item in value.items():
			yield from texts_in(key)
			yield from texts_in(item)


def placeholder_texts(action: Action) -> Iterator[str]:
	"""The texts in the params of ``action`` as they are when the engine looks for
	placeholders in them."""
	for param, value in action.params.items():
		yield param
		if action.type == _CURL_ACTION and param == "command" and isinstance(value, str):
			# Its quotes and escapes can hide a {secret:name}.
			from .actions.builtins._curl import placeholder_texts as curl_texts

			yield from curl_texts(value)
		else:
			yield from texts_in(value)


def names_secret(action: Action) -> bool:
	"""Whether the "name" param of ``action`` is the name of a secret."""
	return action.type == _SECRET_ACTION


def secret_names(workflows: Iterable, reads_only: bool = False) -> list:
	"""The names of the secrets that ``workflows`` read, set or delete, or with
	``reads_only`` just those they read. Each is listed once, in its first spelling."""
	found: dict = {}
	for action in (action for workflow in workflows for action in walk_actions(workflow.actions)):
		for name in filter(None, map(str.strip, secrets_of(action, reads_only))):
			found.setdefault(name_key(name), name)
	return list(found.values())


def secrets_of(action: Action, reads_only: bool = False) -> list:
	"""The names of secrets in ``action`` itself, exactly as written there."""
	names = [
		match["secret"]
		for text in placeholder_texts(action)
		for match in SECRET_RE.finditer(text)
		if match["secret"]
	]
	if names_secret(action) and (action.params.get("mode") == "get" or not reads_only):
		names += texts_in(action.params.get("name"))
	return names


def secret_users(store: Store, name: str) -> list:
	"""The workflows that use the secret ``name``, as ``(category, workflow)`` pairs."""
	return [
		(category, workflow)
		for category, workflow in store.iter_workflows()
		if name_key(name) in map(name_key, secret_names([workflow]))
	]


# ---------------------------------------------------------------------------
# Variables: which actions produce and read which names
# ---------------------------------------------------------------------------
def produced_names(action: Action) -> list:
	"""The variable names an action defines for later actions, without duplicates."""
	names = [action.outputName or ""]
	if (action.outputTo or "").startswith("var:"):
		names.append(action.outputTo[len("var:") :])
	action_type = get_action(action.type)
	if action_type is not None:
		try:
			names.extend(action_type.produced_vars(all_params(action_type, action.params)) or [])
		except Exception:
			pass  # another add-on's code; the names above are still right
	return list(dict.fromkeys(n.strip() for n in names if n and n.strip()))


def remembered_names(actions: Iterable) -> list:
	"""The variables that ``actions`` remember when their workflow ends, without duplicates. A workflow with
	one of these actions starts with the values from before."""
	names = []
	for action in actions:
		action_type = get_action(action.type)
		if action_type is not None:
			names += action_type._remembered_vars(all_params(action_type, action.params))
	return list(dict.fromkeys(names))


def changed_saved_names(actions: Iterable) -> list:
	"""The remembered variables that ``actions`` set or delete, also with a placeholder in the name."""
	names = [
		str(action.params.get("name") or "").strip()
		for action in actions
		if action.type == _VARIABLE_ACTION
		and (action.params.get("remember") or action.params.get("operation") == _DELETE_OPERATION)
	]
	return list(dict.fromkeys(filter(None, names)))


def saved_names(actions: Iterable) -> list:
	"""The remembered variables that ``actions`` use: they read them with {global:name}, or change them."""
	actions = list(actions)
	names = [
		match["stored"].strip()
		for action in actions
		for text in placeholder_texts(action)
		for match in _ANY_PLACEHOLDER_RE.finditer(text)
		if match["kind"] == "global"
	]
	return list(dict.fromkeys(names + changed_saved_names(actions)))


def remembered_placeholders(store: Store, workflow: Workflow) -> list:
	"""The placeholders for all remembered variables, as ``(name, placeholder without braces)``. Those of
	``workflow`` itself come first. It uses them like any other variable."""
	own = remembered_names(walk_actions(workflow.actions))
	everywhere = remembered_names(a for _cat, other in store.iter_workflows() for a in walk_actions(other.actions))
	return [(name, name) for name in own] + [(name, "global:" + name) for name in everywhere if name not in own]


def _variable_in(placeholder: str, names: Container) -> str:
	"""Which of ``names`` a placeholder such as "forecast.current.time" reads, in the same way as the
	engine; "" if none."""
	if placeholder in names:
		return placeholder
	return next((variable for variable, _path in splits(placeholder) if variable in names), "")


def _read_names(action: Action, names: Container) -> set:
	"""Those of ``names`` that ``action`` reads."""
	found = {
		_variable_in(placeholder, names)
		for value in action.params.values()
		if isinstance(value, str)
		for placeholder in _PLACEHOLDER_RE.findall(value)
	}
	if (action.inputFrom or "").startswith("var:"):
		found.add(action.inputFrom[len("var:") :].strip())
	return found


def rename_variables(action: Action, names: dict, others: Iterable = ()) -> None:
	"""Make ``action`` read the variables in ``names`` (old name: new name) under their new names, also
	in {name.path}. Its nested actions are not changed. ``others`` are variables that keep their names."""

	known = {*names, *others}

	def rename(match):
		name = match.group(1)
		old = _variable_in(name, known)
		return "{%s%s}" % (names[old], name[len(old) :]) if old in names else match.group()

	for param, value in action.params.items():
		if isinstance(value, str):
			action.params[param] = _PLACEHOLDER_RE.sub(rename, value)
	prefix, colon, name = action.inputFrom.partition(":")
	if colon:
		action.inputFrom = prefix + colon + names.get(name, name)


def dependents(workflow: Workflow, action: Action) -> list:
	"""The other actions of ``workflow`` that read a variable ``action`` (or an action
	nested in it) defines, and so would get nothing without it."""
	own = list(walk_actions([action]))
	produced = {n for a in own for n in produced_names(a)}
	outside = [a for a in walk_actions(workflow.actions) if index_of(own, a) < 0]
	names = produced.union(*map(produced_names, outside))
	return [a for a in outside if produced & _read_names(a, names)]


def jumps_at(workflow: Optional[Workflow], target: Action) -> list[str]:
	"""Which ``ctx.jump`` is possible for ``target`` where it is in ``workflow``."""

	def look(actions: list, around: list) -> Optional[list]:
		for action in actions:
			if action is target:
				return around
			action_type = get_action(action.type)
			inside = around if action_type is None else [*around, action_type]
			for slot, nested in (action.children or {}).items():
				# Nothing leads out of a block that runs meanwhile.
				if (found := look(nested, [] if slot == _meanwhile_block(action) else inside)) is not None:
					return found
		return None

	return possible_jumps((look(workflow.actions, []) if workflow is not None else None) or [])


def actions_before(workflow: Optional[Workflow], target: Action) -> list:
	"""The actions that may have run when ``target`` runs, but not all that come after it in a loop.

	Inside a block these are the actions before the block's owner, the owner, and the
	earlier actions of the same block. A sibling block ("Then" for an action in "Else")
	is left out, because only one of the two runs. So are the other choices of a menu, unless it can be
	shown again.
	"""

	def path_to_end(actions):
		for action in actions:
			yield action
			for nested in _lasting_blocks(action):
				yield from path_to_end(nested)

	def path_to(actions, only_one_runs=False):
		before: list = []
		for action in actions:
			if action is target:
				return before
			for slot, nested in (action.children or {}).items():
				once = _runs_one_block(action) and not _is_shown_again(action)
				inner = path_to(nested, once and _holds_data(action, slot))
				if inner is not None:
					return before + [action] + inner
			if not only_one_runs:
				before.append(action)
				for nested in _lasting_blocks(action):
					before.extend(path_to_end(nested))
		return None

	return (path_to(workflow.actions) if workflow is not None else None) or []
