"""The NVDA setting action against NVDA's own configuration code, of every supported release.

Each release runs in a process of its own: its config package, synthesizer base classes and
extension points are taken from the clone; whatever else they import is a mock.
"""
import importlib, importlib.abc, importlib.machinery, io, os, subprocess, sys, tarfile, tempfile, types
from pathlib import Path
from unittest.mock import MagicMock

from nvda_clone import NVDA

ROOT = Path(__file__).resolve().parent.parent.parent
RELEASES = ("release-2026.1", "release-2026.3.3")
REAL = {
	"config", "extensionPoints", "autoSettingsUtils", "baseObject", "driverHandler", "synthDriverHandler",
	"synthSettingsRing", "utils", "garbageHandler", "addonAPIVersion",
}  # fmt: skip


def check(release, folder):
	archive = subprocess.run(["git", "-C", str(NVDA), "archive", release, "source"], capture_output=True, check=True).stdout
	with tarfile.open(fileobj=io.BytesIO(archive)) as tar:
		members = [m for m in tar if len(p := Path(m.name).parts) > 1 and p[1].removesuffix(".py") in REAL]
		tar.extractall(folder, members, filter="data")
	source = Path(folder) / "source"

	class Mocks(importlib.abc.MetaPathFinder, importlib.abc.Loader):
		"""Stands in for NVDA's other modules."""

		def find_spec(self, name, path=None, target=None):
			top = name.partition(".")[0]
			if (top not in REAL and top != "keycubes") or name in ("config.profileUpgrader", "baseObject.log"):
				return importlib.machinery.ModuleSpec(name, self, is_package=True)

		def create_module(self, spec):
			module = MagicMock(name=spec.name)
			module.__path__, module.__spec__, module.__name__ = [], spec, spec.name
			return module

		def exec_module(self, module):
			pass

	sys.path.insert(0, str(source))
	sys.meta_path.append(Mocks())
	import builtins

	builtins._ = lambda text: text
	builtins.ngettext = lambda one, many, n: one if n == 1 else many
	builtins.pgettext = lambda context, text: text
	errors = []

	class Log:
		def __getattr__(self, level):
			def write(message, *args, **kwargs):
				if level in ("error", "exception", "critical"):
					import traceback

					errors.append(f"{message}\n{traceback.format_exc()}")

			return write

		def isEnabledFor(self, level):
			return False

	import logHandler, NVDAState, addonHandler, core, characterProcessing, globalVars

	logHandler.log = Log()
	addonHandler.AddonError, addonHandler.initTranslation = OSError, lambda: None
	core._hasShutdownBeenTriggered, globalVars.settingsRing = False, None
	characterProcessing.SymbolLevel = int
	NVDAState._allowDeprecatedAPI = lambda: True
	NVDAState.shouldWriteToDisk = lambda: True
	NVDAState.WritePaths.nvdaConfigFile = str(Path(folder) / "nvda.ini")
	NVDAState.WritePaths.getProfileConfigFile = lambda name: str(Path(folder) / f"{name}.ini")

	import config
	import synthDriverHandler
	from autoSettingsUtils.utils import paramToPercent, percentToParam
	from config import configFlags

	conf = config.conf = config.ConfigManager()
	conf._writeProfileToFile = lambda filename, profile: files.__setitem__(filename, profile.dict())
	files = {}

	class Synth(synthDriverHandler.SynthDriver):
		"""As coarse as SAPI 5, so it rounds."""

		name, description = "coarse", "Coarse"
		supportedSettings = tuple(
			getattr(synthDriverHandler.SynthDriver, kind + "Setting")() for kind in ("Rate", "Pitch", "Volume")
		)
		voice, speak = None, lambda self, sequence: None

		def __init__(self):
			super().__init__()
			self._params = {"rate": 0, "pitch": 0, "volume": 10}

		def _value(name):
			return (
				lambda self: paramToPercent(self._params[name], -10, 10),
				lambda self, value: self._params.__setitem__(name, percentToParam(value, -10, 10)),
			)

		_get_rate, _set_rate = _value("rate")
		_get_pitch, _set_pitch = _value("pitch")
		_get_volume, _set_volume = _value("volume")

	class Other(Synth):
		name = "other"

	class Voices(synthDriverHandler.SynthDriver):
		"""Late like OneCore, with voices that bring their own rate, and the settings of NVDA's synthesizers."""

		name, description = "voices", "Voices"
		speak = lambda self, sequence: None
		_rateBoost, _variant, _voice = False, "none", "a"

		def _get_supportedSettings(self):
			kinds = ["Voice", "Variant", "Rate", "RateBoost", "Pitch", "Inflection", "Volume", "UseWasapi"]
			return [getattr(synthDriverHandler.SynthDriver, kind + "Setting")() for kind in kinds]

		def __init__(self):
			super().__init__()
			self._told, self._queue = {"rate": 50, "pitch": 50, "inflection": 50, "volume": 100}, []

		def catch_up(self):
			self._told.update(self._queue)
			self._queue.clear()

		def _value(name):
			return lambda self: self._told[name], lambda self, value: self._queue.append((name, value))

		_get_rate, _set_rate = _value("rate")
		_get_pitch, _set_pitch = _value("pitch")
		_get_inflection, _set_inflection = _value("inflection")
		_get_volume, _set_volume = _value("volume")

		def _getAvailableVoices(self):
			return {id: synthDriverHandler.VoiceInfo(id, name, "en") for id, name in (("a", "Ann"), ("b", "Bob"), ("b2", "Bob"))}

		def _get_voice(self):
			return self._voice

		def _set_voice(self, id):
			if id not in self.availableVoices:
				raise LookupError(id)
			self._voice = id
			self._told["rate"] = {"a": 11, "b": 22, "b2": 33}[id]

		def _getAvailableVariants(self):
			return {id: synthDriverHandler.VoiceInfo(id, id.title()) for id in ("none", "max")}

		def _get_variant(self):
			return self._variant

		def _set_variant(self, value):
			self._variant = value

		def _get_rateBoost(self):
			return self._rateBoost

		def _set_rateBoost(self, enable):
			if enable != self._rateBoost:
				rate, self._rateBoost = self._told["rate"], enable
				self.rate = rate

	synthDriverHandler._getSynthDriver = {"coarse": Synth, "other": Other, "voices": Voices}.__getitem__
	synthDriverHandler.initialize()
	assert synthDriverHandler.setSynth("coarse"), errors
	conf["audio"]  # the output device is part of what a profile switch compares

	# The add-on's own code, without its __init__
	package = types.ModuleType("keycubes")
	package.__path__ = [str(ROOT / "addon" / "globalPlugins" / "keycubes")]
	sys.modules["keycubes"] = package
	for name in ("actions", "actions.builtins"):
		module = sys.modules["keycubes." + name] = types.ModuleType("keycubes." + name)
		module.__path__ = [str(ROOT.joinpath("addon", "globalPlugins", "keycubes", *name.split(".")))]
	settings = importlib.import_module("keycubes.actions.builtins._settings")
	temporary = importlib.import_module("keycubes.actions.builtins._temporary")

	# Every path exists, every value is accepted unchanged, and the usual value is NVDA's default.
	checker = conf.validator
	for setting in settings.SETTINGS.values():
		if not isinstance(setting, settings._Stored):
			continue
		spec = config.confspec
		for part in setting.path:
			spec = spec[part]
		default = checker.get_default_value(spec)
		assert default in setting.values.values(), (setting.id, default)
		assert setting.has_two_values or setting.usual == default, setting.id
		for name, raw in setting.values.items():
			checked = checker.check(spec, raw)
			assert checked == raw and type(checked) is type(raw), (setting.id, name)
			assert checker.check(spec, str(raw)) == raw, (setting.id, name)  # as read from the file
		if set(setting.values) == {"on", "off"}:
			assert spec.startswith("boolean"), setting.id
	by_id = settings.SETTINGS
	assert by_id["keyboard.speakTypedCharacters"].values == {
		"off": configFlags.TypingEcho.OFF, "edit controls": configFlags.TypingEcho.EDIT_CONTROLS, "always": configFlags.TypingEcho.ALWAYS,
	}  # fmt: skip
	indentation = configFlags.ReportLineIndentation
	assert by_id["documentFormatting.reportLineIndentation"].values == {
		"off": indentation.OFF, "speech": indentation.SPEECH, "tones": indentation.TONES, "both": indentation.SPEECH_AND_TONES,
	}  # fmt: skip
	flags = configFlags.ReportSpellingErrors
	assert by_id["documentFormatting.reportSpellingErrors"].values == {
		"off": flags.OFF, "speech": flags.SPEECH, "sound": flags.SOUND, "speech and sound": flags.SPEECH_AND_SOUND,
		"braille": flags.BRAILLE, "speech and braille": flags.SPEECH | flags.BRAILLE,
		"sound and braille": flags.SOUND | flags.BRAILLE, "all": flags.SPEECH_AND_SOUND | flags.BRAILLE,
	}  # fmt: skip

	def source_of(path):
		return subprocess.run(["git", "-C", str(NVDA), "show", f"{release}:source/{path}"], capture_output=True, check=True).stdout.decode()

	def namespace(path, *names):
		"""Classes and constants of a module that cannot be imported here."""
		import ast, enum

		class Shown(enum.IntEnum):  # utils.displayString
			pass

		found = {"IntEnum": enum.IntEnum, "DisplayStringIntEnum": Shown, "Self": object, "pgettext": pgettext}
		for node in ast.parse(source_of(path)).body:
			target = getattr(node, "name", None) or getattr(getattr(node, "targets", [None])[0], "id", None)
			if target in names:
				exec(compile(ast.Module([node], []), path, "exec"), found)
		return found

	levels = namespace("characterProcessing.py", "SymbolLevel", "CONFIGURABLE_SPEECH_SYMBOL_LEVELS")
	assert by_id["speech.symbolLevel"].values == {x.name.lower(): x for x in levels["CONFIGURABLE_SPEECH_SYMBOL_LEVELS"]}
	modes = namespace("speech/speech.py", "SpeechMode")["SpeechMode"]
	assert set(by_id["speechMode"].values.values()) == {mode.name for mode in modes}

	# Changing for a while, with NVDA's own sections, synthesizer settings and saving
	synth, ends = synthDriverHandler.getSynth, []
	level, rate = by_id["speech.symbolLevel"], by_id["speech.rate"]

	def lend(setting, raw, run="run"):
		temporary.change(setting, setting.place(), raw, run, lambda fn, *args: ends.append((fn, args)))

	def end():
		while ends:
			fn, args = ends.pop()
			fn(*args)

	def saved():
		files.clear()
		conf.save()
		return dict(files)

	rate.write(rate.place(), 40)
	before = saved()
	lend(level, 300), lend(rate, 72)
	assert conf["speech"]["symbolLevel"] == 300 and synth().rate == conf["speech"]["coarse"]["rate"] == 70
	assert saved() == before, "a temporary value reached the file"
	synth().saveSettings()  # the settings dialog, a change of voice, another synthesizer
	conf["speech"]["symbolLevel"] = 300
	assert saved() == before
	end()
	assert conf["speech"]["symbolLevel"] == 100 and synth().rate == 40 and saved() == before

	# The user changes them meanwhile.
	lend(level, 300), lend(rate, 72)
	conf["speech"]["symbolLevel"] = 200
	synth().rate = 90
	conf["speech"]["coarse"]["rate"] = 90
	end()
	assert conf["speech"]["symbolLevel"] == 200 and synth().rate == conf["speech"]["coarse"]["rate"] == 90
	conf["speech"]["symbolLevel"] = 100
	rate.write(rate.place(), 40)

	# A profile with the same synthesizer, and one with another
	(Path(folder) / "work.ini").write_text("[speech]\nsymbolLevel = 200\n[[coarse]]\nrate = 70\n")
	(Path(folder) / "read.ini").write_text("[speech]\nsynth = other\n")
	before = saved()
	for notify in (True, False):
		lend(level, 300), lend(rate, 72)
		if notify:
			conf.manualActivateProfile("work")
		else:  # speech.manager, for a profile that belongs to a part of the speech
			trigger = types.SimpleNamespace(profileName="work", _shouldNotifyProfileSwitch=False)
			conf._triggerProfileEnter(trigger)
			synthDriverHandler.handlePostConfigProfileSwitch(resetSpeechIfNeeded=False)
		assert conf["speech"]["symbolLevel"] == 200 and synth().rate == 70
		end()
		assert conf["speech"]["symbolLevel"] == 200 and synth().rate == 70 and saved() == before, saved()
		if notify:
			conf.manualActivateProfile(None)
		else:
			conf._triggerProfileExit(trigger)
			synthDriverHandler.handlePostConfigProfileSwitch(resetSpeechIfNeeded=False)
		assert conf["speech"]["symbolLevel"] == 100 and synth().rate == 40
	lend(rate, 72)
	conf.manualActivateProfile("read")
	assert synth().name == "other"
	end()
	section = conf.profiles[-1]["speech"].get("coarse", {})
	assert str(section.get("rate", 40)) == "40", f"the temporary value is in the profile: {section}"
	conf.manualActivateProfile(None)
	assert synth().name == "coarse" and synth().rate == 40

	# The settings of the synthesizer, with its own classes
	assert synthDriverHandler.setSynth("voices"), errors
	ids = [setting.id for setting in settings.available()]
	assert ids[1:9] == ["speech.rate", "speech.pitch", "speech.volume", *("synth." + x for x in ("voice", "variant", "rateBoost", "inflection", "useWasapi"))]
	voice = settings.find("synth.voice")
	assert voice.label == "Voice (Speech)" and list(voice.values) == ["Ann", "Bob (b)", "Bob (b2)"] == voice.suggestions()
	assert (voice.parse("ann"), voice.parse("B2"), voice.name("b")) == ("a", "b2", "Bob (b)")
	assert settings.find("synth.useWasapi").values == {"on": True, "off": False} and settings.find("synth.inflection").values == range(101)
	loaded = sys.modules["speechDictHandler"].loadVoiceDict
	voice.write(voice.place(), "b")
	synth().catch_up()
	assert conf["speech"]["voices"]["voice"] == "b" and loaded.call_args[0][0] is synth()
	for id, raw in (("synth.voice", "a"), ("speech.rate", 40), ("speech.pitch", 45), ("synth.variant", "none"), ("synth.rateBoost", False)):
		setting = settings.find(id)
		setting.write(setting.place(), raw)
		assert setting.read(setting.place()) == raw
	synth().catch_up()
	told = lambda: {x.id: getattr(synth(), x.id) for x in synth().supportedSettings}
	base = lambda: saved()[conf.profiles[0].filename]
	before, at_first = base(), told()
	assert at_first["rate"] == 40 and before["speech"]["voices"]["rate"] in (40, "40"), before
	for catch_up in (True, False):
		for id, raw in (("speech.rate", 90), ("synth.voice", "b2"), ("synth.rateBoost", True), ("synth.variant", "max"), ("speech.volume", 57)):
			lend(settings.find(id), raw)
		assert base() == before, "a temporary value of the synthesizer reached the file"
		if catch_up:
			synth().catch_up()
			assert (synth().voice, synth().rate, synth().rateBoost, synth().variant) == ("b2", 90, True, "max")
		assert base() == before
		synth().saveSettings()
		assert not catch_up or base() == before
		end()
		assert base() == before, "before the synthesizer has caught up"
		synth().catch_up()
		assert told() == at_first and base() == before
	# The user turns the synth settings ring meanwhile.
	lend(voice, "b"), lend(rate, 90)
	synth().catch_up()
	ring = globalVars.settingsRing
	assert type(ring).__module__ == "synthSettingsRing"
	ring._current = next(i for i, x in enumerate(ring.settings) if x.setting.id == "pitch")
	ring.increase()
	synth().catch_up()  # NVDA speaks the new value
	ring._current = next(i for i, x in enumerate(ring.settings) if x.setting.id == "voice")
	ring.last()
	synth().catch_up()
	end()
	synth().catch_up()
	assert told() == {**at_first, "voice": "b2", "pitch": 50, "rate": 33}, told()  # with the rate of the chosen voice
	voice.write(voice.place(), "a")
	pitch = settings.find("speech.pitch")
	pitch.write(pitch.place(), 45), rate.write(rate.place(), 40)
	synth().catch_up()
	assert told() == at_first and base() == before
	# Profiles during a temporary voice: the same synthesizer, with the lent voice, and another synthesizer
	(Path(folder) / "voice.ini").write_text("[speech]\n[[voices]]\nvoice = b\nrate = 90\n")
	for profile, expected in (("voice", {**at_first, "voice": "b", "rate": 90}), ("read", None)):
		lend(voice, "b"), lend(rate, 90)
		conf.manualActivateProfile(profile)
		if expected:
			synth().catch_up()
			assert told() == expected, told()
		end()
		section = conf.profiles[-1]["speech"].get("voices", {})
		assert {**section} == ({"voice": "b", "rate": "90"} if expected else {}), section
		conf.manualActivateProfile(None)
		synth().catch_up()
		assert synth().name == "voices" and told() == at_first and base() == before

	# Factory reset during the change
	lend(level, 300)
	conf.reset()
	end()
	assert conf["speech"]["symbolLevel"] == 100
	assert not temporary._loans and not errors, errors
	print(release, "OK")


if len(sys.argv) > 1:
	check(*sys.argv[1:])
else:
	failed = False
	for _release in RELEASES:
		with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as _folder:
			failed |= bool(subprocess.run([sys.executable, __file__, _release, _folder]).returncode)
	print("FAILED" if failed else "ALL OK")
