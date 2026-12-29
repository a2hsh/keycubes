# -*- coding: UTF-8 -*-
# Keycubes - built-in action: run a block, and another one beside it until the first is done.
#
# The work is in ActionContext.run_children.

from __future__ import annotations

from ..base import KeycubesAction
from ..registry import register
from ...translation import _

_MAIN, _MEANWHILE = "do", "meanwhile"


class DoMeanwhileAction(KeycubesAction):
	id = "doMeanwhile"
	# Translators: the action-picker category for flow-control actions.
	category = _("Flow")
	# Translators: display name of the action that runs some actions, and others at the same time.
	displayName = _("Do something meanwhile")
	# Translators: other words by which the search finds the action "Do something meanwhile". Users never see them.
	searchWords = _("progress, at the same time, parallel, background, while waiting, during, reminder")
	blocks = [
		# Translators: the inline block of the action "Do something meanwhile" for what has to be done. The workflow goes on
		# when it is done.
		(_MAIN, _("Do")),
		# Translators: the inline block of the action "Do something meanwhile" for what happens at the same time. It is
		# stopped when the block "Do" is done.
		(_MEANWHILE, _("Meanwhile")),
	]
	runsOneBlock = True
	meanwhileBlock = _MEANWHILE

	def run(self, ctx, params, input):
		ctx.run_children(_MAIN, meanwhile=True)
		return None  # the last result of the block Do stays the previous result


register(DoMeanwhileAction)
