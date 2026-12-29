# -*- coding: UTF-8 -*-
# Keycubes - built-in action: store / read / delete a named secret in the
# secret store (Windows Credential Manager). Reference a secret anywhere as {secret:name}.
#
# To set a secret WITHOUT it living in the workflow file, put "Ask a question" before this
# action and leave the value blank instead of typing it here.
#
# SECURITY: the name is used as it is written, without filling in {placeholders}. An import
# tells the user which of their secrets the workflows use, and it could not do that for a
# name that is only put together while the workflow runs.

from __future__ import annotations

from ..base import Field, FormState, KeycubesAction
from ..registry import register
from ...translation import _

MODES = [
	# Translators: secret mode: store/replace a secret.
	("set", _("Save")),
	# Translators: secret mode: read a secret's value.
	("get", _("Read")),
	# Translators: secret mode: delete a secret.
	("delete", _("Delete")),
]


class SecretAction(KeycubesAction):
	id = "secret"
	# Translators: the action-picker category for security actions.
	category = _("Security")
	# Translators: display name of the secret-store action.
	displayName = _("Secret")
	consumesInput = True
	producesOutput = True
	mainField = "value"
	fields = [
		# Translators: the secret-name field.
		Field("name", _("Secret &name (used as {secret:name})"), "text", optional=False, placeholders=False),
		# Translators: the mode field of the secret action.
		Field("mode", _("&Mode"), "choice", choices=MODES, default="set", optional=False),
		# Translators: the value field for setting a secret. The hint warns against typing the secret there.
		Field("value", _("&Value, kept in the workflow if you type it here"), "text", optional=False),
	]
	# Never the value: the tree and the messages of the manager show the summary.

	# Translators: short description of a Secret action in the list of actions, such as "Read, my-key".
	summaryTemplate = _("{mode}, {name}")

	def form_state(self, values):
		disabled = set() if values.get("mode") == "set" else {"value", "inputFrom"}
		if values.get("mode") != "get":
			disabled.add("outputTo")
		return FormState(disabled=disabled)

	def run(self, ctx, params, input):
		from ... import secret_store

		name = params.get("name", "")
		mode = params.get("mode", "set")
		if mode == "get":
			value = secret_store.get_secret(name)
			ctx.mark_secret(value)
			return value
		if mode == "delete":
			secret_store.delete_own_secret(name)
			return None
		# set
		value = input if input else ctx.interpolate(params.get("value", ""))
		ctx.mark_secret(value)
		secret_store.set_secret(name, value)
		return None


register(SecretAction)
