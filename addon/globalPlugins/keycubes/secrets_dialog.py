# -*- coding: UTF-8 -*-
# Keycubes - the dialogs for secrets: managing them, and choosing what an imported
# workflow uses.
#
# SECURITY: this is the only place that links another application's credential, always
# after a question to the user. No value is shown, spoken or put in a message; the only
# exception is a value the user is typing, with "Show value" checked.

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable, Optional

import winUser
import wx
from gui import guiHelper

from . import secret_store, transfer
from .dialogs import (
	EditorDialog,
	NameList,
	PickDialog,
	announce,
	announce_after_focus,
	confirm,
	confirm_names,
	is_enter,
	show_error,
	show_info,
)
from .model import Store
from .outline import name_list, run_by, search_key, secret_names, secret_users, shorten, workflow_path
from .secret_store import Secret, SecretError, name_key
from .services import display_name as service_name, users_of_secret
from .translation import _, ngettext

_LIST_SIZE = (500, 200)
_FIELD_SIZE = (400, -1)

_EM_SETPASSWORDCHAR = 0xCC
_EM_GETPASSWORDCHAR = 0xD2


def _secret_label(secret: Secret) -> str:
	if not secret.target:
		return secret.name
	# Translators: a secret in a list that is a link. {credential} is the name under which another
	# application saved it in Windows.
	return _("{name}, linked to {credential}").format(name=secret.name, credential=shorten(secret.target))


# ---------------------------------------------------------------------------
# Typing a value
# ---------------------------------------------------------------------------
class SecretValueDialog(EditorDialog):
	"""Asks for the value of a secret and hands it to ``store(name, value)``, which raises
	SecretError if it cannot take it."""

	def __init__(self, parent: wx.Window, name: str, store: Callable[[str, str], None]):
		self.name = name
		self._store = store
		super().__init__(parent, self._title())

	def _title(self) -> str:
		# Translators: title of the dialog for typing the value of a secret. {name} is the secret.
		return _("Value of {name}").format(name=shorten(self.name))

	def makeContent(self, sHelper):
		# Translators: the label of the field for a password or key to store.
		self.valueCtrl = sHelper.addLabeledControl(_("&Value"), wx.TextCtrl, style=wx.TE_PASSWORD, size=_FIELD_SIZE)
		self._passwordChar = winUser.sendMessage(self.valueCtrl.GetHandle(), _EM_GETPASSWORDCHAR, 0, 0)
		# Translators: a check box: whether the password field shows, and NVDA reads, what is typed.
		self.showCheckBox = sHelper.addItem(wx.CheckBox(self.body, label=_("&Show value")))
		self.showCheckBox.Bind(wx.EVT_CHECKBOX, self._onShow)

	def initialFocus(self):
		return self.valueCtrl

	def _onShow(self, evt):
		# wx can only choose this when it creates a field. Windows also changes the style of the
		# field with this message, so NVDA treats it as an ordinary field while it is shown.
		char = 0 if self.showCheckBox.GetValue() else self._passwordChar
		winUser.sendMessage(self.valueCtrl.GetHandle(), _EM_SETPASSWORDCHAR, char, 0)
		self.valueCtrl.Refresh()

	def onOk(self) -> bool:
		try:
			self._store(self.name, self.valueCtrl.GetValue())
		except SecretError as e:
			return self.reject(str(e), self.valueCtrl)
		return True


class AddSecretDialog(SecretValueDialog):
	"""Asks for a name and a value, and stores them."""

	def __init__(self, parent: wx.Window):
		self.replaced = False
		super().__init__(parent, "", secret_store.set_secret)

	def _title(self) -> str:
		# Translators: title of the dialog for storing a new secret.
		return _("Add a secret")

	def makeContent(self, sHelper):
		# Translators: the label of the name field of a secret.
		self.nameCtrl = sHelper.addLabeledControl(_("&Name"), wx.TextCtrl, size=_FIELD_SIZE)
		super().makeContent(sHelper)

	def initialFocus(self):
		return self.nameCtrl

	def onOk(self) -> bool:
		try:
			self.name = secret_store.clean_name(self.nameCtrl.GetValue())
			existing = secret_store.find(self.name)
		except SecretError as e:
			return self.reject(str(e), self.nameCtrl)
		self.replaced = False
		if existing is not None and existing.target:
			return self.reject(
				_(
					# Translators: error when the name for a new secret belongs to a link.
					"{name} is linked to a credential of another app, so it cannot be replaced. "
					"Choose another name, or remove the link first."
				).format(name=existing.name),
				self.nameCtrl,
			)
		if existing is not None and self.valueCtrl.GetValue():
			if not confirm(
				self,
				# Translators: asked when the name for a new secret already exists.
				_("There is already a secret named {name}. Do you want to replace its value?").format(
					name=existing.name
				),
				# Translators: title of a question about replacing the value of a secret.
				_("Replace value"),
			):
				self.nameCtrl.SetFocus()
				return False
			self.name = existing.name
			self.replaced = True
		return super().onOk()


# ---------------------------------------------------------------------------
# Linking another application's credential
# ---------------------------------------------------------------------------
class LinkDialog(EditorDialog):
	"""Pick a credential of another application and give it a name for workflows."""

	def __init__(self, parent: wx.Window, credentials: list, taken: list):
		self.name = ""
		self._credentials = credentials
		self._taken = taken
		self._labels = [self._labelOf(credential) for credential in credentials]
		self._shown: list = []
		self._suggested = ""
		# Translators: title of the dialog for using a credential that another application saved.
		super().__init__(parent, _("Link a credential from another app"))
		self.Bind(wx.EVT_CHAR_HOOK, self._onCharHook)

	@staticmethod
	def _labelOf(credential) -> str:
		if not credential.user:
			return credential.target
		# Translators: a saved credential in a list. {name} is its name and {user} the user name stored with it.
		return _("{name}, user {user}").format(name=credential.target, user=credential.user)

	def makeContent(self, sHelper):
		# Translators: the label of the field that filters the list of saved credentials.
		self.filterCtrl = sHelper.addLabeledControl(_("&Filter"), wx.TextCtrl, size=(300, -1))
		self.filterCtrl.Bind(wx.EVT_TEXT, lambda evt: self._fillList())
		self.credentialList = sHelper.addLabeledControl(
			# Translators: the label of the list of credentials that other applications saved.
			_("&Credentials"),
			wx.ListBox,
			size=_LIST_SIZE,
		)
		self.credentialList.Bind(wx.EVT_LISTBOX, lambda evt: self._suggestName())
		# Translators: the label of the field for the name of a linked credential.
		self.nameCtrl = sHelper.addLabeledControl(_("&Name to use in workflows"), wx.TextCtrl, size=_FIELD_SIZE)
		self._fillList()

	def initialFocus(self):
		return self.filterCtrl

	def _selected(self):
		index = self.credentialList.GetSelection()
		return self._shown[index] if index != wx.NOT_FOUND else None

	def _fillList(self) -> None:
		"""Show the credentials that match the filter, keeping the selected one if possible."""
		selected = self._selected()
		query = search_key(self.filterCtrl.GetValue().strip())
		matches = [pair for pair in zip(self._credentials, self._labels, strict=True) if query in search_key(pair[1])]
		self._shown = [credential for credential, _label in matches]
		self.credentialList.Set([label for _credential, label in matches])
		if matches:
			self.credentialList.SetSelection(self._shown.index(selected) if selected in self._shown else 0)
		self._suggestName()

	def _suggestName(self) -> None:
		"""Suggest a name for the selected credential, unless the user has typed one."""
		if self.nameCtrl.GetValue() != self._suggested:
			return
		credential = self._selected()
		self._suggested = secret_store.suggest_link_name(credential.target, self._taken) if credential else ""
		self.nameCtrl.ChangeValue(self._suggested)

	def _onCharHook(self, evt):
		"""Enter in the filter goes to the matches instead of accepting the first one."""
		if not is_enter(evt) or wx.Window.FindFocus() is not self.filterCtrl:
			evt.Skip()
		elif self._shown:
			self.credentialList.SetFocus()
		else:
			self._announceNoMatch()

	@staticmethod
	def _announceNoMatch() -> None:
		# Translators: spoken when no saved credential matches the filter.
		announce(_("No matching credentials"))

	def onOk(self) -> bool:
		credential = self._selected()
		if credential is None:
			self._announceNoMatch()
			self.filterCtrl.SetFocus()
			return False
		try:
			name = secret_store.clean_name(self.nameCtrl.GetValue())
			if secret_store.find(name) is not None:
				# Translators: error when the name chosen for a linked credential already exists.
				raise SecretError(_("There is already a secret named {name}. Choose another name.").format(name=name))
		except SecretError as e:
			return self.reject(str(e), self.nameCtrl)
		try:
			secret_store.check_linkable(credential.target)
			if not self._confirmLink(name, credential):
				self.credentialList.SetFocus()
				return False
			secret_store.link_secret(name, credential.target)
		except SecretError as e:
			return self.reject(str(e), self.credentialList)
		self.name = name
		return True

	def _confirmLink(self, name: str, credential) -> bool:
		return confirm(
			self,
			_(
				# Translators: asked before linking a credential of another application. {credential} is its name
				# there, and {name} the short name for workflows.
				"Every workflow will be able to use {credential} through the name {name}, including workflows "
				"you import later. A workflow could also send it to someone else. Do you want to link it?"
			).format(credential=credential.target, name=name),
			# Translators: title of the question before linking a credential of another application.
			_("Link credential"),
		)


# ---------------------------------------------------------------------------
# The list of secrets
# ---------------------------------------------------------------------------
class SecretsDialog(EditorDialog):
	"""The user's secrets and the commands on them, which all work at once.

	``store`` is the manager's working copy, to say which workflows use a secret. Raises
	SecretError if the secrets cannot be listed.
	"""

	dismissButtons = wx.CLOSE

	def __init__(self, parent: wx.Window, store: Store):
		self._store = store
		self._secrets = secret_store.list_secrets()
		# Translators: title of the dialog for managing secrets.
		super().__init__(parent, _("Secrets"))
		self.Bind(wx.EVT_CHAR_HOOK, self._onCharHook)

	def makeContent(self, sHelper):
		self.addText(
			sHelper,
			_(
				# Translators: an explanation in the dialog for secrets. "Cancel" is a button of the manager.
				"Secrets are passwords and keys that workflows use by name. Changes here are saved at once, "
				"even if you later close the manager with Cancel."
			),
		)
		# Translators: the label of the list of secrets.
		self._list = sHelper.addLabeledControl(_("&Secrets"), wx.ListBox, size=_LIST_SIZE)
		self._list.Bind(wx.EVT_LISTBOX, lambda evt: self._updateButtons())
		buttons = guiHelper.ButtonHelper(wx.HORIZONTAL)
		# Translators: a button in the dialog for secrets.
		self._addButton = buttons.addButton(self.body, label=_("&Add..."))
		# Translators: a button in the dialog for secrets: changes the value of the selected one.
		self._replaceButton = buttons.addButton(self.body, label=_("Re&place value..."))
		# Translators: a button in the dialog for secrets: uses a credential that another application saved.
		self._linkButton = buttons.addButton(self.body, label=_("&Link a credential from another app..."))
		# Translators: a button in the dialog for secrets: removes the selected one.
		self._removeButton = buttons.addButton(self.body, label=_("&Remove"))
		self._addButton.Bind(wx.EVT_BUTTON, self.onAdd)
		self._replaceButton.Bind(wx.EVT_BUTTON, self.onReplace)
		self._linkButton.Bind(wx.EVT_BUTTON, self.onLink)
		self._removeButton.Bind(wx.EVT_BUTTON, self.onRemove)
		sHelper.addItem(buttons)
		self._fillList()

	def initialFocus(self):
		return self._list if self._secrets else self._addButton

	def _selected(self) -> Optional[Secret]:
		index = self._list.GetSelection()
		return self._secrets[index] if index != wx.NOT_FOUND else None

	def _fillList(self, index: int = 0) -> None:
		self._list.Set([_secret_label(secret) for secret in self._secrets])
		if self._secrets:
			self._list.SetSelection(min(index, len(self._secrets) - 1))
		self._updateButtons()

	def _updateButtons(self) -> None:
		secret = self._selected()
		self._replaceButton.Enable(secret is not None and not secret.target)
		self._removeButton.Enable(secret is not None)

	def _reload(self, select: str = "", index: int = 0) -> None:
		"""Show what is stored now. Selects the secret named ``select``, or else the one at
		``index``."""
		try:
			self._secrets = secret_store.list_secrets()
		except SecretError as e:
			show_error(self, str(e))
		else:
			keys = [name_key(secret.name) for secret in self._secrets]
			self._fillList(keys.index(name_key(select)) if name_key(select) in keys else index)
		self.initialFocus().SetFocus()

	def _onCharHook(self, evt):
		"""Enter and Delete act on the selected secret."""
		if wx.Window.FindFocus() is not self._list:
			evt.Skip()
		elif is_enter(evt):
			self.onReplace(evt)
		elif evt.GetKeyCode() == wx.WXK_DELETE:
			self.onRemove(evt)
		else:
			evt.Skip()

	def onAdd(self, evt):
		dialog = AddSecretDialog(self)
		if not dialog.run():
			return
		self._reload(select=dialog.name)
		if dialog.replaced:
			self._announceReplaced(dialog.name)
		else:
			# Translators: spoken after storing a new secret.
			announce_after_focus(_("Added {name}").format(name=dialog.name))

	@staticmethod
	def _announceReplaced(name: str) -> None:
		# Translators: spoken after storing another value for a secret.
		announce_after_focus(_("Replaced the value of {name}").format(name=name))

	def onReplace(self, evt):
		secret = self._selected()
		if secret is None:
			return
		if secret.target:
			# Translators: spoken when the user presses Enter on a linked secret.
			announce(_("This secret is a link. Its value can only be changed in the other app."))
			return
		if SecretValueDialog(self, secret.name, secret_store.set_secret).run():
			self._reload(select=secret.name)
			self._announceReplaced(secret.name)

	def onLink(self, evt):
		try:
			credentials = secret_store.list_linkable()
		except SecretError as e:
			show_error(self, str(e))
			return
		if not credentials:
			show_info(
				self,
				# Translators: shown when there is nothing that could be linked as a secret.
				_("No other app has saved a credential in Windows that could be linked."),
				# Translators: title of the dialog for using a credential that another application saved.
				_("Link a credential from another app"),
			)
			return
		dialog = LinkDialog(self, credentials, [secret.name for secret in self._secrets])
		if dialog.run():
			self._reload(select=dialog.name)
			# Translators: spoken after linking a credential of another application.
			announce_after_focus(_("Linked {name}").format(name=dialog.name))

	def onRemove(self, evt):
		secret = self._selected()
		if secret is None:
			return
		index = self._list.GetSelection()
		# Translators: title of the question before removing a secret.
		if not confirm(self, self._removalQuestion(secret), _("Remove secret")):
			return
		try:
			secret_store.remove_secret(secret.name)
		except SecretError as e:
			show_error(self, str(e))
			return
		self._reload(index=index)
		# Translators: spoken after removing a secret.
		announce_after_focus(_("Removed {name}").format(name=secret.name))

	def _removalQuestion(self, secret: Secret) -> str:
		if secret.target:
			parts = [
				_(
					# Translators: asked before removing a link to a credential of another application.
					"Remove the link {name}? The credential {credential} of the other app stays."
				).format(name=secret.name, credential=secret.target),
			]
		else:
			# Translators: asked before removing a secret.
			parts = [_("Remove the secret {name}? Its value will be deleted.").format(name=secret.name)]
		users = [workflow_path(category, workflow) for category, workflow in secret_users(self._store, secret.name)]
		if users:
			warning = ngettext(
				# Translators: added to the question about removing a secret. A list of workflows follows on the next
				# lines.
				"This workflow uses it and will not work without it:",
				"These workflows use it and will not work without it:",
				len(users),
			)
			parts.append(warning + "\n" + name_list(users))
		services = [service_name(service) for service in users_of_secret(self._store.services, secret.name)]
		if services:
			warning = ngettext(
				# Translators: added to the question about removing a secret. A list of services follows on the next
				# lines. "Services" is a command in the manager.
				"It is the key of this service in the Services window:",
				"It is the key of these services in the Services window:",
				len(services),
			)
			parts.append(warning + "\n" + name_list(services))
		return "\n\n".join(parts)


# ---------------------------------------------------------------------------
# Import
# ---------------------------------------------------------------------------
class MissingSecretsDialog(EditorDialog):
	"""What to do about the secrets that imported workflows need and the user does not have.

	Values are stored on OK, all of them or none. ``stored`` then lists the names of these
	secrets, ``replacements`` maps the name_key of a missing secret to the name of the one to
	use instead, and ``unresolved`` lists those left for later.

	They are not kept until the manager saves: without them "Run now" would fail, and changes
	in the Secrets window are stored at once too. The dialog says so.
	"""

	def __init__(self, parent: wx.Window, title: str, missing: list, existing: list):
		self._missing = missing
		self._existing = existing
		self._values: dict = {}  # missing name -> value typed for it
		self._instead: dict = {}  # missing name -> name of the secret to use
		self.stored: list = []
		self.replacements: dict = {}
		self.unresolved: list = []
		super().__init__(parent, title)
		self.Bind(wx.EVT_CHAR_HOOK, self._onCharHook)

	def makeContent(self, sHelper):
		self.addText(
			sHelper,
			_(
				# Translators: an explanation when importing workflows. "More" and "Secrets" are commands of the
				# manager.
				"The workflows use passwords or keys that you have not stored yet. Choose what to do about "
				"each one. You can also add them later with More, Secrets in the manager; until then, the "
				"actions that need them fail."
			),
		)
		self.addText(
			sHelper,
			_(
				# Translators: an explanation when importing workflows. "OK", "Cancel" and "More" are buttons, and
				# "Secrets" is a command in the manager.
				"Values that you add are stored in Windows as soon as you press OK here. They stay there even if "
				"you later close the manager with Cancel. You can remove them with More, Secrets."
			),
		)
		# Translators: the label of the list of secrets that imported workflows need.
		self._list = sHelper.addLabeledControl(_("&Missing secrets"), wx.ListBox, size=_LIST_SIZE)
		self._list.Set([self._labelOf(name) for name in self._missing])
		self._list.SetSelection(0)
		self._list.Bind(wx.EVT_LISTBOX, lambda evt: self._updateButtons())
		buttons = guiHelper.ButtonHelper(wx.HORIZONTAL)
		# Translators: a button when importing workflows: types the value of a missing secret.
		self._valueButton = buttons.addButton(self.body, label=_("&Add value..."))
		# Translators: a button when importing workflows: uses a secret that the user already has.
		self._insteadButton = buttons.addButton(self.body, label=_("&Use an existing secret..."))
		# Translators: a button when importing workflows: does nothing about a missing secret for now.
		self._laterButton = buttons.addButton(self.body, label=_("&Leave for later"))
		self._valueButton.Bind(wx.EVT_BUTTON, self.onAddValue)
		self._insteadButton.Bind(wx.EVT_BUTTON, self.onUseExisting)
		self._laterButton.Bind(wx.EVT_BUTTON, self.onLeave)
		sHelper.addItem(buttons)
		self._updateButtons()

	def initialFocus(self):
		return self._list

	def enteredValues(self):
		return tuple(self._values), tuple(self._instead.items())

	def _labelOf(self, name: str) -> str:
		shown = shorten(name)
		if name in self._values:
			# Translators: a missing secret in a list, after the user typed a value for it.
			return _("{name}: value added").format(name=shown)
		if name in self._instead:
			# Translators: a missing secret in a list. {other} is the secret that will be used instead.
			return _("{name}: use {other} instead").format(name=shown, other=self._instead[name])
		# Translators: a missing secret in a list, while the user has not done anything about it.
		return _("{name}: left for later").format(name=shown)

	def _selected(self) -> str:
		return self._missing[self._list.GetSelection()]

	def _updateButtons(self) -> None:
		name = self._selected()
		self._insteadButton.Enable(bool(self._existing))
		self._laterButton.Enable(name in self._values or name in self._instead)

	def _showChoice(self) -> None:
		"""Show, and report, what was chosen for the selected secret."""
		index = self._list.GetSelection()
		label = self._labelOf(self._missing[index])
		self._list.SetFocus()  # before its button may be disabled
		self._list.SetString(index, label)
		self._list.SetSelection(index)
		self._updateButtons()
		announce_after_focus(label)

	def _onCharHook(self, evt):
		"""Enter in the list does something about the secret; OK is for all of them."""
		if is_enter(evt) and wx.Window.FindFocus() is self._list:
			self.onAddValue(evt)
		else:
			evt.Skip()

	def _keepValue(self, name: str, value: str) -> None:
		secret_store.check_value(value)
		self._values[name] = value
		self._instead.pop(name, None)

	def onAddValue(self, evt):
		if SecretValueDialog(self, self._selected(), self._keepValue).run():
			self._showChoice()

	def onUseExisting(self, evt):
		name = self._selected()
		index = PickDialog.ask(
			self,
			# Translators: title of the dialog for choosing a secret to use in place of {name}.
			_("Use instead of {name}").format(name=shorten(name)),
			# Translators: the label of the list of the user's secrets.
			_("&Secrets"),
			[_secret_label(secret) for secret in self._existing],
		)
		if index is not None:
			self._instead[name] = self._existing[index].name
			self._values.pop(name, None)
			self._showChoice()

	def onLeave(self, evt):
		self._values.pop(self._selected(), None)
		self._instead.pop(self._selected(), None)
		self._showChoice()

	def onOk(self) -> bool:
		try:
			secret_store.add_secrets(self._values)
		except secret_store.AddError as e:
			self._list.SetSelection(self._missing.index(e.name))
			self._updateButtons()
			return self.reject(str(e), self._list)
		self.stored = list(self._values)
		self.replacements = {name_key(name): other for name, other in self._instead.items()}
		self.unresolved = [name for name in self._missing if name not in self._values and name not in self._instead]
		return True


@dataclass
class SettledSecrets:
	"""What was decided about the secrets of imported workflows."""

	#: How many secrets the workflows still need.
	missing: int = 0
	#: The names of the secrets that were stored for them.
	stored: list = field(default_factory=list)


def settle_imported_secrets(
	parent: wx.Window, workflows: list, store: Store, title: str
) -> Optional[SettledSecrets]:
	"""Let the user decide about the secrets of ``workflows``, and about the workflows in
	``store`` that they run, before they are added to ``store``.

	Returns None if the user does not want the workflows after all. Raises SecretError if the
	user's own secrets cannot be listed, as nobody could tell then which of them the
	workflows would use. After an exception nothing stays stored.
	"""
	# These have the user's own secrets in them, and do for the new workflows what they do.
	existing = run_by(store, workflows)
	everything = workflows + [workflow for _category, workflow in existing]
	secrets = secret_store.list_secrets() if secret_names(everything) else []
	used, _unused = transfer.match_secrets(everything, secrets)
	if (used or existing) and not confirm_names(parent, _reach_question(existing, used), title):
		return None
	_used, missing = transfer.match_secrets(workflows, secrets)
	if not missing:
		return SettledSecrets()
	dialog = MissingSecretsDialog(parent, title, missing, secrets)
	if not dialog.run():
		return None
	try:
		kept = transfer.rename_secrets(workflows, dialog.replacements)
		if kept:
			_report_kept(parent, kept, title)
	except Exception:
		secret_store.delete_added(dialog.stored)
		raise
	return SettledSecrets(len(dialog.unresolved) + len(kept), dialog.stored)


def _reach_question(existing: list, used: list) -> list:
	"""The question about what imported workflows can reach: workflows that the user already
	has, as ``(category, workflow)`` pairs, and Secrets."""
	parts: list = []
	if existing:
		heading = ngettext(
			# Translators: asked when importing workflows. The name of a workflow follows.
			"The imported workflows run a workflow that you already have:",
			"The imported workflows run {n} workflows that you already have:",
			len(existing),
		).format(n=len(existing))
		parts.append(NameList(heading, [workflow_path(category, workflow) for category, workflow in existing]))
	if used:
		heading = ngettext(
			# Translators: asked when importing workflows. The name of a secret follows.
			"The imported workflows use a secret that you already have, themselves or through other workflows:",
			"The imported workflows use {n} secrets that you already have, themselves or through other workflows:",
			len(used),
		).format(n=len(used))
		parts.append(NameList(heading, [_secret_label(secret) for secret in used]))
		parts.append(
			ngettext(
				# Translators: asked when importing workflows that use secrets which the user already has.
				"They could change it or send it to someone. Do you want to add the workflows anyway?",
				"They could change them or send them to someone. Do you want to add the workflows anyway?",
				len(used),
			),
		)
	else:
		# Translators: the question at the end of a message about workflows that are being imported.
		parts.append(_("Do you want to add the workflows anyway?"))
	return parts


def _report_kept(parent: wx.Window, names: list, title: str) -> None:
	message = ngettext(
		# Translators: shown when importing workflows. The user chose another secret to use instead of the one
		# named in {names}. "More" and "Secrets" are commands of the manager.
		"A cURL command still uses this secret, because the other name could not be put into the command "
		"safely:\n{names}\n\nChange the command yourself, or add a secret with this name with More, Secrets.",
		"Some cURL commands still use these secrets, because the other names could not be put into the "
		"commands safely:\n{names}\n\nChange the commands yourself, or add secrets with these names with "
		"More, Secrets.",
		len(names),
	).format(names=name_list(names))
	show_info(parent, message, title)
