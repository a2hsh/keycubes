import math

import addonHandler
from globalPlugins.keycubes import api as keycubes

try:
	addonHandler.initTranslation()
except addonHandler.AddonError:
	pass  # The code runs from NVDA's scratchpad, where add-ons have no translations.


class ReadingTime(keycubes.KeycubesAction):
	id = "readingTime.estimate"
	# Translators: the name of an action in Keycubes. It says how long it takes to read a text.
	displayName = _("Reading time")
	# Translators: the group in the list of actions in Keycubes that has the actions of this add-on.
	category = _("Reading time")
	fields = [
		# Translators: the field for the text whose reading time the user wants to know.
		keycubes.Field("text", _("&Text"), "multiline", optional=False),
		# Translators: the field for how many words the user reads in a minute.
		keycubes.Field("speed", _("&Words per minute"), "int", default=200),
	]
	mainField = "text"
	consumesInput = True
	producesOutput = True
	summaryTemplate = "{text}"

	def run(self, ctx, params, input):
		text = input or ctx.interpolate(params["text"])
		if params["speed"] < 1:
			# Translators: the error if the number of words per minute is 0 or less.
			raise ValueError(_("The number of words per minute must be 1 or more."))
		minutes = math.ceil(len(text.split()) / params["speed"])
		# Translators: how long it takes to read a text. {minutes} is a number.
		return ngettext("{minutes} minute", "{minutes} minutes", minutes).format(minutes=minutes)


ACTIONS = [ReadingTime]


def register():
	for action in ACTIONS:
		keycubes.register_action(action)


def unregister():
	for action in ACTIONS:
		keycubes.unregister_action(action)
