# -*- coding: UTF-8 -*-
# Keycubes - checks on what the user types into the editors.
#
# Each check returns the cleaned value or raises FormError with a translated message, so
# the dialogs only have to show the message and move focus to the field. triggers.py is
# deliberately forgiving at run time; a mistake has to be caught here, where the user
# can still correct it.

from __future__ import annotations

import re

from .model import MAX_DESCRIPTION, TRIGGER_IDLE, TRIGGER_INTERVAL, clean_description, clean_extension
from .translation import _, ngettext

MIN_MINUTES = 1
MAX_MINUTES = 35000

_SUGGESTED_MINUTES = {TRIGGER_INTERVAL: "5", TRIGGER_IDLE: "30"}

_DAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")

# What the engine cannot read back out of a {placeholder}.
_NAME_BREAKERS = re.compile(r"[{}:\r\n]")


class FormError(ValueError):
	"""An invalid value. The message is translated and meant for the user."""


def check_name(text: str) -> str:
	"""A category or workflow name. The leader menu speaks it, so it cannot be blank."""
	name = text.strip()
	if not name:
		# Translators: error when the name field of a category or workflow is empty.
		raise FormError(_("Type a name."))
	return name


def check_description(text: str) -> str:
	"""The description of a workflow. A text that is too long is refused rather than cut: nobody would hear of it."""
	description = clean_description(text)
	excess = len(description) - MAX_DESCRIPTION
	if excess > 0:
		raise FormError(
			ngettext(
				# Translators: error when the description of a workflow is longer than allowed. {n} is by how much, and
				# {limit} the most that is allowed.
				"The description is {n} character too long. It can have {limit}.",
				"The description is {n} characters too long. It can have {limit}.",
				excess,
			).format(n=excess, limit=MAX_DESCRIPTION)
		)
	return description


def check_variable(text: str) -> str:
	"""The name of a workflow variable."""
	name = text.strip()
	if not name:
		# Translators: error when a variable was chosen but its name was left empty.
		raise FormError(_("Type a name for the variable."))
	if _NAME_BREAKERS.search(name):
		# Translators: error when a variable name could not be used as a {placeholder}.
		raise FormError(_("A variable name cannot contain braces or a colon."))
	return name


def clean_output_name(text: str) -> str:
	"""An output name with the characters a {placeholder} cannot hold removed."""
	return _NAME_BREAKERS.sub("", text).strip()


def parse_count(text: str) -> int | str | None:
	"""How many: a whole number of 0 or more, or a text with a {placeholder}, whose value is only known when
	the workflow runs. None if ``text`` is neither."""
	text = text.strip()
	if re.search(r"\{[^{}]+\}", text):
		return text
	try:
		number = int(text)
	except ValueError:
		return None
	return number if number >= 0 else None


def check_extensions(text: str) -> list[str]:
	"""File extensions, separated by commas, semicolons or spaces, in the form that is stored."""
	extensions = [clean_extension(entry) for entry in re.split(r"[\s,;،؛]+", text) if entry]
	if not all(extensions):
		# Translators: error when a list of file extensions has something else in it.
		raise FormError(_("Type file extensions such as pdf, jpg, or leave the field blank to allow all files."))
	return list(dict.fromkeys(extensions))


def check_minutes(text: str) -> int:
	"""The minutes of an interval or idle trigger."""
	try:
		minutes = int(text.strip())
	except ValueError:
		minutes = 0
	if not MIN_MINUTES <= minutes <= MAX_MINUTES:
		raise FormError(
			# Translators: error when the number of minutes of an automatic trigger is not valid.
			_("The minutes must be a whole number from {min} to {max}.").format(min=MIN_MINUTES, max=MAX_MINUTES),
		)
	return minutes


def minutes_for(trigger: str, text: str, edited: bool) -> str:
	"""What the minutes field shows after the user picks ``trigger``.

	A number the user typed or saved stays. Otherwise every trigger gets its own
	suggestion, so that passing "Every N minutes" on the way to "When idle" does not
	leave its suggestion behind.
	"""
	if edited and text.strip():
		return text
	return _SUGGESTED_MINUTES.get(trigger, "")


def check_time(text: str, required: bool = False) -> str:
	"""A time of day as HH:MM. Blank means no limit, unless a time is ``required``."""
	text = text.strip()
	if not text and not required:
		return ""
	match = re.fullmatch(r"(\d{1,2}):(\d{2})", text)
	if match:
		hours, minutes = int(match.group(1)), int(match.group(2))
		if hours <= 23 and minutes <= 59:
			return "%02d:%02d" % (hours, minutes)
	# Translators: error when a time of day is not valid.
	raise FormError(_("Type the time as hours and minutes on the 24-hour clock, for example 09:30."))


def check_time_window(start: str, end: str) -> None:
	"""Both limits of an idle trigger, already checked with check_time."""
	if start and start == end:
		# Translators: error when the start and end of an allowed time range are identical.
		raise FormError(_("The two times are the same, so the workflow would never run."))


def check_days(text: str) -> str:
	"""A day filter such as "Sun-Thu" or "Mon, Wed", or "" for every day."""

	def short_name(word: str) -> str:
		word = word.strip().lower()
		for day in _DAYS:
			if len(word) >= 3 and day.startswith(word):
				return day[:3].capitalize()
		raise FormError(
			# Translators: error when a day filter is not valid. The day names must stay in English.
			_("Type days as English names, for example Sun-Thu or Mon, Wed, Fri."),
		)

	parts = [part for part in re.split(r"[,،]", text) if part.strip()]
	return ", ".join("-".join(short_name(day) for day in part.split("-", 1)) for part in parts)
