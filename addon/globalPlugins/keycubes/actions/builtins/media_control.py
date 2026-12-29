# -*- coding: UTF-8 -*-
# Keycubes - built-in action: volume / media control.

from __future__ import annotations

from ..base import KeycubesAction, Field
from ..registry import register
from ...translation import _
from ._util import unknown_choice


class MediaControlAction(KeycubesAction):
	id = "mediaControl"
	# Translators: the action-picker category for system control actions.
	category = _("System")
	# Translators: display name of the action that controls volume and media playback.
	displayName = _("Volume / media control")
	fields = [
		Field(
			"action",
			# Translators: label of the action-selection field of the Volume / media control action.
			_("&Do"),
			"choice",
			choices=[
				# Translators: media control choice: raise the volume.
				("volumeUp", _("Volume up")),
				# Translators: media control choice: lower the volume.
				("volumeDown", _("Volume down")),
				# Translators: media control choice: toggle mute.
				("mute", _("Toggle mute")),
				# Translators: media control choice: play or pause.
				("playPause", _("Play / pause")),
				# Translators: media control choice: next track.
				("next", _("Next track")),
				# Translators: media control choice: previous track.
				("prev", _("Previous track")),
				# Translators: media control choice: stop playback.
				("stop", _("Stop")),
			],
			default="playPause",
			optional=False,
		),
	]
	summaryTemplate = "{action}"

	def run(self, ctx, params, input):
		import ctypes

		VK = {
			"volumeUp": 0xAF,
			"volumeDown": 0xAE,
			"mute": 0xAD,
			"playPause": 0xB3,
			"next": 0xB0,
			"prev": 0xB1,
			"stop": 0xB2,
		}
		vk = VK.get(params.get("action", "playPause"))
		if vk is None:
			raise unknown_choice(params.get("action"))
		KEYEVENTF_KEYUP = 0x0002
		ctypes.windll.user32.keybd_event(vk, 0, 0, 0)
		ctypes.windll.user32.keybd_event(vk, 0, KEYEVENTF_KEYUP, 0)
		return None


register(MediaControlAction)
