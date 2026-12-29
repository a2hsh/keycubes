"""Record audio, and starting a workflow again to finish it.

No test uses a microphone: the functions of Windows are replaced by ``Device``, which fills the same
buffers. Speech and tones are stand-ins too.
"""

import array
import ctypes
import enum
import math
import os
import sys
import tempfile
import threading
import types
import wave

import pytest
from conftest import _Action
from keycubes_helpers import action

RATE = 16000


def _voice(seconds):
	return array.array("h", (int(3000 * math.sin(n / 5)) for n in range(int(RATE * seconds)))).tobytes()


class Device:
	"""The waveIn functions of Windows. ``give`` is what comes in through the microphone."""

	def __init__(self, events):
		self.events, self.open, self.queue, self.formats = events, False, [], []
		self.lock = threading.Lock()
		self.errors = {}  # name of a function -> the code it returns
		self.opened = threading.Event()
		self.microphones = []  # (id, name)
		self.default = 0
		self.used = []  # the numbers of those that were opened

	def waveInGetNumDevs(self):
		assert threading.current_thread() is not threading.main_thread()
		return len(self.microphones)

	def waveInGetDevCapsW(self, number, about, size):
		assert size == 80  # as in Windows
		about._obj.szPname = self.microphones[number][1][:31]
		return 0

	def waveInMessage(self, number, message, one, two):
		if message == 0x2015:
			assert number == 0xFFFFFFFF
			ctypes.c_uint32.from_address(one).value = self.default
			return 0
		id_ = self.microphones[number][0]
		if not id_:
			return 8  # not supported
		data = (id_ + "\0").encode("utf-16-le")
		if message == 0x0812:
			ctypes.c_uint32.from_address(one).value = len(data)
		else:
			assert message == 0x0811 and two == len(data)
			ctypes.memmove(one, data, two)
		return 0

	def _error(self, name):
		return self.errors.get(name, 0)

	def waveInOpen(self, handle, device, format_, callback, instance, flags):
		assert threading.current_thread() is not threading.main_thread()
		assert (callback, instance, flags) == (0, 0, 0)
		self.used.append(device)
		if self._error("waveInOpen"):
			return self._error("waveInOpen")
		assert not self.open
		format_ = format_._obj
		self.formats.append((format_.wFormatTag, format_.nChannels, format_.nSamplesPerSec, format_.wBitsPerSample))
		assert format_.nAvgBytesPerSec == 32000 and format_.nBlockAlign == 2 and ctypes.sizeof(format_) == 18
		handle._obj.value = 7
		self.open = True
		self.events.append("open")
		return 0

	def waveInPrepareHeader(self, handle, header, size):
		assert handle.value == 7 and size == ctypes.sizeof(header._obj)
		return self._error("waveInPrepareHeader")

	def waveInAddBuffer(self, handle, header, size):
		assert self.open
		with self.lock:
			if self._error("waveInAddBuffer"):
				return self._error("waveInAddBuffer")
			assert not header._obj.dwFlags & 1 and header._obj.dwBytesRecorded == 0
			self.queue.append(header._obj)
		return 0

	def waveInStart(self, handle):
		if not self._error("waveInStart"):
			self.opened.set()
		return self._error("waveInStart")

	def give(self, data):
		"""Like Windows: fills the buffers in turn, and drops what does not fit."""
		with self.lock:
			while data and self.queue:
				header = self.queue[0]
				part = data[: header.dwBufferLength - header.dwBytesRecorded]
				ctypes.memmove(header.lpData + header.dwBytesRecorded, part, len(part))
				header.dwBytesRecorded += len(part)
				data = data[len(part) :]
				if header.dwBytesRecorded == header.dwBufferLength:
					self.queue.pop(0).dwFlags |= 1
		assert not data, "the buffers are full"

	def waveInReset(self, handle):
		with self.lock:
			while self.queue:
				self.queue.pop(0).dwFlags |= 1
		return 0

	def waveInUnprepareHeader(self, handle, header, size):
		assert header._obj not in self.queue
		return 0

	def waveInClose(self, handle):
		assert self.open and not self.queue
		self.open = False
		self.opened.clear()
		self.events.append("close")
		return self._error("waveInClose")


@pytest.fixture
def studio(nvda, engine, tmp_path, monkeypatch):
	"""Everything around a recording. ``events`` has the order of what the user hears and what the
	microphone does."""
	from keycubes import sounds, temp_files
	from keycubes.actions.builtins import _microphone, record_audio

	events = []
	state = types.SimpleNamespace(
		events=events, device=Device(events), talks=True, silent=True, tone_error=None, pending=[], module=record_audio,
		synth=types.SimpleNamespace(name="espeak", volume=80, isSupported=lambda setting: setting == "volume"),
		muted=False,
	)
	folder = tmp_path / "temp"
	folder.mkdir()
	state.folder = folder
	monkeypatch.setattr(tempfile, "tempdir", str(folder))
	monkeypatch.setattr(_microphone, "_winmm", state.device)

	class CallbackCommand:
		def __init__(self, callback, name=None):
			self.run = callback

	def speak(sequence, priority=None):
		assert threading.current_thread() is threading.main_thread()
		events.extend("say " + item for item in sequence if isinstance(item, str))
		state.pending += [item.run for item in sequence if not isinstance(item, str)]
		if state.silent:  # NVDA has nothing else to say
			speech_is_over()

	def speech_is_over():
		while state.pending:
			state.pending.pop(0)()

	def cancel():
		assert threading.current_thread() is threading.main_thread()
		events.append("silence")
		state.pending.clear()
		speech.speechCanceled.notify()

	state.speech_is_over = speech_is_over
	# As NVDA has it, with its usual settings.
	state.braille = {"showMessages": 1, "mode": "followCursors"}
	monkeypatch.setattr(sys.modules["config"], "conf", {"braille": state.braille})

	def braille_message(text):
		if state.braille == {"showMessages": 0, "mode": "followCursors"} or state.braille["mode"] == "speechOutput":
			return
		events.append("braille " + text)

	# The newer audio functions, which know the full names.
	apartments = []
	state.names = {}

	def full_name(id_):
		assert apartments[-1] == "in"
		return types.SimpleNamespace(FriendlyName=state.names[id_])

	enumerator = types.SimpleNamespace(GetDevice=lambda id_: id_)
	stubs = {
		"comtypes": dict(CoInitialize=lambda: apartments.append("in"), CoUninitialize=lambda: apartments.append("out")),
		"pycaw": {},
		"pycaw.utils": dict(
			AudioUtilities=types.SimpleNamespace(GetDeviceEnumerator=lambda: enumerator, CreateDevice=full_name)
		),
		"speech": dict(
			speak=speak,
			cancelSpeech=cancel,
			speechCanceled=_Action(),
			SpeechMode=types.SimpleNamespace(talk=2),
			getState=lambda: types.SimpleNamespace(speechMode=2 if state.talks else 0),
		),
		"synthDriverHandler": dict(getSynth=lambda: state.synth),
		"speech.commands": dict(CallbackCommand=CallbackCommand),
		"braille": dict(handler=types.SimpleNamespace(enabled=False, display=None, message=braille_message)),
		"config.configFlags": dict(
			BrailleMode=enum.Enum("BrailleMode", {"FOLLOW_CURSORS": "followCursors", "SPEECH_OUTPUT": "speechOutput"}),
			ShowMessages=enum.IntEnum("ShowMessages", {"DISABLED": 0, "USE_TIMEOUT": 1, "SHOW_INDEFINITELY": 2}),
		),
		"utils": {},
		"utils.security": dict(post_sessionLockStateChanged=_Action()),
		"winAPI.secureDesktop": dict(post_secureDesktopStateChange=_Action()),
		"winAPI.messageWindow": dict(pre_handleWindowMessage=_Action()),
	}
	for name, content in stubs.items():
		module = types.ModuleType(name)
		module.__dict__.update(content)
		monkeypatch.setitem(sys.modules, name, module)
	speech = sys.modules["speech"]
	state.lock = sys.modules["utils.security"].post_sessionLockStateChanged
	state.secure = sys.modules["winAPI.secureDesktop"].post_secureDesktopStateChange
	state.window = sys.modules["winAPI.messageWindow"].pre_handleWindowMessage
	state.canceled = speech.speechCanceled
	names = {}

	def play(sound, must_be_heard=False, **blocks):
		assert must_be_heard
		assert threading.current_thread() is threading.main_thread()
		if state.tone_error:
			raise state.tone_error
		events.append("tone " + names[sound])
		done = threading.Event()
		threading.Timer(0.05, lambda: (events.append("tone over"), done.set())).start()
		return types.SimpleNamespace(done=done)

	monkeypatch.setattr(record_audio, "_escape_explained", True)
	monkeypatch.setattr(sounds, "tone", lambda name: names.setdefault(name, name))
	monkeypatch.setattr(sounds, "play", play)
	monkeypatch.setattr(sounds, "is_muted", lambda: state.muted)
	monkeypatch.setattr(sys.modules["ui"], "message", lambda text, speechPriority=None: (events.append("say " + text), nvda.spoken.append(text)))
	yield state
	engine.cancel_all()
	nvda.pump_until(lambda: not engine._runs)
	assert not state.device.open
	assert not any(point.handlers for point in (state.lock, state.secure, state.window, state.canceled))
	assert not record_audio._recording.locked()
	assert apartments.count("in") == apartments.count("out")
	temp_files.end()


@pytest.fixture
def start(nvda, engine, studio):
	"""Start a workflow with these steps, and wait until it records. Returns the workflow."""
	from keycubes.model import Workflow

	def _start(*steps, wait=True, automatic=False, **params):
		steps = steps or (action("recordAudio", **params), action("announce", message="={previous}"))
		workflow = Workflow(name="W", enabled=True, actions=list(steps), onStart=[], onFinish=[])
		engine.run_workflow(workflow, automatic=automatic)
		if wait:
			nvda.pump_until(studio.device.opened.is_set)
		return workflow

	return _start


@pytest.fixture
def ends(nvda, engine):
	"""Wait for the end of a workflow. Returns the messages of its actions."""

	def _ends(workflow):
		nvda.pump_until(lambda: not engine.is_running(workflow.id))
		return [text for text in nvda.spoken if text.startswith(("=", "Error"))]

	return _ends


@pytest.fixture
def press(nvda):
	"""Press a key as in keyboardHandler.internal_keyDownEvent. Returns whether the app gets it."""
	import inputCore
	import keyboardHandler

	def _press(vk=0x1B, modifiers=(), repeated=False):
		if not repeated:
			keyboardHandler.trappedKeys.clear()
		gesture = keyboardHandler.KeyboardInputGesture("escape", vk, modifiers)
		passes = []
		thread = threading.Thread(target=lambda: passes.append(inputCore.decide_executeGesture.decide(gesture=gesture)))
		thread.start()
		thread.join()
		if not passes[0]:
			keyboardHandler.trappedKeys.add((vk, False))
		return passes[0]

	return _press


def _content(path):
	with wave.open(path) as f:
		assert (f.getnchannels(), f.getsampwidth(), f.getframerate()) == (1, 2, RATE)
		return f.readframes(f.getnframes())


# -- one recording --------------------------------------------------------------------
def test_starting_the_workflow_again_finishes_the_recording(studio, start, ends, engine, nvda):
	workflow = start()
	voice = _voice(1.23)
	studio.device.give(voice)
	engine.run_workflow(workflow)
	assert len(engine._runs) == 1
	(message,) = ends(workflow)
	assert _content(message[1:]) == voice
	assert studio.device.formats == [(1, 1, RATE, 16)] and studio.device.used == [0xFFFFFFFF]
	# Neither signal is in the recording.
	assert studio.events[:5] == ["tone start", "tone over", "open", "close", "tone done"]
	assert os.path.basename(message).startswith("recording-") and message.endswith(".wav")
	studio.events.clear()
	engine.run_workflow(workflow)  # this one is a new run
	nvda.pump_until(studio.device.opened.is_set)


def test_a_long_recording_goes_through_all_buffers_in_order(studio, start, ends, engine, nvda):
	workflow = start()
	voice = _voice(5)
	for place in range(0, len(voice), 9000):
		studio.device.give(voice[place : place + 9000])
		nvda.pump_until(lambda: len(studio.device.queue) >= 9)
	engine.run_workflow(workflow)
	(message,) = ends(workflow)
	assert _content(message[1:]) == voice


@pytest.mark.parametrize(
	("params", "before", "after"),
	[
		({"speak": True}, ["braille Recording", "say Recording", "tone start", "tone over"], ["tone done", "say Recording finished"]),
		({"beep": False, "speak": True}, ["braille Recording", "say Recording"], ["say Recording finished"]),
	],
)
def test_the_signals(studio, start, ends, engine, params, before, after):
	workflow = start(**{"beep": True, **params})
	studio.device.give(_voice(1))
	engine.run_workflow(workflow)
	ends(workflow)
	place = studio.events.index("open")
	assert studio.events[:place] == before
	assert [event for event in studio.events[place + 2 :] if "=" not in event and event != "tone over"] == after


def test_without_a_signal_nothing_is_recorded(studio, start, ends):
	assert "Check Beep or Speak" in ends(start(beep=False, speak=False, wait=False))[0]
	assert not studio.events[:-1]


def test_a_tone_that_cannot_be_played_is_replaced_by_speech(studio, start, ends, engine):
	studio.tone_error = OSError()
	workflow = start()
	studio.device.give(_voice(1))
	engine.run_workflow(workflow)
	ends(workflow)
	assert studio.events[:5] == ["braille Recording", "say Recording", "open", "close", "say Recording finished"]


def test_the_microphone_waits_for_speech_but_not_for_long(studio, start, nvda, monkeypatch):
	studio.silent = False
	start(wait=False)
	nvda.pump_until(lambda: studio.pending)
	for _round in range(20):
		nvda.pump()
	assert studio.events == []
	studio.speech_is_over()
	nvda.pump_until(studio.device.opened.is_set)
	assert studio.events == ["tone start", "tone over", "open"]


def test_speech_that_does_not_end_is_cut_off(studio, start, nvda, monkeypatch):
	monkeypatch.setattr(studio.module, "_EARLIER_SPEECH_S", 0.2)
	studio.silent = False
	start()
	assert studio.events == ["silence", "tone start", "tone over", "open"]


def test_silencing_nvda_starts_the_recording(studio, start, nvda):
	studio.silent = False
	start(wait=False)
	nvda.pump_until(lambda: studio.pending)
	studio.canceled.notify()
	nvda.pump_until(studio.device.opened.is_set)


def _nobody_hears_nvda(studio, how):
	if how == "speech mode":  # off, beeps or on-demand. Nobody waits for the end of speech that does not come
		studio.talks = studio.silent = False
	elif how == "volume":
		studio.synth.volume = 5
	else:
		studio.synth.name = "silence"


@pytest.mark.parametrize("how", ["speech mode", "volume", "no speech"])
def test_tones_play_if_nobody_hears_the_speech(studio, start, ends, engine, how):
	"""An earlier step, or the user, may have turned speech off. The microphone opened without a sound then."""
	_nobody_hears_nvda(studio, how)
	workflow = start(speak=True, beep=False)
	assert "tone start" in studio.events and studio.events[-2:] == ["tone over", "open"]
	studio.device.give(_voice(1))
	engine.run_workflow(workflow)
	ends(workflow)
	assert "tone done" in studio.events


@pytest.mark.parametrize("params", [{}, {"speak": True, "beep": False}, {"speak": True}])
def test_what_cannot_be_heard_does_not_start(studio, start, ends, params):
	studio.muted = True
	assert "The sound is off" in ends(start(wait=False, **params))[0]
	studio.muted = False
	studio.tone_error = OSError()
	_nobody_hears_nvda(studio, "speech mode")
	assert any("neither a tone nor speech" in text for text in ends(start(wait=False, **params)))
	assert "open" not in studio.events


@pytest.mark.parametrize("why", ["muted", "no device"])
def test_a_braille_display_is_enough(studio, start, ends, engine, why):
	"""Somebody who is deafblind may have no sound at all."""
	import braille

	braille.handler.enabled, braille.handler.display = True, types.SimpleNamespace(numCells=40)
	if why == "muted":
		studio.muted = True
	else:
		studio.tone_error = OSError()
		_nobody_hears_nvda(studio, "speech mode")
	workflow = start()
	assert "braille Recording" in studio.events and studio.events[-1] == "open"
	studio.device.give(_voice(1))
	engine.run_workflow(workflow)
	ends(workflow)
	assert "say Recording finished" in studio.events


@pytest.mark.parametrize("why", ["Braille Viewer", "no display", "messages are off", "only what is spoken"])
def test_a_signal_that_no_braille_display_shows_does_not_count(studio, start, ends, why):
	"""The microphone opened without any signal."""
	import braille

	braille.handler.enabled, braille.handler.display = True, types.SimpleNamespace(numCells=40)
	if why == "Braille Viewer":
		braille.handler.display.numCells = 0
	elif why == "no display":
		braille.handler.display = None
	elif why == "messages are off":
		studio.braille["showMessages"] = 0
	else:
		studio.braille["mode"] = "speechOutput"
	studio.muted, studio.talks = True, False
	assert "The sound is off" in ends(start(wait=False, speak=True))[0]
	assert "open" not in studio.events


@pytest.mark.parametrize("display", [False, True])
def test_a_mute_key_that_takes_effect_during_the_signal(studio, start, ends, monkeypatch, display):
	import braille
	from keycubes import sounds

	if display:
		braille.handler.enabled, braille.handler.display = True, types.SimpleNamespace(numCells=40)
	monkeypatch.setattr(sounds, "is_muted", lambda: "tone over" in studio.events)
	workflow = start(wait=display)
	if display:
		assert studio.events == ["tone start", "tone over", "braille Recording", "say Recording", "open"]
	else:
		assert "The sound is off" in ends(workflow)[0]
		assert "open" not in studio.events


def test_the_longest_duration(studio, start, ends, nvda):
	workflow = start(longest=1)
	studio.device.give(_voice(1.5))
	(message,) = ends(workflow)
	assert len(_content(message[1:])) == RATE * 2
	assert "tone attention" not in studio.events


def test_the_warning_comes_once_shortly_before_the_end(studio, start, ends, nvda, monkeypatch):
	monkeypatch.setattr(studio.module, "_WARNING_S", 1)
	monkeypatch.setattr(studio.module, "_SHORTEST_WITH_WARNING_S", 3)
	workflow = start(longest=3, beep=True, speak=True)
	studio.device.give(_voice(1.5))
	nvda.pump_until(lambda: len(studio.device.queue) >= 9)
	assert "tone attention" not in studio.events
	for _round in range(3):
		studio.device.give(_voice(0.6))
		nvda.pump_until(lambda: len(studio.device.queue) >= 9 or not studio.device.open)
	ends(workflow)
	assert studio.events.count("tone attention") == studio.events.count("say 1 seconds left") == 1
	assert studio.events.index("tone attention") < studio.events.index("close")


def test_the_limit_fits_in_a_request_to_an_ai_service(studio):
	from keycubes.actions.builtins._attachments import _MAX_AUDIO_BYTES, MAX_REQUEST_BYTES

	size = studio.module._MAX_LONGEST_S * 32000 + 44
	assert size < _MAX_AUDIO_BYTES and MAX_REQUEST_BYTES - size / 3 * 4 > 400_000


# -- which microphone -----------------------------------------------------------------
_YETI, _HEADSET = "Microphone (Yeti Stereo Microphone)", "Headset Microphone (WH-1000XM5 Hands-Free)"


def _connect(studio, *names, default=0):
	studio.device.microphones = [("id%d" % number, name) for number, name in enumerate(names)]
	studio.device.default = default
	studio.names.update(studio.device.microphones)


@pytest.mark.parametrize(
	("chosen", "there", "default", "number"),
	[
		(_YETI, (_HEADSET, _YETI), 0, 1),
		(" microphone (yeti  stereo microphone) ", (_HEADSET, _YETI), 0, 1),
		("Yeti", (_HEADSET, _YETI), 0, 1),
		(_YETI, (_HEADSET, "Microphone (2- Yeti Stereo Microphone)"), 0, 1),  # at another USB port
		("Microphone (2- Yeti Stereo Microphone)", (_HEADSET, _YETI), 0, 1),
		(_YETI, ("Microphone (2- Yeti Stereo Microphone)", _YETI), 0, 1),  # the exact name comes first
		(_YETI, (_HEADSET, _YETI, _YETI), 2, 2),  # two with the same name: the default one
		(_YETI, (_HEADSET, _YETI, _YETI), 0, 1),
		("", (_HEADSET, _YETI), 1, 0xFFFFFFFF),
	],
)
def test_the_chosen_microphone(studio, start, chosen, there, default, number):
	_connect(studio, *there, default=default)
	start(microphone=chosen)
	assert studio.device.used == [number]


def test_a_microphone_that_is_not_there(studio, start, ends):
	_connect(studio, _HEADSET)
	(message,) = ends(start(wait=False, microphone=_YETI))
	assert "no microphone with the name " + _YETI in message
	assert studio.events == ["say " + message]  # no signal before


def test_the_number_can_change_during_the_signal(studio, start, nvda):
	_connect(studio, _HEADSET, _YETI)
	studio.silent = False
	start(wait=False, microphone=_YETI)
	nvda.pump_until(lambda: studio.pending)
	_connect(studio, _YETI)
	studio.speech_is_over()
	nvda.pump_until(studio.device.opened.is_set)
	assert studio.device.used == [0]


def _in_thread(function):
	found = []
	thread = threading.Thread(target=lambda: found.append(function()))
	thread.start()
	thread.join()
	return found[0]


def test_names_without_the_newer_functions(studio):
	from keycubes.actions.builtins import _microphone

	_connect(studio, _HEADSET, _YETI, _YETI)
	assert _in_thread(_microphone.names) == [_HEADSET, _YETI]
	studio.device.microphones[0] = ("", _HEADSET)
	assert _in_thread(_microphone.names) == [_HEADSET[:31], _YETI]
	studio.names.clear()  # they fail
	assert _in_thread(_microphone.names) == [_HEADSET[:31], _YETI[:31]]
	studio.device.microphones.clear()
	assert _in_thread(_microphone.names) == []


def test_the_editor_lists_the_microphones_without_waiting(studio, nvda, monkeypatch):
	from keycubes.actions import registry

	monkeypatch.setattr(studio.module, "_names", studio.module._Names())
	_connect(studio, _HEADSET, _YETI)
	known, ready = registry.get("recordAudio"), []
	assert known._suggestions_from(None, "microphone", {}, lambda: ready.append(1)) == [""]
	assert known.suggestions("microphone", {}) == [""]
	nvda.pump_until(lambda: ready)
	assert known.suggestions("microphone", {}) == ["", _HEADSET, _YETI] and ready == [1]
	assert studio.module._names._task is None  # they are not asked for at every key press
	assert not studio.device.used


# -- nothing to use -------------------------------------------------------------------
@pytest.mark.parametrize(("sound", "message"), [(b"", "too short"), (_voice(0.4), "too short"), (bytes(64000), "no sound"), (b"\1\0\0\0" * 16000, "no sound")])
def test_silence_is_an_error(studio, start, ends, engine, sound, message):
	workflow = start()
	studio.device.give(sound)
	engine.run_workflow(workflow)
	(error,) = ends(workflow)
	assert message in error and ("Privacy" in error) == (message == "no sound")
	assert studio.events[-1] == "say " + error and "tone done" not in studio.events
	assert not list(studio.folder.iterdir())


def test_finished_before_it_began(studio, start, ends, engine, nvda):
	studio.silent = False
	workflow = start(wait=False)
	nvda.pump_until(lambda: studio.pending)
	engine.run_workflow(workflow)
	studio.speech_is_over()
	assert "too short" in ends(workflow)[0] and "open" not in studio.events


@pytest.mark.parametrize(
	("name", "code", "message"),
	[
		("waveInOpen", 2, "There is no microphone"),
		("waveInOpen", 6, "There is no microphone"),
		("waveInOpen", 4, "Another program"),
		("waveInOpen", 1, "Privacy"),
		("waveInPrepareHeader", 7, "Privacy"),
		("waveInAddBuffer", 7, "Privacy"),
		("waveInStart", 1, "Privacy"),
	],
)
def test_a_microphone_that_does_not_open(studio, start, ends, name, code, message):
	studio.device.errors[name] = code
	assert message in ends(start(wait=False))[0]


@pytest.mark.parametrize("way", ["silent", "refuses"])
def test_an_unplugged_microphone(studio, start, ends, nvda, monkeypatch, way):
	"""What was said before that is kept."""
	monkeypatch.setattr(studio.module, "_LOST_S", 0.3)
	for seconds, kept in ((1.5, True), (0.2, False)):
		studio.device.errors.clear()
		nvda.spoken.clear()
		workflow = start()
		if way == "refuses":
			studio.device.errors["waveInAddBuffer"] = 5
		studio.device.give(_voice(seconds))
		(message,) = ends(workflow)
		if kept:
			assert len(_content(message[1:])) == RATE * 2 * seconds
			assert any("What you said before that was recorded" in text for text in nvda.spoken)
		else:
			assert "stopped working, and nothing" in message


def test_buffers_that_windows_keeps_stay_in_memory(studio, start, engine, ends):
	from keycubes.actions.builtins import _microphone

	studio.device.errors["waveInClose"] = 33
	workflow = start()
	engine.run_workflow(workflow)
	ends(workflow)
	assert len(_microphone._not_returned) == 1 and len(_microphone._not_returned[0]) == 10


def test_a_full_disk(studio, start, ends, engine, monkeypatch):
	def fail(*_args):
		raise OSError

	monkeypatch.setattr(studio.module, "save", fail)
	workflow = start()
	studio.device.give(_voice(1))
	engine.run_workflow(workflow)
	assert "disk may be full" in ends(workflow)[0]


# -- Escape ----------------------------------------------------------------------------
def test_escape_drops_the_recording(studio, start, ends, engine, press, nvda):
	workflow = start(speak=True)
	studio.device.give(_voice(1))
	assert not press()  # the app does not get it
	assert ends(workflow) == [] and "say Recording finished" not in studio.events
	assert studio.events[studio.events.index("close") :][:3] == ["close", "tone cancelled", "say Recording cancelled"]
	assert not list(studio.folder.iterdir())
	assert not press(repeated=True)  # the key is still down
	assert press()  # and from here on, it belongs to the app again


def test_escape_without_speech(studio, start, ends, press, nvda):
	workflow = start()
	assert not press()
	assert ends(workflow) == [] and nvda.spoken == [] and "tone cancelled" in studio.events


@pytest.mark.parametrize("modifier", ["shift", "control", "alt", "windows", "NVDA"])
def test_escape_with_a_modifier_and_other_keys_pass(studio, start, press, modifier):
	start()
	assert press(modifiers=[modifier]) and press(vk=0x41) and studio.device.open


def test_escape_belongs_to_an_open_menu(studio, start, press):
	import inputCore

	start()
	inputCore.manager._captureFunc = lambda gesture: False
	assert press()
	inputCore.manager._captureFunc = None
	assert studio.device.open


def test_escape_before_and_after_the_recording(studio, start, ends, engine, press, nvda):
	studio.silent = False
	workflow = start(wait=False)
	nvda.pump_until(lambda: studio.pending)
	assert press()  # NVDA is still speaking
	studio.speech_is_over()
	nvda.pump_until(studio.device.opened.is_set)
	studio.device.give(_voice(1))
	engine.run_workflow(workflow)
	nvda.pump_until(lambda: not studio.device.open)
	assert press()
	assert ends(workflow)[0].startswith("=")


def test_a_wait_that_never_ends_takes_one_press(engine, nvda, press):
	from keycubes import escape_key

	ctx = types.SimpleNamespace(call_on_main=lambda fn: fn())
	with escape_key.pressed(ctx) as outer, escape_key.pressed(ctx) as inner:
		assert not press() and inner.is_set() and not outer.is_set()  # the latest one
		assert not press() and outer.is_set()
		assert press() and press()
	escape_key.end()
	import inputCore

	assert not inputCore.decide_executeGesture.handlers
	escape_key.end()


def test_the_first_recording_explains_escape(studio, start, ends, engine, monkeypatch):
	monkeypatch.setattr(studio.module, "_escape_explained", False)
	for expected in ("Recording. Escape cancels.", "Recording"):
		studio.events.clear()
		workflow = start(speak=True)
		assert studio.events[:2] == ["braille " + expected, "say " + expected]
		engine.run_workflow(workflow)
		ends(workflow)


# -- releasing the microphone ---------------------------------------------------------
def test_stopping_the_workflow_drops_the_recording(studio, start, ends, engine):
	workflow = start()
	studio.device.give(_voice(1))
	engine.cancel_all()
	assert ends(workflow) == [] and studio.events[-1] == "close"
	assert not list(studio.folder.iterdir())


@pytest.mark.parametrize("what", ["lock", "secure", "sleep"])
def test_locking_and_sleeping_drop_the_recording(studio, start, ends, what):
	workflow = start()
	studio.device.give(_voice(1))
	studio.lock.notify(isNowLocked=False)
	studio.secure.notify(isSecureDesktop=False)
	studio.window.notify(msg=0x218, wParam=0xA, lParam=0)
	assert studio.device.open
	if what == "sleep":
		studio.window.notify(msg=0x218, wParam=4, lParam=0)
		assert not studio.device.open  # before Windows gets an answer
	else:
		studio.lock.notify(isNowLocked=True) if what == "lock" else studio.secure.notify(isSecureDesktop=True)
	assert "The recording was dropped" in ends(workflow)[0]
	assert not list(studio.folder.iterdir())


def test_no_recording_while_the_computer_is_locked(studio, start, ends, nvda):
	nvda.locked = True
	assert "The recording was dropped" in ends(start(wait=False))[0]
	assert "open" not in studio.events


@pytest.mark.parametrize("nvda_exiting", [True, False])
def test_the_end_of_the_plugin_releases_the_microphone(studio, start, engine, nvda, nvda_exiting):
	start()
	studio.device.give(_voice(1))
	engine.shut_down(nvda_exiting)
	assert not studio.device.open  # at once: the main thread has not done anything else
	nvda.pump_until(lambda: not engine._runs)
	assert nvda.spoken == [] and not list(studio.folder.iterdir())
	engine._shut_down = False


# -- who starts and finishes ----------------------------------------------------------
def _store(*workflows):
	from keycubes.model import Category, Store

	return Store(categories=[Category(name="C", workflows=list(workflows))])


@pytest.mark.parametrize("which", ["outer", "inner"])
def test_a_workflow_that_runs_the_recording_one(studio, engine, nvda, ends, which):
	"""Both finish the recording. After it, the inner one can start by itself."""
	from keycubes.model import Workflow

	inner = Workflow(name="inner", actions=[action("recordAudio")], onStart=[], onFinish=[])
	outer = Workflow(
		name="outer",
		actions=[action("runSubWorkflow", workflowId=inner.id), action("wait", length=60000, unit="milliseconds")],
		onStart=[],
		onFinish=[],
	)
	other = Workflow(name="other", actions=[action("announce", message="=other")], onStart=[], onFinish=[])
	store = _store(inner, outer, other)
	engine.run_workflow(outer, store=store)
	nvda.pump_until(studio.device.opened.is_set)
	engine.run_workflow(other, store=store)
	assert ends(other) == ["=other"] and studio.device.open  # it has nothing to do with this one
	studio.device.give(_voice(1))
	engine.run_workflow({"outer": outer, "inner": inner}[which], store=store)
	nvda.pump_until(lambda: not studio.device.open)
	assert len(engine._runs) == 1
	nvda.pump_until(lambda: not any(run.next_start for run in engine._runs))
	engine.run_workflow(inner, store=store)
	assert len(engine._runs) == 2


def test_the_copy_of_run_now_counts_as_the_same_workflow(studio, start, engine, ends):
	import copy

	workflow = start()
	studio.device.give(_voice(1))
	engine.run_workflow(copy.deepcopy(workflow), store=_store())
	assert ends(workflow)[0].startswith("=")


def test_a_second_press_during_the_end_starts_nothing(studio, start, engine, ends, monkeypatch):
	workflow = start()
	studio.device.give(_voice(1))
	save, presses = studio.module.save, []

	def slow(*args):
		engine.run_workflow(workflow)
		presses.append(len(engine._runs))
		save(*args)

	monkeypatch.setattr(studio.module, "save", slow)
	engine.run_workflow(workflow)
	assert ends(workflow)[0].startswith("=") and presses == [1]


def test_a_trigger_neither_records_nor_finishes(studio, start, engine, nvda, ends):
	workflow = start()
	engine.run_workflow(workflow, automatic=True)
	nvda.pump_until(lambda: len(engine._runs) == 1)
	assert studio.device.open and any("Only you can start a recording" in text for text in nvda.spoken)


def test_only_one_recording_at_a_time(studio, start, ends):
	first = start()
	second = start(wait=False)
	assert "Another recording is in progress" in ends(second)[0] and studio.device.open
	assert first.id != second.id


def test_several_recordings_in_one_workflow(studio, start, engine, nvda, ends):
	steps = [action("recordAudio"), action("announce", message="={previous}")] * 2
	workflow = start(*steps)
	for seconds in (1, 2):
		nvda.pump_until(studio.device.opened.is_set)
		studio.device.give(_voice(seconds))
		engine.run_workflow(workflow)
		nvda.pump_until(lambda: not studio.device.open)
	assert [len(_content(message[1:])) for message in ends(workflow)] == [RATE * 2, RATE * 4]


def test_a_failure_workflow_can_record(studio, engine, nvda, ends):
	from keycubes.model import Workflow

	handler = Workflow(name="handler", actions=[action("recordAudio"), action("announce", message="={previous}")])
	failing = Workflow(name="failing", actions=[action("recordAudio", beep=False)], onFailure=handler.id)
	engine.run_workflow(failing, store=_store(handler, failing))
	nvda.pump_until(studio.device.opened.is_set)
	studio.device.give(_voice(1))
	engine.run_workflow(handler, store=_store(handler, failing))
	assert ends(failing)[-1].startswith("=")
