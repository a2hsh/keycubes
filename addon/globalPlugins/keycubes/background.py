# -*- coding: UTF-8 -*-
# Keycubes - work for a dialog that would block NVDA, such as a request to a web service.
#
# A dialog belongs to the main thread and cannot wait. It starts a Task, goes on, and gets the
# result on the main thread. A cancelled Task never reports back, so a dialog that cancels its
# tasks when it closes needs no other precaution.

from __future__ import annotations

import threading
import time
from typing import Any, Callable, Optional

from logHandler import log


class TaskCancelled(Exception):
	"""Ends the work of a cancelled task."""


class Task:
	"""Runs ``work(task)`` in a thread of its own, then ``finished(result, error)`` on the main
	thread, where one of the two is None.

	``work`` can pass the task to fetch() and similar functions in place of an ActionContext.
	"""

	def __init__(self, work: Callable[["Task"], Any], finished: Callable[[Any, Optional[Exception]], None]) -> None:
		self._work = work
		self._finished = finished
		self._cancelled = threading.Event()
		threading.Thread(target=self._run, name="Keycubes-background", daemon=True).start()

	def cancel(self) -> None:
		"""Stop waiting. ``finished`` will not be called. Main thread only."""
		self._cancelled.set()

	def wait_for(self, event: threading.Event, timeout: Optional[float] = None) -> bool:
		"""As in ActionContext: False if the time is over, TaskCancelled if nobody wants the result."""
		deadline = None if timeout is None else time.monotonic() + timeout
		while not event.wait(0.05):
			if self._cancelled.is_set():
				raise TaskCancelled
			if deadline is not None and time.monotonic() >= deadline:
				return False
		return True

	def _run(self) -> None:
		import wx

		result, error = None, None
		try:
			result = self._work(self)
		except Exception as e:
			error = e
		if self._cancelled.is_set():
			return
		try:
			wx.CallAfter(self._deliver, result, error)
		except (AssertionError, RuntimeError):
			pass  # NVDA is exiting, and wx is gone already

	def _deliver(self, result: Any, error: Optional[Exception]) -> None:
		if self._cancelled.is_set():
			return
		try:
			self._finished(result, error)
		except Exception:
			log.error("Keycubes: could not use the result of a background task", exc_info=True)
