# -*- coding: UTF-8 -*-
# Keycubes - what all settings of NVDA have in common, for the action NVDA setting (not an action).
#
# _settings.py has the list of the settings, _synthesizer.py those of the synthesizer, and
# _temporary.py keeps the loans.

from __future__ import annotations

from typing import Any, Union

from ...translation import _, join_list, pgettext

ON_OFF = {"on": True, "off": False}

# Translators: a category in NVDA's settings dialog. Use the wording of NVDA.
SPEECH = _("Speech")

# What NVDA is told to say for a value. Workflows always use the English words, the keys.
_SPOKEN_VALUES = {
	# Translators: the value of an NVDA setting, spoken after the name of the setting.
	"on": pgettext("value of an NVDA setting", "on"),
	# Translators: the value of an NVDA setting, spoken after the name of the setting.
	"off": pgettext("value of an NVDA setting", "off"),
	# Translators: a symbol level of NVDA, spoken after "Symbol level".
	"none": pgettext("value of an NVDA setting", "none"),
	# Translators: a symbol level of NVDA, spoken after "Symbol level".
	"some": pgettext("value of an NVDA setting", "some"),
	# Translators: a symbol level of NVDA, spoken after "Symbol level".
	"most": pgettext("value of an NVDA setting", "most"),
	# Translators: a symbol level of NVDA, or all ways to report spelling errors, spoken after the setting.
	"all": pgettext("value of an NVDA setting", "all"),
	# Translators: a speech mode of NVDA, spoken after "Speech mode".
	"talk": pgettext("value of an NVDA setting", "talk"),
	# Translators: a speech mode of NVDA, spoken after "Speech mode".
	"beeps": pgettext("value of an NVDA setting", "beeps"),
	# Translators: a speech mode of NVDA, spoken after "Speech mode".
	"on-demand": pgettext("value of an NVDA setting", "on-demand"),
	# Translators: where NVDA speaks typed characters or words: only in edit controls.
	"edit controls": pgettext("value of an NVDA setting", "only in edit controls"),
	# Translators: when NVDA speaks typed characters or words.
	"always": pgettext("value of an NVDA setting", "always"),
	# Translators: how NVDA reports progress bars.
	"speak": pgettext("value of an NVDA setting", "speak"),
	# Translators: how NVDA reports progress bars.
	"beep": pgettext("value of an NVDA setting", "beep"),
	# Translators: how NVDA reports progress bars (speak and beep) or line indentation (speech and tones).
	"both": pgettext("value of an NVDA setting", "both"),
	# Translators: how NVDA reports line indentation or spelling errors.
	"speech": pgettext("value of an NVDA setting", "speech"),
	# Translators: how NVDA reports line indentation.
	"tones": pgettext("value of an NVDA setting", "tones"),
	# Translators: how NVDA reports spelling errors.
	"sound": pgettext("value of an NVDA setting", "sound"),
	# Translators: how NVDA reports spelling errors.
	"braille": pgettext("value of an NVDA setting", "braille"),
	# Translators: how NVDA reports spelling errors.
	"speech and sound": pgettext("value of an NVDA setting", "speech and sound"),
	# Translators: how NVDA reports spelling errors.
	"speech and braille": pgettext("value of an NVDA setting", "speech and braille"),
	# Translators: how NVDA reports spelling errors.
	"sound and braille": pgettext("value of an NVDA setting", "sound and braille"),
	# Translators: NVDA's browse mode, spoken after "Document mode".
	"browse": pgettext("value of an NVDA setting", "browse"),
	# Translators: NVDA's focus mode, spoken after "Document mode".
	"focus": pgettext("value of an NVDA setting", "focus"),
}


class Setting:
	"""One setting of NVDA.

	A *raw* value is what NVDA works with; workflows see its name(). The *place* of a setting is
	where its value lives at the moment: a section of the configuration, a document, a program.
	The methods with a place are for places that place() has returned.
	"""

	#: Whether the value can reach NVDA's configuration file.
	stored = False
	#: The accepted values: ``{name: raw value}``, or a range of whole numbers.
	values: Union[dict, range]

	def __init__(
		self,
		id: str,
		category: str,
		label: str,
		values: Union[dict, range, None],
		usual: Any = None,
		spoken: str = "",
	) -> None:
		#: Stored in workflows, so it never changes.
		self.id = id
		#: The label without the category.
		self.short_name = label
		if category:
			# Translators: a setting of NVDA in a list. {category} is the category in NVDA's settings dialog.
			label = _("{setting} ({category})").format(setting=label, category=category)
		self.label = label
		if values is not None:
			self.values = values
		#: What Toggle switches to if it does not know an earlier value.
		self.usual = usual
		self._spoken = spoken or self.short_name

	@property
	def has_two_values(self) -> bool:
		"""Whether Toggle knows what to do without a value."""
		return isinstance(self.values, dict) and len(self.values) == 2

	def suggestions(self) -> list:
		"""The names of the values to choose from. Of many numbers, only every tenth."""
		if isinstance(self.values, dict):
			return list(self.values)
		numbers = self.values[::10] if len(self.values) > 20 else self.values
		return [str(number) for number in dict.fromkeys((*numbers, self.values[-1]))]

	def parse(self, text: str) -> Any:
		"""The raw value that ``text`` names. Raises ValueError with a message for the user."""
		if isinstance(self.values, range):
			try:
				number = int(text)
			except ValueError:
				number = None
			if number in self.values:
				return number
			raise ValueError(
				# Translators: error for a wrong value of an NVDA setting.
				_('"{setting}" needs a whole number from {lowest} to {highest}.').format(
					setting=self.short_name, lowest=self.values[0], highest=self.values[-1]
				)
			)
		raw = self.values.get(" ".join(text.lower().split()))
		if raw is None:
			raise ValueError(
				# Translators: error for a wrong value of an NVDA setting. {values} is a list of English words.
				_('"{setting}" needs one of these values: {values}.').format(
					setting=self.short_name, values=join_list(self.values)
				)
			)
		return raw

	def name(self, raw: Any) -> str:
		"""The value as workflows see it, whatever the language of NVDA."""
		if not isinstance(self.values, range):
			for name, value in self.values.items():
				if value == raw:
					return name
		return str(raw)

	def announcement(self, raw: Any) -> str:
		# Translators: tells the new value of an NVDA setting, for example "Symbol level all".
		return _("{setting} {value}").format(setting=self._spoken, value=self._spoken_value(self.name(raw)))

	def _spoken_value(self, name: str) -> str:
		return _SPOKEN_VALUES.get(name, name)

	# -- the value ---------------------------------------------------------
	def place(self) -> Any:
		"""Where the value lives now. Raises RuntimeError with a message for the user if the
		setting does not exist at the moment."""
		raise NotImplementedError

	def is_current(self, place: Any) -> bool:
		"""Whether NVDA still uses the value in ``place``."""
		return True

	def read(self, place: Any) -> Any:
		raise NotImplementedError

	def write(self, place: Any, raw: Any) -> None:
		"""Change the setting as NVDA does it when the user changes it."""
		raise NotImplementedError

	# -- changing it for a while, see _temporary.py -------------------------
	def borrow(self, place: Any) -> Loan:
		"""Prepare a temporary change. Changes nothing yet."""
		return Loan(self, place)

	def lend(self, place: Any, raw: Any) -> None:
		"""Change the setting in a way that NVDA never saves."""
		self.write(place, raw)

	def snapshot(self, place: Any) -> Any:
		"""What give_back() needs to know, from before the first lend()."""
		return self.read(place)

	def give_back(self, place: Any, lent: Any, original: Any) -> None:
		"""Undo lend(). The place is current, and still has the value ``lent``."""
		self.write(place, original)

	def release(self, place: Any) -> None:
		"""Forget lend(), and leave the setting as somebody else has changed it. The place may
		be out of use."""


# Equal to no value, so a loan with it counts as changed by somebody else.
_OVER = object()


class Loan:
	"""A setting that workflows have changed for a while. Each run has a wish; the latest counts.
	If somebody else changes the setting meanwhile, most likely the user, all wishes end."""

	def __init__(self, setting: Setting, place: Any) -> None:
		self._setting = setting
		self._place = place
		self._original = setting.snapshot(place)
		#: The value NVDA has because of the loan.
		self._lent: Any = None
		#: Which run wants which value, the latest last.
		self._wishes: dict = {}

	@property
	def runs(self) -> set:
		"""The runs that still wish for something."""
		return set(self._wishes)

	def covers(self, setting: Setting, place: Any) -> bool:
		return self._setting is setting and self._place == place

	def wish(self, run: Any, setting: Setting, raw: Any) -> None:
		"""Change ``setting`` to ``raw`` until ``run`` ends. After an error, nothing is changed."""
		if self._wishes and not self._is_untouched():
			self._drop()
			self._original = self._setting.snapshot(self._place)
		self._wishes.pop(run, None)
		self._wishes[run] = raw
		try:
			self._lend()
		except Exception:
			# Nobody knows what has been changed by now.
			self._wishes.clear()
			self._setting.give_back(self._place, raw, self._original)
			raise

	def end(self, run: Any) -> None:
		"""``run`` has ended."""
		if run not in self._wishes:
			return
		counted = next(reversed(self._wishes)) is run
		del self._wishes[run]
		if not self._wishes:
			self._return()
		elif not self._is_untouched():
			self._drop()
		elif counted:
			self._lend()

	def settle(self, setting: Setting) -> None:
		"""End what is wished for ``setting``, because it is about to be changed for good."""
		self._wishes.clear()
		self._return()

	def _is_untouched(self) -> bool:
		return self._setting.is_current(self._place) and self._setting.read(self._place) == self._lent

	def _lend(self) -> None:
		self._setting.lend(self._place, list(self._wishes.values())[-1])
		self._lent = self._setting.read(self._place)

	def _return(self) -> None:
		import core

		# What is not stored ends with NVDA. Touching documents and programs then would only be a risk.
		if not self._setting.stored and getattr(core, "_hasShutdownBeenTriggered", False):
			return
		if self._is_untouched():
			self._setting.give_back(self._place, self._lent, self._original)
		else:
			self._drop()

	def _drop(self) -> None:
		self._wishes.clear()
		self._setting.release(self._place)

	# -- what NVDA does meanwhile ---------------------------------------------
	def before_profile_switch(self) -> None:
		"""The configuration has changed, but the rest of NVDA has not noticed yet."""
		if not self._setting.is_current(self._place):
			self._lent = _OVER

	def after_profile_switch(self) -> None:
		"""NVDA has reacted."""

	def before_save(self) -> None:
		"""NVDA is about to save its configuration."""

	def after_save(self) -> None:
		"""NVDA has saved its configuration."""
