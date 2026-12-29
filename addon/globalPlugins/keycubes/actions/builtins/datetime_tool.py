# -*- coding: UTF-8 -*-
# Keycubes - built-in action: format / shift dates and compute date differences.

from __future__ import annotations

import datetime
import math
import re

from ..base import Field, FormState, KeycubesAction
from ..registry import register
from ...translation import _
from ._numbers import duration_in_words
from ._util import unknown_choice

MODES = [
	# Translators: date mode: format the current date/time.
	("now", _("Format current date/time")),
	# Translators: date mode: shift the current date/time by an amount then format.
	("shift", _("Format a date/time before or after now")),
	# Translators: date mode: whole units from now until a given date or time.
	("until", _("Count the time until a date or time")),
	# Translators: date mode: how long it is until a given date or time, such as "2 hours, 5 minutes".
	("untilInWords", _("Time until a date or time, in words")),
]
_UNTIL = ("until", "untilInWords")

UNITS = [
	# Translators: time unit: days.
	("days", _("Days")),
	# Translators: time unit: hours.
	("hours", _("Hours")),
	# Translators: time unit: minutes.
	("minutes", _("Minutes")),
	# Translators: time unit: seconds.
	("seconds", _("Seconds")),
]


_TIME_RE = re.compile(r"(?<![\d:.])([01]?\d|2[0-3]):([0-5]\d)(?![\d:])")


def _next(time: re.Match, now: datetime.datetime) -> datetime.datetime:
	"""The next moment with a time of day such as 17:30. It is not over before its minute is."""
	moment = now.replace(hour=int(time[1]), minute=int(time[2]), second=0, microsecond=0)
	if moment + datetime.timedelta(minutes=1) <= now:
		moment += datetime.timedelta(days=1)
	return moment


def _parse(text: str, now: datetime.datetime):
	"""The date in ``text``, or else the first time of day in it ("Asr 15:26" gives the next 15:26), or
	None."""
	text = (text or "").strip()
	if not text:
		return None
	try:
		value = datetime.datetime.fromisoformat(text)
	except ValueError:
		time = _TIME_RE.search(text)
		return _next(time, now) if time else None
	# A date with a time zone becomes local time, to be comparable with now().
	return value.astimezone().replace(tzinfo=None) if value.tzinfo else value


class DateTimeAction(KeycubesAction):
	id = "dateTime"
	# Translators: the action-picker category for data actions.
	category = _("Data")
	# Translators: display name of the date/time action.
	displayName = _("Date & time")
	consumesInput = True
	producesOutput = True
	mainField = "date"
	fields = [
		# Translators: the mode field of the date/time action.
		Field("mode", _("&Mode"), "choice", choices=MODES, default="now", optional=False),
		# Translators: the strftime pattern field of the date/time action.
		Field("pattern", _("&Format (codes such as %Y-%m-%d %H:%M)"), "text", default="%Y-%m-%d %H:%M"),
		# Translators: the amount field for shifting a date.
		Field("amount", _("&Amount"), "int", default=1),
		# Translators: the unit field for shifting / difference.
		Field("unit", _("&Unit"), "choice", choices=UNITS, default="days"),
		# Translators: the date or time to count to.
		Field("date", _("Da&te or time, such as 2026-12-31 or 17:30"), "text", optional=False),
	]
	summaryTemplate = "{mode}"

	def form_state(self, values):
		disabled = set()
		mode = values.get("mode")
		if mode == "now":
			disabled.update({"amount", "unit", "date", "inputFrom"})
		elif mode == "shift":
			disabled.update({"date", "inputFrom"})
		elif mode in _UNTIL:
			disabled.update({"amount", "pattern"})
		if mode == "untilInWords":
			disabled.add("unit")
		return FormState(disabled=disabled)

	def run(self, ctx, params, input):
		mode = params.get("mode", "now")
		pattern = ctx.interpolate(params.get("pattern", "")) or "%Y-%m-%d %H:%M"
		unit = params.get("unit", "days")
		try:
			amount = int(params.get("amount", 0))
		except (TypeError, ValueError):
			amount = 0
		now = datetime.datetime.now()
		if mode == "now":
			return now.strftime(pattern)
		if mode == "shift":
			shifted = now + datetime.timedelta(**{unit: amount})
			return shifted.strftime(pattern)
		if mode in _UNTIL:
			target = _parse(input if input else ctx.interpolate(params.get("date", "")), now)
			if target is None:
				# Translators: error when a text is neither a date in a form such as 2026-12-31 nor a time.
				raise ValueError(_("This is not a date such as 2026-12-31 or a time such as 17:30."))
			if mode == "untilInWords":
				seconds = max(0, math.ceil((target - now).total_seconds()))
				# Nobody needs the seconds of a longer time. Rounded up, so that it is never too short.
				return duration_in_words(seconds if seconds < 60 else math.ceil(seconds / 60) * 60, with_days=True)
			if unit == "days":
				# Calendar days: at 11 pm, tomorrow is one day away, not zero.
				return str((target.date() - now.date()).days)
			delta = target - now
			seconds = delta.total_seconds()
			divisor = {"hours": 3600, "minutes": 60}.get(unit, 1)
			return str(int(seconds / divisor))
		raise unknown_choice(mode)


register(DateTimeAction)
