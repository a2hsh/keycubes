# -*- coding: UTF-8 -*-
# Keycubes - the settings of the current synthesizer, for the action NVDA setting (not an action).
#
# Three things make them different from the other settings of NVDA:
#
# - NVDA saves the values of the synthesizer by itself: with the configuration, also on exit, and
#   when another synthesizer takes over (AutoSettings.saveSettings). It leaves out a value that
#   equals the one it reads from the configuration. See _Cover.
# - The synthesizer may be late: eSpeak while it speaks, and OneCore until it speaks again, still
#   tell the old rate, pitch and volume after a change. See _Late and _Leftovers.
# - A change of the voice can change other settings too. See SynthLoan.
#
# Synthesizers of other add-ons can raise any exception from any property.
#
# Everything except seen, label() and the attributes of a setting needs NVDA's main thread.

from __future__ import annotations

import weakref
from dataclasses import dataclass, field
from functools import cached_property
from typing import Any, Callable, Union

from logHandler import log

from ...translation import _
from ._setting_base import ON_OFF, SPEECH, Loan, Setting

_PREFIX = "synth."
_VOICE = "voice"
# These have fixed entries in the list of _settings.py.
_LISTED = ("rate", "pitch", "volume")


def _synth() -> Any:
	import synthDriverHandler

	return synthDriverHandler.getSynth()


def _synth_name(synth: Any) -> str:
	"""The name of the synthesizer for the user."""
	try:
		return str(synth.description or synth.name)
	except Exception:
		return str(synth.name)


def _failed(setting_name: str) -> RuntimeError:
	return RuntimeError(
		_(
			# Translators: error when a synthesizer cannot read or change one of its settings. {synthesizer} is,
			# for example, eSpeak NG, and {setting} is, for example, Voice.
			'The current synthesizer is {synthesizer}. It reports an error for the setting "{setting}".'
		).format(synthesizer=_synth_name(_synth()), setting=setting_name)
	)


def _lacks(setting_name: str) -> RuntimeError:
	synth = _synth()
	if synth is None:
		# Translators: error when a workflow uses a setting of the synthesizer, but there is no synthesizer.
		return RuntimeError(_("NVDA has no synthesizer at the moment."))
	return RuntimeError(
		# Translators: error when the current synthesizer lacks a setting. {synthesizer} is, for example,
		# eSpeak NG, and {setting} is, for example, Pitch.
		_('The current synthesizer is {synthesizer}. It does not have the setting "{setting}".').format(
			synthesizer=_synth_name(synth), setting=setting_name
		)
	)


# ---------------------------------------------------------------------------
# Reading and changing values
# ---------------------------------------------------------------------------
@dataclass
class _Late:
	"""A value that the synthesizer has accepted but does not tell yet."""

	synth: weakref.ref
	raw: Any
	#: What it tells until then.
	shown: Any


_late: dict[str, _Late] = {}


def _read(synth: Any, key: str) -> Any:
	"""The value the synthesizer has, or will have as soon as it gets to it."""
	shown = getattr(synth, key)
	late = _late.get(key)
	if late is None:
		return shown
	if late.synth() is synth and late.shown == shown:
		return late.raw
	del _late[key]
	return shown


def _assign(synth: Any, key: str, raw: Any) -> None:
	"""Change a value without storing it."""
	import synthDriverHandler

	before = getattr(synth, key)
	if key == _VOICE:
		# Also loads the speech dictionary of the voice and updates the synth settings ring.
		synthDriverHandler.changeVoice(synth, raw)
	else:
		setattr(synth, key, raw)
	after = getattr(synth, key)
	_late.pop(key, None)
	if after == before != raw:
		_late[key] = _Late(weakref.ref(synth), raw, after)


def _store_all(synth: Any, section: Any) -> None:
	"""Store the values of the synthesizer as NVDA does it after a change of the voice, because
	others may have changed with it. Late values would overwrite the ones that are already stored."""
	for key in list(_late):
		_read(synth, key)  # forgets it if it is not late any more
	stored = {key: section.get(key) for key in _late if section.get(key) is not None}
	section._cache.update({key: _late[key].shown for key in stored})
	try:
		synth.saveSettings()
	finally:
		section._cache.update(stored)


def _tell(synth: Any, key: str) -> Any:
	"""The value the synthesizer tells, which may be late, or None if it raises an exception."""
	try:
		return getattr(synth, key)
	except Exception:
		log.debugWarning("Keycubes: the synthesizer cannot tell %s" % key, exc_info=True)
		return None


def _is_number(value: Any) -> bool:
	return isinstance(value, (int, float)) and not isinstance(value, bool)


# ---------------------------------------------------------------------------
# The settings
# ---------------------------------------------------------------------------
class SynthSetting(Setting):
	"""A number or an on-off setting. Its place is the name of the synthesizer and its section of
	the configuration. The name, because NVDA may load the same synthesizer again."""

	stored = True

	def __init__(self, key: str, *args, prefix: str = "speech.", **kwargs) -> None:
		super().__init__(prefix + key, *args, **kwargs)
		self.key = key

	@property
	def is_number(self) -> bool:
		return isinstance(self.values, range)

	def _is_supported(self) -> bool:
		synth = _synth()
		try:
			return synth is not None and bool(synth.isSupported(self.key))
		except Exception:
			log.error("Keycubes: the synthesizer cannot tell its settings", exc_info=True)
			return False

	def place(self):
		import config

		if not self._is_supported():
			raise _lacks(self.short_name)
		name = _synth().name
		return name, config.conf["speech"][name]

	def is_current(self, place) -> bool:
		return _is_current(place)

	def read(self, place):
		try:
			return _read(_synth(), self.key)
		except Exception as e:
			raise _failed(self.short_name) from e

	def write(self, place, raw) -> None:
		"""As synthSettingsRing does it."""
		synth = _synth()
		try:
			_assign(synth, self.key, raw)
			if self.key == _VOICE:
				_store_all(synth, place[1])
			else:
				place[1][self.key] = raw
		except Exception as e:
			raise _failed(self.short_name) from e

	def borrow(self, place) -> SynthLoan:
		return SynthLoan(place)


class VoiceMissing(ValueError):
	"""The current synthesizer does not have a voice. The message is for the user."""


class _SynthChoice(SynthSetting):
	"""A setting with a list of values of the synthesizer, such as the voice.

	Workflows see the name of a value. If several have the same name, its id is added.
	"""

	is_number = False
	has_two_values = False

	@cached_property
	def _options(self) -> list:
		"""The ``(id, name)`` of each value. Asked only once, as it can take a while."""
		try:
			options = getattr(_synth(), "available%ss" % self.key.capitalize())
			return [
				(option.id, " ".join(str(option.displayName or option.id).split()))
				for option in options.values()
			]
		except Exception as e:
			raise _failed(self.short_name) from e

	@cached_property
	def values(self) -> dict:
		names = [name for _id, name in self._options]
		return {
			(name if names.count(name) == 1 else "%s (%s)" % (name, id)): id for id, name in self._options
		}

	def parse(self, text: str) -> str:
		text = " ".join(text.split())
		if not text:
			raise ValueError(
				# Translators: error when a setting of NVDA, such as the voice, needs a value but none is given.
				_('"{setting}" needs a value. Choose one from the list.').format(setting=self.short_name)
			)
		named = [*self.values.items(), *((name, id) for id, name in self._options)]
		for fold in (str, str.casefold):
			for known in (named, [(id, id) for id, _name in self._options]):
				found = {id for name, id in known if fold(name) == fold(text)}
				if len(found) == 1:
					return found.pop()
				if found:
					raise ValueError(
						# Translators: error when, for example, two voices have the name that was given.
						_('"{setting}": several values have this name. Choose one from the list.').format(
							setting=self.short_name
						)
					)
		synthesizer = _synth_name(_synth())
		if self.key == _VOICE:
			raise VoiceMissing(
				# Translators: error when a voice is not installed. {synthesizer} is, for example, eSpeak NG.
				_("The current synthesizer is {synthesizer}. It does not have this voice.").format(
					synthesizer=synthesizer
				)
			)
		raise ValueError(
			# Translators: error when the synthesizer does not have a value, for example a variant of the voice.
			_('The current synthesizer is {synthesizer}. It does not have this value for "{setting}".').format(
				synthesizer=synthesizer, setting=self.short_name
			)
		)

	def _spoken_value(self, name: str) -> str:
		return name


#: The settings of synthesizers by id that settings() has returned, also those of earlier ones.
seen: dict[str, Setting] = {}


def _describe(declared: Any) -> SynthSetting:
	"""The setting that a synthesizer declares with a DriverSetting."""
	from autoSettingsUtils.driverSetting import BooleanDriverSetting, NumericDriverSetting

	name = declared.displayName or declared.id
	if isinstance(declared, NumericDriverSetting):
		lowest, highest = int(declared.minVal), int(declared.maxVal)
		if "volume" in declared.id.lower():
			# The user has to hear NVDA.
			lowest += -(-(highest - lowest) // 10)
		values = range(lowest, highest + 1)
		return SynthSetting(declared.id, SPEECH, name, values, usual=declared.defaultVal, prefix=_PREFIX)
	if isinstance(declared, BooleanDriverSetting):
		return SynthSetting(declared.id, SPEECH, name, ON_OFF, prefix=_PREFIX)
	return _SynthChoice(declared.id, SPEECH, name, None, prefix=_PREFIX)


def settings() -> list:
	"""The settings of the current synthesizer that are not in the list of _settings.py."""
	found: list = []
	synth = _synth()
	try:
		supported = list(synth.supportedSettings) if synth is not None else []
	except Exception:
		log.error("Keycubes: the synthesizer cannot tell its settings", exc_info=True)
		supported = []
	for declared in supported:
		try:
			# Like NVDA, leave out those that are not for the user. Without useConfig, the synthesizer
			# saves the value itself, so that nobody can promise to put it back.
			if declared.id not in _LISTED and not declared.id.startswith("_") and declared.useConfig:
				found.append(_describe(declared))
		except Exception:
			log.error("Keycubes: the synthesizer has a setting that cannot be used", exc_info=True)
	seen.update((setting.id, setting) for setting in found)
	return found


def is_id(id: str) -> bool:
	"""Whether ``id`` stands for a setting that a synthesizer declares."""
	return id.startswith(_PREFIX)


def find(id: str) -> Union[Setting, None]:
	"""The setting of the current synthesizer with this id, or None if it is not the id of one."""
	if not is_id(id):
		return None
	setting = next((setting for setting in settings() if setting.id == id), None)
	if setting is None:
		raise _lacks(_name_of(id))
	return setting


def _name_of(id: str) -> str:
	"""The name of a setting that the current synthesizer may not have."""
	key = id.removeprefix(_PREFIX)
	if id in seen:
		return seen[id].short_name
	try:
		from synthDriverHandler import SynthDriver

		# For example VoiceSetting, which makes the entry that most synthesizers use.
		return getattr(SynthDriver, key[:1].upper() + key[1:] + "Setting")().displayName
	except Exception:
		return key


def label(id: str) -> str:
	"""What to call a setting that the current synthesizer does not have, as far as Keycubes
	knows. Any thread."""
	return _name_of(id) if is_id(id) else id


def lacks(setting: Setting) -> bool:
	"""Whether ``setting`` belongs to the synthesizer, but not to the current one."""
	return isinstance(setting, SynthSetting) and not setting._is_supported()


# ---------------------------------------------------------------------------
# Changing them for a while
# ---------------------------------------------------------------------------
def _is_current(place: tuple) -> bool:
	"""Whether the synthesizer and its section of the configuration are in use."""
	import config

	synth = _synth()
	return synth is not None and synth.name == place[0] and config.conf["speech"].get(place[0]) is place[1]


def _settings_dialog_is_open() -> bool:
	"""Whether the synthesizer may have a value that the user has not confirmed yet."""
	import wx
	from gui.settingsDialogs import NVDASettingsDialog

	return any(isinstance(window, NVDASettingsDialog) for window in wx.GetTopLevelWindows())


class _Cover:
	"""Values that NVDA reads from a section of its configuration in place of the stored ones.

	A section (config.AggregatedSection) looks in its cache first, and does not store a value that
	equals the one it finds. What is only in the cache is never saved.
	"""

	def __init__(self, section: Any) -> None:
		self.section = section
		self.values: dict[str, Any] = {}

	def put(self, key: str, value: Any) -> None:
		self.section._cache[key] = value
		self.values[key] = value

	def lift(self, *keys: str) -> None:
		"""NVDA reads the stored value again. Without keys, all of them."""
		for key in keys or tuple(self.values):
			if key in self.values:
				del self.values[key]
				self.section._cache.pop(key, None)


@dataclass
class _Leftovers:
	"""Temporary values that the synthesizer still tells after they have been put back, because it is
	late or has failed. NVDA must not save them. During a save only, so that NVDA loads the right
	values if it loads the synthesizer again."""

	synth: Callable = lambda: None
	#: During a save.
	cover: Union[_Cover, None] = None
	shown: dict = field(default_factory=dict)


_leftovers = _Leftovers()


def before_save() -> None:
	"""NVDA is about to save its configuration."""
	import config

	synth = _synth()
	if synth is None or _leftovers.synth() is not synth:
		return
	_leftovers.cover = _Cover(config.conf["speech"][synth.name])
	for key, shown in list(_leftovers.shown.items()):
		if _tell(synth, key) == shown:
			_leftovers.cover.put(key, shown)
		else:
			del _leftovers.shown[key]


def after_save() -> None:
	"""NVDA has saved its configuration."""
	if _leftovers.cover is not None:
		_leftovers.cover.lift()
		_leftovers.cover = None


@dataclass
class _Before:
	"""What a setting returns to."""

	value: Any
	stored: Any


class SynthLoan(Loan):
	"""Settings of one synthesizer that workflows have changed for a while.

	One loan has all of them, because a voice can bring other values with it: whoever changes the
	voice also has to put back the rate, and that rate must not be the temporary one of another
	workflow. A number is expected to change nothing else.
	"""

	def __init__(self, place: tuple) -> None:
		self._place = place
		self._cover = _Cover(place[1])
		#: (run, key) -> (setting, raw value), the latest last.
		self._wishes = {}
		self._runs: set = set()
		#: For each setting that may have changed because of the loan.
		self._before: dict[str, _Before] = {}
		#: The values that each of them had because of the loan.
		self._lent: dict[str, list] = {}
		self._is_over = False
		self._next_cover: Union[_Cover, None] = None

	@property
	def runs(self) -> set:
		return self._runs

	def covers(self, setting: Setting, place: Any) -> bool:
		return isinstance(setting, SynthSetting) and self._place == place

	def wish(self, run: Any, setting: SynthSetting, raw: Any) -> None:
		self._notice_changes()
		self._runs.add(run)
		wish = run, setting.key
		self._wishes.pop(wish, None)
		try:
			self._remember([setting.key] if setting.is_number else self._supported_keys())
			self._wishes[wish] = setting, raw
			self._apply(setting, raw)
		except Exception as e:
			self._wishes.pop(wish, None)
			if not any(other is run for other, _key in self._wishes):
				self._runs.discard(run)
			self._renew(tuple(self._before))
			raise _failed(setting.short_name) from e
		self._put_cover()

	def end(self, run: Any) -> None:
		if run in self._runs:
			self._runs.discard(run)
			self._remove(lambda wisher, _key: wisher is run)

	def settle(self, setting: SynthSetting) -> None:
		self._remove(lambda _run, key: key == setting.key)
		self._cover.lift(setting.key)
		self._before.pop(setting.key, None)
		self._lent.pop(setting.key, None)
		self._runs = {run for run, _key in self._wishes}

	# -- the values --------------------------------------------------------------
	@staticmethod
	def _supported_keys() -> list:
		return [declared.id for declared in _synth().supportedSettings if declared.useConfig]

	def _remember(self, keys: list) -> None:
		"""Note what the settings return to, before the first change."""
		synth = _synth()
		for key in keys:
			if key in self._before:
				continue
			try:
				shown = getattr(synth, key)
				value = _read(synth, key)
			except Exception:
				log.debugWarning("Keycubes: the synthesizer cannot tell %s" % key, exc_info=True)
				continue
			stored = self._place[1].get(key)
			is_leftover = _leftovers.synth() is synth and _leftovers.shown.get(key) == shown
			# The stored number is more reliable: the synthesizer may be late or round it. For
			# anything else, it tells what it really uses, which a missing voice is not.
			if stored is not None and (_is_number(value) or is_leftover):
				value = stored
			self._before[key] = _Before(value, stored)
			self._lent[key] = []

	def _apply(self, setting: SynthSetting, raw: Any) -> None:
		synth = _synth()
		lent = self._lent[setting.key]  # first: without it, the change could not be undone
		if setting.is_number or _read(synth, setting.key) != raw:
			_assign(synth, setting.key, raw)
		lent.append(raw)
		if setting.is_number and setting.key in _late:
			lent += raw - 1, raw + 1  # OneCore rounds the volume, but does not tell it yet
		if not setting.is_number:
			# The voice may have brought its own numbers, but a workflow has asked for others.
			for other, number in list(self._wishes.values()):
				if other.is_number:
					_assign(synth, other.key, number)

	def _put_cover(self) -> None:
		"""Keep NVDA from saving what the synthesizer has at the moment."""
		synth = _synth()
		keys = set(self._before)
		if not all(setting.is_number for setting, _raw in self._wishes.values()):
			try:
				keys.update(self._supported_keys())  # the voice may have brought further ones
			except Exception:
				log.error("Keycubes: the synthesizer cannot tell its settings", exc_info=True)
		for key in keys:
			try:
				value = _read(synth, key)
			except Exception:
				continue
			self._lent.setdefault(key, []).append(value)
			self._cover.put(key, value)

	def _notice_changes(self) -> None:
		"""Somebody else may have changed a setting, most likely the user. Then the setting returns
		to that value, and all wishes for it end."""
		section = self._place[1]
		is_current = _is_current(self._place)
		for key, before in self._before.items():
			self._cover.lift(key)
			stored = section.get(key)
			if stored != before.stored:
				if self._is_ours(key, stored) and before.stored is not None:
					# NVDA has stored the temporary value.
					section[key] = before.stored
					continue
			elif is_current and self._is_unconfirmed(key):
				before.value = _read(_synth(), key)
				self._forget_wishes(key)
				continue
			else:
				continue
			before.value = before.stored = stored
			self._forget_wishes(key)

	def _forget_wishes(self, key: str) -> None:
		self._wishes = {wish: value for wish, value in self._wishes.items() if wish[1] != key}

	def _is_ours(self, key: str, value: Any) -> bool:
		return value == self._before[key].value or value in self._lent[key]

	def _is_unconfirmed(self, key: str) -> bool:
		"""Whether the user has changed the setting in NVDA's settings dialog, which is still open."""
		if not any(wished == key for _run, wished in self._wishes):
			return False
		try:
			return not self._is_ours(key, _read(_synth(), key)) and _settings_dialog_is_open()
		except Exception:
			log.debugWarning("Keycubes: cannot tell whether %s was changed" % key, exc_info=True)
			return False

	def _remove(self, is_meant: Callable) -> None:
		"""Take back wishes. ``is_meant`` gets the run and the key of each."""
		if self._is_over:
			return
		self._notice_changes()
		removed = {wish: self._wishes[wish][0] for wish in self._wishes if is_meant(*wish)}
		for wish in removed:
			del self._wishes[wish]
		if all(setting.is_number for setting in removed.values()):
			self._renew(tuple({setting.key for setting in removed.values()}))
		else:
			self._renew(tuple(self._before))

	def _renew(self, keys: tuple) -> None:
		"""Put back the settings ``keys``, and then carry out the wishes that are left."""
		if not self._wishes:
			self._finish()
			return
		self._put_back(keys)
		for setting, raw in list(self._wishes.values()):
			try:
				self._apply(setting, raw)
			except Exception:
				log.error("Keycubes: could not change %s" % setting.id, exc_info=True)
		self._put_cover()

	def _finish(self) -> None:
		"""Put everything back for good."""
		self._cover.lift()
		if _is_current(self._place):
			self._put_back(tuple(self._before))
			self._note_leftovers()
		self._before.clear()
		self._lent.clear()

	def _put_back(self, keys: tuple) -> None:
		synth = _synth()
		values = {key: self._before[key].value for key in keys if key in self._before}
		# The voice comes first, because it can change the others, and the numbers last, because
		# an on-off setting can change them.
		for key in sorted(values, key=lambda key: (key != _VOICE, _is_number(values[key]))):
			try:
				if synth.isSupported(key) and (_is_number(values[key]) or _read(synth, key) != values[key]):
					_assign(synth, key, values[key])
			except Exception:
				log.error("Keycubes: could not put back %s of the synthesizer" % key, exc_info=True)

	def _note_leftovers(self) -> None:
		synth = _synth()
		if _leftovers.synth() is not synth:
			_leftovers.synth = weakref.ref(synth)
			_leftovers.shown.clear()
		for key, before in self._before.items():
			shown = _tell(synth, key)
			_leftovers.shown.pop(key, None)
			if shown is not None and shown != before.value:
				_leftovers.shown[key] = shown

	# -- what NVDA does meanwhile ---------------------------------------------
	def before_profile_switch(self) -> None:
		"""If the profile has another synthesizer, NVDA saves the values of this one first, and in
		the profile that has just become active. Otherwise it loads the values that differ."""
		import config

		if self._is_over or _is_current(self._place):
			return
		self._is_over = True
		self._cover.lift()
		synth = _synth()
		if synth is None or synth.name != self._place[0]:
			return
		self._next_cover = _Cover(config.conf["speech"][synth.name])
		for key in self._lent:
			value = _tell(synth, key)
			if value is not None:
				self._next_cover.put(key, value)

	def after_profile_switch(self) -> None:
		cover, self._next_cover = self._next_cover, None
		if cover is None:
			return
		keys = tuple(cover.values)
		cover.lift()
		synth = _synth()
		if synth is None or synth.name != self._place[0]:
			return
		# NVDA has not loaded these, as they seemed to be the same.
		synth.loadSettings(onlyChanged=True)
		for key in keys:
			value = cover.section.get(key)
			if _is_number(value):
				_assign(synth, key, value)  # in case it is late

	def before_save(self) -> None:
		"""The synthesizer may tell another value by now, because it was late."""
		if self._is_over or not _is_current(self._place):
			return
		for key in tuple(self._cover.values):
			value = _tell(_synth(), key)
			if value is not None and not self._is_unconfirmed(key):
				self._lent[key].append(value)
				self._cover.put(key, value)

	def after_save(self) -> None:
		if not self._is_over and _is_current(self._place):
			self._put_cover()
