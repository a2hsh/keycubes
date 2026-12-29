# -*- coding: UTF-8 -*-
# Keycubes - built-in action: speak/braille a message, optionally in a specific
# language, rate or volume.
#
# Language, rate and volume are applied as PER-UTTERANCE speech commands, which the
# speech manager resets automatically after this phrase - they never change a global
# setting, so an interrupted utterance can never leave the synthesizer in a wrong
# state. (A voice/synth override would be a global change with no safe restore on
# interruption, so it is intentionally not offered; use a language code, which
# auto-selects an appropriate voice.)

from __future__ import annotations

from ..base import KeycubesAction, Field
from ..registry import register
from ...translation import _
from ._speaking import speak_to_end


_AUTOMATIC, _WAIT, _INTERRUPT = "auto", "wait", "interrupt"
_WHEN_SPEAKING = [
	# Translators: what a message does while NVDA is speaking: it interrupts right after a dialog of the
	# workflow has closed, and waits otherwise.
	(_AUTOMATIC, _("Automatic")),
	# Translators: what a message does while NVDA is speaking.
	(_WAIT, _("Wait for NVDA to finish")),
	# Translators: what a message does while NVDA is speaking.
	(_INTERRUPT, _("Interrupt")),
]


def _pct_to_multiplier(text):
	"""'150' -> 1.5, '50' -> 0.5. Blank / '100' / invalid / <=0 -> None (no change)."""
	s = (text or "").strip().rstrip("%").strip()
	if not s:
		return None
	try:
		pct = float(s)
	except ValueError:
		return None
	if pct <= 0:
		return None
	m = pct / 100.0
	return None if m == 1.0 else m


def _styled_speak(text, language, rate, volume, interrupt):
	"""Speak and braille a styled message. Main thread only."""
	import braille
	import config
	from speech import speak
	from speech.commands import LangChangeCommand, RateCommand, VolumeCommand
	from speech.priorities import Spri

	if not text:
		return
	seq = []
	if language:
		seq.append(LangChangeCommand(language))
	mult = _pct_to_multiplier(rate)
	if mult is not None:
		seq.append(RateCommand(multiplier=mult))
	mult = _pct_to_multiplier(volume)
	if mult is not None:
		seq.append(VolumeCommand(multiplier=mult))
	seq.append(text)
	if language:
		seq.append(LangChangeCommand(None))

	# NVDA drops language commands while automatic language switching is off. speak()
	# reads that setting before it returns, so it only has to be on for the call itself.
	# Only NVDA's cache of the setting is changed: assigning the setting would write it
	# into the user's active configuration profile for good.
	speechConf = config.conf["speech"]
	switchOn = bool(language) and not speechConf["autoLanguageSwitching"]
	if switchOn:
		speechConf._cache["autoLanguageSwitching"] = True
	try:
		speak(seq, priority=Spri.NOW if interrupt else Spri.NORMAL)
	finally:
		if switchOn:
			speechConf._cache["autoLanguageSwitching"] = False
	braille.handler.message(text)


class AnnounceAction(KeycubesAction):
	id = "announce"
	# Translators: display name of the action that speaks a message.
	displayName = _("Announce message")
	# Translators: the action-picker category for text actions.
	category = _("Text")
	mainField = "message"
	fields = [
		# Translators: the message an Announce action speaks.
		Field("message", _("&Message"), "multiline", optional=False),
		# Translators: optional language code for an Announce action (blank = current).
		Field("language", _("&Language (such as ar, blank = current)"), "text", more=True),
		# Translators: optional speech rate percentage for an Announce action.
		Field("rate", _("&Rate % (blank = current; 100 = normal)"), "text", more=True),
		# Translators: optional speech volume percentage for an Announce action.
		Field("volume", _("Vol&ume % (blank = current; 100 = normal)"), "text", more=True),
		Field(
			"whenSpeaking",
			# Translators: the choice of what a message does if NVDA is speaking at that moment.
			_("&When NVDA is speaking"),
			"choice",
			choices=_WHEN_SPEAKING,
			default=_AUTOMATIC,
			more=True,
		),
	]
	consumesInput = True
	supportsWait = True
	waitsByDefault = False
	summaryTemplate = "{message}"

	def run(self, ctx, params, input):
		msg = input if input else ctx.interpolate(params.get("message", ""))
		language = ctx.interpolate(params.get("language", "")).strip()
		rate = ctx.interpolate(params.get("rate", "")).strip()
		volume = ctx.interpolate(params.get("volume", "")).strip()
		interrupt = {_WAIT: False, _INTERRUPT: True}.get(params.get("whenSpeaking"))
		if language or rate or volume:
			automatic = ctx._takes_over_speech()
			if interrupt is None:
				interrupt = automatic
			# Styled speech must be built and spoken on the main thread.
			styled = (_styled_speak, msg, language, rate, volume, interrupt)
			if ctx.wait_until_finished:
				speak_to_end(ctx, *styled)
			else:
				ctx.call_on_main(*styled)
		else:
			ctx.speak(msg, interrupt, wait=ctx.wait_until_finished)
		return None


register(AnnounceAction)
