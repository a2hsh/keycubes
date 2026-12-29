# -*- coding: UTF-8 -*-
# Keycubes - built-in action: run another workflow inline.

from __future__ import annotations

from ..base import KeycubesAction, Field
from ..registry import register
from ...translation import _


class RunSubWorkflowAction(KeycubesAction):
	id = "runSubWorkflow"
	# Translators: display name of the action that runs another workflow.
	displayName = _("Run another workflow")
	# Translators: the action-picker category for flow-control actions.
	category = _("Flow")
	fields = [
		# Translators: the workflow-selection field of the Run another workflow action.
		Field("workflowId", _("&Workflow"), "workflow", optional=False),
	]
	summaryTemplate = "{workflowId}"

	def run(self, ctx, params, input):
		sub = ctx.find_workflow(params.get("workflowId", ""))
		if sub is None:
			# Translators: error spoken when the selected workflow could not be found.
			raise RuntimeError(_("The workflow to run no longer exists."))
		ctx.run_workflow_inline(sub)
		return None


register(RunSubWorkflowAction)
