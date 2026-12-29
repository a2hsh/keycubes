# -*- coding: UTF-8 -*-
# Keycubes - built-in action: play a tone or a sound file.

from __future__ import annotations

from ... import sounds
from ...translation import _, pgettext
from ..base import Field, FormState, KeycubesAction
from ..registry import register
from ._util import clean_path, empty_field, os_error_text, unknown_choice

_FILE = "file"
SOUNDS = [
	# Translators: a built-in tone, named after what it stands for: two notes, the second one higher.
	("done", pgettext("sound", "Done")),
	# Translators: a built-in tone, named after what it stands for: two low notes, the second one lower.
	("error", pgettext("sound", "Error")),
	# Translators: a built-in tone, named after what it stands for: the same high note three times.
	("attention", pgettext("sound", "Attention")),
	# Translators: a built-in tone, named after what it stands for: one note.
	("start", pgettext("sound", "Start")),
	# Translators: the choice of a sound file instead of a built-in tone. WAV is a type of file.
	(_FILE, _("My own sound file (WAV)")),
]

# How much longer than the sound itself playing it may take, before something must be wrong.
_GRACE_S = 5.0


def _load(sound: str, path: str) -> sounds.Sound:
	if sound != _FILE:
		try:
			return sounds.tone(sound)
		except KeyError:
			raise unknown_choice(sound) from None
	if not path:
		raise empty_field(PlaySoundAction, "path")
	try:
		return sounds.read_file(path)
	except (FileNotFoundError, ValueError):  # ValueError: characters that no path can have
		# Translators: error when the sound file that an action should play does not exist.
		raise RuntimeError(_("The sound file does not exist.")) from None
	except OSError as e:  # also if it is a folder
		raise RuntimeError(
			# Translators: error when a sound file cannot be opened. {reason} comes from Windows.
			_("The sound file could not be opened: {reason}.").format(reason=os_error_text(e))
		) from None


class PlaySoundAction(KeycubesAction):
	id = "playSound"
	# Translators: the action-picker category for text actions.
	category = _("Text")
	# Translators: display name of the action that plays a tone or a sound file.
	displayName = _("Play a sound")
	fields = [
		# Translators: the field of the Play a sound action that chooses a tone or a file.
		Field("sound", _("&Sound"), "choice", choices=SOUNDS, default="done", optional=False),
		# Translators: the field for the user's own sound file in the Play a sound action.
		Field("path", _("&Path of the sound file"), "path"),
	]
	supportsWait = True
	waitsByDefault = False

	def summarize(self, params):
		from ...outline import shorten, unknown_option

		sound = params.get("sound")
		detail = shorten(params.get("path", ""), 60) if sound == _FILE else ""
		return "%s: %s" % (self.displayName, detail or dict(SOUNDS).get(sound) or unknown_option(sound))

	def form_state(self, values):
		return FormState(disabled=set() if values.get("sound") == _FILE else {"path"})

	def run(self, ctx, params, input):
		# File Explorer's "Copy as path" adds quotes.
		path = clean_path(ctx.interpolate(params.get("path", "")))
		sound = _load(params.get("sound", "done"), path)

		def play() -> sounds.Playback:
			playback = ctx._play(sound)
			# The audio device can take so long to open that nobody waits for the result any more.
			if ctx.cancelled and ctx.wait_until_finished:
				playback.stop()
			return playback

		try:
			playback = ctx.call_on_main(play)
		except TimeoutError:  # an OSError as well, but it has a message of its own
			raise
		except OSError:
			raise RuntimeError(
				# Translators: error when Windows cannot play a sound.
				_("The sound could not be played. Check NVDA's audio output device, or try another file.")
			) from None
		if not ctx.wait_until_finished:
			return None
		try:
			ended = ctx.wait_for(playback.done, sound.seconds + _GRACE_S)
		finally:
			if not playback.done.is_set():
				ctx.run_on_main(playback.stop)
		if not ended:
			# Translators: error when a sound does not end, for example because the audio device does not answer.
			raise RuntimeError(_("The sound did not end in time. Check NVDA's audio output device."))
		return None


register(PlaySoundAction)
