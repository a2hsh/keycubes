# -*- coding: UTF-8 -*-
# Keycubes - built-in action: show a Windows notification.

from __future__ import annotations

from ..base import Field, KeycubesAction
from ..registry import register
from ...translation import _

# Keep the most recent notification object alive until the next one, so wx doesn't
# garbage-collect it before Windows finishes rendering the toast.
_pending = []


def _notify(title, message):
	import wx.adv

	note = wx.adv.NotificationMessage(title, message)
	_pending.clear()
	_pending.append(note)
	if not note.Show(timeout=wx.adv.NotificationMessage.Timeout_Auto):
		# Translators: error when Windows did not accept a notification.
		raise RuntimeError(_("The notification could not be shown."))


class NotificationAction(KeycubesAction):
	id = "notification"
	# Translators: the action-picker category for system actions.
	category = _("System")
	# Translators: display name of the show-notification action.
	displayName = _("Show notification")
	consumesInput = True
	mainField = "message"
	fields = [
		# Translators: the message field of the notification action.
		Field("message", _("&Message"), "multiline", optional=False),
		# Translators: the title field of the notification action.
		Field("title", _("&Title"), "text"),
	]
	summaryTemplate = "{message}"

	def run(self, ctx, params, input):
		title = ctx.interpolate(params.get("title", "")) or "Keycubes"
		message = input if input else ctx.interpolate(params.get("message", ""))
		ctx.call_on_main(_notify, title, message)
		return None


register(NotificationAction)
