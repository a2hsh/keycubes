# -*- coding: UTF-8 -*-
# Keycubes - copying workflows: duplicate, export to a file, import from a file.
#
# No wx here: the dialogs are passed in as callables, so the rules that protect the user
# (a cancelled question never exports the raw value, a pack never starts running by
# itself) can be tested outside NVDA.
#
# A pack is a normal store file plus "importQuestions". On export the user picks values,
# such as an API key; each is replaced by a %%token%%, and whoever imports the pack is
# asked for their own value.

from __future__ import annotations

import copy
import json
import os
import re
import uuid
from dataclasses import asdict, dataclass, field, fields
from typing import Callable, Iterable, Optional

from . import migration, storage
from .action_draft import next_free_name
from .actions.base import NVDA_COMMAND, Field
from .actions.registry import get as get_action
from .model import SCHEMA_VERSION, TRIGGER_MANUAL, Action, Category, Service, Store, Workflow, limited_description
from .outline import (
	CATEGORY,
	SECRET_RE,
	WORKFLOW,
	Node,
	changed_saved_names,
	display_name,
	field_name,
	first_names,
	is_alternative,
	names_secret,
	placeholder_texts,
	powerful_workflows,
	produced_names,
	reference_params,
	rename_variables,
	run_by,
	saved_names,
	search_key,
	secret_names,
	secrets_of,
	services_used,
	shorten,
	texts_in,
	walk_actions,
	workflow_path,
)
from .private_values import PrivateValues
from .secret_store import has_control_characters, name_key
from .services import (
	capability_of,
	default_service,
	display_name as service_name,
	from_file,
	matching,
	usual_texts,
)
from .translation import _, ngettext

_TOKEN_RE = re.compile(r"%%(\w+)%%")

# The warning before an import shows the descriptions of so many workflows. The list before it has them all.
_MAX_DESCRIPTIONS = 50


class PackError(Exception):
	"""A file that cannot be imported. The message is translated and meant for the user."""


class ExportRefused(ValueError):
	"""Workflows that must not be written to a file. The message is for the user."""


@dataclass
class Question:
	"""Something to ask the person who imports a pack."""

	token: str
	prompt: str
	default: str = ""


@dataclass
class Pack:
	store: Store
	questions: list = field(default_factory=list)
	# The values the user chose to leave out of an export. Never written to the file.
	private: Optional[PrivateValues] = None


def _all_actions(store: Store) -> Iterable[Action]:
	for _category, workflow in store.iter_workflows():
		yield from walk_actions(workflow.actions)


# ---------------------------------------------------------------------------
# Fresh copies
# ---------------------------------------------------------------------------
def _new_id() -> str:
	return uuid.uuid4().hex


def _renew_ids(categories: Iterable = (), workflows: Iterable = (), actions: Iterable = ()) -> None:
	"""Give copied items new ids, and point references between them at the copies.

	A reference to something that is not part of the copy keeps its id: the target may
	exist in the user's store.
	"""
	categories = list(categories)
	workflows = list(workflows) + [wf for category in categories for wf in category.workflows]
	actions = list(walk_actions(list(actions) + [a for wf in workflows for a in wf.actions]))
	new_ids: dict = {CATEGORY: {}, WORKFLOW: {}}
	for kind, copies in ((CATEGORY, categories), (WORKFLOW, workflows)):
		for item in copies:
			old, item.id = item.id, _new_id()
			new_ids[kind].setdefault(old, item.id)
	for workflow in workflows:
		workflow.onFailure = new_ids[WORKFLOW].get(workflow.onFailure, workflow.onFailure)
	for action in actions:
		action.id = _new_id()
		for name, kind in reference_params(action).items():
			target = action.params.get(name)
			if isinstance(target, str) and target in new_ids.get(kind, {}):
				action.params[name] = new_ids[kind][target]


def runs_automatically(workflow: Workflow) -> bool:
	return workflow.triggerType != TRIGGER_MANUAL


def _clear_bindings(workflow: Workflow) -> None:
	workflow.shortcut = None
	workflow.gesture = None


def _rename_outputs(action: Action, store: Store) -> None:
	"""Give the outputs of a copied action, and of those nested in it, names that ``store``
	does not use yet. With the old names, later actions would silently read the copy.

	Actions inside the copy that read a renamed output follow it to the new name.
	"""
	taken = {name for existing in _all_actions(store) for name in produced_names(existing)}
	own = {name for copied in walk_actions([action]) for name in produced_names(copied)}
	renamed: dict = {}
	for copied in walk_actions([action]):
		rename_variables(copied, renamed, own)
		if copied.outputName:
			# "result2" becomes "result3", not "result22".
			base = re.sub(r"(?<!\d)\d+$", "", copied.outputName) or copied.outputName
			name = next_free_name(base, taken)
			taken.add(name)
			renamed[copied.outputName] = name
			copied.outputName = name


def duplicate(node: Node, store: Store) -> tuple:
	"""Copy a category, workflow or action of ``store``. Returns ``(copy, cleared)``.

	A copied workflow has no shortcut, gesture or automatic trigger: it must not take a
	key from the original, nor run alongside it. ``cleared`` says whether there was
	anything to clear, so the user can be told. A copied action gets a new output name, but not the
	copy of a choice in a menu: only one of the two runs, and what follows reads the same names.
	"""
	dup = copy.deepcopy(node.obj)
	if node.kind == CATEGORY:
		workflows = dup.workflows
		_renew_ids(categories=[dup])
	elif node.kind == WORKFLOW:
		workflows = [dup]
		_renew_ids(workflows=[dup])
	else:
		workflows = []
		_renew_ids(actions=[dup])
		if not is_alternative(store, node):
			_rename_outputs(dup, store)
	cleared = False
	for workflow in workflows:
		cleared = cleared or bool(workflow.shortcut or workflow.gesture or runs_automatically(workflow))
		_clear_bindings(workflow)
		workflow.triggerType = TRIGGER_MANUAL
		workflow.triggerParams = {}
	if node.kind in (CATEGORY, WORKFLOW):
		# Translators: the name given to a copy of a category or workflow.
		dup.name = _("{name} (copy)").format(name=display_name(dup.name))
	return dup, cleared


def subset(store: Store, workflows: Iterable) -> Store:
	"""A deep copy of ``store`` with only ``workflows``, in their original categories, and the
	services they name. Categories left empty are dropped."""
	workflows = list(workflows)
	used = {service_id for _capability, service_id in services_used(workflows)}
	keep = {id(workflow) for workflow in workflows}
	categories = []
	for category in store.categories:
		kept = [workflow for workflow in category.workflows if id(workflow) in keep]
		if kept:
			categories.append(
				Category(name=category.name, apps=list(category.apps), workflows=kept, id=category.id),
			)
	services = [service for service in store.services if service.id in used]
	return copy.deepcopy(Store(categories=categories, services=services))


# ---------------------------------------------------------------------------
# Export
# ---------------------------------------------------------------------------
@dataclass
class Candidate:
	"""A stored value the user may replace with an import question."""

	value: str
	field_label: str
	workflow: str


def _command_params(action: Action) -> set:
	"""The names of the params of ``action`` that hold a command of NVDA."""
	action_type = get_action(action.type)
	return {f.name for f in action_type.fields if f.kind == NVDA_COMMAND} if action_type is not None else set()


def _text_params(action: Action) -> dict:
	"""The params of ``action`` that hold text the user typed: ``{name: field label}``.

	Everything else is an id, a command of NVDA or a fixed option, which must reach the file
	unchanged.
	"""
	action_type = get_action(action.type)
	fields = {f.name: f for f in action_type.fields} if action_type is not None else {}
	targets = reference_params(action)
	commands = _command_params(action)
	found = {}
	for name, value in action.params.items():
		known = fields.get(name)
		options = [option for option, _label in known.choices or []] if known is not None else []
		if name in targets or value in options or name in commands:
			continue
		found[name] = field_name(known.label) if known is not None else name
	return found


# Credentials inside a longer text. Each pattern stops where the value ends, so that the
# value can also be found where it stands alone. The length of a name is limited, because the
# search in "tokentokentoken..." would otherwise take minutes.
_CREDENTIAL_RES = (
	# "Authorization: Bearer abc", "X-API-Key: abc", "Cookie: a=b; c=d", {"token": "abc"}
	re.compile(
		r"""(?<![\w.-])(?P<name>[\w.-]{0,60}(?:authorization|cookie|api[-_]?key|access[-_]?key|token|secret|password)[\w-]{0,60})
		\\?["']?[^\S\r\n]*:[^\S\r\n]*\\?["']?(?:(?:bearer|basic|token|apikey)[^\S\r\n]+)?(?P<value>[^\r\n"']+)""",
		re.IGNORECASE | re.VERBOSE,
	),
	# "?api_key=abc&page=2", token = "abc"
	re.compile(
		r"""(?<![\w.-])(?P<name>[\w.-]{0,60}(?:api[-_]?key|access[-_]?key|token|secret|password)[\w-]{0,60})
		[^\S\r\n]*=[^\S\r\n]*\\?["']?(?P<value>[^\s"'&;]+)""",
		re.IGNORECASE | re.VERBOSE,
	),
	re.compile(r"\bBearer[^\S\r\n]+(?P<value>[\w.~+/=-]+)", re.IGNORECASE),
	# curl -u name:password
	re.compile(r"""(?:^|\s)(?:-u|--user)[\s=]*["']?(?P<value>[^\s"':]+:[^\s"']+)"""),
	# https://name:password@example.com
	re.compile(r"://[^/\s:@]+:(?P<value>[^/\s@]+)@"),
)
# Not a pair of braces in JSON, which would hide what is inside them.
_PLACEHOLDER_RE = re.compile(r"""\{[^{}\r\n"']*\}|%%\w+%%""")

# What is left of "Authorization: Bearer {secret:key}" once the placeholder is gone.
_SCHEMES = ("bearer", "basic", "token", "apikey")

#: Shorter finds are words such as "Token: no", not credentials.
_MIN_CREDENTIAL = 4


def _credentials(text: str) -> Iterable[tuple]:
	"""``(name or "", value)`` of everything in ``text`` that looks like a credential."""
	# A {secret:name} is not private. The line break ends any value next to it.
	text = _PLACEHOLDER_RE.sub("\n", SECRET_RE.sub("\n", text))
	for pattern in _CREDENTIAL_RES:
		for match in pattern.finditer(text):
			value = match.group("value").strip().rstrip("\\")
			if len(value) >= _MIN_CREDENTIAL and value.casefold() not in _SCHEMES:
				yield match.groupdict().get("name") or "", value


def _only_names_secrets(text: str) -> bool:
	"""Whether ``text`` is a {secret:name}, such as "Bearer {secret:key}", and nothing more
	that could be private."""
	rest = SECRET_RE.sub(lambda m: "" if m["secret"] else m.group(), text)
	return rest != text and rest.strip().casefold() in ("", *_SCHEMES)


def _credential_candidates(text: str, label: str, place: str) -> Iterable[Candidate]:
	"""What looks like a credential inside the field ``label`` of the workflow ``place``."""
	for name, value in _credentials(text):
		if name:
			# Translators: names a part of a field. {name} is for example "Authorization" and
			# {field} "Headers".
			part = _("{name} in {field}").format(name=name, field=label)
		else:
			# Translators: names a part of a field that looks like a password or key.
			part = _("password or key in {field}").format(field=label)
		yield Candidate(value, part, place)


def export_candidates(store: Store) -> list:
	"""Every distinct text value in the store, including inside nested blocks, and the
	credentials inside longer values. The names of secrets are left out."""
	found: dict = {}
	for _category, workflow in store.iter_workflows():
		place = display_name(workflow.name)
		for action in walk_actions(workflow.actions):
			for name, label in _text_params(action).items():
				value = action.params[name]
				if not isinstance(value, str) or not value.strip():
					continue
				if _only_names_secrets(value) or (name == "name" and names_secret(action)):
					continue
				# Without outer spaces, so that "key " and "key" are one private value.
				value = value.strip()
				found.setdefault(value, Candidate(value, label, place))
				for candidate in _credential_candidates(value, label, place):
					found.setdefault(candidate.value, candidate)
		# Translators: the label of the field for what a workflow does and needs, which its author can fill in.
		label = field_name(_("Descr&iption"))
		# Its author wrote the description for others to read, so only what looks like a credential is offered.
		for candidate in _credential_candidates(workflow.description, label, place):
			found.setdefault(candidate.value, candidate)
	usual = usual_texts()
	for service in store.services:
		# Translators: names a value in a list of private values: the name of a service.
		values = [(_("Name"), service.name)]
		# Translators: names a value in a list of private values: the web address of a service.
		values.append((_("Address"), service.address))
		# Translators: names a value in a list of private values: the model that a service uses.
		values += [(_("Model"), model) for model in service.models.values()]
		for label, value in values:
			if value.strip() and value not in usual:
				found.setdefault(value.strip(), Candidate(value.strip(), label, service_name(service)))
	return list(found.values())


def candidate_label(candidate: Candidate) -> str:
	"""How a value is listed when choosing what to leave out of an export."""
	first, *others = candidate.value.splitlines()
	texts = {
		"value": shorten(first, 50),
		"field": candidate.field_label,
		"workflow": candidate.workflow,
	}
	lines = 1 + len(others)
	if others:
		return ngettext(
			# Translators: a value in a workflow that has several lines. {value} is the first of its {n} lines,
			# and {field} is the label of the field that holds it.
			"{value} (first of {n} line, {field}, {workflow})",
			"{value} (first of {n} lines, {field}, {workflow})",
			lines,
		).format(n=lines, **texts)
	# Translators: a value in a workflow. {field} is the label of the field that holds it.
	return _("{value} ({field}, {workflow})").format(**texts)


def _map_value(value, fn: Callable[[str], str]):
	"""Apply ``fn`` to a param. An action of another add-on may store lists or dicts."""
	if isinstance(value, str):
		return fn(value)
	if isinstance(value, list):
		return [_map_value(item, fn) for item in value]
	if isinstance(value, dict):
		return {fn(key): _map_value(item, fn) for key, item in value.items()}
	return value


def _map_variable(target: str, fn: Callable[[str], str]) -> str:
	"""Apply ``fn`` to the name in an inputFrom or outputTo value such as "var:name"."""
	prefix, colon, name = target.partition(":")
	return prefix + colon + fn(name) if colon else target


def _map_strings(store: Store, fn: Callable[[str], str]) -> None:
	"""Apply ``fn`` to every text in the store that the user wrote."""
	for category in store.categories:
		category.name = fn(category.name)
		category.apps = [fn(app) for app in category.apps]
		for workflow in category.workflows:
			workflow.name = fn(workflow.name)
			workflow.description = fn(workflow.description)
			workflow.triggerParams = _map_value(workflow.triggerParams, fn)
	for action in _all_actions(store):
		for name in _text_params(action):
			action.params[name] = _map_value(action.params[name], fn)
		action.outputName = fn(action.outputName)
		action.inputFrom = _map_variable(action.inputFrom, fn)
		action.outputTo = _map_variable(action.outputTo, fn)
	for service in store.services:
		service.name, service.address = fn(service.name), fn(service.address)
		service.models = {capability: fn(model) for capability, model in service.models.items()}


def _tokens_in(store: Store) -> set:
	found: set = set()

	def collect(text):
		found.update(_TOKEN_RE.findall(text))
		return text

	_map_strings(store, collect)
	return found


def _check_secret_names(store: Store, private: PrivateValues) -> None:
	"""Raise ExportRefused if a secret's name contains a private value. Replacing it there would
	make the workflow ask for another secret, and leaving it would publish the value."""
	workflows = [workflow for _category, workflow in store.iter_workflows()]
	for name in secret_names(workflows):
		if private.occur_in([name]):
			raise ExportRefused(
				_(
					# Translators: the reason why workflows could not be exported. {name} is the name of a secret.
					"the name of the secret {name} contains a value that you chose to leave out. "
					"Use a secret with another name, or keep the value in the file."
				).format(name=name),
			)


def add_questions(store: Store, choose: Callable, ask: Callable) -> Optional[Pack]:
	"""Let the user turn values in ``store`` into import questions, in place.

	``choose(candidates)`` returns the picked Candidates and ``ask(candidates)`` the
	question text for each; either returns None when the user cancels. Returns the Pack to
	write, or None if the export must be abandoned: the user has just said that a value is
	private, so carrying on without the questions would publish it.
	"""
	candidates = export_candidates(store)
	if not candidates:
		return Pack(store)
	chosen = choose(candidates)
	if chosen is None:
		return None
	if not chosen:
		return Pack(store)
	prompts = ask(chosen)
	if prompts is None:
		return None
	taken = _tokens_in(store)
	questions = []
	replacements: dict = {}
	number = 0
	for candidate, prompt in zip(chosen, prompts, strict=True):
		number += 1
		while "q%d" % number in taken:
			number += 1
		token = "q%d" % number
		questions.append(Question(token, prompt.strip() or candidate.field_label))
		replacements[candidate.value] = "%%" + token + "%%"
	private = PrivateValues(replacements)
	_check_secret_names(store, private)
	_map_strings(store, private.replace)
	# A value that only occurred inside a longer one is gone, and so is its question.
	present = _tokens_in(store)
	return Pack(store, [q for q in questions if q.token in present], private)


def _own_strings(store: Store) -> set:
	"""Every string in a pack that comes from the add-on and not from the user."""
	found = {f.name for cls in (Store, Category, Workflow, Action, Service, Question) for f in fields(cls)}
	found.add("importQuestions")
	found.update(text for service in store.services for text in (service.id, service.kind, *service.models))
	for category, workflow in store.iter_workflows():
		found.update((category.id, workflow.id, workflow.onFailure, workflow.triggerType))
		found.update((*workflow.onStart, *workflow.onFinish, *workflow.triggerParams))
		found.update((*workflow.inputChain, *workflow.inputAccepts, *workflow.inputExtensions))
	for action in _all_actions(store):
		found.update((action.id, action.type, action.onError, *action.params, *action.children))
		found.update(end for end in (action.inputFrom, action.outputTo) if ":" not in end)
		# The name of a command can contain the user's own words: those for a configuration profile
		# have its name. So it counts as text here, although it is never replaced.
		texts = _text_params(action).keys() | _command_params(action)
		found.update(v for k, v in action.params.items() if k not in texts and isinstance(v, str))
	return found


def _checked(text: str) -> str:
	"""``text`` without what the format adds: the question tokens and the word "secret"."""
	return SECRET_RE.sub(lambda m: "\n%s\n" % (m["secret"] or m.group()), _TOKEN_RE.sub("\n", text))


def _check_private(pack: Pack) -> None:
	"""Raise ExportRefused if a value the user chose to leave out is still in ``pack``. This
	looks at all of its texts rather than trusting that every place was replaced."""
	own = _own_strings(pack.store)

	def _found(data) -> bool:
		return pack.private.occur_in(_checked(text) for text in texts_in(data) if text not in own)

	if not _found(_pack_data(pack)):
		return
	if _found([vars(question) for question in pack.questions]):
		raise ExportRefused(
			# Translators: the reason why workflows could not be exported. The user chose values to leave out,
			# and typed the questions that replace them.
			_("a private value would still be in the file. Check the questions you typed for it."),
		)
	if _found(_shared_services(pack.store)):
		raise ExportRefused(
			# Translators: the reason why workflows could not be exported.
			_("a value that you chose to leave out would still be in the settings of a service."),
		)
	raise ExportRefused(
		_(
			# Translators: the reason why workflows could not be exported. {names} is a list of workflows. Base64
			# is the name of an encoding.
			"a value that you chose to leave out would still be in the file, possibly in an encoded form such "
			"as Base64. Take it out of these workflows, or keep it in the file: {names}"
		).format(names=", ".join(_places(pack, _found))),
	)


def _places(pack: Pack, found: Callable) -> Iterable[str]:
	"""Names the workflows that still hold a private value. A name that holds one itself is
	left out, because the message also goes to people who help with a problem."""
	for category, workflow in pack.store.iter_workflows():
		if found([category.name, category.apps, asdict(workflow)]):
			path = workflow_path(category, workflow)
			# Translators: stands for a workflow in a message when its name must not be shown.
			yield _("(name hidden)") if found(path) else path


def _shared_services(store: Store) -> list:
	"""What a file says about the services in it. Not the name of the secret with the key: on
	another computer, that could be the key for something else. Nor what this version does not
	understand, because nobody can say whether it is private."""
	return [
		{name: getattr(service, name) for name in ("id", "kind", "name", "address", "models")}
		for service in store.services
	]


def _pack_data(pack: Pack) -> dict:
	data = pack.store.to_dict()
	del data["defaultServices"]
	data["services"] = _shared_services(pack.store)
	if pack.questions:
		data["importQuestions"] = [vars(question) for question in pack.questions]
	return data


def write_pack(path: str, pack: Pack) -> None:
	"""Write a pack. Raises OSError or ExportRefused if it cannot be written, or if a value
	the user chose to leave out would still be in it. A file that is already there then
	stays as it was."""
	if pack.private:
		_check_private(pack)
	try:
		content = storage.encode_json(_pack_data(pack))
	except ValueError:
		raise ExportRefused(
			# Translators: the reason why workflows could not be exported.
			_("a text in the workflows contains a damaged character, such as half of an emoji."),
		) from None
	storage.replace_file(path, content)


# ---------------------------------------------------------------------------
# What a selection of workflows needs
# ---------------------------------------------------------------------------
def missing_targets(store: Store, picked: list) -> list:
	"""The workflows that the ``picked`` ones run, directly or through others, but that are
	not picked, as ``(category, workflow)`` pairs.

	A category that is referred to counts as present if any of its workflows is picked:
	the user has then chosen what it should hold.
	"""
	present = {id(workflow) for workflow in picked}
	chosen = {category.id for category, workflow in store.iter_workflows() if id(workflow) in present}
	return run_by(store, picked, open_categories=chosen)


# ---------------------------------------------------------------------------
# Import
# ---------------------------------------------------------------------------
def _damaged() -> PackError:
	return PackError(
		# Translators: error when a file chosen for import is not usable.
		_("This is not a Keycubes workflow file, or the file is damaged."),
	)


def _dict_list(owner: dict, key: str) -> list:
	"""``owner[key]`` checked to be a list of objects; missing counts as empty."""
	value = owner.get(key)
	if value is None:
		return []
	if not isinstance(value, list) or not all(isinstance(x, dict) for x in value):
		raise _damaged()
	return value


def _fits(known: Field, value) -> bool:
	"""Whether ``value`` has a type that the field can hold. Everything else would end up as
	text in some way nobody expects, and could hide in it what the workflow uses."""
	if value == known.default:
		return True
	if known.kind in (WORKFLOW, CATEGORY, NVDA_COMMAND) or capability_of(known.kind):
		return isinstance(value, str)
	if known.kind == "bool":
		return isinstance(value, bool)
	if known.kind == "choice":
		return isinstance(value, str) or value in [option for option, _label in known.choices or []]
	return isinstance(value, (str, int, float))  # a bool is an int


def _check_params(type_id: str, params: dict) -> None:
	action_type = get_action(type_id)
	for known in action_type.fields if action_type is not None else ():
		if known.name in params and not _fits(known, params[known.name]):
			raise PackError(
				# Translators: error when a file chosen for import has, for example, a list where a text belongs.
				# {field} is the label of a field and {action} the name of an action.
				_("The file is damaged: the content of {field} in the action {action} is not valid.").format(
					field=field_name(known.label), action=action_type.displayName
				),
			)


def _check_actions(actions: list) -> None:
	for action in actions:
		if not isinstance(action.get("type"), str) or not action["type"]:
			raise _damaged()
		params = action.get("params") or {}
		if not isinstance(params, dict) or isinstance(action.get("timeoutMs"), (dict, list)):
			raise _damaged()
		_check_params(action["type"], params)
		blocks = action.get("children") or {}
		if not isinstance(blocks, dict):
			raise _damaged()
		for slot in blocks:
			_check_actions(_dict_list(blocks, slot))


def _check_workflow(workflow: dict) -> None:
	settings = workflow.get("triggerParams") or {}
	if not isinstance(settings, dict):
		raise _damaged()
	for name, value in settings.items():
		# All of them are texts, but the minutes can be a number. Anything else would stop the timer that
		# looks after the triggers of all workflows.
		if not (value is None or isinstance(value, str) or name == "minutes" and type(value) is int):
			raise _damaged()
	_check_actions(_dict_list(workflow, "actions"))


def _check_names_of_secrets(store: Store) -> None:
	"""Refuse names that no secret can have. Shown to the user, "key" and "key" with an
	invisible character in it are the same."""
	if any(has_control_characters(name) for action in _all_actions(store) for name in secrets_of(action)):
		raise PackError(
			# Translators: error when a file chosen for import refers to a secret in an invalid way.
			_("The file is damaged: the name of a secret in it contains control characters."),
		)


def _parse_question(raw: dict) -> Question:
	token, prompt, default = raw.get("token"), raw.get("prompt"), raw.get("default")
	if not isinstance(token, str) or not re.fullmatch(r"\w+", token):
		raise _damaged()
	if not isinstance(prompt or "", str) or isinstance(default, (dict, list)):
		raise _damaged()
	return Question(token, shorten(prompt or "", 200) or token, "" if default is None else str(default))


def parse_pack(raw) -> Pack:
	"""Turn decoded JSON into a Pack, or raise PackError.

	Loading the user's own store skips bad entries to save the rest. A pack is stricter:
	importing half of someone's workflows without saying so is worse than refusing.
	"""
	if not isinstance(raw, dict) or not isinstance(raw.get("categories"), list):
		raise _damaged()
	if migration.version_of(raw) > SCHEMA_VERSION:
		raise PackError(
			# Translators: error when a file chosen for import needs a newer version of this add-on.
			_("This file was made by a newer version of Keycubes. Update the add-on, then import it."),
		)
	for category in _dict_list(raw, "categories"):
		for workflow in _dict_list(category, "workflows"):
			_check_workflow(workflow)
	_dict_list(raw, "services")  # a wrong type is refused, not skipped
	questions = [_parse_question(q) for q in _dict_list(raw, "importQuestions")]
	try:
		storage.encode_json(raw)
	except ValueError as e:
		# It could never be saved, and neither could any of the user's own workflows with it.
		raise PackError(
			# Translators: error when a file chosen for import contains text that cannot be stored.
			_("The file is damaged: a text in it contains half of a character, such as half of an emoji."),
		) from e
	migration.upgrade(raw)
	store = Store.from_dict(raw)
	_check_names_of_secrets(store)
	for service in store.services:
		# A file does not decide which of the user's keys goes to which address.
		service.key, service.raw = "", {}
	store.defaultServices = {}
	return Pack(store, questions)


def read_pack(path: str) -> Pack:
	"""Read a pack file. Raises PackError with a message for the user."""
	try:
		with open(path, "r", encoding="utf-8-sig") as f:
			raw = json.load(f)
		return parse_pack(raw)
	except OSError as e:
		raise PackError(
			# Translators: error when a file chosen for import cannot be opened. {error} is the reason.
			_("The file could not be opened: {error}").format(error=e.strerror or e),
		) from e
	except (ValueError, RecursionError) as e:  # bad JSON, bad encoding, absurd nesting
		raise _damaged() from e


def starter_pack_path(language: str) -> str:
	"""The workflows that come with the add-on, in the format of an exported file, for an
	NVDA ``language`` such as "ar" or "pt_BR": ``starter.<language>.json``, or the English
	``starter.json`` when there is no translation."""
	folder = os.path.dirname(__file__)
	for code in (language, language.partition("_")[0]):
		path = os.path.join(folder, "starter.%s.json" % code)
		if os.path.isfile(path):
			return path
	return os.path.join(folder, "starter.json")


def pending_questions(pack: Pack, chosen: Store) -> list:
	"""The questions of ``pack`` whose token occurs in the ``chosen`` workflows."""
	present = _tokens_in(chosen)
	return [q for q in pack.questions if q.token in present]


def readable_description(workflow: Workflow) -> str:
	"""What the author of a file says about a workflow, before its questions have been answered."""
	return _TOKEN_RE.sub("…", workflow.description)


def descriptions(chosen: Store) -> str:
	"""What the author of a file says about its workflows, in one text: with their names if there are several, and ""
	if none has a description."""
	workflows = list(chosen.iter_workflows())
	if len(workflows) == 1:
		return readable_description(workflows[0][1])
	texts = [
		workflow_path(category, workflow) + "\n" + readable_description(workflow)
		for category, workflow in workflows
		if workflow.description
	]
	return "\n\n".join(first_names(texts, _MAX_DESCRIPTIONS))


def automatic_count(store: Store) -> int:
	return sum(1 for _category, workflow in store.iter_workflows() if runs_automatically(workflow))


def match_secrets(workflows: list, secrets: list) -> tuple:
	"""Compare what ``workflows`` need with the user's ``secrets``. Returns ``(used, missing)``:
	the Secrets they read, set or delete, and the names they read but nobody has stored.
	A secret that is only set needs no value from the user."""
	names = set(map(name_key, secret_names(workflows)))
	used = [secret for secret in secrets if name_key(secret.name) in names]
	known = {name_key(secret.name) for secret in used}
	return used, [n for n in secret_names(workflows, reads_only=True) if name_key(n) not in known]


@dataclass
class Foreign:
	"""A service of an imported file that the user does not have."""

	file_id: str
	#: As a new service of the user's own, without a key.
	service: Service
	#: What the workflows need it for.
	capabilities: set


def match_services(chosen: Store, own: Store) -> tuple:
	"""Compare the services in an imported file with the user's own. Returns ``(found, foreign)``:
	the id in the file -> the id of the user's service with the same address, and a Foreign for
	each one with an address that none of the user's has. Names and ids prove nothing: anyone can
	write them in a file."""
	needs: dict = {}  # id -> capabilities
	for capability, service_id in services_used(workflow for _category, workflow in chosen.iter_workflows()):
		needs.setdefault(service_id, set()).add(capability)
	found: dict = {}
	foreign: list = []
	for service in chosen.services:
		if service.id not in needs:
			continue
		mine = matching(service, own, needs[service.id])
		if mine is not None:
			found[service.id] = mine.id
		else:
			foreign.append(Foreign(service.id, from_file(service), needs[service.id]))
	return found, foreign


def use_services(chosen: Store, ids: dict) -> None:
	"""Make the imported workflows use the user's services: ``ids`` maps the id of a service in the
	file to one of the user's. Any other id gets a value that no service has, because it could be
	the id of a service that has nothing to do with the workflow."""
	unknown: dict = {}
	for action in _all_actions(chosen):
		for name, kind in reference_params(action).items():
			old = action.params.get(name)
			if capability_of(kind) and old:
				action.params[name] = ids.get(old) or unknown.setdefault(old, _new_id())


def lacks_service(workflows: Iterable, store: Store) -> bool:
	"""Whether ``workflows`` ask a default service that ``store`` does not have."""
	return any(
		not service_id and default_service(store, capability) is None
		for capability, service_id in services_used(workflows)
	)


def rename_secrets(workflows: Iterable, names: dict) -> list:
	"""Make ``workflows`` use other secrets: ``names`` maps the name_key of a secret to the
	name of the one to use instead.

	Returns the names of the secrets that are still used somewhere, because a cURL command
	would mean something else with the other name in it. Such a command is not changed.
	"""
	kept: dict = {}
	for action in (action for workflow in workflows for action in walk_actions(workflow.actions)):
		used = {name_key(name): name.strip() for name in secrets_of(action)}
		for key in used.keys() & names.keys():
			if not _rename_secret(action, key, names[key]):
				kept.setdefault(key, used[key])
	return list(kept.values())


def _rename_secret(action: Action, key: str, new: str) -> bool:
	"""Make ``action`` use the secret ``new`` instead of the one with this name_key, if that
	changes nothing else. Returns whether it did."""

	def _rename(text: str) -> str:
		return SECRET_RE.sub(
			lambda m: "{secret:%s}" % new if m["secret"] and name_key(m["secret"]) == key else m.group(), text
		)

	params = {name: _map_value(value, _rename) for name, value in action.params.items()}
	renamed = Action(type=action.type, params=params)
	# In a cURL command, quotes and escapes can hide the old name, and characters of the new
	# one can change where an argument ends.
	if list(placeholder_texts(renamed)) != list(map(_rename, placeholder_texts(action))):
		return False
	if names_secret(action) and name_key(str(params.get("name", ""))) == key:
		params["name"] = new
	# A secret that another program stored for the add-on can have a name that no placeholder can.
	if name_key(new) not in map(name_key, secrets_of(renamed)):
		return False
	action.params = params
	return True


def powerful_imports(chosen: Store, own: Store) -> list:
	"""The workflows of ``chosen`` that would run or control programs, change files, contact other computers, or record,
	once they are added to the store ``own``, also through workflows there, as ``(category, workflow)`` pairs."""
	added = copy.deepcopy(chosen)
	_renew_ids(categories=added.categories)  # as the import does, so that nothing is confused
	found = {id(wf) for _cat, wf in powerful_workflows(Store(categories=[*own.categories, *added.categories]))}
	return [pair for pair in added.iter_workflows() if id(pair[1]) in found]


def changed_variables(chosen: Store, own: Store) -> list[str]:
	"""The remembered variables that workflows of ``own`` use, and that those of ``chosen`` can change."""

	def is_same(one: str, other: str) -> bool:
		if "{" not in one + other:
			return one == other
		# A placeholder can stand for anything, so only what is before it can tell them apart.
		one, other = one.partition("{")[0], other.partition("{")[0]
		return one.startswith(other) or other.startswith(one)

	changed = changed_saved_names(_all_actions(chosen))
	return [name for name in saved_names(_all_actions(own)) if any(is_same(name, other) for other in changed)]


def prepare_import(chosen: Store, answers: dict) -> list:
	"""Turn the ``chosen`` part of a pack into categories ready to add to the user's store.

	Works on ``chosen`` in place. Key bindings are dropped, because they could take over
	the user's own. Workflows that run by themselves arrive disabled, so nothing from a
	stranger's file runs before the user has looked at it.

	Raises PackError if an answer makes a name of a secret that cannot exist.
	"""
	# One pass over the text: an answer that itself contains %%q2%% stays as typed.
	_map_strings(chosen, lambda text: _TOKEN_RE.sub(lambda m: answers.get(m.group(1), m.group(0)), text))
	_check_names_of_secrets(chosen)
	_renew_ids(categories=chosen.categories)
	for _category, workflow in chosen.iter_workflows():
		workflow.description = limited_description(workflow.description)  # an answer can be anything
		_clear_bindings(workflow)
		if runs_automatically(workflow):
			workflow.enabled = False
	return chosen.categories


def add_to_categories(store: Store, added: list) -> None:
	"""Add the categories ``added`` to ``store``. The workflows of one that the user has already, with
	the same name and for the same apps, go into that one.

	Only for the starter workflows. Those from a file stay in categories of their own, so that the user
	can tell them from their own workflows until they have looked at them.
	"""
	homes: dict = {}  # id of an added category -> id of the user's
	for category in added:
		home = next((own for own in store.categories if _looks_like(own) == _looks_like(category)), None)
		if home is None:
			store.categories.append(category)
		else:
			homes[category.id] = home.id
			home.workflows.extend(category.workflows)
	for action in walk_actions([action for category in added for wf in category.workflows for action in wf.actions]):
		for name, kind in reference_params(action).items():
			if kind == CATEGORY and action.params.get(name) in homes:
				action.params[name] = homes[action.params[name]]


def _looks_like(category: Category) -> tuple:
	return search_key(category.name.strip()), sorted(category.apps)
