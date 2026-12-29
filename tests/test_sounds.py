"""Play a sound. The player is a stand-in: no test makes a sound."""

import enum
import gc
import io
import struct
import sys
import threading
import time
import types
import wave
import weakref

import pytest
from keycubes_helpers import action, at_most


class Purpose(enum.Enum):
	SPEECH, SOUNDS = 1, 2


@pytest.fixture
def audio(nvda, monkeypatch):
	"""NVDA's nvwave. ``ended`` is set when a sound may end by itself."""
	state = types.SimpleNamespace(
		players=[], options=[], fed=[], stops=0, ended=threading.Event(), error=None, feeding=threading.Event()
	)
	state.ended.set()
	monkeypatch.setattr(
		sys.modules["config"], "conf", {"audio": dict(outputDevice="headphones", soundVolume=70, soundVolumeFollowsVoice=False)}, raising=False
	)
	synth = types.SimpleNamespace(volume=100, isSupported=lambda setting: True)
	monkeypatch.setitem(sys.modules, "synthDriverHandler", types.SimpleNamespace(getSynth=lambda: synth))
	state.synth, state.volumes = synth, []

	class WavePlayer:
		def __init__(self, **options):
			assert threading.current_thread() is threading.main_thread()
			state.options.append(options)
			if state.error:
				raise state.error
			state.players.append(weakref.ref(self))
			self._stopped = threading.Event()

		def feed(self, data, size=None, onDone=None):
			assert threading.current_thread() is not threading.main_thread()
			state.fed.append(data)
			self._stopped.clear()  # NVDA forgets an earlier stop here
			state.feeding.set()
			while not (state.ended.wait(0.002) or self._stopped.is_set()):
				pass

		def setVolume(self, all):
			state.volumes.append(all)

		def idle(self):
			assert threading.current_thread() is not threading.main_thread()

		def stop(self):
			assert threading.current_thread() is threading.main_thread()
			state.stops += 1
			self._stopped.set()

		def __del__(self):
			state.released_on_main = threading.current_thread() is threading.main_thread()

	module = types.ModuleType("nvwave")
	module.WavePlayer, module.AudioPurpose = WavePlayer, Purpose
	monkeypatch.setitem(sys.modules, "nvwave", module)
	yield state
	state.ended.set()


def _wav(path, seconds=0.01, channels=1, width=2, rate=8000, extra=b""):
	with wave.open(str(path), "wb") as f:
		f.setnchannels(channels)
		f.setsampwidth(width)
		f.setframerate(rate)
		f.writeframes(b"\1" * (channels * width * int(rate * seconds)))
	if extra:
		with open(path, "ab") as f:
			f.write(extra)
	return str(path)


def _said(spoken):
	return [text for text in spoken if not text.startswith("Running ") and not text.endswith(" done")]


def _all_released(nvda, audio):
	nvda.pump_until(lambda: not any(player() for player in audio.players))
	return audio.released_on_main


# -- the built-in tones ---------------------------------------------------------------
def test_tones(nvda):
	from keycubes import sounds
	from keycubes.actions.builtins.play_sound import SOUNDS

	names = [name for name, _label in SOUNDS if name != "file"]
	assert {*names, "cancelled"} == set(sounds._TONES)  # that one is only for a recording
	names.append("cancelled")
	for name in names:
		tone = sounds.tone(name)
		samples = struct.unpack("<%dh" % tone.samples, tone.data)
		assert 0.1 < tone.seconds < 0.5 and (tone.channels, tone.sample_bytes) == (1, 2)
		# About as loud as a beep of NVDA, without a click at the start, between the notes or at the end.
		assert 6000 < max(samples) <= 8000 and samples[0] == samples[-1] == 0
		assert max(abs(a - b) for a, b in zip(samples, samples[1:], strict=False)) < 1500
	assert len({sounds.tone(name).data for name in names}) == len(names)


def test_a_tone_goes_to_the_output_of_nvda(audio, nvda, run):
	from keycubes import sounds

	assert _said(run([action("playSound", sound="error")])) == []
	nvda.pump_until(lambda: audio.fed)
	assert audio.fed == [sounds.tone("error").data]
	assert audio.options == [
		{
			"channels": 1,
			"samplesPerSec": 44100,
			"bitsPerSample": 16,
			"outputDevice": "headphones",
			"wantDucking": False,
			"purpose": Purpose.SOUNDS,
		}
	]
	assert _all_released(nvda, audio)  # the device is closed, on the main thread


@pytest.mark.parametrize(
	("sound_volume", "voice", "follows", "changes"), [(70, 0, False, False), (0, 100, False, True), (70, 10, True, True), (0, 60, True, False)]
)
def test_a_sound_that_must_be_heard(audio, nvda, sound_volume, voice, follows, changes):
	from keycubes import sounds

	sys.modules["config"].conf["audio"].update(soundVolume=sound_volume, soundVolumeFollowsVoice=follows)
	audio.synth.volume = voice
	for must_be_heard in (False, True):
		playback = sounds.play(sounds.tone("start"), must_be_heard)
		nvda.pump_until(playback.done.is_set)
	assert [options["purpose"] for options in audio.options] == [Purpose.SOUNDS, Purpose.SPEECH if changes else Purpose.SOUNDS]
	assert audio.volumes == ([0.2] if changes else [])


def test_whether_the_sound_is_muted(audio, monkeypatch):
	from keycubes import sounds

	asked = []

	class Devices:
		def GetDevice(self, name):
			asked.append(name)
			if name == "gone":
				raise OSError
			return name

		def GetDefaultAudioEndpoint(self, flow, role):
			assert (flow, role) == (0, 0)  # eRender, eConsole, like NVDA
			return "default"

	states = {"headphones": (0, 0.5), "default": (1, 1.0)}

	def create(device):
		muted, level = states[device]
		volume = types.SimpleNamespace(GetMute=lambda: muted, GetMasterVolumeLevelScalar=lambda: level)
		return types.SimpleNamespace(EndpointVolume=volume)

	utilities = types.SimpleNamespace(GetDeviceEnumerator=Devices, CreateDevice=create)
	assert sounds.is_muted() is False  # without a way to find out
	monkeypatch.setitem(sys.modules, "pycaw", types.ModuleType("pycaw"))
	monkeypatch.setitem(sys.modules, "pycaw.utils", types.SimpleNamespace(AudioUtilities=utilities))
	assert sounds.is_muted() is False
	for level, muted in ((0.0, True), (0.02, True), (0.09, True), (0.0999999, False), (0.1, False)):
		states["headphones"] = (0, level)
		assert sounds.is_muted() is muted
	sys.modules["config"].conf["audio"]["outputDevice"] = "gone"
	assert sounds.is_muted() is True
	assert asked == ["headphones"] * 6 + ["gone"]


def _waiting(sound):
	result = action("playSound", sound=sound)
	result.waitUntilFinished = True
	return result


# -- waiting and stopping -------------------------------------------------------------
def test_the_workflow_goes_on_while_a_sound_plays(audio, nvda, run):
	audio.ended.clear()
	assert _said(run([action("playSound", sound="done"), action("announce", message="next")])) == ["next"]
	assert any(player() for player in audio.players)


def test_waiting(audio, nvda, engine):
	from keycubes.model import Workflow

	audio.ended.clear()
	steps = [_waiting("done"), action("announce", message="next")]
	workflow = Workflow(name="T", enabled=True, actions=steps)
	engine.run_workflow(workflow)
	nvda.pump_until(audio.feeding.is_set)
	assert engine.is_running(workflow.id) and "next" not in nvda.spoken
	audio.ended.set()
	nvda.pump_until(lambda: not engine.is_running(workflow.id))
	assert "next" in nvda.spoken and not audio.stops


def test_stopping_a_workflow_that_waits(audio, nvda, engine):
	from keycubes.model import Workflow

	audio.ended.clear()
	workflow = Workflow(name="T", enabled=True, actions=[_waiting("done")])
	engine.run_workflow(workflow)
	nvda.pump_until(audio.feeding.is_set)
	engine.cancel_all()
	nvda.pump_until(lambda: not engine.is_running(workflow.id))
	assert _all_released(nvda, audio) and audio.stops
	assert not any("Error" in text or "done" in text for text in nvda.spoken)


def test_a_sound_that_never_ends(audio, nvda, run, monkeypatch):
	from keycubes.actions.builtins import play_sound

	monkeypatch.setattr(play_sound, "_GRACE_S", 0.05)
	audio.ended.clear()
	assert "did not end in time" in _said(run([_waiting("start")]))[0]
	assert _all_released(nvda, audio)


def test_the_next_sound_replaces_the_last_one(audio, nvda):
	from keycubes import sounds

	audio.ended.clear()
	first = sounds.play(sounds.tone("done"))
	second = sounds.play(sounds.tone("error"))
	assert first.done.is_set() and not second.done.is_set()
	assert sounds.stop() and second.done.is_set()
	assert not sounds.stop()


@pytest.fixture
def test_actions(audio, engine):
	"""Two actions for the blocks of Do something meanwhile: one waits until a sound is being played, and one until
	Meanwhile is over."""
	from keycubes.actions import registry
	from keycubes.actions.base import KeycubesAction

	class Playing(KeycubesAction):
		id = "test.playing"

		def run(self, ctx, params, input):
			assert ctx.wait_for(audio.feeding, 5)

	class Over(KeycubesAction):
		id = "test.over"

		def run(self, ctx, params, input):
			while any(thread.name == "Keycubes-meanwhile" for thread in threading.enumerate()):
				ctx.sleep(0.002)

	for cls in (Playing, Over):
		registry.register(cls)
	yield
	for cls in (Playing, Over):
		registry.unregister(cls)


def _both(main, beside):
	result = action("doMeanwhile")
	result.children = {"do": main, "meanwhile": beside}
	return result


def _still_playing():
	from keycubes import sounds

	return [playback for _block, playback in sounds._playing if not playback.done.is_set()]


def test_two_blocks_do_not_end_the_sounds_of_each_other(audio, nvda, engine, test_actions):
	from keycubes import sounds
	from keycubes.model import Workflow

	audio.ended.clear()
	main = [_waiting("done"), action("announce", message="heard")]
	beside = [action("test.playing"), action("playSound", sound="start"), action("playSound", sound="error"),
		action("announce", message="beside"), _waiting("attention")]  # fmt: skip
	workflow = Workflow(name="T", actions=[_both(main, beside)], onStart=[], onFinish=[])
	engine.run_workflow(workflow)
	nvda.pump_until(lambda: "beside" in nvda.spoken and len(audio.players) == 4)
	# In Meanwhile, each sound has replaced the one before it.
	assert [playback._sound for playback in _still_playing()] == [sounds.tone("done"), sounds.tone("attention")]
	assert nvda.spoken == ["beside"] and engine.is_running(workflow.id)
	audio.ended.set()
	nvda.pump_until(lambda: not engine.is_running(workflow.id))
	assert nvda.spoken == ["beside", "heard"]


def test_the_stop_command_ends_the_sounds_of_both_blocks(audio, nvda, engine, test_actions, monkeypatch):
	from keycubes import running
	from keycubes.model import Workflow

	audio.ended.clear()
	both = _both([_waiting("done")], [action("test.playing"), _waiting("error")])
	workflow = Workflow(name="T", actions=[both], onStart=[], onFinish=[])
	engine.run_workflow(workflow)
	nvda.pump_until(lambda: len(audio.players) == 2)
	assert len(_still_playing()) == 2
	assert running.stop_all() == "Workflows stopped" and not _still_playing()
	nvda.pump_until(lambda: not engine.is_running(workflow.id))
	assert _all_released(nvda, audio)


@pytest.mark.parametrize("longest", [2.0, 0.1])
def test_a_sound_does_not_outlive_its_block(audio, nvda, engine, step, monkeypatch, longest):
	"""The audio device takes a moment to open while the block Do ends. Also if nobody waits for the sound by then."""
	from keycubes import sounds
	from keycubes.model import Workflow

	monkeypatch.setattr(engine, "_STOPPED_CALL_S", longest)
	audio.ended.clear()
	opening, play = threading.Event(), sounds.play

	def slow(*args, **options):
		opening.set()
		time.sleep(0.6)
		return play(*args, **options)

	monkeypatch.setattr(sounds, "play", slow)
	both = _both([step(lambda ctx: ctx.wait_for(opening))], [_waiting("done")])
	engine.run_workflow(Workflow(name="T", actions=[both], onStart=[], onFinish=[]))
	nvda.pump_until(lambda: not engine.running())
	nvda.pump_until(lambda: not _still_playing())
	assert len(audio.players) == 1 and _all_released(nvda, audio)


def test_the_sound_of_a_block_that_has_ended_is_replaced(audio, nvda, run, test_actions):
	"""So the sounds of a loop do not pile up, and the first one after the blocks replaces them too."""
	audio.ended.clear()
	loop = action("repeat", count=4)
	loop.children = {"body": [_both([action("test.over")], [action("playSound", sound="error")])]}
	run([loop])
	assert len(audio.players) == 4 and len(_still_playing()) == 1
	run([loop, action("playSound", sound="done")])
	assert len(audio.players) == 9 and len(_still_playing()) == 1


def test_a_stop_right_before_the_player_is_fed(audio, nvda, monkeypatch):
	"""NVDA forgets it, so it has to be repeated."""
	from keycubes import sounds

	audio.ended.clear()
	player = sys.modules["nvwave"].WavePlayer
	feed, waiting = player.feed, threading.Event()

	def late(self, data):
		waiting.set()
		assert self._stopped.wait(5)
		feed(self, data)

	monkeypatch.setattr(player, "feed", late)
	playback = sounds.play(sounds.tone("done"))
	assert waiting.wait(5)
	assert sounds.stop() and playback.done.is_set() and audio.stops >= 2


def test_a_device_that_does_not_answer_cannot_block_nvda(audio, nvda, monkeypatch):
	import time

	from keycubes import sounds

	audio.ended.clear()

	def fail(self):
		raise OSError("no device")

	monkeypatch.setattr(sys.modules["nvwave"].WavePlayer, "stop", fail)
	sounds.play(sounds.tone("done"))
	started = time.monotonic()
	sounds.stop()
	assert time.monotonic() - started < at_most(2)


def test_the_end_of_the_plugin(audio, nvda):
	from keycubes import sounds

	audio.ended.clear()
	playback = sounds.play(sounds.tone("done"))
	sounds.end()
	assert playback.done.is_set()
	del playback
	gc.collect()
	assert not any(player() for player in audio.players)  # before NVDA closes its audio
	with pytest.raises(RuntimeError, match="closing"):
		sounds.play(sounds.tone("done"))


def test_the_last_moments_of_a_long_sound(audio, nvda, monkeypatch):
	"""NVDA takes a long sound for finished too early."""
	from keycubes import sounds

	assert sounds._MAX_COUNTED_SAMPLES * 1000 <= 2**32 < (sounds._MAX_COUNTED_SAMPLES + 1) * 1000
	monkeypatch.setattr(sounds, "_MAX_COUNTED_SAMPLES", 10)
	monkeypatch.setattr(sounds, "_BUFFER_S", 0.2)
	playback = sounds.play(sounds.tone("done"))
	assert not playback.done.wait(0.1) and playback.done.wait(2)
	monkeypatch.setattr(sounds, "_BUFFER_S", 60)
	playback = sounds.play(sounds.tone("done"))
	assert not playback.done.wait(0.05) and sounds.stop() and playback.done.is_set()


# -- files ----------------------------------------------------------------------------
@pytest.mark.parametrize(("channels", "width", "rate"), [(1, 1, 8000), (2, 2, 48000), (2, 3, 44100), (1, 4, 96000)])
def test_a_file(audio, nvda, act, tmp_path, channels, width, rate):
	path = _wav(tmp_path / "صوت.wav", 0.01, channels, width, rate, extra=b"LIST")
	act("playSound", sound="file", path=' "%s" ' % path, waits=True)
	assert audio.fed == [b"\1" * (channels * width * (rate // 100))]
	options = audio.options[0]
	assert (options["channels"], options["bitsPerSample"], options["samplesPerSec"]) == (channels, width * 8, rate)


def test_a_file_is_not_open_while_it_plays(audio, nvda, act, tmp_path):
	path = tmp_path / "a.wav"
	_wav(path)
	audio.ended.clear()
	act("playSound", sound="file", path=str(path))
	path.rename(tmp_path / "b.wav")
	(tmp_path / "b.wav").unlink()


def test_a_file_that_is_cut_off(audio, nvda, tmp_path):
	from keycubes import sounds

	path = _wav(tmp_path / "a.wav", 0.01, 2, 2)
	with open(path, "rb") as f:
		content = f.read()
	(tmp_path / "a.wav").write_bytes(content[:-3])
	assert sounds.read_file(path).samples == 79
	# A program that writes to a pipe does not know the length and gives the largest one.
	(tmp_path / "a.wav").write_bytes(content.replace(struct.pack("<L", 320), b"\xff" * 4))
	assert sounds.read_file(path).samples == 80


def _header(channels, rate, bits, kind=1):
	fmt = struct.pack("<HHLLHH", kind, channels, rate, 0, 0, bits)
	body = b"WAVEfmt " + struct.pack("<L", len(fmt)) + fmt + b"data" + struct.pack("<L", 8) + bytes(8)
	return b"RIFF" + struct.pack("<L", len(body)) + body


@pytest.mark.parametrize(
	"content",
	[
		b"",
		b"ID3" + bytes(100),
		b"RIFF\1\0\0\0WAVE",
		_header(1, 8000, 16)[:30],
		_header(0, 8000, 16),
		_header(1, 0, 16),
		_header(1, 8000, 0),
		_header(1, 8000, 64),
		_header(300, 8000, 16),
		_header(1, 8000, 32, kind=3),  # numbers with a fraction
	],
)
def test_a_file_that_is_not_a_sound(audio, nvda, act, tmp_path, content):
	path = tmp_path / "SECRET.wav"
	path.write_bytes(content)
	with pytest.raises(RuntimeError, match="uncompressed WAV") as error:
		act("playSound", sound="file", path=str(path))
	assert "SECRET" not in str(error.value) and not audio.options


def test_problems(audio, nvda, act, tmp_path, monkeypatch):
	from keycubes import sounds

	def fails(text, kind=RuntimeError, **params):
		with pytest.raises(kind, match=text) as error:
			act("playSound", **params)
		assert str(tmp_path) not in str(error.value)

	fails('"Path of the sound file" is empty', ValueError, sound="file", path=" ")
	fails("does not exist", sound="file", path=str(tmp_path / "missing.wav"))
	fails("does not exist", sound="file", path="a\0b")
	fails("could not be opened", sound="file", path=str(tmp_path))
	fails("unknown option: other", ValueError, sound="other")
	path = _wav(tmp_path / "a.wav")
	monkeypatch.setattr(sounds, "MAX_FILE_BYTES", 10)
	fails("larger than the limit", sound="file", path=path)
	audio.error = OSError("SECRET")
	fails("audio output device", sound="done")


def test_the_form(nvda):
	from keycubes.actions import registry

	sound = registry.get("playSound")
	assert sound.form_state({"sound": "done"}).disabled == {"path"}
	assert sound.form_state({"sound": "file"}).disabled == set()
	assert not sound.consumesInput and not sound.producesOutput
	assert sound.supportsWait and not sound.waitsByDefault and not sound.supportsTimeout
	keys = [field.label[field.label.index("&") + 1].lower() for field in sound.fields]
	assert len(set(keys)) == len(keys)


def test_reading_needs_no_real_file_type(nvda, tmp_path):
	"""The content counts, not the name."""
	from keycubes import sounds

	stream = io.BytesIO()
	with wave.open(stream, "wb") as f:
		f.setparams((1, 2, 8000, 0, "NONE", ""))
		f.writeframes(bytes(20))
	(tmp_path / "sound").write_bytes(stream.getvalue())
	assert sounds.read_file(str(tmp_path / "sound")).samples == 10
