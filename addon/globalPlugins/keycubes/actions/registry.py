# -*- coding: UTF-8 -*-
# Keycubes - the action registry.
#
# A single process-wide registry maps action ids to KeycubesAction instances.
# Built-ins register themselves when `actions.builtins` is imported; other
# add-ons register in their GlobalPlugin.__init__, with register_action of api.py.

from __future__ import annotations

from typing import Union

from logHandler import log

from .base import KeycubesAction


class ActionRegistry:
	def __init__(self) -> None:
		self._actions: dict[str, KeycubesAction] = {}
		self._order: list[str] = []  # registration order = display order

	def register(self, action: Union[KeycubesAction, type]) -> KeycubesAction:
		"""Add an action, given as a class or an instance. Returns the registered instance.

		If the id exists already, the first registration counts, and that one is returned: an
		add-on cannot replace an action of Keycubes or of another add-on. Raises TypeError or
		ValueError if ``action`` cannot be registered. Main thread only.
		"""
		obj = action() if isinstance(action, type) else action
		if not isinstance(obj, KeycubesAction):
			raise TypeError("register expects a KeycubesAction subclass or instance")
		if not getattr(obj, "id", ""):
			raise ValueError("action %r has no id" % type(obj).__name__)
		if obj.id in self._actions:
			log.warning("Keycubes: action id %r already registered; ignoring duplicate" % obj.id)
			return self._actions[obj.id]
		self._order.append(obj.id)
		self._actions[obj.id] = obj
		return obj

	def unregister(self, action: Union[KeycubesAction, type]) -> None:
		"""Remove the class or instance that was registered, for example when an add-on ends. Does
		nothing if ``action`` is not the one that counts for its id. Main thread only."""
		registered = self._actions.get(action.id)
		if registered is not None and (registered is action or type(registered) is action):
			del self._actions[action.id]
			self._order.remove(action.id)

	def get(self, action_id: str) -> KeycubesAction | None:
		return self._actions.get(action_id)

	def all(self) -> list[KeycubesAction]:
		return [self._actions[i] for i in self._order]

	def for_block(self, container_id: str = "", slot: str = "") -> list[KeycubesAction]:
		"""The action types that can be in a block of ``container_id``, or directly in a
		workflow if no block is given."""
		container = self.get(container_id)
		wanted = (getattr(container, "blockTypes", None) or {}).get(slot)
		if wanted:
			return [action for action in self.all() if action.id in wanted]
		elsewhere = {
			type_id
			for action in self.all()
			for types in (getattr(action, "blockTypes", None) or {}).values()
			for type_id in types
		}
		return [action for action in self.all() if action.id not in elsewhere]

	def __contains__(self, action_id: str) -> bool:
		return action_id in self._actions


#: The process-wide registry instance.
registry = ActionRegistry()


def register(action: Union[KeycubesAction, type]) -> KeycubesAction:
	return registry.register(action)


def unregister(action: Union[KeycubesAction, type]) -> None:
	registry.unregister(action)


def get(action_id: str) -> KeycubesAction | None:
	return registry.get(action_id)


def is_built_in(action_type) -> bool:
	"""Whether a kind of action is from Keycubes itself, and not from another add-on."""
	return type(action_type).__module__.startswith(__package__ + ".")


def all_actions() -> list[KeycubesAction]:
	return registry.all()


def actions_for_block(container_id: str = "", slot: str = "") -> list[KeycubesAction]:
	return registry.for_block(container_id, slot)
