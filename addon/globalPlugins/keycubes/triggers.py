# -*- coding: UTF-8 -*-
# Keycubes - automatic workflow triggers (the Phase-3 engine addition).
#
# The GlobalPlugin owns one TriggerManager. It listens for the moments a workflow
# might want to run automatically and calls run_workflow for the matching, enabled
# workflows. Everything here runs on NVDA's main thread (the startup and
# profile-switch extension points, wx timers all fire on it), so it is safe to call
# run_workflow directly (which snapshots focus/selection on the main thread).
#
# ROBUSTNESS: a trigger must never break NVDA. Every entry point is wrapped so an
# error is logged and swallowed rather than propagated into NVDA's core.
#
# Two `config` modules are in play: NVDA's (for the profile-switch extension point)
# and this add-on's (for the workflow store). They are imported under distinct names.

from __future__ import annotations

import ctypes
import datetime
import time
from typing import Optional

import config as _nvdaConfig  # NVDA's config: post_configProfileSwitch, conf.profiles
import core  # core.postNvdaStartup (fires once per NVDA session, not on reload)
import ui
import wx
from logHandler import log

from . import actions, config
from .clipboard_watch import ClipboardWatch
from .translation import _
from .model import (
	TRIGGER_CLIPBOARD,
	TRIGGER_IDLE,
	TRIGGER_INTERVAL,
	TRIGGER_PROFILE,
	TRIGGER_STARTUP,
	TRIGGER_TIME,
)

# Used when a stored minutes value is missing or invalid (a hand-edited store).
_DEFAULT_INTERVAL_MINUTES = 60
_DEFAULT_IDLE_MINUTES = 30
# Keeps minutes*60*1000 within a 32-bit millisecond timer.
_MAX_INTERVAL_MINUTES = 35000
# Safety net against an accidental profile-switch -> profile-trigger -> switch loop:
# at most this many profile-triggered runs per window before suppressing.
_PROFILE_BURST_WINDOW_S = 10.0
_PROFILE_BURST_MAX = 30
# How often to poll system idle time for "when idle" triggers.
_IDLE_POLL_MS = 60000
_TIME_POLL_MS = 15000
_CLIPBOARD_POLL_MS = 500
# A time-of-day workflow still runs this long after its time, for example when the
# computer was just waking up. Later than that it is skipped until the next day.
_TIME_GRACE = datetime.timedelta(minutes=10)


class _LastInputInfo(ctypes.Structure):
	_fields_ = [("cbSize", ctypes.c_uint), ("dwTime", ctypes.c_uint32)]


def _idle_seconds() -> float:
	"""Seconds since the last system-wide keyboard/mouse input."""
	try:
		info = _LastInputInfo()
		info.cbSize = ctypes.sizeof(info)
		if not ctypes.windll.user32.GetLastInputInfo(ctypes.byref(info)):
			return 0.0
		gtc = ctypes.windll.kernel32.GetTickCount
		gtc.restype = ctypes.c_uint32
		# Both are 32-bit tick counts; mask the difference so a wrap is handled.
		return ((gtc() - info.dwTime) & 0xFFFFFFFF) / 1000.0
	except Exception:
		return 0.0


def _parse_hhmm(text) -> "int | None":
	text = (text or "").strip()
	if not text:
		return None
	try:
		hh, mm = (int(part) for part in text.split(":"))
	except (ValueError, TypeError):
		return None
	return hh * 60 + mm if 0 <= hh <= 23 and 0 <= mm <= 59 else None


def _in_time_window(from_text, to_text) -> bool:
	"""Whether now is within [from, to] (HH:MM). Blank ends = open; a from > to
	window wraps past midnight (e.g. 22:00 to 06:00)."""
	start = _parse_hhmm(from_text)
	end = _parse_hhmm(to_text)
	if start is None and end is None:
		return True
	now = time.localtime()
	minutes = now.tm_hour * 60 + now.tm_min
	start = 0 if start is None else start
	end = 24 * 60 if end is None else end
	if start <= end:
		return start <= minutes < end
	return minutes >= start or minutes < end


# Weekday names -> Python's tm_wday / weekday() (Monday is 0 ... Sunday is 6).
_DAY_NAMES = {"mon": 0, "tue": 1, "wed": 2, "thu": 3, "fri": 4, "sat": 5, "sun": 6}


def _parse_days(text) -> "set | None":
	"""Parse a day filter like "Sun-Thu" or "Mon,Wed,Fri" into a set of weekday
	numbers (Mon=0..Sun=6). Blank / unparseable -> None (means "any day")."""
	text = (text or "").strip().lower().replace(" ", "")
	if not text:
		return None
	days: set = set()
	for token in text.split(","):
		if not token:
			continue
		if "-" in token:
			a, _, b = token.partition("-")
			start = _DAY_NAMES.get(a[:3])
			end = _DAY_NAMES.get(b[:3])
			if start is None or end is None:
				continue
			if start <= end:
				days.update(range(start, end + 1))
			else:  # wrap, e.g. Sun-Thu = {Sun, Mon, Tue, Wed, Thu}
				days.update(range(start, 7))
				days.update(range(0, end + 1))
		else:
			day = _DAY_NAMES.get(token[:3])
			if day is not None:
				days.add(day)
	return days or None


def _today_allowed(days_text) -> bool:
	allowed = _parse_days(days_text)
	return allowed is None or time.localtime().tm_wday in allowed


def _time_due(params: dict, since: datetime.datetime, now: datetime.datetime) -> Optional[datetime.datetime]:
	"""When a time-of-day trigger became due, if that was after ``since`` and up to ``now``."""
	minutes = _parse_hhmm(params.get("time"))
	if minutes is None:
		return None
	days = _parse_days(params.get("days"))
	# Yesterday too: at 00:01, a 23:59 trigger may have become due since the last look.
	for date in (now.date(), now.date() - datetime.timedelta(days=1)):
		due = datetime.datetime.combine(date, datetime.time(minutes // 60, minutes % 60))
		if since < due <= now and now - due <= _TIME_GRACE and (days is None or date.weekday() in days):
			return due
	return None


def _active_profile_name() -> str:
	"""Name of the topmost active NVDA config profile, or "" for the normal config."""
	try:
		for profile in reversed(_nvdaConfig.conf.profiles):
			name = getattr(profile, "name", None)
			if name:
				return name
	except Exception:
		log.error("Keycubes: could not read active profile", exc_info=True)
	return ""


def _minutes(value, default: int) -> int:
	"""A trigger's minutes setting as a positive int; ``default`` if it is not one."""
	try:
		n = int(value)
	except (TypeError, ValueError, OverflowError):
		return default
	return n if n >= 1 else default


class _RepeatTimer(wx.Timer):
	"""A wx.Timer that calls a callback (on the main thread) on every tick."""

	def __init__(self, callback):
		super().__init__()
		self._callback = callback

	def Notify(self):  # noqa: N802 - wx override
		try:
			self._callback()
		except Exception:
			log.error("Keycubes: interval trigger failed", exc_info=True)


class TriggerManager:
	def __init__(self, run_workflow):
		self._runWorkflow = run_workflow  # as actions.run_workflow
		# The profile that was active at the last switch notification. NVDA notifies on
		# every change to the profile stack, including ones that leave the same profile
		# on top, so "activated" has to be detected by comparison.
		self._activeProfile = ""
		# workflow id -> (minutes, timer); lets us preserve unchanged timers on save.
		self._timers: dict = {}
		self._started = False
		# Rate-limit state for the profile-switch loop guard.
		self._profileWindowStart = 0.0
		self._profileFires = 0
		# Trigger type -> the poll timer it needs, while any enabled workflow uses it.
		self._pollTimers: dict = {}
		# Idle: the ids that have already fired during the current idle stretch (re-armed
		# when the user becomes active).
		self._idleFired: set = set()
		# Time of day: when the clock was last looked at.
		self._lastTimePoll = datetime.datetime.now()
		# Workflow id -> the time it last became due. When the clock is set back, the same
		# time passes twice.
		self._lastDue: dict = {}
		self._clipboardWatch = None
		# Monotonic times of the last idle poll and of the last wake-up from sleep.
		self._lastIdlePoll = 0.0
		self._awakeSince = 0.0

	def _run(self, wf, **start) -> None:
		"""Run a triggered workflow unless its previous run is still going: a slow
		workflow on a short interval must not pile up copies of itself. ``start`` is what else
		run_workflow has to know."""
		if actions.is_running(wf.id):
			log.debugWarning("Keycubes: %r is still running; trigger skipped" % wf.name)
			return
		self._runWorkflow(wf, automatic=True, **start)

	# -- lifecycle ---------------------------------------------------------
	def start(self) -> None:
		if self._started:
			return
		self._started = True
		self._activeProfile = _active_profile_name()
		try:
			_nvdaConfig.post_configProfileSwitch.register(self._onProfileSwitch)
		except Exception:
			log.error("Keycubes: could not register profile-switch trigger", exc_info=True)
		try:
			# Fires once, at the end of a real NVDA startup (not on add-on reload).
			core.postNvdaStartup.register(self._runStartup)
		except Exception:
			log.error("Keycubes: could not register startup trigger", exc_info=True)
		config.register_change_listener(self.reconfigure)
		self._buildIntervalTimers()
		self._buildPollTimers()

	def stop(self) -> None:
		self._started = False
		for unregister in (
			lambda: _nvdaConfig.post_configProfileSwitch.unregister(self._onProfileSwitch),
			lambda: core.postNvdaStartup.unregister(self._runStartup),
			lambda: config.unregister_change_listener(self.reconfigure),
		):
			try:
				unregister()
			except Exception:
				pass
		self._clearTimers()
		for trigger in list(self._pollTimers):
			self._stopPolling(trigger)

	def reconfigure(self) -> None:
		"""Rebuild timers after the store changes. Interval timers whose interval is
		unchanged keep running (so editing config never resets their countdown); poll
		timers start and stop with whether any workflow needs them."""
		self._buildIntervalTimers()
		self._idleFired.clear()
		self._buildPollTimers()

	def _enabled(self, trigger: str) -> list:
		"""The enabled workflows with this trigger type."""
		return [
			wf
			for _cat, wf in config.get_store().iter_workflows()
			if wf.enabled and wf.triggerType == trigger
		]

	# -- polling -----------------------------------------------------------
	def _buildPollTimers(self) -> None:
		for trigger, interval, poll in (
			(TRIGGER_IDLE, _IDLE_POLL_MS, self._onIdlePoll),
			(TRIGGER_TIME, _TIME_POLL_MS, self._onTimePoll),
			(TRIGGER_CLIPBOARD, _CLIPBOARD_POLL_MS, self._onClipboardPoll),
		):
			try:
				needed = bool(self._enabled(trigger))
				if needed and trigger not in self._pollTimers:
					# Only what happens from now on counts.
					if trigger == TRIGGER_TIME:
						self._lastTimePoll = datetime.datetime.now()
					elif trigger == TRIGGER_CLIPBOARD:
						self._clipboardWatch = ClipboardWatch()
					else:
						self._lastIdlePoll = time.monotonic()
					timer = _RepeatTimer(poll)
					timer.Start(interval)
					self._pollTimers[trigger] = timer
				elif not needed:
					self._stopPolling(trigger)
			except Exception:
				log.error("Keycubes: could not set up the %s trigger" % trigger, exc_info=True)

	def _stopPolling(self, trigger: str) -> None:
		timer = self._pollTimers.pop(trigger, None)
		if timer is not None:
			try:
				timer.Stop()
			except Exception:
				log.debugWarning("Keycubes: could not stop a timer", exc_info=True)

	def _onTimePoll(self) -> None:
		now = datetime.datetime.now()
		since, self._lastTimePoll = self._lastTimePoll, now
		for wf in self._enabled(TRIGGER_TIME):
			due = _time_due(wf.triggerParams or {}, since, now)
			if due and due != self._lastDue.get(wf.id):
				self._lastDue[wf.id] = due
				self._run(wf)

	def _onClipboardPoll(self) -> None:
		workflows = self._enabled(TRIGGER_CLIPBOARD)
		text = self._clipboardWatch.poll(any(actions.is_running(wf.id) for wf in workflows))
		if text is not None:
			if not self._clipboardWatch.started():
				log.warning("Keycubes: a workflow keeps starting itself by copying; trigger suspended")
				ui.message(
					_(
						# Translators: spoken when workflows that run on copied text keep starting themselves.
						"Keycubes has paused the workflows that run when you copy text, because they "
						"keep starting themselves. They resume after a minute without copying."
					)
				)
				return
			for wf in workflows:
				self._run(wf, copied_text=text)

	# -- idle --------------------------------------------------------------
	def _idleTime(self) -> float:
		"""Seconds the user has been idle. Time the computer spent asleep does not count:
		otherwise opening the lid could start an idle workflow, even one that puts the
		computer back to sleep."""
		now = time.monotonic()
		if now - self._lastIdlePoll > 3 * _IDLE_POLL_MS / 1000:
			self._awakeSince = now
		self._lastIdlePoll = now
		return min(_idle_seconds(), now - self._awakeSince)

	def _isOwnInput(self, idle: float, workflows: list) -> bool:
		"""Whether the last input came from an idle workflow itself. Media keys and typed
		text count as input for Windows, but they do not mean that the user is back."""
		lastInput = time.monotonic() - idle
		return any(
			actions.is_running(wf.id) or lastInput <= actions.last_finished(wf.id) + 1 for wf in workflows
		)

	def _onIdlePoll(self) -> None:
		try:
			idle = self._idleTime()
			workflows = self._enabled(TRIGGER_IDLE)
			ownInput = self._isOwnInput(idle, workflows)
			for wf in workflows:
				params = wf.triggerParams or {}
				threshold = _minutes(params.get("minutes"), _DEFAULT_IDLE_MINUTES) * 60
				if idle < threshold:
					if not ownInput:
						self._idleFired.discard(wf.id)  # user active again -> re-arm
					continue
				if wf.id in self._idleFired:
					continue  # already fired for this idle stretch
				if not _in_time_window(params.get("from"), params.get("to")):
					continue
				if not _today_allowed(params.get("days")):
					continue
				self._idleFired.add(wf.id)
				self._run(wf)
		except Exception:
			log.error("Keycubes: idle trigger failed", exc_info=True)

	# -- interval ----------------------------------------------------------
	def _clearTimers(self) -> None:
		for _minutes, timer in self._timers.values():
			try:
				timer.Stop()
			except Exception:
				pass
		self._timers = {}

	def _buildIntervalTimers(self) -> None:
		try:
			wanted = {
				wf.id: _minutes((wf.triggerParams or {}).get("minutes"), _DEFAULT_INTERVAL_MINUTES)
				for _cat, wf in config.get_store().iter_workflows()
				if wf.enabled and wf.triggerType == TRIGGER_INTERVAL
			}
		except Exception:
			log.error("Keycubes: could not read interval triggers", exc_info=True)
			return
		# Drop timers no longer wanted, or whose interval changed.
		for wid in list(self._timers):
			minutes, timer = self._timers[wid]
			if wanted.get(wid) != minutes:
				try:
					timer.Stop()
				except Exception:
					pass
				del self._timers[wid]
		# Start timers for new / changed workflows (unchanged ones keep running).
		for wid, minutes in wanted.items():
			if wid in self._timers:
				continue
			try:
				timer = _RepeatTimer(self._makeIntervalCallback(wid))
				timer.Start(min(minutes, _MAX_INTERVAL_MINUTES) * 60 * 1000)
				self._timers[wid] = (minutes, timer)
			except Exception:
				log.error("Keycubes: could not start interval timer for %r" % wid, exc_info=True)

	def _makeIntervalCallback(self, workflow_id: str):
		def _fire():
			wf = config.get_store().find_workflow(workflow_id)
			# Re-check at fire time: the workflow may have been disabled or retyped.
			if wf is not None and wf.enabled and wf.triggerType == TRIGGER_INTERVAL:
				self._run(wf)

		return _fire

	# -- startup -----------------------------------------------------------
	def _runStartup(self) -> None:
		if not self._started:
			return
		try:
			for wf in self._enabled(TRIGGER_STARTUP):
				self._run(wf)
		except Exception:
			log.error("Keycubes: could not run startup triggers", exc_info=True)

	# -- profile activation ------------------------------------------------
	def _onProfileSwitch(self, *args, **kwargs) -> None:
		try:
			now = time.time()
			if now - self._profileWindowStart > _PROFILE_BURST_WINDOW_S:
				self._profileWindowStart = now
				self._profileFires = 0
			current = _active_profile_name()
			previous, self._activeProfile = self._activeProfile, current
			if not current or current == previous:
				return  # back to the normal configuration, or no change on top
			for wf in self._enabled(TRIGGER_PROFILE):
				want = ((wf.triggerParams or {}).get("profile", "") or "").strip()
				if want and want != current:
					continue
				if self._profileFires >= _PROFILE_BURST_MAX:
					# Almost certainly a switch->trigger->switch loop; stop feeding it.
					log.warning("Keycubes: suppressing runaway profile-activation triggers")
					return
				self._profileFires += 1
				self._run(wf)
		except Exception:
			log.error("Keycubes: profile-activation trigger failed", exc_info=True)
