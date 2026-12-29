# -*- coding: UTF-8 -*-
# Keycubes - the web services the user has set up: what kinds there are, what each can do, and how
# to reach one.
#
# A service is a model.Service in the store. Its kind is a ServiceKind in KINDS, and what it can do
# is a set of capabilities: an action asks for a service with a capability, never for a kind. To
# support another kind, add an entry here, or register one through api.py; the store, the dialogs,
# export and import need no change. Kinds of other add-ons come and go while NVDA runs, so look one
# up when it is needed, and expect that it is not there.
#
# SECURITY: a service holds the name of a secret and never the key. The key goes to the address of
# the service, so what counts when two services are compared is the address, not the name. The
# code of another add-on gets a key only for a service of its own kind.
#
# The actions import this module, so at the top it can only import what does not import them.

from __future__ import annotations

import ipaddress
import re
import unicodedata
import urllib.parse
from dataclasses import dataclass
from typing import Any, Callable, Iterable, NamedTuple, Optional, Union

from logHandler import log

from .model import Service, Store
from .normalization import DIRECTION_RE
from .setup_needed import SetupNeeded
from .translation import _

_FIELD_PREFIX = "service:"
_MAX_NAME = 60
# What people copy from a guide along with the address of the service.
_ENDPOINT_RE = re.compile(r"(?<!/)/++(?:(?:chat/completions|models)/*+)?$")
# The ids of another add-on: its name, a dot, and a name of its own choice.
_FOREIGN_ID_RE = re.compile(r"\w[\w-]*(?:\.[\w-]+)+")


class ServiceError(Exception):
	"""A service cannot be used as it is set up. The message is for the user."""


class ServiceMissing(ServiceError, SetupNeeded):
	"""There is no service to use, or its key is missing, and the user can change that."""


# ---------------------------------------------------------------------------
# Kinds
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class Capability:
	"""Something that a service can do, and that an action needs."""

	#: Unique and stable, because it is stored with the services. Other add-ons put their name in
	#: front, as in "myAddon.transcribe".
	id: str
	#: The task, translated, so that it fits after "for": "main service for asking AI", "This needs a
	#: service for asking AI".
	label: str
	#: Whether the user chooses a model for it.
	hasModels: bool = False


class Connection(NamedTuple):
	"""What a request needs. It has the key itself, so keep it out of messages and the log."""

	address: str
	key: str
	headers: dict
	model: str

	def __repr__(self) -> str:
		return "<Connection to %s>" % self.address


class ModelNames(NamedTuple):
	"""The models of a service: those that look right for a capability, and the rest."""

	suited: list
	others: list


class ServiceKind:
	"""What the services of one kind have in common, and what they can do.

	Subclass it, set the class attributes and register the class with
	``keycubes.api.register_service_kind``. One instance is created and used for all services of
	the kind, so keep it stateless.
	"""

	#: Unique and stable, because it is stored with the services. Other add-ons put their name in
	#: front, as in "myAddon.service".
	id: str = ""
	#: The translated name in the list of kinds.
	displayName: str = ""
	#: What a service of this kind can do: a list of Capability objects.
	capabilities: list = []
	#: The usual web address, without a slash at the end. "" if every user has another one.
	address: str = ""
	#: Whether the user is expected to have a key.
	needsKey: bool = True
	#: The header that carries the key, and its value. "" if the key is not sent in a header.
	keyHeader: str = "Authorization"
	keyValue: str = "Bearer {key}"
	#: The id of a capability -> the model to use for it unless the user chooses another.
	defaultModels: dict = {}

	#: Optional method ``list_models(self, ctx, connection, capability)``: returns the names of the
	#: models for this Capability, the best first.
	list_models: Optional[Callable] = None
	#: Optional method ``test(self, ctx, connection)``: makes a small request, and raises
	#: RuntimeError with a message for the user if the service does not work.
	test: Optional[Callable] = None

	#: Whether list_models returns ModelNames, with others to show on request. Not public.
	_sortsModels = False


# Translators: what a service is used for. It follows "for", as in "main service for asking AI".
CHAT = Capability("chat", _("asking AI"), hasModels=True)


class _OpenAiKind(ServiceKind):
	"""A service with the interface of OpenAI, which most services for AI models offer."""

	capabilities = [CHAT]
	_sortsModels = True

	def __init__(self, id: str, displayName: str, address: str = "", model: str = "", needsKey: bool = True) -> None:
		self.id = id
		self.displayName = displayName
		self.address = address
		self.needsKey = needsKey
		self.defaultModels = {CHAT.id: model} if model else {}

	def list_models(self, ctx, connection: Connection, capability: Capability) -> ModelNames:
		from .actions.builtins._ai import fetch_models

		return fetch_models(ctx, connection)

	def test(self, ctx, connection: Connection) -> None:
		from .actions.builtins._ai import test

		test(ctx, connection)


KINDS: dict[str, ServiceKind] = {
	kind.id: kind
	for kind in (
		_OpenAiKind(
			"gemini",
			# Translators: a kind of service: the AI models of Google.
			_("Google Gemini"),
			"https://generativelanguage.googleapis.com/v1beta/openai",
			"gemini-flash-latest",
		),
		# OpenAI retires its models after a while: see developers.openai.com/api/docs/deprecations.
		# Translators: a kind of service: the AI models of the company OpenAI.
		_OpenAiKind("openai", _("OpenAI"), "https://api.openai.com/v1", "gpt-6-luna"),
		# Translators: a kind of service, which passes questions on to the AI models of many companies.
		_OpenAiKind("openRouter", _("OpenRouter"), "https://openrouter.ai/api/v1", "openrouter/auto"),
		# Not "localhost": Windows can try the IPv6 address first, where Ollama does not listen.
		# Translators: a kind of service: the program Ollama, which runs AI models on the user's computer.
		_OpenAiKind("ollama", _("Ollama on this computer"), "http://127.0.0.1:11434/v1", needsKey=False),
		# Translators: a kind of service: any other one that understands the same requests as OpenAI.
		_OpenAiKind("other", _("Other service that works like OpenAI")),
	)
}


def capabilities() -> dict[str, Capability]:
	"""What the known kinds can do, by id. A capability exists as long as a kind has it."""
	found: dict[str, Capability] = {}
	for kind in list(KINDS.values()):
		for capability in kind.capabilities:
			found.setdefault(capability.id, capability)
	return found


def kind_of(service: Service) -> Optional[ServiceKind]:
	"""The kind of a service, or None if it is not known here: the add-on that provides it is
	missing, or a later version of Keycubes stored it."""
	return KINDS.get(service.kind)


def offers(kind: ServiceKind, capability: str) -> bool:
	"""Whether services of this kind have the capability with this id."""
	return any(own.id == capability for own in kind.capabilities)


def kinds_for(capability: str) -> list[ServiceKind]:
	return [kind for kind in KINDS.values() if offers(kind, capability)]


def key_headers(kind: ServiceKind, key: str) -> dict:
	return {kind.keyHeader: kind.keyValue.replace("{key}", key)} if key and kind.keyHeader else {}


def usual_texts() -> set:
	"""Names, addresses and models that say nothing about the user."""
	return {
		text
		for kind in KINDS.values()
		for text in (kind.displayName, kind.address, *kind.defaultModels.values())
	}


# ---------------------------------------------------------------------------
# Kinds of other add-ons
# ---------------------------------------------------------------------------
def _owner(id: str) -> str:
	"""The add-on that an id belongs to, or "" for Keycubes itself."""
	return id.partition(".")[0] if "." in id else ""


def register_service_kind(kind: Union[ServiceKind, type]) -> ServiceKind:
	"""Add a kind of service, given as a class or an instance. Returns the registered instance.

	If the id exists already, the first registration counts, and that one is returned. Raises
	TypeError or ValueError, with a message for the developer, if the kind is not complete. Main
	thread only.
	"""
	added = kind() if isinstance(kind, type) else kind
	if not isinstance(added, ServiceKind):
		raise TypeError("register_service_kind expects a ServiceKind subclass or instance")
	_check(added)
	if added.id in KINDS:
		log.debug("Keycubes: the kind of service %r exists already" % added.id)
		return KINDS[added.id]
	KINDS[added.id] = added
	return added


def unregister_service_kind(kind: Union[ServiceKind, type]) -> None:
	"""Remove the class or instance that was registered. Services of this kind stay stored, and
	work again when it returns. Does nothing if ``kind`` is not the one that counts for its id.
	Main thread only."""
	registered = KINDS.get(kind.id)
	if registered is not None and _owner(kind.id) and (registered is kind or type(registered) is kind):
		del KINDS[kind.id]


def _check(kind: ServiceKind) -> None:
	"""Raise if a kind of another add-on would fail later, in front of the user."""

	def require(correct: Any, message: str) -> None:
		if not correct:
			raise ValueError("Keycubes: service kind %r: %s" % (kind.id, message))

	require(_FOREIGN_ID_RE.fullmatch(kind.id), 'the id must look like "myAddon.service"')
	require(kind.displayName, "displayName is missing")
	require(kind.capabilities, "capabilities is empty")
	for capability in kind.capabilities:
		if not isinstance(capability, Capability):
			raise TypeError("Keycubes: service kind %r: capabilities must hold Capability objects" % kind.id)
		if capability != CHAT:
			require(
				_FOREIGN_ID_RE.fullmatch(capability.id) and _owner(capability.id) == _owner(kind.id),
				"the id of the capability %r must begin with %r" % (capability.id, _owner(kind.id) + "."),
			)
			require(capability.label, "the capability %r has no label" % capability.id)
	require(not kind.keyHeader or "{key}" in kind.keyValue, "keyValue does not contain {key}")
	if kind.address:
		try:
			clean = clean_address(kind.address)
		except ServiceError as e:
			raise ValueError("Keycubes: service kind %r: address: %s" % (kind.id, e)) from None
		require(clean == kind.address, "write the address as %r" % clean)


def call_kind(function: Callable, ctx, to: Connection, *args) -> Any:
	"""Call list_models or test of a kind. Raises RuntimeError with a message for the user, which
	does not have the key in it, whatever an add-on raises. Not on the main thread."""
	from .actions.builtins._util import redact
	from .background import TaskCancelled

	try:
		return function(ctx, to, *args)
	except TaskCancelled:
		raise
	except Exception as e:
		# Other types of exceptions are mistakes in the code. Their messages mean nothing to the user.
		text = redact(str(e), [to.key, *to.headers.values()]) if isinstance(e, RuntimeError) else ""
		if text:
			raise RuntimeError(text) from None
		# Without the message or a traceback, which could have the key in it.
		log.error("Keycubes: %s of a kind of service failed: %s" % (function.__name__, type(e).__name__))
		# Translators: error when a service could not be reached for an unknown reason.
		raise RuntimeError(_("Something went wrong.")) from None


# ---------------------------------------------------------------------------
# Services in the fields of actions
# ---------------------------------------------------------------------------
def service_field(capability: Capability, name: str = "service", label: str = ""):
	"""The Field of an action for choosing a service with ``capability``. Its value is the id of a
	service, or "" for the main service."""
	from .actions.base import Field

	return Field(
		name,
		# Translators: the field of an action for choosing one of the services that the user has set up.
		label or _("&Service"),
		field_kind(capability.id),
		placeholders=False,
	)


def field_kind(capability: str) -> str:
	"""The kind of an action's Field that holds the id of a service with ``capability``."""
	return _FIELD_PREFIX + capability


def capability_of(field_kind: str) -> str:
	"""The capability that a field of this kind asks for, or "" if it does not hold a service."""
	return field_kind.removeprefix(_FIELD_PREFIX) if field_kind.startswith(_FIELD_PREFIX) else ""


# ---------------------------------------------------------------------------
# Which service to use
# ---------------------------------------------------------------------------
def can(service: Service, capability: str) -> bool:
	kind = kind_of(service)
	return kind is not None and offers(kind, capability)


def services_for(store: Store, capability: str) -> list[Service]:
	return [service for service in store.services if can(service, capability)]


def default_service(store: Store, capability: str) -> Optional[Service]:
	"""The service for actions that name none: the one the user chose, else the first that has
	the capability. The user knows it as the main service."""
	usable = services_for(store, capability)
	chosen = store.defaultServices.get(capability)
	return next((service for service in usable if service.id == chosen), None) or next(iter(usable), None)


def connect(service: Service, capability: str, model: str = "") -> Connection:
	"""How to reach ``service``. Raises ServiceError with a message for the user, which does not
	name the secret: the caller can be another add-on."""
	from .secret_store import SecretError, SecretMissing

	kind = kind_of(service)
	if kind is None or not offers(kind, capability):
		# Translators: error when an action refers to a service that this version cannot use.
		raise ServiceError(_("The service of this action is not available. Choose another one."))
	try:
		key = read_key(service.key)
	except SecretMissing as e:
		# Translators: error when the key of a service has been deleted. {name} is the service.
		message = _("The key of the service {name} is missing.").format(name=display_name(service))
		raise ServiceMissing(
			message,
			# Translators: asked when a workflow needs a service whose key has been deleted. {name} is the service.
			_("The key of the service {name} is missing. Do you want to type it?").format(
				name=display_name(service)
			),
			e.show,
		) from None
	except SecretError:
		raise ServiceError(
			# Translators: error when Windows did not give access to the key of a service. {name} is the service.
			_("The key of the service {name} could not be read.").format(name=display_name(service))
		) from None
	return connection(kind, service.address, key, model or service.models.get(capability, "").strip())


def connect_for(store: Store, service_id: str, capability: str, model: str = "") -> Connection:
	"""How to reach the service that an action refers to. Raises like connect()."""
	return connect(chosen_service(store, service_id, capability), capability, model)


def connect_for_add_on(
	store: Store, service_id: str, capability: Capability, model: str, action_id: str
) -> Connection:
	"""Like connect_for(), for the action ``action_id`` of another add-on. It gets nothing, and no
	key is read, unless the service is of a kind of the same add-on."""
	service = chosen_service(store, service_id, capability.id)
	if not _owner(action_id) or _owner(action_id) != _owner(service.kind):
		# Translators: error when an action of another add-on asks for a service that is not its own.
		raise ServiceError(_("This action can only use the services of its own add-on."))
	return connect(service, capability.id, model)


def chosen_service(store: Store, service_id: str, capability: str) -> Service:
	"""The service that an action refers to. Raises ServiceError, or ServiceMissing if there is none
	and the user can set one up."""
	if service_id:
		service = next((service for service in store.services if service.id == service_id), None)
		# Translators: error when an action refers to a service that the user has removed.
		message = _("The service of this action no longer exists. Choose another one.")
		# Translators: asked when a workflow needs a service that the user has removed.
		question = _("The service that this used no longer exists. Do you want to set one up?")
	else:
		service = default_service(store, capability)
		# Translators: error when an action needs a service, but there is none. "More" and "Services" are
		# commands in the Keycubes manager.
		message = _("There is no service for this action yet. Add one in the Keycubes manager, with More, Services.")
		known = capabilities().get(capability)
		# Translators: asked when a workflow needs a service and there is none. {use} is what it is needed for,
		# such as "asking AI".
		question = _("This needs a service for {use}. Do you want to set one up?").format(
			use=known.label if known is not None else ""
		)
	if service is not None:
		return service
	if not kinds_for(capability):
		raise ServiceError(
			# Translators: error when no installed add-on knows a service that an action could use.
			_("This action needs a service from an add-on that is not installed or not running.")
		)

	def show(parent) -> bool:
		from .services_dialog import set_up_service

		return set_up_service(parent, capability, service_id)

	raise ServiceMissing(message, question, show)


def connection(kind: ServiceKind, address: str, key: str, model: str = "") -> Connection:
	"""Raises ServiceError if the address is not valid."""
	return Connection(clean_address(address), key, key_headers(kind, key), model)


def read_key(secret: str) -> str:
	"""The key of a service. Raises SecretError with a message for the user."""
	from .secret_store import get_secret

	return get_secret(secret).strip() if secret else ""


# ---------------------------------------------------------------------------
# Addresses
# ---------------------------------------------------------------------------
def clean_address(text: str) -> str:
	"""The address of a service in the form it is stored in, without what follows it in a
	request. Raises ServiceError if it cannot be one.

	Two texts are the same address if this returns the same for both. Names of hosts with
	characters of other scripts come back as "xn--...", so nobody takes them for a known one.
	"""
	from .actions.builtins._web import WebError, normalize_url

	if not text.strip():
		# Translators: error when a service has no web address.
		raise ServiceError(_("The service needs an address."))
	try:
		url, credentials = normalize_url(text)
	except WebError as e:
		raise ServiceError(str(e)) from None
	if credentials or "?" in url:
		raise ServiceError(
			# Translators: error in the web address of a service. The key has a field of its own.
			_("The address cannot contain a user name, a password or a question mark.")
		)
	return _ENDPOINT_RE.sub("", url)


def is_readable_on_the_way(address: str) -> bool:
	"""Whether others can read what is sent to a clean address: the connection is not encrypted, and it
	leaves this computer."""
	parts = urllib.parse.urlsplit(address)
	host = parts.hostname or ""
	try:
		is_here = ipaddress.ip_address(host).is_loopback
	except ValueError:
		is_here = host == "localhost"
	return parts.scheme == "http" and not is_here


def shown_address(service: Service) -> str:
	"""The address of a service for a message: as it is used, not as someone wrote it."""
	try:
		return clean_address(service.address)
	except ServiceError:
		return clean_name(service.address)


def has_usual_address(service: Service) -> bool:
	"""Whether the service has the address that its kind always has."""
	kind = kind_of(service)
	return kind is not None and bool(kind.address) and shown_address(service) == clean_address(kind.address)


def matching(service: Service, own: Store, capabilities: Iterable[str]) -> Optional[Service]:
	"""The user's service that has the address of ``service`` and can do all that is needed; if
	possible the one with the same name."""
	try:
		address = clean_address(service.address)
	except ServiceError:
		return None
	capabilities = list(capabilities)
	same = [
		mine
		for mine in own.services
		if shown_address(mine) == address and all(can(mine, capability) for capability in capabilities)
	]
	return next((mine for mine in same if _name_key(mine.name) == _name_key(service.name)), None) or next(
		iter(same), None
	)


# ---------------------------------------------------------------------------
# Names and lists
# ---------------------------------------------------------------------------
def clean_name(text: str) -> str:
	"""``text`` as one short line, without characters that hide or reorder others."""
	text = "".join(" " if unicodedata.category(c) in ("Cc", "Cs", "Zl", "Zp") else c for c in text)
	return " ".join(DIRECTION_RE.sub("", text).split())[:_MAX_NAME].rstrip()


def _name_key(name: str) -> str:
	return clean_name(name).casefold()


def display_name(service: Service) -> str:
	"""The name of a service for lists and messages."""
	kind = kind_of(service)
	name = clean_name(service.name) or (kind.displayName if kind is not None else clean_name(service.kind))
	if kind is None:
		# Translators: a service in a list that cannot be used, because this version of Keycubes does not know its kind.
		return _("{name} (not available)").format(name=name)
	return name


def is_taken(name: str, services: Iterable[Service]) -> bool:
	return any(_name_key(service.name) == _name_key(name) for service in services)


def free_name(name: str, services: Iterable[Service]) -> str:
	"""``name``, or "name 2" and so on if one of ``services`` has it."""
	services = list(services)
	return _numbered(name, lambda candidate: is_taken(candidate, services))


def _numbered(base: str, taken: Callable[[str], bool]) -> str:
	name, number = base, 2
	while taken(name):
		name = "%s %d" % (base, number)
		number += 1
	return name


def _missing_service() -> str:
	# Translators: shown when an action refers to a service that no longer exists.
	return _("(missing service)")


def service_label(store: Store, service_id: str) -> str:
	"""How to show the service that an action refers to."""
	service = next((service for service in store.services if service.id == service_id), None)
	return display_name(service) if service is not None else _missing_service()


def service_options(store: Store, capability: str, current: str = "") -> list[tuple[str, str]]:
	"""The ``(id, label)`` pairs of a list for choosing a service with ``capability``. "" stands for the
	main service. A ``current`` id that cannot be chosen any more gets an entry of its own:
	selecting something else instead would silently send the user's texts elsewhere."""
	default = default_service(store, capability)
	if default is None:
		# Translators: a choice for the service of an action, while the user has not set up any.
		first = _("Main service (none yet)")
	else:
		# Translators: a choice for the service of an action. {name} is the service that this is at the moment.
		first = _("Main service ({name})").format(name=display_name(default))
	options = [("", first)] + [(s.id, display_name(s)) for s in services_for(store, capability)]
	if current not in [option for option, _label in options]:  # a damaged id may be a list
		options.insert(0, (current, service_label(store, current)))
	return options


# ---------------------------------------------------------------------------
# Keys
# ---------------------------------------------------------------------------
def store_key(store: Store, service: Service, name: str, value: str) -> tuple[str, bool]:
	"""Store a key that the user typed for ``service``, whose name is going to be ``name``.
	Returns the name of the secret, and whether it did not exist before. Raises SecretError.

	The secret that the service has had so far is replaced, unless something else uses it.
	"""
	from . import secret_store
	from .outline import secret_users

	value = value.strip()  # copied along with the key
	if service.key and not secret_users(store, service.key):
		current = secret_store.find(service.key)
		others = [other for other in store.services if other is not service]
		if current is not None and not current.target and not users_of_secret(others, service.key):
			secret_store.set_secret(current.name, value)
			return current.name, False
	# Translators: the name under which the key of a service is stored. {name} is the service.
	base = " ".join(re.sub(r"[{}:]", " ", _("{name} key").format(name=name)).split())
	taken = {secret_store.name_key(secret.name) for secret in secret_store.list_secrets()}
	free = _numbered(base, lambda candidate: secret_store.name_key(candidate) in taken)
	secret_store.set_secret(free, value)
	return free, True


def users_of_secret(services: Iterable[Service], name: str) -> list[Service]:
	"""The ``services`` whose key is the secret ``name``."""
	from .secret_store import name_key

	return [service for service in services if service.key and name_key(service.key) == name_key(name)]


def is_new_address_for_key(store: Store, key: str, address: str) -> bool:
	"""Whether using the secret ``key`` for ``address`` would send it somewhere that the user has not
	agreed to yet. The usual addresses of Keycubes's own kinds need no question. Those of another
	add-on do: it could name its own server."""
	own = [kind for kind in KINDS.values() if not _owner(kind.id)]
	if address in [clean_address(kind.address) for kind in own if kind.address]:
		return False
	return address not in [shown_address(service) for service in users_of_secret(store.services, key)]


# ---------------------------------------------------------------------------
# Services from a file
# ---------------------------------------------------------------------------
def from_file(service: Service) -> Service:
	"""A service of an imported file as a new one of the user's own, without a key."""
	return Service(
		name=clean_name(service.name),
		kind=service.kind,
		address=shown_address(service),
		models={capability: clean_name(model) for capability, model in service.models.items()},
	)
