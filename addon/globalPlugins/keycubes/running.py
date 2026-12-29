# -*- coding: UTF-8 -*-
# Keycubes - what the user hears about the workflows that are running, and stopping them. Without wx.
#
# Every text is made at the moment when somebody asks for it, so nothing has to keep the times up to
# date. What an action says about itself comes from ActionContext.set_status.

from __future__ import annotations

import math
import time
from dataclasses import dataclass
from typing import Optional

from . import sounds
from .actions import engine
from .actions.builtins._numbers import duration_in_words
from .outline import display_name, name_list, shorten
from .translation import _, join_list, ngettext

# From this many seconds on, only whole minutes are said.
_LONG_S = 600
# The Keycubes menu has no place for a longer text about an action.
_SHORT_STATUS = 20


def _duration(seconds: float) -> str:
	whole = math.ceil(seconds)
	if whole >= _LONG_S:
		whole = round(whole / 60) * 60
	return duration_in_words(whole, with_days=True)


def _time_text(since: float, until: Optional[float], percent: Optional[float]) -> str:
	"""How much of something is done, how long it still takes, or how long it has taken so far; "" if there is
	nothing to say."""
	if percent is not None:
		# Translators: how much an action has done, as in "Backup: Download file, 40 percent". {number} is from 0 to 100.
		return _("{number} percent").format(number=int(min(max(percent, 0), 100)))
	now = time.monotonic()
	if until is not None:
		# Translators: how long an action still takes, as in "Timer: Wait, 4 minutes left". {time} is a duration.
		return _("{time} left").format(time=_duration(until - now)) if until > now else ""
	passed = int(now - since)
	return _duration(passed) if passed else ""


def doing(steps: list[engine._Step]) -> str:
	"""What a run is doing, such as "round 3 of 10, Wait, 4 minutes left". ``steps`` are the actions in progress, from
	the outermost to the innermost. Also what {progress} stands for."""
	*around, last = steps
	text, since, until, percent = last.status
	# Of the actions around it, only those that say something, such as the round of a Repeat.
	details = [*(step.status[0] for step in around), text or last.name, _time_text(since, until, percent)]
	return join_list(shorten(detail) for detail in details if detail)


def label(run: engine._Run) -> str:
	"""A run with what it is doing, such as "Timer: Wait, 4 minutes left"."""
	name = display_name(run.name)
	steps = list(run.steps)  # the workflow goes on meanwhile
	if engine.has_ended(run):
		return _ended_label(name)
	if run.cancelled.is_set():
		# Translators: in the list of running workflows, for one that the user has stopped, but whose action has
		# not ended yet.
		status = _("stopping")
	elif steps:
		status = doing(steps)
	else:
		return name  # it is about to start or to end
	# Translators: a running workflow, as in "Timer: Wait, 4 minutes left". {status} is what it is doing.
	return _("{workflow}: {status}").format(workflow=name, status=status)


def short_status(workflow_id: str) -> str:
	"""What a workflow is doing, in a word or two for the Keycubes menu, or "" if it is not running. Several runs count
	as one. For any thread, and fast enough for that of the keyboard."""
	runs = engine.runs_with(workflow_id)
	for run in runs:
		for step in run.steps[-1:]:
			text = step.status[0]
			# The text of a step that runs another workflow is the name of that one.
			if text and text != step.name and len(text) <= _SHORT_STATUS:
				return text
	# Translators: in the Keycubes menu, after the name of a workflow that is running, as in "Timer, running".
	return _("running") if runs else ""


def _ended_label(name: str) -> str:
	# Translators: in the list of running workflows, for one that has ended since the list was opened.
	return _("{workflow}: ended").format(workflow=name)


def _nothing() -> str:
	# Translators: spoken when the user asks for the running workflows, or wants to stop them, but none is running.
	return _("No workflows are running")


def report() -> str:
	"""Everything that is running, to be spoken."""
	labels = [label(run) for run in engine.running()]
	if len(labels) < 2:
		return labels[0] if labels else _nothing()
	# Translators: spoken before the names of the running workflows, if there are several.
	heading = ngettext("{n} workflow is running", "{n} workflows are running", len(labels)).format(n=len(labels))
	return "\n".join((heading, name_list(labels)))


def stop_all() -> str:
	"""Stop every workflow and what is being played. Returns what to say about it, which is nothing if
	there was only a sound."""
	# A long sound may still be playing after its workflow has ended.
	stopped_sound = sounds.stop()
	if engine.cancel_all():
		# Translators: spoken when the user stops the running workflows.
		return _("Workflows stopped")
	return "" if stopped_sound else _nothing()


@dataclass
class _Row:
	name: str
	run: Optional[engine._Run]  # None once it has ended


class Rows:
	"""The list of running workflows in a window. While it is open, the row the user is on never changes its
	place, because NVDA would read it again. So a run that ends at or above this row stays there as ended,
	and only its name is kept."""

	def __init__(self) -> None:
		self._rows: list[_Row] = []
		self.update(0)

	def __len__(self) -> int:
		return len(self._rows)

	def label(self, index: int) -> str:
		row = self._rows[index]
		return label(row.run) if row.run else _ended_label(row.name)

	def update(self, selected: int) -> None:
		"""Add what has started since the last time, at the end, and take out what has ended below the row
		``selected``."""
		running = engine.running()
		for row in self._rows:
			if row.run not in running:
				row.run = None
		self._rows = [row for index, row in enumerate(self._rows) if row.run or index <= selected]
		shown = [row.run for row in self._rows]
		self._rows += [_Row(display_name(run.name), run) for run in running if run not in shown]

	def stop(self, index: int) -> tuple[str, int]:
		"""Stop the run in a row, and take the row out, with all others whose run has ended. Returns what to say
		about it, and the row to select next: the one after it, or else the last one."""
		stopped = self._rows[index]
		if stopped.run and not engine.has_ended(stopped.run):
			engine.cancel(stopped.run)
			# Translators: spoken after the user has stopped one of the running workflows. {workflow} is its name.
			message = _("{workflow} stopped")
		else:
			# Translators: spoken when the user wants to stop a workflow that has ended by itself meanwhile.
			message = _("{workflow} had already ended")

		def stays(row: _Row) -> bool:
			return row is not stopped and row.run is not None and not engine.has_ended(row.run)

		before = sum(map(stays, self._rows[:index]))
		self._rows = [row for row in self._rows if stays(row)]
		return message.format(workflow=stopped.name), max(0, min(before, len(self._rows) - 1))
