# -*- coding: UTF-8 -*-
# Keycubes - built-in action: switch the active configuration profile.

from __future__ import annotations

from ..base import KeycubesAction, Field
from ..registry import register
from ...translation import _, join_list


def _apply_profile(name: str, shown: str) -> None:
	"""Activate a profile. ``shown`` is the name as the user typed it, for an error message: a
	placeholder in it could stand for something private."""
	import config

	# Checked first because NVDA drops the current manual profile before it looks the
	# new one up, so a mistyped name would leave the user in neither.
	if name and name not in config.conf.listProfiles():
		# Translators: error when the named configuration profile does not exist.
		raise ValueError(_("There is no configuration profile named {name}.").format(name=shown))
	config.conf.manualActivateProfile(name or None)


def _names_of_active() -> list[str]:
	"""The profiles that NVDA uses at the moment, apart from the normal configuration."""
	import config

	return [profile.name for profile in config.conf.profiles if profile.name]


class SwitchProfileAction(KeycubesAction):
	id = "switchProfile"
	# Translators: display name of the action that switches the NVDA configuration profile.
	displayName = _("Switch configuration profile")
	# Translators: the action-picker category for NVDA actions.
	category = _("NVDA")
	fields = [
		# Translators: the profile-name field of the Switch configuration profile action.
		Field("profile", _("&Profile name (blank = normal)"), "text"),
	]
	summaryTemplate = "{profile}"

	def run(self, ctx, params, input):
		name = ctx.interpolate(params.get("profile", "")).strip()
		ctx.call_on_main(_apply_profile, name, params.get("profile", ""))
		if name:
			# Translators: announces the configuration profile that was activated.
			ctx.speak(_("Profile {name}").format(name=name))
		elif still_active := ctx.call_on_main(_names_of_active):
			# NVDA has activated them itself, for example for the app with the focus.
			# Translators: announced instead of "Normal configuration" if NVDA still uses configuration profiles that it
			# has activated by itself, such as the one for the current app. {names} are one or several names.
			ctx.speak(_("Profile still active: {names}").format(names=join_list(still_active)))
		else:
			# Translators: announces that no configuration profile is manually active.
			ctx.speak(_("Normal configuration"))
		return None


register(SwitchProfileAction)
