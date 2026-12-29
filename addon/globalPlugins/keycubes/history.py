# -*- coding: UTF-8 -*-
# Keycubes - what ran, when, and how it ended.
#
# Kept in memory only, for the current NVDA session: names and error messages say a lot
# about the user, so they are not written to disk. Workflows run on several threads, so
# access is locked.

from __future__ import annotations

import datetime
import html
import threading
from collections import deque
from dataclasses import dataclass, field
from typing import Optional

from .translation import _

_MAX_ENTRIES = 200

DONE = "done"
FAILED = "failed"
STOPPED = "stopped"

_lock = threading.Lock()
_entries: deque = deque(maxlen=_MAX_ENTRIES)


@dataclass
class Entry:
	"""One run of a workflow. ``result`` is None while it is running."""

	name: str
	started: datetime.datetime = field(default_factory=datetime.datetime.now)
	ended: Optional[datetime.datetime] = None
	result: Optional[str] = None
	error: str = ""


def begin(name: str) -> Entry:
	"""Record that a workflow started. Pass the entry to ``finish`` when it ends."""
	entry = Entry(name)
	with _lock:
		_entries.append(entry)
	return entry


def discard(entry: Entry) -> None:
	"""Forget a run that did not get as far as starting."""
	with _lock:
		if entry in _entries:
			_entries.remove(entry)


def finish(entry: Entry, result: str, error: str = "") -> None:
	"""Record how a run ended: DONE, FAILED or STOPPED."""
	with _lock:
		entry.ended = datetime.datetime.now()
		entry.result = result
		entry.error = error


def entries() -> list[Entry]:
	"""The recorded runs, newest first."""
	with _lock:
		return list(reversed(_entries))


def _result_text(entry: Entry) -> str:
	if entry.result == DONE:
		# Translators: result of a workflow run in the run history.
		return _("Done")
	if entry.result == STOPPED:
		# Translators: result of a workflow run in the run history: the user ended it early.
		return _("Stopped")
	if entry.result == FAILED:
		if entry.error:
			# Translators: result of a workflow run in the run history. {error} says why.
			return _("Failed: {error}").format(error=entry.error)
		# Translators: result of a workflow run in the run history.
		return _("Failed")
	# Translators: result of a workflow run in the run history: it has not ended yet.
	return _("Running")


def _duration_text(entry: Entry) -> str:
	if entry.ended is None:
		return ""
	# Translators: how long a workflow ran, in seconds.
	return _("{seconds} s").format(seconds="%.1f" % (entry.ended - entry.started).total_seconds())


def to_html() -> str:
	"""The history as an HTML table for a browse mode document."""
	runs = entries()
	if not runs:
		# Translators: shown in the run history when no workflow has run yet.
		return "<p>%s</p>" % html.escape(_("No workflow has run since NVDA started."))
	headers = (
		# Translators: a column header of the run history.
		_("Workflow"),
		# Translators: a column header of the run history.
		_("Result"),
		# Translators: a column header of the run history: when the workflow started.
		_("Started"),
		# Translators: a column header of the run history: how long the workflow ran.
		_("Duration"),
	)
	rows = ["<tr>%s</tr>" % "".join('<th scope="col">%s</th>' % html.escape(h) for h in headers)]
	for run in runs:
		cells = (_result_text(run), run.started.strftime("%Y-%m-%d %H:%M:%S"), _duration_text(run))
		rows.append(
			'<tr><th scope="row">%s</th>%s</tr>'
			% (html.escape(run.name), "".join("<td>%s</td>" % html.escape(c) for c in cells))
		)
	return "<table>%s</table>" % "".join(rows)


def show() -> None:
	"""Open the history as a browse mode document. Main thread only."""
	import ui

	# Translators: title of the document that lists the workflows that ran.
	ui.browseableMessage(to_html(), _("Keycubes run history"), isHtml=True, closeButton=True)
