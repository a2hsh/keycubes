# -*- coding: UTF-8 -*-
# Keycubes - the names of the models that a service offers, for this session.
#
# They come from the service itself, so they are asked for in the background and only when
# someone needs them. What is asked, and how, is up to the kind of the service.

from __future__ import annotations

import threading
from typing import Callable, Optional

from .background import Task
from .model import Store
from .services import (
	Connection,
	ModelNames,
	ServiceError,
	ServiceKind,
	call_kind,
	clean_address,
	connection,
	default_service,
	kind_of,
	read_key,
)

_lock = threading.Lock()
_known: dict[tuple[str, str], ModelNames] = {}  # (address, capability) -> names
_loading: dict[tuple[str, str], list] = {}  # what to call when they are there; main thread only


def known_models(address: str, capability: str) -> Optional[ModelNames]:
	"""The models of a service if they have been asked for in this session, else None."""
	with _lock:
		return _known.get((address, capability))


def load_models(ctx, kind: ServiceKind, to: Connection, capability: str) -> ModelNames:
	"""Ask a service for its models, and remember them. Not on the main thread. Raises
	RuntimeError with a message for the user. ``kind`` must have ``list_models``."""
	wanted = next(own for own in kind.capabilities if own.id == capability)
	names = call_kind(kind.list_models, ctx, to, wanted)
	if not isinstance(names, ModelNames):
		names = ModelNames([name for name in names or () if isinstance(name, str)], [])
	with _lock:
		_known[to.address, capability] = names
	return names


def model_suggestions(
	store: Store, service_id: str, capability: str, ready: Optional[Callable[[], None]] = None
) -> list[str]:
	"""The models to suggest in the editor of an action, for the chosen service.

	Returns at once. If the models are not known yet, that is [], and they are asked for in the
	background; ``ready()`` is called on the main thread when they are there. A failure is
	silent, because any name can be typed. Main thread only.
	"""
	if service_id:
		service = next((service for service in store.services if service.id == service_id), None)
	else:
		service = default_service(store, capability)
	kind = kind_of(service) if service is not None else None
	if kind is None or kind.list_models is None:
		return []
	try:
		address = clean_address(service.address)
	except ServiceError:
		return []
	names = known_models(address, capability)
	if names is not None:
		return list(names.suited)
	secret = service.key
	place = (address, capability)

	def finished(_result, error) -> None:
		for call in _loading.pop(place, []):
			if error is None:
				call()

	if place not in _loading:
		_loading[place] = []
		Task(lambda task: load_models(task, kind, connection(kind, address, read_key(secret)), capability), finished)
	if ready is not None:
		_loading[place].append(ready)
	return []
