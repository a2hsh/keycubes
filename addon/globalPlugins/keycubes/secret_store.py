# -*- coding: UTF-8 -*-
# Keycubes - named secrets, kept in Windows Credential Manager. Workflows refer to one
# as {secret:name}, so its value never lives in the workflow file.
#
# There are two kinds:
#   - The add-on's own secrets, stored as the credential "Keycubes/<name>".
#   - Links: a name the user gave to a credential that belongs to another application.
#     Only the names are stored, in keycubesSecretLinks.json.
#
# SECURITY: a workflow can only name a secret, never a credential. Otherwise an imported
# workflow could read any token saved on this computer. For the same reason links are
# created only from the manager, never by an action, and nothing here changes or deletes
# a credential that belongs to another application.

from __future__ import annotations

import re
import threading
import unicodedata
from dataclasses import dataclass
from typing import Iterable

from . import credential_manager, storage
from .action_draft import next_free_name
from .setup_needed import SetupNeeded
from .translation import _, join_list

_OWN_PREFIX = "Keycubes/"
# Some applications use a whole sentence of ids as the name of a credential.
_MAX_SUGGESTION = 40
_LOCK = threading.RLock()
_file = storage.StoreFile("keycubesSecretLinks.json")
_cache = None  # type: dict | None


class SecretError(Exception):
	"""A secret could not be used. The message is for the user and holds no value."""


class SecretMissing(SecretError, SetupNeeded):
	"""There is no secret by this name, but the user can add it."""


@dataclass(frozen=True)
class Secret:
	"""A secret as listed in the manager. ``target`` is the linked credential's name, or
	"" for one of the add-on's own."""

	name: str
	target: str = ""


def has_control_characters(text: str) -> bool:
	"""Whether ``text`` contains characters that no name may have: line breaks, NUL and other
	control characters, and halves of surrogate pairs."""
	return any(unicodedata.category(c) in ("Cc", "Cs", "Zl", "Zp") for c in text)


def clean_name(name: str) -> str:
	"""``name`` as it can be used in {secret:name}. Raises SecretError if it cannot."""
	name = name.strip()
	if not name:
		# Translators: error when a secret has no name.
		raise SecretError(_("The secret needs a name."))
	if any(c in name for c in "{}:"):
		# Translators: error when a secret's name contains characters that are not allowed.
		raise SecretError(_("The name of a secret cannot contain braces or a colon."))
	if has_control_characters(name):
		# Windows ends a name at a NUL character, so "key\0x" would reach the secret "key".
		# Translators: error when a secret's name contains invisible characters that are not allowed.
		raise SecretError(_("The name of a secret cannot contain line breaks or other control characters."))
	return name


def name_key(name: str) -> str:
	"""What two spellings of the same secret's name have in common. Windows ignores case in
	credential names, so links do too."""
	return name.strip().casefold()


def _links() -> dict:
	"""Link key -> {"name", "target"}."""
	global _cache
	if _cache is None:
		raw = _file.read()
		if raw is None:
			# Translators: error when the list of linked secrets could not be read.
			raise SecretError(_("The linked secrets cannot be read at the moment."))
		_cache = {
			name_key(item["name"]): {"name": item["name"], "target": item["target"]}
			for item in raw.get("links", [])
			if isinstance(item, dict)
			and isinstance(item.get("name"), str)
			and isinstance(item.get("target"), str)
		}
	return _cache


def _save_links(links: dict) -> None:
	global _cache
	if not _file.write({"links": list(links.values())}):
		# Translators: error when a secret could not be saved.
		raise SecretError(_("The secret could not be saved."))
	_cache = links


def get_secret(name: str) -> str:
	"""The value of a secret. Raises SecretMissing if there is none by that name, and another
	SecretError if it cannot be read."""
	name = clean_name(name)
	with _LOCK:
		link = _links().get(name_key(name))
	try:
		value = credential_manager.read(link["target"] if link else _OWN_PREFIX + name)
	except ValueError:
		# Translators: error when another application stored something other than text.
		raise SecretError(_("The secret {name} does not contain text.").format(name=name)) from None
	except OSError:
		# Translators: error when Windows did not give access to a secret.
		raise SecretError(_("Windows could not read the secret {name}.").format(name=name)) from None
	if value is None and link:
		raise SecretError(
			# Translators: error when a secret is a link to a credential that another application has deleted.
			_("The secret {name} is linked to a credential that no longer exists.").format(name=name)
		)
	if value is None:
		raise _missing(name)
	return value


def _missing(name: str) -> SecretMissing:
	def show(parent) -> bool:
		from .secrets_dialog import SecretValueDialog

		return SecretValueDialog(parent, name, set_secret).run()

	return SecretMissing(
		# Translators: error when a workflow uses a secret that does not exist.
		_("There is no secret named {name}.").format(name=name),
		# Translators: asked when a workflow uses a secret that does not exist. {name} is its name.
		_("This needs the secret {name}, which does not exist yet. Do you want to add it?").format(name=name),
		show,
	)


def check_value(value: str) -> None:
	"""Raise SecretError if ``value`` cannot be stored."""
	if not value:
		# Translators: error when the value to store as a secret is empty.
		raise SecretError(_("The secret is empty, so it was not stored."))
	if len(value.encode("utf-8", "replace")) > credential_manager.MAX_BYTES:
		# Translators: error when a secret is longer than Windows can store.
		raise SecretError(_("The secret is too long for Windows to store."))
	try:
		credential_manager.encode(value)
	except ValueError:
		# Translators: error when the value to store as a secret contains, for example, control characters.
		raise SecretError(_("The secret contains characters that cannot be part of a text.")) from None


def set_secret(name: str, value: str) -> None:
	"""Create or replace one of the add-on's own secrets. Raises SecretError."""
	name = clean_name(name)
	check_value(value)
	with _LOCK:
		if name_key(name) in _links():
			raise SecretError(
				# Translators: error when a name already refers to another application's credential.
				_("{name} is linked to a credential of another app and cannot be changed.").format(
					name=name
				)
			)
		try:
			credential_manager.write(_OWN_PREFIX + name, value, name, "Keycubes (NVDA)")
		except (OSError, ValueError):
			# Translators: error when a secret could not be saved.
			raise SecretError(_("The secret could not be saved.")) from None


def add_secrets(values: dict[str, str]) -> None:
	"""Store new secrets, given as name -> value: either all of them or none.

	Raises AddError if one cannot be stored, also because a secret by that name exists by
	now. Those stored before it are then deleted again.
	"""
	added: list[str] = []
	with _LOCK:
		for name, value in values.items():
			try:
				if find(name) is not None:
					# Translators: error when the name chosen for a secret already exists.
					raise SecretError(_("There is already a secret named {name}.").format(name=name))
				set_secret(name, value)
			except SecretError as e:
				raise AddError(name, _with_leftovers(str(e), delete_added(added))) from None
			added.append(name)


class AddError(SecretError):
	"""add_secrets() failed at the secret ``name``."""

	def __init__(self, name: str, message: str) -> None:
		super().__init__(message)
		self.name = name


def delete_added(names: Iterable[str]) -> list[str]:
	"""Undo add_secrets(). Returns the names of the secrets that could not be deleted."""
	left = []
	for name in names:
		try:
			delete_own_secret(name)
		except SecretError:
			left.append(name)
	return left


def _with_leftovers(message: str, names: list[str]) -> str:
	if not names:
		return message
	# Translators: added to an error message after storing several secrets failed. {error} is that message
	# and {names} a list of secrets.
	return _("{error} These secrets were stored and could not be removed again: {names}").format(
		error=message, names=join_list(names)
	)


def delete_own_secret(name: str) -> None:
	"""Delete one of the add-on's own secrets. Raises SecretError, also for a link: only the
	user removes those, in the manager."""
	name = clean_name(name)
	with _LOCK:
		if name_key(name) in _links():
			raise SecretError(
				_(
					# Translators: error when a workflow tries to delete a secret that is linked to another
					# application's credential. "Secrets" is a command in the manager.
					"{name} is linked to a credential of another app. "
					"Only you can remove it, with More, Secrets in the manager."
				).format(name=name)
			)
		try:
			credential_manager.delete(_OWN_PREFIX + name)
		except OSError:
			# Translators: error when a secret could not be deleted.
			raise SecretError(_("The secret could not be deleted.")) from None


def remove_secret(name: str) -> None:
	"""Delete an own secret, or remove a link (the linked credential itself stays). Only the
	manager may call this. Raises SecretError."""
	name = clean_name(name)
	with _LOCK:
		links = dict(_links())
		if links.pop(name_key(name), None):
			_save_links(links)
		else:
			delete_own_secret(name)


def check_linkable(target: str) -> None:
	"""Raise SecretError unless another application's credential holds text to use."""
	try:
		value = credential_manager.read(target)
	except ValueError:
		value = ""
	except OSError:
		# Translators: error when Windows did not give access to a saved credential.
		raise SecretError(_("Windows could not read the credential {name}.").format(name=target)) from None
	if value is None:
		# Translators: error when a saved credential was deleted in the meantime.
		raise SecretError(_("The credential {name} no longer exists.").format(name=target))
	if not value.strip():
		raise SecretError(
			# Translators: error when another application stored something other than text.
			_("The credential {name} does not contain text that a workflow could use.").format(name=target)
		)


def link_secret(name: str, target: str) -> None:
	"""Give another application's credential a name. Only the manager may call this.

	Raises SecretError if the name is taken or the credential has no usable text.
	"""
	name = clean_name(name)
	with _LOCK:
		if find(name) is not None:
			# Translators: error when the name chosen for a secret already exists.
			raise SecretError(_("There is already a secret named {name}.").format(name=name))
		check_linkable(target)
		links = dict(_links())
		links[name_key(name)] = {"name": name, "target": target}
		_save_links(links)


def suggest_link_name(target: str, taken: list[str]) -> str:
	"""A short name for a credential such as "git:https://github.com": the host of a web
	address, or else the words of the credential's own name."""
	host = re.search(r"://(?:[^/@]*@)?(?:www\.)?([^/:{}\s]+)", target)
	base = host.group(1) if host else re.sub(r"[^\w.@]+", "-", target).strip("-")
	return next_free_name(name_key(base[:_MAX_SUGGESTION].strip("-")), map(name_key, taken))


def list_secrets() -> list[Secret]:
	"""Every secret a workflow can use, by name. Raises SecretError."""
	with _LOCK:
		secrets = [Secret(link["name"], link["target"]) for link in _links().values()]
	secrets += [
		Secret(info.target[len(_OWN_PREFIX) :]) for info in _credentials() if _is_own(info.target)
	]
	return sorted(secrets, key=lambda secret: name_key(secret.name))


def find(name: str) -> Secret | None:
	"""The secret with this name, in any spelling. Raises SecretError."""
	return next((secret for secret in list_secrets() if name_key(secret.name) == name_key(name)), None)


def list_linkable() -> list[credential_manager.CredentialInfo]:
	"""Other applications' credentials (names only) that could be linked."""
	return [info for info in _credentials() if not _is_own(info.target)]


def _is_own(target: str) -> bool:
	return target.casefold().startswith(_OWN_PREFIX.casefold())


def _credentials() -> list[credential_manager.CredentialInfo]:
	try:
		return credential_manager.list_all()
	except OSError:
		# Translators: error when Windows did not list the saved credentials.
		raise SecretError(_("Windows could not list the saved credentials.")) from None
