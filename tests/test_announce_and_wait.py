"""Announce message with "Wait until this is done": when the wait ends. The option in the editor is that of every other
action.

The speech of NVDA here does what speech.speech and speech.manager do, as far as a message can notice it. Nothing in it goes
on by itself: a test says when the synthesizer has finished an utterance."""

import enum
import sys
import threading
import time
import types

import pytest
from keycubes_helpers import action, at_most

SpeechMode = enum.IntEnum("SpeechMode", {"off": 0, "beeps": 1, "talk": 2, "onDemand": 3})


class _Point:
	"""An extension point of NVDA. An error of a handler never reaches the code of NVDA; here it fails the test."""

	def __init__(self):
		self.handlers = []

	def register(self, handler):
		self.handlers.append(handler)

	def unregister(self, handler):
		if handler not in self.handlers:
			return False
		self.handlers.remove(handler)
		return True

	def notify(self, **kwargs):
		for handler in list(self.handlers):
			names = handler.__code__.co_varnames if hasattr(handler, "__code__") else ()
			handler(**{name: value for name, value in kwargs.items() if name in names})

	def apply(self, value):
		for handler in list(self.handlers):
			value = handler(value)
		return value


class _Callback:
	def __init__(self, callback, name=None):
		self.run = callback


class _Cancellable:
	pass


class _Param:
	def __init__(self, value=None, multiplier=1):
		self.value = value or multiplier


class _Speech:
	def __init__(self):
		self.mode, self.isPaused, self.canceled = SpeechMode.talk, False, True
		self.queues = {"now": [], "normal": []}
		self.now = None  # the queue whose first utterance the synthesizer has
		self.said, self.sequences, self.interrupted = [], [], []
		self.index_reached = _Point()
		self.synth = types.SimpleNamespace(name="espeak", supportedNotifications={self.index_reached})
		names = ("filter", "queued", "silenced", "paused", "synth_speaks", "synth_changed")
		self.points = {name: _Point() for name in names}

	# speech.speech
	def speak(self, sequence, priority=None):
		assert threading.current_thread() is threading.main_thread()
		sequence = self.points["filter"].apply(sequence)
		if not sequence or self.mode is not SpeechMode.talk:
			return
		if self.isPaused:
			self.cancelSpeech()
		self.canceled = False
		self.points["queued"].notify(speechSequence=sequence)
		self.sequences.append(sequence)
		queue = self.queues["now" if priority == "now" else "normal"]
		queue.append(sequence)
		if priority == "now" and len(queue) == 1 and self.now:
			self.interrupted.append(_text(self.now[0]))
			self.now = None
		self._push()

	def cancelSpeech(self):
		if self.canceled or self.mode in (SpeechMode.off, SpeechMode.beeps):
			return
		self._clear()
		self.points["silenced"].notify()
		self.canceled, self.isPaused = True, False

	def pauseSpeech(self, switch):
		self.points["paused"].notify(switch=switch)
		self.isPaused, self.canceled = switch, False

	# speech.manager
	def _clear(self):
		self.now = None
		for queue in self.queues.values():
			queue.clear()

	def _push(self):
		while self.now is None:
			queue = self.queues["now"] or self.queues["normal"]
			if not queue:
				return
			if not _is_wanted(queue[0]):
				queue.pop(0)
				continue
			self.now = queue
			self.points["synth_speaks"].notify(speechSequence=queue[0])
			self.said.append(_text(queue[0]))

	def finish(self):
		"""The synthesizer has come to the end of what it is speaking."""
		sequence, self.now = self.now.pop(0), None
		for item in sequence:
			if isinstance(item, _Callback):
				item.run()
		self._push()

	def removeCancelledSpeechCommands(self):
		if self.now and not _is_wanted(self.now[0]):
			self.now.pop(0)
			self.now = None
			self._push()

	# synthDriverHandler
	def change_synth(self, **attributes):
		self.synth = types.SimpleNamespace(**{**vars(self.synth), **attributes})
		self.points["synth_changed"].notify(synth=self.synth, isFallback=False)


def _text(sequence):
	return "".join(item for item in sequence if isinstance(item, str))


def _is_wanted(sequence):
	return all(item._checkIfValid() for item in sequence if isinstance(item, _Cancellable))


@pytest.fixture
def speech(nvda, monkeypatch):
	state = _Speech()
	points = state.points
	stubs = {
		"speech": dict(
			speak=state.speak, cancelSpeech=state.cancelSpeech, _manager=state, SpeechMode=SpeechMode,
			getState=lambda: types.SimpleNamespace(speechMode=state.mode, isPaused=state.isPaused),
		),
		"speech.commands": dict(
			CallbackCommand=_Callback, _CancellableSpeechCommand=_Cancellable,
			LangChangeCommand=_Param, RateCommand=_Param, VolumeCommand=_Param,
		),
		"speech.extensions": dict(
			filter_speechSequence=points["filter"], pre_speechQueued=points["queued"],
			speechCanceled=points["silenced"], post_speechPaused=points["paused"],
		),
		"synthDriverHandler": dict(
			getSynth=lambda: state.synth, synthIndexReached=state.index_reached,
			pre_synthSpeak=points["synth_speaks"], synthChanged=points["synth_changed"],
		),
		"braille": dict(handler=types.SimpleNamespace(message=lambda text: None)),
	}  # fmt: skip
	for name, content in stubs.items():
		module = types.ModuleType(name)
		module.__dict__.update(content)
		monkeypatch.setitem(sys.modules, name, module)

	class Speech(dict):
		_cache = {}

	monkeypatch.setattr(sys.modules["config"], "conf", {"speech": Speech(autoLanguageSwitching=True)}, raising=False)
	sys.modules["speech.priorities"].Spri.NORMAL = "normal"
	monkeypatch.setattr(sys.modules["ui"], "message", lambda text, speechPriority=None: state.speak([text], speechPriority))
	return state


@pytest.fixture
def start(nvda, engine, speech):
	"""Start a workflow. Afterwards, nothing of it may be left in NVDA, however it has ended."""
	from keycubes.model import Workflow

	def _start(*actions, until=None):
		workflow = Workflow(name="W", actions=list(actions), onStart=[], onFinish=[])
		engine.run_workflow(workflow)
		nvda.pump_until(lambda: until in speech.said if until else not engine.running())
		return workflow

	yield _start
	engine.cancel_all()
	nvda.pump_until(lambda: not engine.running())
	assert not any(point.handlers for point in speech.points.values())


@pytest.fixture
def ends(nvda, engine):
	def _ends():
		nvda.pump_until(lambda: not engine.running())

	return _ends


@pytest.fixture
def waits(nvda, engine):
	"""That a workflow goes on waiting. This can only be seen by looking for a moment."""

	def _waits():
		until = time.monotonic() + 0.25
		while time.monotonic() < until:
			nvda.pump()
			assert engine.running()
			time.sleep(0.01)
		return True

	return _waits


@pytest.fixture
def taken(nvda, speech):
	"""Wait until this many messages are with NVDA."""

	def _taken(count=1):
		nvda.pump_until(lambda: len(speech.points["silenced"].handlers) == count)

	return _taken


def _say(text, wait=True, **params):
	result = action("announce", message=text, **params)
	result.waitUntilFinished = wait
	return result


def _meanwhile(main, beside):
	result = action("doMeanwhile")
	result.children = {"do": list(main), "meanwhile": list(beside)}
	return result


_STYLES = [{}, {"language": "ar"}, {"rate": "150", "volume": "50"}]


# -- the end of the message -----------------------------------------------------------------------------------
@pytest.mark.parametrize("params", _STYLES)
def test_the_next_action_starts_after_the_message(speech, start, ends, waits, params):
	start(_say("first", **params), _say("second", wait=False), until="first")
	assert waits() and speech.said == ["first"]
	speech.finish()
	ends()
	assert speech.said == ["first", "second"]


@pytest.mark.parametrize("params", _STYLES)
@pytest.mark.parametrize("wait", [None, False])
def test_without_the_option_nothing_waits(speech, start, params, wait):
	start(_say("first", wait=wait, **params), _say("second", wait=wait))
	assert speech.said == ["first"] and len(speech.queues["normal"]) == 2
	assert not any(isinstance(item, _Callback) for sequence in speech.sequences for item in sequence)


@pytest.mark.parametrize("params", _STYLES)
@pytest.mark.parametrize(("when", "interrupts"), [("auto", False), ("wait", False), ("interrupt", True)])
def test_while_nvda_is_speaking(speech, start, ends, waits, params, when, interrupts):
	speech.speak(["earlier"])
	start(_say("message", whenSpeaking=when, **params), until="message" if interrupts else "earlier")
	if not interrupts:
		assert waits()
		speech.finish()
	assert speech.said == ["earlier", "message"] and speech.interrupted == ["earlier"] * interrupts
	assert waits()
	speech.finish()
	ends()


def test_speech_that_interrupts_the_message_only_makes_it_later(speech, start, ends, waits):
	start(_say("message"), until="message")
	speech.speak(["urgent"], "now")
	speech.finish()
	assert waits() and speech.said == ["message", "urgent", "message"]
	speech.finish()
	ends()


def test_a_blank_message_does_not_wait(speech, start):
	start(action("setVariable", name="a", value=""), _say("{a}"), _say("{a}", language="ar"))
	assert not speech.said


def test_a_change_until_the_end_of_the_workflow_stays_for_the_whole_message(speech, start, ends, waits):
	"""What "NVDA setting" does for a voice."""
	from keycubes.actions import registry
	from keycubes.actions.base import KeycubesAction

	voice = ["own"]

	class Lend(KeycubesAction):
		id = displayName = "test.lend"

		def run(self, ctx, params, input):
			ctx.at_end(voice.append, "own")
			voice.append("other")

	registry.register(Lend)
	try:
		start(action("test.lend"), _say("text"), until="text")
		assert waits() and voice == ["own", "other"]
		speech.finish()
		ends()
		assert voice == ["own", "other", "own"]
	finally:
		registry.unregister(Lend)


# -- the message is never spoken to its end -------------------------------------------------------------------
@pytest.mark.parametrize("params", _STYLES)
@pytest.mark.parametrize("earlier", [False, True])
def test_the_user_silences_speech(speech, start, ends, taken, params, earlier):
	"""Also before the synthesizer has got to the message."""
	if earlier:
		speech.speak(["earlier"])
	start(_say("message", **params), _say("next", wait=False), until="earlier" if earlier else "message")
	taken()
	speech.cancelSpeech()
	ends()
	assert speech.said[-1] == "next"


@pytest.mark.parametrize("params", _STYLES)
@pytest.mark.parametrize("mode", [SpeechMode.off, SpeechMode.beeps, SpeechMode.onDemand])
def test_nvda_does_not_speak(speech, start, params, mode):
	speech.mode = mode
	start(_say("message", **params))
	assert not speech.said


def test_the_speech_mode_changes_during_the_message(speech, start, ends, waits):
	"""The command of NVDA silences speech before it changes the mode. If something else changes it, NVDA still speaks
	the message to its end."""
	start(_say("message"), until="message")
	speech.mode = SpeechMode.off
	speech.cancelSpeech()  # which does nothing in this mode
	assert waits()
	speech.finish()
	ends()


@pytest.mark.parametrize("params", _STYLES)
def test_a_synthesizer_that_never_says_where_it_is(speech, start, params):
	speech.synth.supportedNotifications = frozenset()  # as for "No speech"
	start(_say("message", **params))
	assert speech.said == ["message"]


@pytest.mark.parametrize("params", _STYLES)
def test_an_error_of_the_synthesizer_is_one_of_the_action(speech, start, monkeypatch, params):
	from keycubes import history

	def fail(speechSequence):
		raise OSError("no device")

	monkeypatch.setattr(sys.modules["ui"], "message", lambda text, speechPriority=None: speech.speak([text]))
	monkeypatch.setattr(speech.points["queued"], "notify", lambda **kwargs: fail(**kwargs) if "message" in kwargs["speechSequence"] else None)
	start(_say("message", **params), _say("never"))
	entry = history.entries()[0]
	assert (entry.result, entry.error) == (history.FAILED, "no device")
	assert speech.said == ["Error in Announce message: no device"]


def test_another_add_on_leaves_nothing_of_the_message(speech, start):
	def nothing(sequence):
		return []

	speech.points["filter"].register(nothing)
	start(_say("message"))
	speech.points["filter"].unregister(nothing)
	assert not speech.said


@pytest.fixture
def clock(speech, monkeypatch, engine):
	"""The time for the last resort, which a test sets. ``allowed`` is how long the synthesizer still has."""
	import keycubes.actions  # noqa: F401 - loads the built-in actions
	from keycubes.actions.builtins import _speaking

	state = types.SimpleNamespace(now=1000.0, module=_speaking)
	monkeypatch.setattr(_speaking, "time", types.SimpleNamespace(monotonic=lambda: state.now))
	monkeypatch.setattr(_speaking, "_CHECK_S", 0.01)
	return state


def test_the_last_resort_leaves_time_for_a_long_text(speech, clock, start, ends, waits):
	text = "a long text " * 1000
	start(_say(text), until=text)
	clock.now += len(text) / 5  # a very slow voice
	assert waits()
	clock.now += len(text)
	ends()
	assert not speech.canceled  # nothing is cut off


def test_the_last_resort_starts_again_with_everything_that_is_spoken_before(speech, clock, start, ends, waits, taken):
	speech.speak(["earlier"]), speech.speak(["also earlier"])
	start(_say("message"), until="earlier")
	taken()
	clock.now += 1500  # nobody knows how long the first one is
	assert waits()
	for _utterance in range(2):
		speech.finish()
		clock.now += 50
		assert waits()
	clock.now += 50
	ends()


def test_paused_speech_is_not_late(speech, clock, start, ends, waits):
	start(_say("message"), until="message")
	speech.pauseSpeech(True)
	clock.now += 100000
	assert waits()
	speech.pauseSpeech(False)
	clock.now += 50
	assert waits()
	speech.finish()
	ends()


def test_a_message_while_speech_is_paused(speech, start, ends, waits):
	"""NVDA silences what was paused, which is not the end of the message."""
	speech.speak(["earlier"])
	speech.pauseSpeech(True)
	start(_say("message"), until="message")
	assert waits()
	speech.finish()
	ends()


def test_a_new_synthesizer(speech, clock, start, ends, waits):
	"""It knows nothing of what the one before it was speaking."""
	start(_say("message"), until="message")
	speech.change_synth(name="oneCore")
	clock.now += 4
	assert waits()
	clock.now += 2
	ends()


# -- stopping -------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("params", _STYLES)
def test_the_stop_command_ends_the_wait_at_once(engine, speech, start, ends, params):
	from keycubes import history

	start(_say("message", **params), _say("never"), until="message")
	begun = time.monotonic()
	assert engine.cancel_all() == 1
	ends()
	assert time.monotonic() - begun < at_most(2) and speech.said == ["message"]
	assert history.entries()[0].result == history.STOPPED


def test_a_stop_before_nvda_has_got_the_message(engine, nvda, speech):
	from keycubes.model import Workflow

	engine.run_workflow(Workflow(name="W", actions=[_say("never")], onStart=[], onFinish=[]))
	deadline = time.monotonic() + 5
	while nvda.queue.empty():  # the main thread is busy
		assert time.monotonic() < deadline
	engine.cancel_all()
	nvda.pump_until(lambda: not engine.running())
	assert not any(point.handlers for point in speech.points.values())


# -- in the blocks of Do something meanwhile ------------------------------------------------------------------
@pytest.mark.parametrize("params", _STYLES)
def test_the_end_of_do_cuts_off_a_message_of_meanwhile(speech, start, ends, params):
	event = action("wait", length=0.2, unit="seconds")
	start(_meanwhile([event], [_say("reminder", **params), _say("never")]), _say("after"), until="after")
	assert speech.said == ["reminder", "after"]
	speech.finish()
	ends()


def test_do_waits_for_its_message(speech, start, ends, waits):
	start(_meanwhile([_say("main")], [action("wait", length=60, unit="minutes")]), until="main")
	assert waits()
	speech.finish()
	ends()


def test_both_blocks_wait_for_their_own_message(speech, start, ends, taken):
	main = [action("wait", length=0.1, unit="seconds"), _say("main")]
	start(_meanwhile(main, [_say("beside"), action("wait", length=60, unit="minutes")]), until="beside")
	taken(2)
	speech.finish()
	taken(1)
	assert speech.said == ["beside", "main"]
	speech.finish()
	ends()


def test_the_main_thread_cannot_wait_for_a_message(engine, nvda, speech, step):
	from keycubes.model import Workflow

	errors = []

	def on_main(ctx):
		for text in ("told", ""):
			try:
				ctx.speak(text, wait=True)
			except RuntimeError as e:
				errors.append(str(e))
		ctx.speak("without waiting")

	workflow = Workflow(name="W", actions=[step(lambda ctx: ctx.call_on_main(on_main, ctx))], onStart=[], onFinish=[])
	engine.run_workflow(workflow)
	threading.Timer(3, engine.cancel_all).start()  # so that nothing hangs without the check
	nvda.pump_until(lambda: not engine.running())
	assert len(errors) == 2 and "must not be called on the main thread" in errors[0]
	assert speech.said == ["without waiting"]


# -- the public interface ---------------------------------------------------------------------------------------
def test_other_add_ons_can_wait_in_the_same_way(speech, start, ends, waits):
	from keycubes import api

	class Tell(api.KeycubesAction):
		id = "other.tell"
		displayName = "Tell"

		def run(self, ctx, params, input):
			ctx.speak("", wait=True)
			ctx.speak("told", wait=True)

	api.register_action(Tell)
	try:
		start(action("other.tell"), until="told")
		assert waits()
		speech.finish()
		ends()
	finally:
		api.unregister_action(Tell)
