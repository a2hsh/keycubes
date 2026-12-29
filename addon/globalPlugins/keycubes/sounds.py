# -*- coding: UTF-8 -*-
# Keycubes - plays short tones and WAV files through NVDA's own audio output.
#
# nvwave.WavePlayer with the purpose SOUNDS uses the device that is chosen for NVDA, and the volume
# of NVDA's sounds, which can follow the voice. nvwave.playWaveFile would do the same, but it cannot
# say when a file has ended, and the next sound of NVDA cuts it off. The same is true for tones.beep,
# whose rhythm would also depend on how busy the main thread is. So everything here is samples for a
# player of our own.
#
# The player is created, stopped and released on the main thread, as NVDA does it. Only feeding it
# blocks, until almost everything has been played, and has a thread of its own.
#
# A sound replaces the one before it. Only the two blocks of "Do something meanwhile" can each have one.

from __future__ import annotations

import io
import math
import struct
import threading
import wave
from dataclasses import dataclass
from typing import Any, Collection

from logHandler import log

from .translation import _

#: A file is read completely before it is played, so that it does not stay open, and has to fit in
#: memory. This is almost five minutes in CD quality.
MAX_FILE_BYTES = 50 * 1024 * 1024

# NVDA divides by the size of a sample, and Windows does not play other sounds in any case.
_CHANNELS, _SAMPLE_BYTES, _SAMPLES_PER_SECOND = range(1, 9), range(1, 5), range(1000, 384001)

# The notes of a tone as (hertz, milliseconds). 0 hertz is a pause. They differ in number and
# direction, so that they can be told apart without knowing their pitch.
_TONES = {
	"start": ((523, 160),),
	"done": ((659, 90), (988, 170)),
	"error": ((330, 150), (220, 260)),
	"cancelled": ((784, 80), (587, 80), (392, 160)),
	"attention": ((1047, 80), (0, 60), (1047, 80), (0, 60), (1047, 80)),
}
_TONE_RATE = 44100
# About as loud as NVDA's own beeps.
_TONE_PEAK = 8000
# How long a note takes to rise and to fall. Without this, it would click.
_FADE_S = 0.008

# NVDA counts milliseconds in 32 bits, so after so many samples it takes a sound for finished while
# up to _BUFFER_S of it are still to be played.
_MAX_COUNTED_SAMPLES = 2**32 // 1000
_BUFFER_S = 0.4

# Under this volume, in percent, a sound that the user must not miss does not follow that of NVDA's sounds.
_LEAST_VOLUME = 20
# Under this volume of Windows, in percent, nobody can rely on hearing anything.
_LEAST_WINDOWS_VOLUME = 10


@dataclass(frozen=True)
class Sound:
	"""Uncompressed samples."""

	data: bytes
	channels: int
	sample_bytes: int
	rate: int

	@property
	def samples(self) -> int:
		return len(self.data) // (self.channels * self.sample_bytes)

	@property
	def seconds(self) -> float:
		return self.samples / self.rate


def tone(name: str) -> Sound:
	"""One of the built-in tones. Raises KeyError if there is no such tone."""
	samples = []
	for hertz, milliseconds in _TONES[name]:
		count = _TONE_RATE * milliseconds // 1000
		fade = _TONE_RATE * _FADE_S
		for number in range(count):
			loudness = min(1.0, number / fade, (count - 1 - number) / fade)
			samples.append(int(_TONE_PEAK * loudness * math.sin(2 * math.pi * hertz * number / _TONE_RATE)))
	return Sound(struct.pack("<%dh" % len(samples), *samples), 1, 2, _TONE_RATE)


def read_file(path: str) -> Sound:
	"""The sound in a WAV file. Raises OSError if the file cannot be read, and RuntimeError with a
	message for the user if it cannot be played."""
	with open(path, "rb") as f:
		content = f.read(MAX_FILE_BYTES + 1)
	if len(content) > MAX_FILE_BYTES:
		raise RuntimeError(
			# Translators: error when a sound file is too large to be played.
			_("The sound file is larger than the limit of {size} megabytes.").format(
				size=MAX_FILE_BYTES // (1024 * 1024)
			)
		)
	try:
		with wave.open(io.BytesIO(content)) as f:
			channels, sample_bytes, rate = f.getnchannels(), f.getsampwidth(), f.getframerate()
			data = f.readframes(f.getnframes())
	except (wave.Error, EOFError, struct.error):
		channels = sample_bytes = rate = 0
		data = b""
	if channels in _CHANNELS and sample_bytes in _SAMPLE_BYTES and rate in _SAMPLES_PER_SECOND:
		size = channels * sample_bytes
		data = data[: len(data) // size * size]  # the file may be cut off
		if data:
			return Sound(data, channels, sample_bytes, rate)
	# Translators: error when a file is not a sound that NVDA can play. PCM is a technical term.
	raise RuntimeError(_("The file is not a sound that can be played. Save it as an uncompressed WAV file (PCM)."))


def _volume() -> int:
	"""The volume of NVDA's sounds in percent, as nvwave.WavePlayer works it out."""
	import config
	import synthDriverHandler

	audio = config.conf["audio"]
	synth = synthDriverHandler.getSynth() if audio["soundVolumeFollowsVoice"] else None
	return synth.volume if synth and synth.isSupported("volume") else audio["soundVolume"]


def is_muted() -> bool:
	"""Whether Windows has turned off the output that NVDA uses, or nearly, so that nobody hears NVDA. False if Windows
	does not say it. Main thread."""
	import config

	try:
		from pycaw.utils import AudioUtilities

		devices = AudioUtilities.GetDeviceEnumerator()
		try:
			device = devices.GetDevice(config.conf["audio"]["outputDevice"])
		except Exception:  # the default one, or one that is not there: then NVDA uses the default one too
			device = devices.GetDefaultAudioEndpoint(0, 0)
		volume = AudioUtilities.CreateDevice(device).EndpointVolume
		return bool(volume.GetMute()) or round(volume.GetMasterVolumeLevelScalar() * 100) < _LEAST_WINDOWS_VOLUME
	except Exception:
		log.debugWarning("Keycubes: could not find out whether the sound is muted", exc_info=True)
		return False


class Playback:
	"""A sound that is being played. Create, stop and release it on the main thread."""

	def __init__(self, sound: Sound, must_be_heard: bool = False) -> None:
		import config
		import nvwave

		#: Set when the sound has ended or was stopped. Any thread can wait for it.
		self.done = threading.Event()
		self._stopping = threading.Event()
		self._sound = sound
		too_quiet = must_be_heard and _volume() < _LEAST_VOLUME
		self._player = nvwave.WavePlayer(
			channels=sound.channels,
			samplesPerSec=sound.rate,
			bitsPerSample=sound.sample_bytes * 8,
			outputDevice=config.conf["audio"]["outputDevice"],
			wantDucking=False,
			# Only the volume of sounds is taken from the configuration, again and again.
			purpose=nvwave.AudioPurpose.SPEECH if too_quiet else nvwave.AudioPurpose.SOUNDS,
		)
		if too_quiet:
			self._player.setVolume(all=_LEAST_VOLUME / 100)
		threading.Thread(target=self._feed, name="Keycubes-sound", daemon=True).start()

	def _feed(self) -> None:
		import queueHandler

		try:
			if not self._stopping.is_set():
				self._player.feed(self._sound.data)
				self._player.idle()
				if self._sound.samples > _MAX_COUNTED_SAMPLES:
					self._stopping.wait(_BUFFER_S)
		except Exception:
			log.error("Keycubes: could not play a sound", exc_info=True)
		finally:
			self.done.set()
			queueHandler.queueFunction(queueHandler.eventQueue, self._release)

	def _release(self) -> None:
		"""Close the audio device. In NVDA 2026.1, doing this on another thread could disturb speech
		that is just starting."""
		self._player = None

	def stop(self) -> None:
		"""End the sound at once. Does nothing if it has ended already."""
		self._stopping.set()
		# NVDA forgets a stop that comes just before the thread feeds the player, so it is repeated.
		# It works at once otherwise. The limit is there because NVDA must not wait for a device that
		# does not answer.
		for _attempt in range(50):
			if self.done.is_set():
				self._release()
				return
			try:
				self._player.stop()
			except OSError:
				log.debugWarning("Keycubes: could not stop a sound", exc_info=True)
			self.done.wait(0.005)


# The sounds that are being played, or have ended since the last call, each with its ``block``. Main thread only.
_playing: list[tuple[Any, Playback]] = []
_ended = False


def play(sound: Sound, must_be_heard: bool = False, block: Any = None, beside: Collection = ()) -> Playback:
	"""Start a sound, instead of the one that is being played. Main thread. Raises OSError if there
	is no audio device or if it cannot play such a sound. ``must_be_heard`` plays it loud enough, whatever volume
	NVDA's sounds have.

	``block`` is any object that stands for who plays it. The sounds of those in ``beside`` go on: two blocks of a
	workflow that run at the same time do not end each other's sounds."""
	if _ended:
		# Translators: error when a workflow that is still running needs a file while the add-on closes.
		raise RuntimeError(_("Keycubes is closing."))
	stop(but_not=beside)
	playback = Playback(sound, must_be_heard)
	_playing.append((block, playback))
	return playback


def stop(but_not: Collection = ()) -> bool:
	"""Stop the sounds that are being played, except those of the blocks in ``but_not``. Returns whether there was one.
	Main thread."""
	playing = [(block, playback) for block, playback in _playing if not playback.done.is_set()]
	_playing[:] = [(block, playback) for block, playback in playing if block in but_not]
	stopped = [playback for block, playback in playing if block not in but_not]
	for playback in stopped:
		playback.stop()
	return bool(stopped)


def end() -> None:
	"""Stop the sound, and refuse further ones, because the plugin ends. Never raises."""
	global _ended
	_ended = True
	try:
		stop()
	except Exception:
		log.error("Keycubes: could not stop a sound", exc_info=True)
