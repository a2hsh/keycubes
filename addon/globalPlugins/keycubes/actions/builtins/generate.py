# -*- coding: UTF-8 -*-
# Keycubes - built-in action: generate values (UUID, random number/password, etc).

from __future__ import annotations

from ..base import Field, FormState, KeycubesAction
from ..registry import register
from ...translation import _
from ._util import unknown_choice

MODES = [
	# Translators: generate mode: a random UUID.
	("uuid", _("UUID")),
	# Translators: generate mode: a random whole number in a range.
	("number", _("Random number")),
	# Translators: generate mode: a random password of a given length.
	("password", _("Random password")),
	# Translators: generate mode: a random true/false.
	("boolean", _("Random true/false")),
	# Translators: generate mode: the current Unix timestamp.
	("unix", _("Current Unix timestamp")),
]


class GenerateAction(KeycubesAction):
	id = "generate"
	# Translators: the action-picker category for data actions.
	category = _("Data")
	# Translators: display name of the generate action.
	displayName = _("Create a random value or ID")
	producesOutput = True
	fields = [
		# Translators: the mode field of the generate action.
		Field("mode", _("&Mode"), "choice", choices=MODES, default="uuid", optional=False),
		# Translators: the minimum field for a random number.
		Field("min", _("M&inimum"), "int", default=1),
		# Translators: the maximum field for a random number.
		Field("max", _("Ma&ximum"), "int", default=100),
		# Translators: the length field for a random password.
		Field("length", _("&Length"), "int", default=16),
	]
	summaryTemplate = "{mode}"

	def form_state(self, values):
		disabled = set()
		mode = values.get("mode")
		if mode != "number":
			disabled.update({"min", "max"})
		if mode != "password":
			disabled.add("length")
		return FormState(disabled=disabled)

	def run(self, ctx, params, input):
		mode = params.get("mode", "uuid")
		if mode == "uuid":
			import uuid

			return str(uuid.uuid4())
		if mode == "number":
			import random

			try:
				lo = int(params.get("min", 1))
				hi = int(params.get("max", 100))
			except (TypeError, ValueError):
				lo, hi = 1, 100
			if lo > hi:
				lo, hi = hi, lo
			return str(random.randint(lo, hi))
		if mode == "password":
			import secrets
			import string

			try:
				length = max(1, int(params.get("length", 16)))
			except (TypeError, ValueError):
				length = 16
			alphabet = string.ascii_letters + string.digits + "!@#$%^&*-_=+"
			return "".join(secrets.choice(alphabet) for _ in range(length))
		if mode == "boolean":
			import secrets

			return "true" if secrets.randbelow(2) else "false"
		if mode == "unix":
			import time

			return str(int(time.time()))
		raise unknown_choice(mode)


register(GenerateAction)
