# -*- coding: UTF-8 -*-
# Keycubes - built-in action: run a command of NVDA or of an add-on by name.
#
# Unlike "Press keys" for NVDA, this needs no gesture, and it does not change when
# the user assigns other keys.

from __future__ import annotations

from ... import nvda_commands
from ..base import NVDA_COMMAND, Field, KeycubesAction
from ..registry import register
from ...translation import _

_SPEAK, _SILENT = "speak", "silent"


class NvdaCommandAction(KeycubesAction):
	id = "nvdaCommand"
	# Translators: display name of the action that runs an NVDA command chosen from a list.
	displayName = _("Run an NVDA command")
	# Translators: the action-picker category for NVDA actions.
	category = _("NVDA")
	fields = [
		# Translators: the field that shows the NVDA command an action runs.
		Field("command", _("&Command"), NVDA_COMMAND, optional=False, placeholders=False),
		Field(
			"speech",
			# Translators: a field of the action that runs an NVDA command: whether NVDA speaks.
			_("&Speech"),
			"choice",
			choices=[
				# Translators: a choice for the speech of an NVDA command that a workflow runs.
				(_SPEAK, _("NVDA speaks as usual")),
				# Translators: a choice for the speech of an NVDA command that a workflow runs.
				(_SILENT, _("Silent")),
			],
			default=_SPEAK,
			optional=False,
		),
	]
	producesOutput = True
	summaryTemplate = "{command}"

	def run(self, ctx, params, input):
		command = nvda_commands.parse(params.get("command", ""))
		if command is None:
			# Translators: error when an action that runs an NVDA command does not say which.
			raise ValueError(_("No NVDA command is chosen."))
		recorder = nvda_commands.Recorder(silent=params.get("speech") == _SILENT)
		try:
			ctx.call_on_main(recorder.run, command)
			while not recorder.finished():
				ctx.sleep(0.02)
		finally:
			ctx.call_on_main(recorder.stop)
		return recorder.text


register(NvdaCommandAction)
