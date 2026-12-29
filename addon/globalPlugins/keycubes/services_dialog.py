# -*- coding: UTF-8 -*-
# Keycubes - the dialogs for services: managing them, and choosing what an imported workflow uses.
#
# SECURITY: the key of a service goes to its address. A key that is stored already is used for
# another address only after a question that names this address. No key is shown or spoken.

from __future__ import annotations

import copy
from dataclasses import dataclass, field
from typing import Optional

import wx
from gui import guiHelper
from logHandler import log

from . import config, secret_store, services, transfer
from .background import Task
from .dialogs import (
	CheckListDialog,
	EditorDialog,
	PickDialog,
	announce,
	announce_after_focus,
	confirm,
	is_enter,
	literal_label,
	show_error,
	show_info,
	unify_access_keys,
)
from .model import Service, Store
from .outline import name_list, service_users, workflow_path
from .secret_store import SecretError, name_key
from .secrets_dialog import LinkDialog
from .service_models import known_models, load_models
from .services import KINDS, Capability, ServiceError, ServiceKind, capabilities, display_name, kind_of, shown_address
from .translation import _, join_list, ngettext

_LIST_SIZE = (500, 200)
_FIELD_SIZE = (400, -1)
_STATUS_WIDTH = 400


class _ModelField:
	"""The model that a service uses for one capability, with suggestions from the service."""

	def __init__(self, dialog: "ServiceDialog", sHelper, capability: Capability) -> None:
		self.capability = capability
		self._dialog = dialog
		self._task: Optional[Task] = None
		self._failed_for = ""  # the address whose list could not be loaded
		self.panel = wx.Panel(dialog.body)
		helper = guiHelper.BoxSizerHelper(self.panel, orientation=wx.VERTICAL)
		self.control = helper.addLabeledControl(self._label(alone=True), wx.ComboBox, size=_FIELD_SIZE)
		self.control.Bind(wx.EVT_SET_FOCUS, self._onFocus)
		# Translators: a check box: whether a list of AI models also has those for other purposes, such as making
		# pictures.
		self.showAll = helper.addItem(wx.CheckBox(self.panel, label=_("Show all m&odels")))
		self.showAll.Bind(wx.EVT_CHECKBOX, lambda evt: self.fill())
		self.panel.SetSizer(helper.sizer)
		sHelper.addItem(self.panel, flag=wx.EXPAND)

	def _label(self, alone: bool) -> str:
		if alone:
			# Translators: the label of the field for the AI model that a service uses.
			return _("&Model")
		# Translators: the label of the field for the AI model of a service that can do several things. {use} is one
		# of them, such as "asking AI".
		return _("&Model for {use}").format(use=literal_label(self.capability.label))

	def applyTo(self, kind: ServiceKind) -> None:
		"""Show only what a service of this kind has."""
		self.panel.Show(services.offers(kind, self.capability.id))
		self.control.GetPrevSibling().SetLabel(self._label(alone=len(kind.capabilities) == 1))
		self.showAll.Show(kind.list_models is not None and kind._sortsModels)

	def cancel(self) -> None:
		if self._task is not None:
			self._task.cancel()
			self._task = None

	def _onFocus(self, evt) -> None:
		evt.Skip()
		self.load()

	def load(self) -> None:
		"""Ask the service for its models, unless they are known or on their way. The list is not
		needed to go on, so nothing waits for it."""
		dialog, capability = self._dialog, self.capability.id
		kind = dialog.kind
		if kind.list_models is None or self._task is not None:
			return
		try:
			address = services.clean_address(dialog.addressCtrl.GetValue())
		except ServiceError:
			return
		if known_models(address, capability) is not None:
			self.fill()
			return
		if address == self._failed_for or not dialog.mayAsk(address):
			return
		read_key = dialog.keyReader()

		def finished(_names, error) -> None:
			self._task = None
			if error is None:
				self.fill(announceCount=True)
				return
			self._failed_for = address
			# Translators: spoken when the list of AI models that a service offers could not be loaded. {error} is a
			# sentence about the reason.
			announce(_("There is no list of models: {error} You can type the name.").format(error=_error_text(error)))

		self._task = Task(
			lambda task: load_models(task, kind, services.connection(kind, address, read_key()), capability),
			finished,
		)

	def keyChanged(self) -> None:
		self._failed_for = ""

	def fill(self, announceCount: bool = False) -> None:
		"""Offer the models that are known, without changing what is in the field."""
		try:
			address = services.clean_address(self._dialog.addressCtrl.GetValue())
		except ServiceError:
			return
		names = known_models(address, self.capability.id)
		if names is None:
			return
		shown = names.suited + (names.others if self.showAll.GetValue() or not names.suited else [])
		if shown != self.control.GetItems():
			text, selection = self.control.GetValue(), self.control.GetTextSelection()
			self.control.SetItems(shown)
			self.control.ChangeValue(text)
			self.control.SetTextSelection(*selection)
		if announceCount and wx.Window.FindFocus() is self.control:
			announce(
				ngettext(
					# Translators: spoken in the field for an AI model when the list of models has arrived.
					"{n} model in the list",
					"{n} models in the list",
					len(shown),
				).format(n=len(shown))
			)


def _error_text(error: Exception) -> str:
	if isinstance(error, (RuntimeError, ServiceError, SecretError)):
		text = str(error)
		return text if text.endswith((".", "!", "?", "...")) else text + "."
	log.error("Keycubes: a request to a service failed: %s" % type(error).__name__)
	# Translators: error when a service could not be reached for an unknown reason.
	return _("Something went wrong.")


class ServiceDialog(EditorDialog):
	"""Sets up one service. ``store`` is the manager's working copy.

	With OK, ``service`` gets the values, and a key that the user typed is stored in Windows at
	once. ``stored`` is then the name of the secret if it is a new one.

	``capability`` is the id of what the service must be able to do, if that matters.

	The kinds and what they can do are those of the moment when the dialog opens: other add-ons can
	add and remove kinds at any time.
	"""

	def __init__(self, parent: wx.Window, service: Service, store: Store, title: str, capability: str = ""):
		self.service = service
		self._store = store
		self.stored = ""
		self._secrets = secret_store.list_secrets()
		self._kinds = services.kinds_for(capability) if capability else list(KINDS.values())
		self._suggested: dict = {}  # control -> the text that came from the kind
		self._agreed: set = set()  # what the user has agreed to: (secret, address), and addresses without encryption
		self._test: Optional[Task] = None
		super().__init__(parent, title)

	# -- controls ---------------------------------------------------------------
	def makeContent(self, sHelper):
		self.kindCtrl = sHelper.addLabeledControl(
			# Translators: the label of the list of kinds of services, such as Google Gemini and Ollama.
			_("&Kind of service"),
			wx.Choice,
			choices=[kind.displayName for kind in self._kinds],
		)
		self.kindCtrl.SetSelection(next((i for i, k in enumerate(self._kinds) if k.id == self.service.kind), 0))
		self.kindCtrl.Bind(wx.EVT_CHOICE, self._onKind)
		# Translators: the label of the field for the name of a service.
		self.nameCtrl = sHelper.addLabeledControl(_("&Name"), wx.TextCtrl, size=_FIELD_SIZE)
		self.nameCtrl.SetValue(self.service.name)
		# Translators: the label of the field for the web address of a service.
		self.addressCtrl = sHelper.addLabeledControl(_("&Address"), wx.TextCtrl, size=_FIELD_SIZE)
		self.addressCtrl.SetValue(self.service.address)
		# Translators: the label of the choice of which key a service gets.
		self.keyCtrl = sHelper.addLabeledControl(_("K&ey"), wx.Choice, size=_FIELD_SIZE)
		self.keyCtrl.Bind(wx.EVT_CHOICE, self._onKey)
		self.typedCtrl = sHelper.addLabeledControl(
			# Translators: the label of the password field for the key of a service.
			_("&Type or paste the key"),
			wx.TextCtrl,
			style=wx.TE_PASSWORD,
			size=_FIELD_SIZE,
		)
		self.typedCtrl.Bind(wx.EVT_TEXT, self._onTypedKey)
		buttons = guiHelper.ButtonHelper(wx.HORIZONTAL)
		# Translators: a button: uses a key that another application saved in Windows.
		self.linkButton = buttons.addButton(self.body, label=_("&Link a key from another app..."))
		self.linkButton.Bind(wx.EVT_BUTTON, self._onLink)
		sHelper.addItem(buttons)
		self._models = [_ModelField(self, sHelper, c) for c in capabilities().values() if c.hasModels]
		for shown in self._models:
			shown.control.SetValue(self.service.models.get(shown.capability.id, ""))
		self._status = sHelper.addItem(wx.StaticText(self.body))
		self._status.Hide()
		buttons = guiHelper.ButtonHelper(wx.HORIZONTAL)
		# Translators: a button that tries out whether a service works.
		self.testButton = buttons.addButton(self.body, label=_("Te&st"))
		self.testButton.Bind(wx.EVT_BUTTON, self._onTest)
		sHelper.addItem(buttons)
		self._fillKeys(self.service.key, typing=not self.service.key and self.kind.needsKey)
		self._applyKind()

	def initialFocus(self):
		return self.kindCtrl

	@property
	def kind(self) -> ServiceKind:
		return self._kinds[self.kindCtrl.GetSelection()]

	@property
	def _others(self) -> list:
		"""The other services. A workflow can add one while this dialog is open."""
		return [other for other in self._store.services if other is not self.service]

	def _onKind(self, evt) -> None:
		if not self.service.key:
			self._fillKeys("", typing=self.kind.needsKey)
		self._applyKind()
		unify_access_keys(self)  # the labels of the models may be others now
		self.fitToScreen()

	def _applyKind(self) -> None:
		"""Fill in what is usual for the kind, except where the user has typed something else."""
		kind = self.kind
		texts = [(self.nameCtrl, services.free_name(kind.displayName, self._others)), (self.addressCtrl, kind.address)]
		for shown in self._models:
			shown.applyTo(kind)
			texts.append((shown.control, kind.defaultModels.get(shown.capability.id, "")))
		usual = services.usual_texts() | {""}
		for control, text in texts:
			current = control.GetValue().strip()
			if current in usual or current == self._suggested.get(control):
				control.ChangeValue(text)
				self._suggested[control] = text
		self.testButton.Enable(kind.test is not None)

	# -- the key ----------------------------------------------------------------
	def _fillKeys(self, chosen: str, typing: bool = False) -> None:
		"""Offer to type a key, to use none, and the secrets the user has."""
		linked = {secret.name for secret in self._secrets if secret.target}
		self._keys = [None, ""] + [secret.name for secret in self._secrets]
		if chosen and name_key(chosen) not in [name_key(key) for key in self._keys if key]:
			self._keys.append(chosen)  # its secret was removed; choosing another key instead is up to the user
		labels = [
			# Translators: a choice for the key of a service: the user types it in the next field.
			_("Type a new key"),
			# Translators: a choice for the key of a service.
			_("No key"),
			*(
				# Translators: a choice for the key of a service: one that another application has saved in Windows.
				_("Saved key: {name} (linked)").format(name=name)
				if name in linked
				# Translators: a choice for the key of a service: one that is saved already, as one of the user's secrets.
				else _("Saved key: {name}").format(name=name)
				for name in self._keys[2:]
			),
		]
		self.keyCtrl.Set(labels)
		index = next((i for i, key in enumerate(self._keys) if key and name_key(key) == name_key(chosen)), 1)
		self.keyCtrl.SetSelection(0 if typing else index)
		self._updateKey()

	@property
	def typesKey(self) -> bool:
		return self._keys[self.keyCtrl.GetSelection()] is None

	@property
	def typedKey(self) -> str:
		return self.typedCtrl.GetValue().strip()

	def _updateKey(self) -> None:
		self.typedCtrl.Enable(self.typesKey)

	def _onKey(self, evt) -> None:
		self._updateKey()
		self._keyChanged()

	def _onTypedKey(self, evt) -> None:
		self._keyChanged()

	def _keyChanged(self) -> None:
		for shown in self._models:
			shown.keyChanged()

	def keyReader(self):
		"""A function for a background task that returns the key as it is chosen now."""
		if self.typesKey:
			typed = self.typedKey
			return lambda: typed
		secret = self._secret
		return lambda: services.read_key(secret)

	def _onLink(self, evt) -> None:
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
			self._secrets = secret_store.list_secrets()
			self._fillKeys(dialog.name)
			self._keyChanged()
			self.keyCtrl.SetFocus()

	@property
	def _secret(self) -> str:
		"""The name of the chosen secret, or "" if the user types the key or uses none."""
		return self._keys[self.keyCtrl.GetSelection()] or ""

	def _needsQuestion(self, address: str) -> bool:
		"""Whether the chosen key is stored already and has not been used for this address."""
		secret = self._secret
		return (
			bool(secret)
			and (secret, address) not in self._agreed
			and services.is_new_address_for_key(self._store, secret, address)
		)

	def _needsWarning(self, address: str) -> bool:
		"""Whether a key would be sent without encryption, and the user has not agreed to that."""
		is_old = self._secret == self.service.key and address == self.service.address
		sends_key = self.typesKey or bool(self._secret) and not is_old
		return sends_key and address not in self._agreed and services.is_readable_on_the_way(address)

	def mayAsk(self, address: str) -> bool:
		"""Whether the service can be asked for something without the user having said so: not
		before a key is typed, not if a stored key would go to a new address, and not without
		encryption."""
		return (
			not (self.typesKey and not self.typedKey)
			and not self._needsQuestion(address)
			and not self._needsWarning(address)
		)

	def _agreesToSendKey(self, address: str) -> bool:
		"""Ask before a key is sent without encryption, and before a stored key goes to an address that it
		has not been used for."""
		if self._needsWarning(address):
			if not confirm(
				self,
				_(
					# Translators: asked before a key is used for a service. {address} is its web address.
					"This address starts with http://, so the connection is not encrypted:\n{address}\n\nOthers in "
					"the network could read your key and the texts you send. Do you want to use the address anyway?"
				).format(address=address),
				# Translators: title of a question before a key is sent to a service without encryption.
				_("No encryption"),
			):
				return False
			self._agreed.add(address)
		if not self._needsQuestion(address):
			return True
		agreed = confirm(
			self,
			_(
				# Translators: asked before a key that is stored already is used for a service. {name} is the name of the
				# key, and {address} the web address of the service.
				"Your saved key {name} will be sent to this address:\n{address}\n\nWhoever runs it can then use the key. "
				"Do you trust this address with it?"
			).format(name=self._secret, address=address),
			# Translators: title of the question before a stored key is sent to another address.
			_("Send key"),
		)
		if agreed:
			self._agreed.add((self._secret, address))
		return agreed

	# -- test -------------------------------------------------------------------
	def _onTest(self, evt) -> None:
		if self._test is not None:
			# Translators: spoken when the user presses Test while the test of a service is still going on.
			announce(_("Still testing"))
			return
		address = self._checkedAddress()
		if address is None or not self._agreesToSendKey(address):
			return
		kind, read_key = self.kind, self.keyReader()
		models = {shown.capability.id: shown.control.GetValue().strip() for shown in self._models}
		model = models.get(kind.capabilities[0].id, "")

		def work(task) -> None:
			services.call_kind(kind.test, task, services.connection(kind, address, read_key(), model))

		self._test = Task(work, self._onTested)
		# Translators: spoken and shown while a service is being tested.
		self._report(_("Testing..."))

	def _onTested(self, _result, error: Optional[Exception]) -> None:
		self._test = None
		if error is None:
			# Translators: spoken and shown when the test of a service was successful.
			self._report(_("The service works."))
		else:
			self._report(_error_text(error))

	def _report(self, text: str) -> None:
		self._status.SetLabel(literal_label(text))
		self._status.Wrap(self.FromDIP(_STATUS_WIDTH))
		self._status.Show()
		self.fitToScreen()
		announce(text)

	# -- accepting --------------------------------------------------------------
	def _checkedAddress(self) -> Optional[str]:
		try:
			return services.clean_address(self.addressCtrl.GetValue())
		except ServiceError as e:
			self.reject(str(e), self.addressCtrl)
			return None

	def _checkedModels(self) -> Optional[dict]:
		"""The default models; those of capabilities that this dialog does not show are kept."""
		fields = {shown.capability.id for shown in self._models}
		models = {c: model for c, model in self.service.models.items() if c not in fields}
		for shown in self._models:
			if not services.offers(self.kind, shown.capability.id):
				continue
			model = shown.control.GetValue().strip()
			if model:
				models[shown.capability.id] = model
			elif self.kind.list_models is not None:
				# Translators: error when no AI model is chosen for a service.
				self.reject(_("Choose a model, or type its name."), shown.control)
				return None
		return models

	def onOk(self) -> bool:
		name = services.clean_name(self.nameCtrl.GetValue())
		if not name:
			# Translators: error when a service has no name.
			return self.reject(_("The service needs a name."), self.nameCtrl)
		if services.is_taken(name, self._others):
			return self.reject(
				# Translators: error when the name of a service is used already.
				_("There is already a service named {name}. Choose another name.").format(name=name), self.nameCtrl
			)
		address = self._checkedAddress()
		if address is None:
			return False
		key = self._keys[self.keyCtrl.GetSelection()]
		if key is None and not self.typedKey:
			# Translators: error when the user wants to type the key of a service, but did not. "No key" is a choice in
			# the list Key.
			return self.reject(_("Type the key, or choose No key."), self.typedCtrl)
		models = self._checkedModels()
		if models is None:
			return False
		if not self._agreesToSendKey(address):
			self.keyCtrl.SetFocus()
			return False
		if key is None:
			try:
				key, added = services.store_key(self._store, self.service, name, self.typedKey)
			except SecretError as e:
				return self.reject(str(e), self.typedCtrl)
			self.stored = key if added else ""
		service = self.service
		service.name, service.kind, service.address = name, self.kind.id, address
		service.key, service.models = key, models
		return True

	def onDismissed(self) -> None:
		if self._test is not None:
			self._test.cancel()
		for shown in self._models:
			shown.cancel()


def _add_title() -> str:
	# Translators: title of the dialog for setting up another service.
	return _("Add a service")


def set_up_service(parent: wx.Window, capability: str, service_id: str) -> bool:
	"""Let the user set up the service that an action lacks while its workflow is waiting. It is
	saved at once, also if the manager is open with unsaved changes. Returns False if the user
	does not want to.

	``service_id`` is the id that the action refers to, or "" for the main service. The service
	gets this id, so that everything that refers to it works again.
	"""
	service = Service()
	if service_id:
		service.id = service_id
	# The names in the manager count too, although they may never be saved.
	known = {service.id: service for store in config.all_copies() for service in store.services}
	try:
		dialog = ServiceDialog(parent, service, Store(services=list(known.values())), _add_title(), capability)
	except SecretError as e:
		show_error(parent, str(e))
		return False
	if not dialog.run():
		return False

	def add(store: Store) -> None:
		if all(other.id != service.id for other in store.services):
			store.services.append(copy.deepcopy(service))

	if not config.amend(add):
		# Translators: error when a service that the user has set up could not be written to disk.
		show_error(parent, _("The service could not be saved. It will work until NVDA restarts."))
	return True


# ---------------------------------------------------------------------------
# The list of services
# ---------------------------------------------------------------------------
class ServicesDialog(EditorDialog):
	"""The services in ``store``, the manager's working copy, and the commands on them."""

	dismissButtons = wx.CLOSE

	def __init__(self, parent: wx.Window, store: Store):
		self._store = store
		# Translators: title of the dialog for managing services.
		super().__init__(parent, _("Services"))
		self.Bind(wx.EVT_CHAR_HOOK, self._onCharHook)
		self.Bind(wx.EVT_ACTIVATE, self._onActivate)

	def _onActivate(self, evt) -> None:
		"""A workflow may have added a service while another window was in front."""
		evt.Skip()
		if evt.GetActive() and self._list.GetCount() != len(self._store.services):
			self._fillList(max(self._list.GetSelection(), 0))

	def makeContent(self, sHelper):
		self.addText(
			sHelper,
			_(
				# Translators: an explanation in the dialog for services. "OK" and "Cancel" are buttons of the manager.
				"Actions such as Ask AI use the services that you set up here. Changes are saved with OK in the "
				"manager. A key that you type is stored in Windows at once, even if you later choose Cancel."
			),
		)
		self._mainHint = self.addText(
			sHelper,
			# Translators: an explanation in the dialog for services, if the user has several for the same purpose.
			_("Actions use the main service unless you choose another one in them."),
		)
		# Translators: the label of the list of services.
		self._list = sHelper.addLabeledControl(_("Ser&vices"), wx.ListBox, size=_LIST_SIZE)
		self._list.Bind(wx.EVT_LISTBOX, lambda evt: self._updateButtons())
		buttons = guiHelper.ButtonHelper(wx.HORIZONTAL)
		# Translators: a button in the dialog for services.
		self._addButton = buttons.addButton(self.body, label=_("&Add..."))
		# Translators: a button in the dialog for services: changes the selected one.
		self._editButton = buttons.addButton(self.body, label=_("&Edit..."))
		# Translators: a button in the dialog for services: actions use the selected one unless they name another.
		self._mainButton = buttons.addButton(self.body, label=_("Make this the &main service"))
		# Translators: a button in the dialog for services: removes the selected one.
		self._removeButton = buttons.addButton(self.body, label=_("&Remove"))
		self._addButton.Bind(wx.EVT_BUTTON, self.onAdd)
		self._editButton.Bind(wx.EVT_BUTTON, self.onEdit)
		self._mainButton.Bind(wx.EVT_BUTTON, self.onMakeMain)
		self._removeButton.Bind(wx.EVT_BUTTON, self.onRemove)
		sHelper.addItem(buttons)
		self._fillList()

	def initialFocus(self):
		return self._list if self._store.services else self._addButton

	def hasChanges(self) -> bool:
		return False  # they are in the manager's copy already

	def _choices(self) -> list:
		"""The capabilities for which there are several services. Only then is one of them the main
		service, as far as the user has to know."""
		return [c for c in capabilities().values() if len(services.services_for(self._store, c.id)) > 1]

	def _isMain(self, service: Service, capability: Capability) -> bool:
		return services.default_service(self._store, capability.id) is service

	def _labelOf(self, service: Service) -> str:
		name = display_name(service)
		if kind_of(service) is not None and not services.has_usual_address(service):
			# Translators: a service in a list. {address} is its web address.
			name = _("{name} at {address}").format(name=name, address=shown_address(service))
		uses = [capability.label for capability in self._choices() if self._isMain(service, capability)]
		if not uses:
			return name
		# Translators: a service in a list. {uses} is what actions use it for if no other is chosen, such as "asking AI".
		return _("{name}, main service for {uses}").format(name=name, uses=join_list(uses))

	def _canBeMainFor(self, service: Optional[Service]) -> list:
		"""The capabilities for which this service could become the main one."""
		if service is None:
			return []
		return [c for c in self._choices() if services.can(service, c.id) and not self._isMain(service, c)]

	def _selected(self) -> Optional[Service]:
		index = self._list.GetSelection()
		return self._store.services[index] if index != wx.NOT_FOUND else None

	def _fillList(self, index: int = 0) -> None:
		entries = [self._labelOf(service) for service in self._store.services]
		self._list.Set(entries)
		if entries:
			self._list.SetSelection(min(index, len(entries) - 1))
		explained = bool(self._choices())
		if explained != self._mainHint.IsShown():
			self._mainHint.Show(explained)
			if self.GetSizer() is not None:  # not while the dialog is being built
				self.fitToScreen()
		self._updateButtons()

	def _updateButtons(self) -> None:
		service = self._selected()
		known = service is not None and kind_of(service) is not None
		self._editButton.Enable(known)
		self._mainButton.Enable(bool(self._canBeMainFor(service)))
		self._removeButton.Enable(service is not None)

	def _show(self, index: int, message: str) -> None:
		"""Show the list after a change, and say what has changed."""
		self._fillList(index)
		self.initialFocus().SetFocus()
		announce_after_focus(message)

	def _onCharHook(self, evt):
		"""Enter and Delete act on the selected service."""
		if wx.Window.FindFocus() is not self._list:
			evt.Skip()
		elif is_enter(evt):
			self.onEdit(evt)
		elif evt.GetKeyCode() == wx.WXK_DELETE:
			self.onRemove(evt)
		else:
			evt.Skip()

	def _open(self, service: Service, title: str) -> bool:
		try:
			dialog = ServiceDialog(self, service, self._store, title)
		except SecretError as e:
			show_error(self, str(e))
			return False
		return dialog.run()

	def onAdd(self, evt):
		service = Service()
		if self._open(service, _add_title()):
			self._store.services.append(service)
			# Translators: spoken after setting up a service.
			self._show(len(self._store.services) - 1, _("Added {name}").format(name=display_name(service)))

	def onEdit(self, evt):
		service = self._selected()
		if service is None:
			return
		if kind_of(service) is None:
			# Translators: spoken when the user presses Enter on a service that this version of Keycubes does not know.
			announce(_("This kind of service is not available, so it cannot be changed. It is kept as it is."))
			return
		# Translators: title of the dialog for changing a service. {name} is the service.
		if self._open(service, _("Edit {name}").format(name=display_name(service))):
			# Translators: spoken after changing a service.
			self._show(self._list.GetSelection(), _("Changed {name}").format(name=display_name(service)))

	def onMakeMain(self, evt):
		service = self._selected()
		uses = self._canBeMainFor(service)
		if len(uses) > 1:
			picked = CheckListDialog.ask(
				self,
				# Translators: title of the dialog for choosing what a service is the main service for. {name} is the
				# service.
				_("Make {name} the main service").format(name=display_name(service)),
				# Translators: the label of a list of what a service can be used for.
				_("&For"),
				[use.label for use in uses],
				checked=range(len(uses)),
			)
			uses = [uses[index] for index in picked or []]
		if not uses:
			return
		for use in uses:
			self._store.defaultServices[use.id] = service.id
		self._show(
			self._list.GetSelection(),
			# Translators: spoken after choosing the main service. {uses} is for example "asking AI".
			_("{name} is the main service for {uses}").format(
				name=display_name(service), uses=join_list(use.label for use in uses)
			),
		)

	def onRemove(self, evt):
		service = self._selected()
		if service is None:
			return
		# Translators: title of the question before removing a service.
		if not confirm(self, self._removalQuestion(service), _("Remove service")):
			return
		index = self._list.GetSelection()
		del self._store.services[index]
		for capability in [c for c, chosen in self._store.defaultServices.items() if chosen == service.id]:
			del self._store.defaultServices[capability]
		# Translators: spoken after removing a service.
		self._show(index, _("Removed {name}").format(name=display_name(service)))

	def _removalQuestion(self, service: Service) -> str:
		# Translators: asked before removing a service.
		parts = [_("Remove the service {name}?").format(name=display_name(service))]
		if service.key:
			parts.append(
				# Translators: added to the question about removing a service. "More" and "Secrets" are commands of the
				# manager. {key} is the name of the key.
				_("Its key {key} stays in Windows. You can remove it with More, Secrets.").format(key=service.key)
			)
		users = [workflow_path(category, workflow) for category, workflow in service_users(self._store, service)]
		if users:
			warning = ngettext(
				# Translators: added to the question about removing a service. A list of workflows follows on the next
				# lines.
				"This workflow uses it:",
				"These workflows use it:",
				len(users),
			)
			parts.append(warning + "\n" + name_list(users))
		return "\n\n".join(parts)


# ---------------------------------------------------------------------------
# Import
# ---------------------------------------------------------------------------
@dataclass
class SettledServices:
	"""What was decided about the services of imported workflows."""

	#: The services to add to the store.
	added: list = field(default_factory=list)
	#: The names of the secrets that were stored for them.
	stored: list = field(default_factory=list)


def settle_imported_services(
	parent: wx.Window, chosen: Store, store: Store, title: str
) -> Optional[SettledServices]:
	"""Make the workflows in ``chosen``, a part of an imported file, use services of the user.

	A service with the address of one that the user has is that one. For any other, the user
	decides, after being told the address. Returns None if the user does not want the workflows
	after all. After that, and after an exception, nothing stays stored.
	"""
	settled = SettledServices()
	done = False
	try:
		ids, foreign = transfer.match_services(chosen, store)
		for item in foreign:
			accepted, service_id = _settle(parent, item, store, settled, title)
			if not accepted:
				return None
			if service_id:
				ids[item.file_id] = service_id
		transfer.use_services(chosen, ids)
		done = True
		return settled
	finally:
		if not done:
			secret_store.delete_added(settled.stored)


def _settle(parent: wx.Window, item: transfer.Foreign, store: Store, settled: SettledServices, title: str) -> tuple:
	"""Ask about one service. Returns whether to go on, and the id of the service to use, if any."""
	service = item.service
	own = [s for s in store.services + settled.added if all(services.can(s, c) for c in item.capabilities)]
	choices = [("own", s.id) for s in own]
	# Translators: a choice for a service that imported workflows need: one that the user already has.
	labels = [_("Use my service {name}").format(name=display_name(s)) for s in own]
	kind = kind_of(service)
	if kind is not None and all(services.offers(kind, capability) for capability in item.capabilities):
		choices.append(("add", ""))
		# Translators: a choice for a service that imported workflows need. {address} is its web address.
		labels.append(_("Add it, and send texts and files to {address}").format(address=service.address))
	choices.append(("later", ""))
	# Translators: a choice for a service that imported workflows need. The actions fail until the user chooses one.
	labels.append(_("Decide later. Until then, the actions that need it fail"))
	while True:
		dialog = _ForeignServiceDialog(parent, title, _question(service, store), labels)
		if not dialog.run():
			return False, ""
		what, service_id = choices[dialog.selection]
		if what != "add":
			return True, service_id
		# A name of the user's own must not cover up that this is another service.
		everything = Store(services=store.services + settled.added)
		service.name = services.free_name(services.clean_name(service.name) or kind.displayName, everything.services)
		editor = ServiceDialog(parent, service, everything, _add_title())
		if editor.run():
			if editor.stored:
				settled.stored.append(editor.stored)
			settled.added.append(service)
			return True, service.id


def _question(service: Service, store: Store) -> str:
	name = display_name(service)
	parts = [
		_(
			# Translators: shown when importing workflows that send data to a service which the user does not have. {name}
			# is what the file calls the service, and {address} its web address.
			"The imported workflows send texts and files to the service {name}, at this address:\n{address}"
		).format(name=name, address=service.address)
	]
	kind = kind_of(service)
	same = next((mine for mine in store.services if services.is_taken(mine.name, [service])), None)
	if same is not None:
		parts.append(
			_(
				# Translators: a warning when importing workflows. The service in the file has the name of one that the user
				# has, but is not the same.
				"This is not your service {name}, which has another address:\n{address}"
			).format(name=display_name(same), address=shown_address(same))
		)
	elif kind is not None and kind.address and not services.has_usual_address(service):
		parts.append(
			_(
				# Translators: a warning when importing workflows. {kind} is a kind of service, such as Google Gemini.
				"This is not the usual address of {kind}, which is:\n{address}"
			).format(kind=kind.displayName, address=kind.address)
		)
	return "\n\n".join(parts)


class _ForeignServiceDialog(PickDialog):
	"""Shows an explanation above the list to pick from."""

	def __init__(self, parent: wx.Window, title: str, text: str, labels: list):
		self._text = text
		# Translators: the label of a list of what can be done about a service that imported workflows need.
		super().__init__(parent, title, _("&What to do"), labels)

	def makeContent(self, sHelper):
		self.addText(sHelper, self._text)
		super().makeContent(sHelper)
