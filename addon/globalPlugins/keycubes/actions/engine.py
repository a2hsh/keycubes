# -*- coding: UTF-8 -*-
# Keycubes - the action-execution engine (action-agnostic orchestration).
#
# This module turns a Workflow (see model.py) into behaviour, but knows nothing
# about specific action types: it looks each one up in the registry and calls its
# run() with an ActionContext. It owns everything that must be shared and correct
# across all actions - threading, input and output, {placeholder} interpolation,
# and error handling.
#
# THREADING (the single most important rule)
# -------------------------------------------
# NVDA runs on one main thread; blocking it freezes the whole screen reader. So a
# workflow runs on ONE background daemon thread (see run_workflow) where all slow
# work happens. NVDA speech/GUI/config are NOT thread-safe, so anything
# user-facing is marshalled back to the main thread via queueHandler. Action
# authors never deal with this directly - the ActionContext helpers do it.
#
# A block that runs meanwhile (ActionContext.run_children) has a thread of its own. The two threads
# share nothing that either of them changes: the block gets a _RunState of its own, with a copy of the
# variables, and a _Run that is a part of the one of the workflow. A part has its own signal to stop, which
# is given when the other block is done or the whole workflow is stopped. The block beside it has a signal too, which
# the part gives when it stops the workflow: the other thread then leaves what it is doing, as after the stop
# command, and ends the workflow as "Stop or go back" does. See _Run.stop_workflow.

from __future__ import annotations

import contextlib
import ctypes
import datetime
import itertools
import json
import math
import numbers
import re
import threading
import time
import traceback
from dataclasses import asdict
from typing import Any, Callable, Iterator, Optional

from logHandler import log

from .. import clipboard_watch, config, history, passing_speech, setup_needed, sounds
from ..model import (
	Action,
	Workflow,
	ON_ERROR_STOP,
	FINISH_SPEAK,
	FINISH_BEEP,
)
from . import json_values
from .base import (
	END_LOOP,
	NEXT_ROUND,
	PREVIOUS_MENU,
	SAME_MENU,
	STOP,
	KeycubesAction,
	all_params,
	effective_state,
	form_values,
	possible_jumps,
	waits,
)
from .device_values import DEVICE_VALUES
from .known_secrets import KnownSecrets
from .registry import get as _get_action
from .workflow_input import NoInput, place_of_selection, read_input, reads_selected_text
from ..setup_needed import SetupNeeded
from ..translation import _

# Guard so a runSubWorkflow chain (or a community action calling
# ctx.run_workflow_inline) cannot recurse forever.
_MAX_DEPTH = 25

#: How often something can repeat: a mistake must not start a loop that nobody can wait for. Also how often a menu
#: can be shown again, because the menu of another add-on may choose without asking the user.
MAX_ROUNDS = 10000

#: Variables a failure workflow starts with: the name of the workflow that failed, the
#: name of the action that failed, and the error message.
FAILURE_VARIABLES = ("failedWorkflow", "failedAction", "errorMessage")

# Pauses between attempts to open the clipboard.
_CLIPBOARD_RETRIES_S = (0.02, 0.05, 0.1, 0.15, 0.2)

# How long after the focus has moved NVDA may still be reading where it is.
_FOCUS_SPEECH_S = 2.0

# How long a worker waits until the main thread begins with its call. Generous, because
# the main thread may be busy; finite, because a worker must never hang for good.
_MAIN_THREAD_TIMEOUT_S = 15.0
# How long it waits for a call that has begun. Giving up earlier wins nothing, because NVDA can do nothing else
# meanwhile, and nobody would know whether the call takes effect.
_LONGEST_CALL_S = 120.0
# How long it waits after a stop. A call that ends in this time may have opened something that has to be closed again.
_STOPPED_CALL_S = 2.0
# How often it looks whether the user has stopped the workflow.
_STOP_POLL_S = 0.1

# So many messages and calls of one run may wait for the main thread. NVDA puts its key commands in the same
# queue, so a loop that adds to it without a limit would keep the user from stopping it.
_MAX_QUEUED = 5
# How long a call of a run that is being stopped waits for the others before it. It may put something
# back, so it is never dropped.
_LAST_CALL_WAIT_S = 1.0
# How long the workflow waits for a block that ran meanwhile, after telling it to stop. Nearly every action
# notices at once. One that does not must not hold up the workflow: what it still says is dropped.
_PART_END_S = 1.0


class StopWorkflow(BaseException):
	"""Raised by the action "Stop or go back" to end the workflow
	cleanly - the engine treats it as "stop", not as an error.

	Not an Exception: an action that catches every error must not catch this by accident, or the
	user could not stop it."""


class WorkflowFailed(StopWorkflow):
	"""An action failed and its on-error policy is "stop". The error has already been
	spoken and logged; this only unwinds the run."""


class WorkflowCancelled(StopWorkflow):
	"""The user asked for running workflows to stop."""


class _Jump(StopWorkflow):
	"""The workflow goes on somewhere else. Leaves every action up to the one of ``target``, the context of a menu
	or a loop, which is always in progress in the same workflow. See ActionContext.jump."""

	def __init__(self, to: str, target: "ActionContext") -> None:
		super().__init__(to)
		self.to = to
		self.target = target


class _SubWorkflowFailed(Exception):
	"""A workflow run inline failed. Its own error was already spoken, so the calling
	action applies its on-error policy without announcing a second error."""


# ---------------------------------------------------------------------------
# Active runs (for stopping them, for what the user hears about them, and for skipping overlapping triggers)
# ---------------------------------------------------------------------------
class _Step:
	"""An action that a run is carrying out, or another workflow that it is running inline. See running.py."""

	def __init__(self, name: str = "", text: str = "") -> None:
		self.name = name
		self.set_status(text)

	def set_status(self, text: str = "", seconds: Optional[float] = None, percent: Optional[float] = None) -> None:
		now = time.monotonic()
		#: What it is doing, or "" if its name says enough; since when; until when, or None (time.monotonic); and how
		#: much of it is done, or None. Always assigned as a whole, because other threads read it at any time.
		self.status: tuple[str, float, Optional[float], Optional[float]] = (
			text,
			now,
			None if seconds is None else now + seconds,
			percent,
		)


class _Run:
	"""A workflow in progress, or a part of it: a block that runs at the same time as the rest, on a thread of its
	own. Everything here belongs to the thread of the run or the part, unless it says something else."""

	_numbers = itertools.count()

	def __init__(self, workflow_id: str, name: str = "", parent: Optional["_Run"] = None) -> None:
		# For a part: the run or the part that it runs beside.
		self._parent = parent
		#: The run that this is a part of, or itself.
		self.whole: _Run = parent.whole if parent else self
		# The parts that are running at the moment beside this, each inside of the block that the one before it runs
		# beside. Guarded by _runs_lock.
		self.parts: list[_Run] = []
		self.workflow_id = workflow_id
		#: The name of the workflow that was started.
		self.name = name
		self.number = next(self._numbers)  # in the order in which they were started
		#: What it is doing at the moment, from the outermost action that has others inside to the innermost.
		self.steps: list[_Step] = []
		#: What ``steps`` was when the last action began. Between two actions, it still says what is going on.
		self.latest_steps: list[_Step] = []
		# The workflow of the run and those it is running inline at the moment. A part only has the latter.
		self.workflow_ids = [] if parent else [workflow_id]
		# Set by starting one of these workflows again, if an action waits for that; see _finished_by_next_start.
		self.next_start: Optional[threading.Event] = None
		# The signal to stop all of this.
		self._cancelled = threading.Event()
		# For a part: the signal to stop the block that it runs beside, and whether the part has given it.
		self._beside_cancelled = threading.Event()
		self._stops_workflow = False
		# One limit for all parts. With one for each, a loop around a part would add to the queue without a limit.
		self._free: threading.Semaphore = parent._free if parent else threading.Semaphore(_MAX_QUEUED)

	@contextlib.contextmanager
	def carrying_out(self, step: _Step) -> Iterator[None]:
		self.steps.append(step)
		self.latest_steps = list(self.steps)
		try:
			yield
		finally:
			self.steps.pop()

	@property
	def is_part(self) -> bool:
		return self.whole is not self

	@property
	def cancelled(self) -> threading.Event:
		"""The signal to stop what this is doing at the moment. In a block that runs beside a part, it is one of its
		own, because the part can stop this block. Look it up each time, and do not keep it for longer than a call."""
		parts = tuple(self.parts)  # another thread may be asking
		return parts[-1]._beside_cancelled if parts else self._cancelled

	def begin_part(self) -> "_Run":
		"""Another part, which is stopped together with this."""
		part = _Run(self.workflow_id, self.name, self)
		with _runs_lock:
			if self.cancelled.is_set():
				part._cancel_with_beside()
			self.parts.append(part)
		return part

	def end_part(self, part: "_Run") -> bool:
		"""Stop a part, because the block beside it has ended. From here on, ``at_end`` refuses calls from it. Returns
		whether the part has stopped the workflow before that."""
		with _runs_lock:
			self.parts.remove(part)
			part._cancel()
			return part._stops_workflow

	def stop_workflow(self) -> None:
		"""For a part that is done with its actions: stop the block beside it, whose thread then ends the workflow. Does
		nothing if that block has ended already, or is being stopped."""
		with _runs_lock:
			if self._cancelled.is_set() or self._beside_cancelled.is_set():
				return
			self._stops_workflow = True
			parts = self._parent.parts
			self._beside_cancelled.set()
			for inner in parts[parts.index(self) + 1 :]:
				inner._cancel_with_beside()

	def _is_over(self) -> bool:
		"""Whether nobody needs what this has said any more. If a part has stopped the workflow, its last messages say
		why, so they are heard like those of any other action before the end."""
		return self._parent._is_over() if self._stops_workflow else self._cancelled.is_set()

	def cancel(self) -> None:
		"""Ask the run to stop, with all of its parts."""
		with _runs_lock:
			self._cancel()

	def _cancel(self) -> None:
		self._cancelled.set()
		for part in self.parts:
			part._cancel_with_beside()

	def _cancel_with_beside(self) -> None:
		self._beside_cancelled.set()
		self._cancel()

	def with_parts(self) -> Iterator["_Run"]:
		"""This and everything that is running beside it. Hold _runs_lock."""
		yield self
		for part in self.parts:
			yield from part.with_parts()

	def beside(self) -> list["_Run"]:
		"""What is running at the same time as this in the same run: the workflow itself, or its parts, or both."""
		with _runs_lock:
			return [part for part in self.whole.with_parts() if part is not self]

	def on_main(self, fn: Callable) -> Callable:
		"""``fn``, for the main thread. What it speaks for a part is over as soon as the part is, even in the
		middle of a sentence. While it runs, main_call() stands for this call."""

		def call(*args, **kwargs) -> Any:
			global _main_call
			before, _main_call = _main_call, object()
			try:
				with passing_speech.only_until(self._is_over) if self.is_part else contextlib.nullcontext():
					return fn(*args, **kwargs)
			finally:
				_main_call = before

		return call

	def queue(self, fn: Callable, *args, is_message: bool = False, **kwargs) -> None:
		"""Call ``fn`` on the main thread without waiting for it. If too much of this run is waiting there
		already, this waits until something is done. Messages are dropped once the run is stopped."""
		if is_message and self.cancelled.is_set():
			return
		has_place = False
		if threading.current_thread() is not threading.main_thread():  # which must never wait
			until = None
			while not (has_place := self._free.acquire(timeout=0.05)):
				if self.cancelled.is_set():
					if is_message:
						return
					until = until or time.monotonic() + _LAST_CALL_WAIT_S
					if time.monotonic() >= until:
						break

		def call() -> None:
			if has_place:
				self._free.release()
			if not (is_message and self._is_over()):
				self.on_main(fn)(*args, **kwargs)

		_run_on_main(call)


# Main thread only, see main_call().
_main_call: Optional[object] = None

_runs: set = set()
_shut_down = False
# Workflow id -> when its last run ended (time.monotonic).
_finished: dict = {}
# Run -> what to call on the main thread when it ends, as [(function, arguments)]. Not in _Run,
# because a run can be over while its calls are still waiting for the main thread.
_at_end: dict = {}
_runs_lock = threading.Lock()


def is_running(workflow_id: str) -> bool:
	"""Whether a run of this workflow is in progress."""
	with _runs_lock:
		return any(run.workflow_id == workflow_id for run in _runs)


def running() -> list[_Run]:
	"""The runs in progress, also those that are being stopped, in the order in which they were started."""
	with _runs_lock:
		return sorted(_runs, key=lambda run: run.number)


def runs_with(workflow_id: str) -> list[_Run]:
	"""The runs of this workflow, and those that are running it inline at the moment. If a block that runs
	meanwhile does that, this gives the part of the run."""
	with _runs_lock:
		return [part for run in _runs for part in run.with_parts() if workflow_id in part.workflow_ids]


def has_ended(run: _Run) -> bool:
	with _runs_lock:
		return run not in _runs


def cancel(run: _Run) -> None:
	"""Ask one run to stop, in the same way as ``cancel_all``."""
	run.cancel()


def _finish_instead(workflow_id: str) -> bool:
	"""If an action in a run of this workflow waits for the user to start the workflow again, tell it that
	this has happened. Returns False if there is no such action, so that a new run can begin."""
	with _runs_lock:
		waiting = [run.next_start for run in _runs if run.next_start and workflow_id in run.workflow_ids]
	for event in waiting:
		event.set()
	return bool(waiting)


@contextlib.contextmanager
def _inside(run: _Run, workflow: Workflow) -> Iterator[None]:
	"""While ``run`` runs another workflow inline."""
	with _runs_lock:
		run.workflow_ids.append(workflow.id)
	try:
		with run.carrying_out(_Step(workflow.name, workflow.name)):
			yield
	finally:
		with _runs_lock:
			run.workflow_ids.pop()


def last_finished(workflow_id: str) -> float:
	"""When the last run of this workflow ended, on the time.monotonic() clock; 0 if it has
	not run in this session."""
	with _runs_lock:
		return _finished.get(workflow_id, 0.0)


def cancel_all() -> int:
	"""Ask every running workflow to stop; returns how many were running. Each one
	stops before its next action, or sooner if the current action is waiting."""
	with _runs_lock:
		runs = list(_runs)
	for run in runs:
		cancel(run)
	return len(runs)


def shut_down(nvda_exiting: bool) -> None:
	"""Refuse further runs, because the plugin is terminating; a start already queued on
	the main thread would otherwise still go ahead.

	On a plugin reload the current runs are stopped too. When NVDA exits they are not: the
	worker threads end with NVDA anyway, while stopping them properly would also end the
	programs they started, such as a backup running in a console.

	In both cases, what the runs have changed for a while is put back before this returns. When
	NVDA exits, it saves its configuration next.
	"""
	global _shut_down
	with _runs_lock:
		_shut_down = True  # from here on, at_end() refuses
	if not nvda_exiting:
		cancel_all()
	for run in list(_at_end):
		_clean_up(run)


def _clean_up(run: _Run) -> None:
	"""Do what is left to do at the end of a run, the latest first. Main thread only; never
	raises."""
	with _runs_lock:
		calls = _at_end.pop(run, [])
	for fn, args in reversed(calls):
		try:
			fn(*args)
		except (Exception, StopWorkflow):  # the others still have to be called
			log.error("Keycubes: could not clean up after a workflow", exc_info=True)


# ---------------------------------------------------------------------------
# Main-thread marshalling
# ---------------------------------------------------------------------------
def _speak(run: _Run, text: str, interrupt: bool = False) -> None:
	"""Queue a spoken message of ``run`` onto NVDA's main thread. Never raises. With ``interrupt``, NVDA
	says it at once and then goes on with what it was saying."""
	if not text:
		return
	try:
		run.queue(_message, str(text), interrupt, is_message=True)
	except Exception:
		log.error("Keycubes: failed to queue speech", exc_info=True)


def _message(text: str, interrupt: bool) -> None:
	"""Give NVDA a message. Main thread only."""
	import ui

	options = {}
	if interrupt:
		from speech.priorities import Spri

		options["speechPriority"] = Spri.NOW
	ui.message(text, **options)


def main_call() -> Optional[object]:
	"""Stands for the call of a workflow that is in progress on the main thread, or None. So something that listens to
	NVDA can tell what a workflow says from what NVDA says by itself. Main thread only, and fast enough for speech."""
	return _main_call


# Held from the moment when _cut_off is put in the queue until it begins there.
_cut_off_waits = threading.Lock()


def _cut_off_soon() -> None:
	"""Cut off what a part that has ended is still saying. One call does it for all of them, so there is never more
	than one in the queue, whatever ends in a loop. The parts must have been told to stop before this."""
	if not _cut_off_waits.acquire(blocking=False):
		return
	try:
		_run_on_main(_cut_off)
	except BaseException:
		_cut_off_waits.release()
		raise


def _cut_off() -> None:
	_cut_off_waits.release()  # first: for a part that ends from now on, this could be too early
	passing_speech.cut_off()


def _run_on_main(fn: Callable, *args) -> None:
	"""Marshal an arbitrary callable onto the main thread (fire and forget)."""
	import queueHandler

	queueHandler.queueFunction(queueHandler.eventQueue, fn, *args)


def _call_on_main(
	fn: Callable, *args, timeout: Optional[float] = None, stop: Optional[threading.Event] = None
) -> Any:
	"""Run ``fn`` on the main thread and return its result, re-raising its exception.

	Raises TimeoutError if it has not begun after ``timeout`` seconds. It is abandoned then, so it cannot take
	effect after the workflow has moved on. Once it has begun, this waits for the end: the caller always knows
	whether the call has taken effect. Only after _LONGEST_CALL_S does this give up, with a TimeoutError that says
	that it does not know. ``fn`` must never wait for the thread that has called this.

	``stop`` is set when the user stops the workflow. If the call has not begun by then, this raises
	WorkflowCancelled at once. If it has, this waits for it a little longer, and returns its result as usual, because
	the caller may have to close what it has got. Without a result, this raises WorkflowCancelled. A call that comes
	after the stop may put something back, so it is carried out.
	"""
	if threading.current_thread() is threading.main_thread():
		return fn(*args)
	timeout = _MAIN_THREAD_TIMEOUT_S if timeout is None else timeout
	was_stopped = stop is not None and stop.is_set()
	done = threading.Event()
	lock = threading.Lock()
	box: dict = {}

	def _invoke():
		with lock:
			if box.get("abandoned"):
				return
			box["started"] = True
		try:
			box["result"] = fn(*args)
		except BaseException as e:  # also the end of the workflow, for example from at_end()
			box["error"] = e
		finally:
			done.set()

	def _abandon() -> bool:
		"""Whether the call has not begun. It never will then."""
		with lock:
			box["abandoned"] = not box.get("started")
			return box["abandoned"]

	since = time.monotonic()
	stopped_at = None
	_run_on_main(_invoke)
	while not done.wait(min(_STOP_POLL_S, timeout)):
		waited = time.monotonic() - since
		if stop is not None and stop.is_set() and (not was_stopped or waited >= timeout):
			if stopped_at is None:
				stopped_at = waited
			if _abandon() or waited - stopped_at >= _STOPPED_CALL_S:
				raise WorkflowCancelled()
			continue
		if waited >= timeout and _abandon():
			# Translators: error when NVDA is too busy to carry out an action.
			raise TimeoutError(_("NVDA did not respond in time."))
		if waited >= max(timeout, _LONGEST_CALL_S):
			raise TimeoutError(
				# Translators: error when NVDA has begun to carry out an action, but does not come to an end.
				_("NVDA has not responded for a long time. What the action does may still happen.")
			)
	if "error" in box:
		if stopped_at is not None:
			raise WorkflowCancelled() from box["error"]  # nobody wants to hear about it any more
		raise box["error"]
	return box.get("result")


def _beep(freq: int) -> None:
	"""Play a short tone (marshalled onto the main thread). Never raises."""
	try:
		import tones

		tones.beep(freq, 120)
	except Exception:
		log.error("Keycubes: beep failed", exc_info=True)


def _start_feedback(workflow: Workflow, run: _Run) -> None:
	"""Signal that the workflow is starting, per its onStart setting. An empty
	onStart means a silent start (nothing spoken, no tone)."""
	modes = getattr(workflow, "onStart", None)
	if modes is None:
		modes = [FINISH_SPEAK]
	if FINISH_BEEP in modes:
		run.queue(_beep, 440, is_message=True)  # lower tone = starting
	if FINISH_SPEAK in modes:
		# Translators: spoken when a workflow starts running. {name} is its name.
		_speak(run, _("Running {name}").format(name=workflow.name))


def _finish_feedback(workflow: Workflow, run: _Run) -> None:
	"""Signal successful completion per the workflow's onFinish setting. An empty
	onFinish means a silent finish (nothing spoken, no tone)."""
	modes = getattr(workflow, "onFinish", None)
	if modes is None:
		modes = [FINISH_SPEAK]
	if FINISH_BEEP in modes:
		run.queue(_beep, 660, is_message=True)  # higher tone = done
	if FINISH_SPEAK in modes:
		# Translators: spoken when a workflow finishes without a fatal error. {name} is its name.
		_speak(run, _("{name} done").format(name=workflow.name))


# ---------------------------------------------------------------------------
# Run state: the variable bag + the running `previous` (last action's output).
# ---------------------------------------------------------------------------
class _RunState:
	def __init__(
		self, snapshot: Optional[dict] = None, run: Optional[_Run] = None, store=None, automatic: bool = False
	) -> None:
		self.run = run or _Run("")
		# Whether it was started by a trigger. The user may be doing anything then, so no window
		# opens to set up what an action lacks.
		self.automatic = automatic
		# The messages of what the user has set up during this run, so that nothing is asked twice.
		self.set_up: set[str] = set()
		# The secrets that have been read, to keep them out of messages. The other states of the run have the same.
		self.secrets = KnownSecrets()
		# The name of the workflow the user started, also while it runs another one.
		self.workflow_name = ""
		# Until when a message has to interrupt NVDA reading the focus (time.monotonic).
		self.focus_speech_until = 0.0
		# (action name, message) of the last error, for the history and the failure workflow.
		self.error: tuple[str, str] = ("", "")
		# The store other workflows are looked up in; None = the saved one.
		self.store = store
		self.variables: dict[str, str] = {}
		# The result of the last action that gave one; None until then.
		self.previous: Optional[str] = None
		# Context captured on the main thread when the workflow was invoked
		# (selection etc. can't be read reliably from the worker thread).
		self.snapshot: dict = snapshot or {}
		# For a block that runs meanwhile: says what the other one is doing. It is {progress}.
		self.progress: Optional[Callable[[], str]] = None
		# The variables of the Repeat actions that are in progress, see builtins/repeat.py.
		self.loop_variables: frozenset = frozenset()
		# The actions in progress with others inside, from the outermost to the innermost, for jump(). Only those of
		# the workflow that runs at the moment: a workflow never leaves the one that has started it.
		self.around: list[tuple[KeycubesAction, ActionContext]] = []
		# What {name.path} reads from.
		self.documents = json_values.Documents()
		# The names that the actions of the workflows in this run give to values, for expects(), and the
		# workflows whose actions are not in it yet.
		self._expected: set[str] = set()
		self._new_workflows: list[Workflow] = []

	def for_part(self, run: _Run, progress: Callable[[], str]) -> "_RunState":
		"""The state for a block that runs meanwhile. It begins with the values of this one, and neither of the two
		sees what the other changes. Nothing is around the actions in it, so that no jump leaves the block. Call it
		on the thread of this state."""
		state = _RunState(dict(self.snapshot), run, self.store, self.automatic)
		state.workflow_name = self.workflow_name
		state.secrets = self.secrets
		state.variables = dict(self.variables)
		state.previous = self.previous
		state.progress = progress
		state.loop_variables = self.loop_variables
		state._expected = set(self._expected)
		state._new_workflows = list(self._new_workflows)
		return state

	def begin(self, workflow: Workflow) -> None:
		"""Has to be called before the actions of a workflow run. The variables that they remember have their
		values from before, unless this run has set them already. Only a workflow that remembers a variable
		itself gets it like this: a name that is empty by mistake must never have a value of another workflow."""
		from ..outline import remembered_names, walk_actions

		self._new_workflows.append(workflow)
		for name in remembered_names(walk_actions(workflow.actions)):
			if name not in self.variables:
				self.variables[name] = _saved_value(name)

	@contextlib.contextmanager
	def inside(self, *added: tuple[KeycubesAction, "ActionContext"]) -> Iterator[None]:
		"""While an action runs. Without one, while another workflow runs, which starts with nothing around it."""
		before = self.around
		self.around = [*before, *added] if added else []
		try:
			yield
		finally:
			self.around = before

	def expects(self, name: str) -> bool:
		"""Whether an action gives a value this name, also if it has failed or has not run yet."""
		from ..outline import produced_names, walk_actions

		while self._new_workflows:
			for action in walk_actions(self._new_workflows.pop().actions):
				self._expected.update(produced_names(action))
		return name in self._expected


# ---------------------------------------------------------------------------
# Safe {placeholder} interpolation
# ---------------------------------------------------------------------------
# Built-ins backed directly by the main-thread snapshot (cheap dict lookups).
_SNAPSHOT_BUILTINS = ("focusedApp", "selectedText", "windowTitle", "shortcutInput")
# The built-ins of which {name.path} gives a value. {input.value} is too common in scripts.
_TEXT_BUILTINS = ("previous", "clipboard", "selectedText", "shortcutInput")


# Everything substitution understands, in ONE pass, so substituted text is never
# itself expanded (a clipboard or secret containing "{input}" stays literal):
#   {{name}}        an escaped placeholder: the literal text {name}
#   {secret:name}   from the secret store
#   {global:name}   from the persistent state store. The name can have placeholders of the last two
#                   kinds in it, as in {global:note for {focusedApp}}
#   {name}          a workflow variable or a built-in
#   {name.path}     a value from the JSON text in one of them, see _value_inside()
# str.format is deliberately not used: it rejects a whole template over one stray
# brace, which made every JSON body impossible, and it evaluates attribute access.
_PLACEHOLDER_RE = re.compile(
	r"\{\{(?P<escaped>[^{}\r\n]+)\}\}"
	# No placeholders in it: what a workflow does with secrets has to be visible before it runs.
	r"|\{secret:(?P<secret>[^{}:\r\n]+)\}"
	r"|\{global:(?P<saved>(?:[^{}:\r\n]|\{[^{}:\r\n]+\})+)\}"
	r"|\{(?P<name>[^{}:\r\n]+)\}"
)


def _secret(name: str, state: "_RunState") -> str:
	"""Raises if the secret does not exist: sending an empty key somewhere would only
	produce a puzzling error from the other side."""
	from ..secret_store import get_secret

	value = get_secret(name)
	state.secrets.add(value)
	return value


def _saved_value(name: str) -> str:
	"""The value of a remembered variable, or "" if there is none."""
	from ..state import get as _state_get

	return _state_get(name)


def _builtin_value(name: str, state: "_RunState", input_str: str) -> Optional[str]:
	"""Value of a built-in placeholder, or None if there is no such built-in."""
	if name == "input":
		return input_str or ""
	if name == "previous":
		return state.previous or ""
	if name in _SNAPSHOT_BUILTINS:
		return state.snapshot.get(name, "")
	if name == "clipboard":
		return _read_clipboard(state)
	if name == "battery":
		return _safe_battery()
	if name == "date":
		return datetime.datetime.now().strftime("%Y-%m-%d")
	if name == "time":
		return datetime.datetime.now().strftime("%H:%M")
	if name == "progress" and state.progress is not None:
		return state.progress()
	if name in DEVICE_VALUES:
		return DEVICE_VALUES[name].get()
	return None


def _value_inside(name: str, state: "_RunState", input_str: str) -> Optional[str]:
	"""The value of {variable.path}, or None if ``name`` begins with no variable. Then it may be code,
	such as {item.length} in a script. The value is empty if the variable has none yet, for example
	because its action has failed, so that a condition can check it."""
	for variable, path in json_values.splits(name):
		if variable in state.variables:
			whole = str(state.variables[variable])
			value = state.documents.value(variable, whole, path)
			if value and state.secrets.is_one(whole):  # such as the key in the credentials of a web service
				state.secrets.add(value)
			return value
		if variable in _TEXT_BUILTINS:
			return state.documents.value(variable, _builtin_value(variable, state, input_str), path)
		if state.expects(variable):
			return ""
	return None


def _interpolate(
	text: Optional[str],
	state: _RunState,
	input_str: str,
	transform: Optional[Callable[[str], str]] = None,
) -> str:
	"""Substitute {placeholders} in ``text``. Workflow variables win over built-ins.

	An unknown placeholder that is a plain word becomes empty; any other braces
	(JSON, CSS, code) are left exactly as written. ``transform`` is applied to every
	substituted value, but not to the text around it. A list from a JSON text is a
	json_values.ListText, whose JSON a ``transform`` can use instead.
	"""
	if not text:
		return ""
	text = str(text)
	if "{" not in text:
		return text
	cache: dict[str, str] = {}  # each built-in is computed at most once per field

	def _lookup(match) -> Optional[str]:
		if match.group("secret"):
			return _secret(match.group("secret").strip(), state)
		if match.group("saved"):
			return _saved_value(_PLACEHOLDER_RE.sub(_plain, match.group("saved")).strip())
		name = match.group("name")
		if name in state.variables:
			return str(state.variables[name])  # a Python action may have stored a number
		if name not in cache:
			value = _builtin_value(name, state, input_str)
			if value is None:
				value = _value_inside(name, state, input_str)
			if value is None:
				if not name.isidentifier():
					return None
				value = ""
			cache[name] = value
		return cache[name]

	def _plain(match) -> str:
		if match.group("escaped") is not None:
			return "{%s}" % match.group("escaped")
		value = _lookup(match)
		return match.group(0) if value is None else value  # None: not a placeholder after all

	def _replace(match) -> str:
		if match.group("escaped") is not None:
			return _plain(match)
		value = _lookup(match)
		if value is None:
			return match.group(0)
		return transform(value) if transform else value

	return _PLACEHOLDER_RE.sub(_replace, text)


def with_clipboard(use: Callable[[], Any], on_main: bool = True, stop: Optional[threading.Event] = None) -> Any:
	"""Call ``use`` on the main thread until it succeeds, for a moment. NVDA opens the
	clipboard with its main window, so two threads doing it at once would race on the same
	owner. Other programs often hold it briefly, most of all right after a copy. ``on_main=False``
	calls it on this thread; it must open the clipboard without that window then. ``stop`` is as in _call_on_main.

	Raises RuntimeError if it stays unavailable. ``use`` reports that with an OSError. Raises TimeoutError if NVDA
	does not respond.
	"""
	for delay in _CLIPBOARD_RETRIES_S:
		try:
			return _call_on_main(use, stop=stop) if on_main else use()
		except TimeoutError:
			raise  # an OSError as well, but the clipboard is not in use, and ``use`` may still take effect
		except OSError:
			time.sleep(delay)
	raise clipboard_in_use()


class ClipboardInUse(RuntimeError):
	"""Another program keeps the clipboard open."""


def clipboard_in_use() -> ClipboardInUse:
	# Translators: error when another program keeps the clipboard open.
	return ClipboardInUse(_("The clipboard is in use by another program."))


def _read_clipboard(state: "_RunState") -> str:
	"""Clipboard text, or "" if it holds none. Raises RuntimeError if it cannot be read, or if it is private and the
	run is automatic: taking that for an empty clipboard could make a workflow erase what the user copied."""
	return with_clipboard(lambda: clipboard_watch.read_text(public_only=state.automatic), stop=state.run.cancelled)


def _write_clipboard(text: str, stop: threading.Event) -> None:
	"""Put text on the clipboard, or raise if that did not work."""

	def _write() -> None:
		import api
		import gui
		import winUser

		if text:
			if not api.copyToClip(text):
				raise OSError
			return
		# copyToClip refuses empty text, but writing "" has to clear the clipboard:
		# leaving the old content there would feed stale data to later actions.
		with winUser.openClipboard(gui.mainFrame.Handle):
			winUser.emptyClipboard()

	with_clipboard(_write, stop=stop)


def read_focus() -> dict:
	"""The focused app's name and the foreground window's title. Main thread only;
	never raises. Shared with the leader menu, which filters categories by them."""
	ctx = {"focusedApp": "", "windowTitle": ""}
	try:
		import api

		ctx["focusedApp"] = api.getFocusObject().appModule.appName or ""
	except Exception:
		log.debugWarning("Keycubes: could not read the focused app", exc_info=True)
	try:
		import api

		fg = api.getForegroundObject()
		ctx["windowTitle"] = (fg.name if fg else "") or ""
	except Exception:
		log.debugWarning("Keycubes: could not read the window title", exc_info=True)
	return ctx


def _foreground_window() -> int:
	import winUser

	return winUser.getForegroundWindow() or 0


def _read_selection() -> str:
	"""The selected text, or "". Main thread only (a worker cannot reliably read
	TextInfos off UIA/IAccessible objects); never raises. In browse mode the selection
	lives on the tree interceptor, as in NVDA's own report-selection command."""
	try:
		import api
		import textInfos
		import treeInterceptorHandler

		obj = api.getFocusObject()
		ti = getattr(obj, "treeInterceptor", None)
		if isinstance(ti, treeInterceptorHandler.DocumentTreeInterceptor) and not ti.passThrough:
			obj = ti
		info = obj.makeTextInfo(textInfos.POSITION_SELECTION)
		return "" if info is None or info.isCollapsed else (info.text or "")
	except (RuntimeError, NotImplementedError):
		return ""  # the control has no text or no selection
	except Exception:
		log.debugWarning("Keycubes: could not read the selection", exc_info=True)
		return ""


class _SystemPowerStatus(ctypes.Structure):
	# Windows SYSTEM_POWER_STATUS. The status fields are BYTEs (unsigned): a signed
	# c_byte makes the "unknown" sentinel 255 read as -1, so a desktop with no
	# battery would report "-1%" instead of empty.
	_fields_ = [
		("ACLineStatus", ctypes.c_ubyte),
		("BatteryFlag", ctypes.c_ubyte),
		("BatteryLifePercent", ctypes.c_ubyte),
		("SystemStatusFlag", ctypes.c_ubyte),
		("BatteryLifeTime", ctypes.c_ulong),
		("BatteryFullLifeTime", ctypes.c_ulong),
	]


def _safe_battery() -> str:
	try:
		sps = _SystemPowerStatus()
		if not ctypes.windll.kernel32.GetSystemPowerStatus(ctypes.byref(sps)):
			return ""
		# 255 = "unknown / no battery"; BatteryFlag bit 128 also flags "no system battery".
		if sps.BatteryLifePercent == 255 or (sps.BatteryFlag & 128):
			return ""
		return "%d%%" % sps.BatteryLifePercent
	except Exception:
		return ""


# ---------------------------------------------------------------------------
# ActionContext: the ONLY surface an action's run() needs. Everything here is
# safe to call from the worker thread.
# ---------------------------------------------------------------------------
class ActionContext:
	def __init__(self, state: _RunState, action: Action, input_str: str, depth: int) -> None:
		self._state = state
		self._action = action
		self._input = input_str
		self._depth = depth
		#: Every value that ``interpolate`` inserted for this action. They may be secrets, so
		#: an action must not repeat them in an error message.
		self.inserted_values: list[str] = []
		self._step = _Step()

	# -- input / variables -------------------------------------------------
	@property
	def input(self) -> str:
		"""The resolved input for this action."""
		return self._input

	def refresh_input(self) -> None:
		"""Read this action's input again. A loop calls this before each check, because its
		body may have changed the variable, clipboard or output the input comes from."""
		self._input = _resolve_input(self._state, self._action)

	@property
	def previous(self) -> str:
		return self._state.previous or ""

	@property
	def variables(self) -> dict:
		return self._state.variables

	def get_var(self, name: str, default: str = "") -> str:
		return self._state.variables.get(name, default)

	def set_var(self, name: str, value) -> None:
		self._state.variables[name] = str(value)

	def interpolate(self, text: Optional[str], transform: Optional[Callable[[str], str]] = None) -> str:
		"""Expand {placeholders} (built-ins + user variables) in `text`.

		Pass ``transform`` when the result is parsed as something other than plain text
		(a command line, JSON). It receives each substituted value and returns it
		escaped, or raises to refuse it: values often come from a web page or the
		clipboard, so they must not be able to change the meaning of the text around them.
		"""

		def _insert(value: str) -> str:
			self.inserted_values += json_values.forms(value)
			return transform(value) if transform else value

		return _interpolate(text, self._state, self._input, _insert)

	# -- NVDA-safe output --------------------------------------------------
	def speak(self, text: str, interrupt: Optional[bool] = None, wait: bool = False) -> None:
		"""Speak+braille a message (marshalled to the main thread). It waits for what NVDA is
		saying, except right after ``focus_moved()``; ``interrupt`` decides otherwise. If several
		messages have not reached NVDA yet, this waits. After a stop, it does nothing.

		With ``wait``, this returns when NVDA has said the message, or at once when it is clear that it
		never will, for example because the user has silenced it. It ends the workflow if the user asks
		to stop. On the main thread, which NVDA needs for speaking, it raises RuntimeError."""
		if wait and threading.current_thread() is threading.main_thread():
			raise RuntimeError("ctx.speak(wait=True) must not be called on the main thread, because NVDA speaks there")
		automatic = self._takes_over_speech()  # ask in any case: it is for the next message only
		interrupt = automatic if interrupt is None else interrupt
		if not wait:
			_speak(self._run, text, interrupt)
		elif text:
			from .builtins._speaking import speak_to_end

			speak_to_end(self, _message, str(text), interrupt)

	def focus_moved(self) -> None:
		"""Tell the engine that this action has just moved the focus, for example by closing
		a dialog. The next message then interrupts NVDA reading the window title."""
		self._state.focus_speech_until = time.monotonic() + _FOCUS_SPEECH_S

	def _takes_over_speech(self) -> bool:
		"""Whether a message spoken now should interrupt; true once after focus_moved()."""
		moved, self._state.focus_speech_until = self._state.focus_speech_until, 0.0
		return time.monotonic() < moved

	def run_on_main(self, fn: Callable, *args) -> None:
		"""Run a callable on NVDA's main thread without waiting for it. Errors in it are
		only logged; use ``call_on_main`` when the user should hear about a failure. If several
		calls have not started yet, this waits for one of them."""
		self._run.queue(fn, *args)

	def call_on_main(self, fn: Callable, *args) -> Any:
		"""Run a callable on NVDA's main thread, wait for it, and return its result. An
		exception it raises is raised here, so the engine reports it. Keep it short:
		the screen reader is blocked while it runs. It must not wait for the thread of the action.

		Raises TimeoutError if NVDA is too busy to begin with it in time. ``fn`` is not called then. If the user
		stops the workflow before it has begun, the workflow ends at once. If it has begun, you get its result all the
		same if it ends within about two seconds, so that you can close or put back what it has opened or changed."""
		return _call_on_main(self._run.on_main(fn), *args, stop=self._run.cancelled)

	def show_dialog(self, create: Callable[[Any], Any], read: Callable[[Any, int], Any]) -> Any:
		"""Show a modal dialog, wait until it is closed, and return ``read(dialog, result)``.

		``create(parent)`` returns the wx dialog. ``read`` gets it and what ``ShowModal`` returned.
		Both are called on the main thread, and an exception in one of them is raised here. If the
		user stops the workflow, the dialog is closed as if they had cancelled it. Afterwards, this
		waits a moment until the focus is back in the window from before.

		Raises RuntimeError in a block that runs meanwhile, where no window can open. An action that says so
		with ``takes_focus`` does not get that far.
		"""
		if self._run.is_part:
			raise RuntimeError(refused_meanwhile())
		from .builtins._dialogs import show_modal

		return show_modal(self, create, read)

	def get_clipboard(self) -> str:
		"""The clipboard's text, or "" if it holds none. Raises if it cannot be read, or if a trigger has started
		the workflow and a password manager has marked the text as private."""
		return _read_clipboard(self._state)

	def set_clipboard(self, text: str) -> None:
		"""Put text on the clipboard; empty text clears it. Raises on failure."""
		_write_clipboard(str(text), self._run.cancelled)

	def live_context(self) -> dict:
		"""The app and window that have focus right now, as ``focusedApp`` and
		``windowTitle``. The placeholders of the same names keep their values from
		when the workflow started."""
		return _call_on_main(read_focus, stop=self._run.cancelled)

	# -- secrets -----------------------------------------------------------
	def contains_secret(self, text: str) -> bool:
		"""Whether there is a secret in ``text`` that this run has read, also through another action or in a common
		encoding. Ask before the action copies, saves or shows a text that the user has not told it to."""
		return self._state.secrets.are_in(str(text))

	def mark_secret(self, value: str) -> None:
		"""Treat ``value`` as a secret until the run ends, for example a password that the action has read somewhere.
		The engine then leaves it out of errors, the log, the run history and ``set_status``. It does so by itself for
		{secret:name} and the key of ``get_connection``. Values of fewer than four characters do not count."""
		self._state.secrets.add(str(value))

	def set_status(self, text: str = "", seconds: Optional[float] = None, percent: Optional[float] = None) -> None:
		"""Say what the action is doing at the moment, for when the user asks which workflows are running.
		Nothing is spoken by itself. ``text`` stands there in place of the name of the action, and must hold
		nothing private; only the secrets that the run knows are left out. With ``percent``, from 0 to 100, the user
		hears how much is done, with ``seconds`` how much of this time is left, and otherwise how much has passed since
		this call. An action that never calls this is there with its name. {progress} gives the same text. Can be called
		from any thread.

		Raises TypeError if ``text`` is no text or one of the others no number, and ValueError for numbers such as
		NaN, because nobody could be told otherwise whose mistake it is when the user asks."""
		if not isinstance(text, str):
			raise TypeError("text must be a str, not %r" % type(text).__name__)
		text = self._state.secrets.hide(text)
		self._step.set_status(text, _finite("seconds", seconds), _finite("percent", percent))

	@property
	def workflow_name(self) -> str:
		"""The name of the workflow the user started, which may have run the current one."""
		return self._state.workflow_name

	# -- cancellation ------------------------------------------------------
	@property
	def cancelled(self) -> bool:
		"""Whether the user has asked running workflows to stop, or the action is in one of two blocks that run at the
		same time, and the other one has ended or stopped it."""
		return self._state.run.cancelled.is_set()

	@property
	def _run(self) -> _Run:
		"""Stands for this run. It is the same object for all of its actions, except those that run meanwhile."""
		return self._state.run

	@property
	def _automatic(self) -> bool:
		"""Whether a trigger started the workflow, and not the user."""
		return self._state.automatic

	@property
	def _first_window(self) -> int:
		"""The handle of the window that was in front when the user started the workflow, or 0."""
		return self._state.snapshot.get("window", 0)

	def _play(self, sound: sounds.Sound, must_be_heard: bool = False) -> sounds.Playback:
		"""Start a sound instead of the one that is being played, but leave alone what plays in a block that runs at
		the same time. Main thread only. Raises what ``sounds.play`` raises."""
		return sounds.play(sound, must_be_heard, block=self._run, beside=self._run.beside())

	@contextlib.contextmanager
	def _finished_by_next_start(self) -> Iterator[threading.Event]:
		"""For an action that goes on until the user starts the workflow again. Gives an event, which is set
		then, in place of another run. This is the same for the menu, a key, a gesture and "Run now", and for
		every workflow that this run is in. A trigger does not count."""
		self._run.next_start = threading.Event()
		try:
			yield self._run.next_start
		finally:
			self._run.next_start = None

	def at_end(self, fn: Callable, *args) -> None:
		"""Call ``fn`` on the main thread when the run ends: after the last action, a failure or
		a stop, and before the plugin or NVDA closes. The latest is called first. Can be called
		from any thread, but best on the main thread, right before the change that ``fn``
		undoes. Ends the workflow instead if the plugin is closing already."""
		run = self._run
		with _runs_lock:
			# A part that has been told to stop may outlive the run, and then nothing would call ``fn``.
			if _shut_down or (run.is_part and run.cancelled.is_set()):
				raise WorkflowCancelled()
			_at_end.setdefault(run.whole, []).append((fn, args))

	def check_cancelled(self) -> None:
		"""Raise (ending the workflow) if the user asked to stop. Long-running actions
		call this periodically; the engine does it between actions."""
		if self.cancelled:
			raise WorkflowCancelled()

	def cancel(self) -> None:
		"""End the whole workflow quietly because the user backed out (for example by
		cancelling a prompt). It is neither an error nor announced as done."""
		raise WorkflowCancelled()

	def jump(self, to: str) -> None:
		"""Go on somewhere else than with the next action. This never returns.

		``to`` is "stop", which ends the workflow as done, "menu" or "previousMenu", which show the nearest menu
		or the one around it again, "endLoop", which goes on after the nearest repetition, or "nextRound". Raises
		RuntimeError with a message for the user if there is no such menu or repetition around this action.

		In a block that runs meanwhile, only "stop" leads out of the block. It also stops what the other block is doing.
		"""
		around = [(action, ctx) for action, ctx in self._state.around if ctx is not self]
		if to not in possible_jumps(action for action, _ctx in around):
			raise RuntimeError(_no_place_for(to))
		if to == STOP:
			raise StopWorkflow()
		if to in (END_LOOP, NEXT_ROUND):
			targets = [ctx for action, ctx in around if action.isLoop]
		else:
			targets = [ctx for action, ctx in around if action.isMenu]
		raise _Jump(to, targets[-2 if to == PREVIOUS_MENU else -1])

	def sleep(self, seconds: float) -> None:
		"""Wait, ending the workflow at once if the user asks to stop."""
		if self._state.run.cancelled.wait(max(0.0, seconds)):
			raise WorkflowCancelled()

	def wait_for(self, event: threading.Event, timeout: Optional[float] = None) -> bool:
		"""Wait for ``event`` (set by a dialog or another thread). Returns False on
		timeout, and ends the workflow if the user asks to stop."""
		deadline = None if timeout is None else time.monotonic() + timeout
		while not event.wait(0.1):
			self.check_cancelled()
			if deadline is not None and time.monotonic() >= deadline:
				return False
		return True

	# -- action envelope ---------------------------------------------------
	@property
	def wait_until_finished(self) -> bool:
		"""Whether the user wants the workflow to wait until what the action starts is done."""
		return waits(_get_action(self._action.type), self._action)

	def timeout_seconds(self) -> Optional[float]:
		# timeoutMs may come from an imported / hand-edited pack, so coerce
		# defensively instead of trusting it to be an int.
		try:
			ms = int(self._action.timeoutMs)
		except (TypeError, ValueError):
			return None
		return ms / 1000.0 if ms > 0 else None

	# -- composition -------------------------------------------------------
	def get_store(self):
		"""The workflow store this run belongs to. Treat it as read-only."""
		if self._state.store is not None:
			return self._state.store
		from ..config import get_store

		return get_store()

	def find_workflow(self, workflow_id: str) -> Optional[Workflow]:
		return self.get_store().find_workflow(workflow_id)

	def get_connection(self, capability, service_id: str = "", model: str = ""):
		"""How to reach the service the user has chosen in a ``service_field``: an object with
		``address``, ``key``, ``headers`` and ``model``. For actions of other add-ons, and only for
		services of a kind that the same add-on has registered.

		Raises an exception with a message for the user if that is not possible. If the service or
		its key does not exist, that is a SetupNeeded, so call this before the action has any effect.
		"""
		from ..services import connect_for_add_on

		found = connect_for_add_on(self.get_store(), service_id or "", capability, model.strip(), self._action.type)
		if found.key:
			self.mark_secret(found.key)
		return found

	def _replace_param(self, name: str, value: str) -> bool:
		"""Change what a field of this action has, for good and in every copy of the workflows, unless
		the user has changed it there meanwhile. Main thread only. Returns False if the workflows
		could not be saved."""
		from ..config import amend
		from ..outline import walk_actions

		old = self._action.params.get(name)

		def change(store) -> None:
			for _category, workflow in store.iter_workflows():
				for action in walk_actions(workflow.actions):
					if action.id == self._action.id and action.params.get(name) == old:
						action.params[name] = value

		saved = amend(change)
		self._action.params[name] = value  # the workflow of this run may be in none of them any more
		return saved

	@property
	def _has_timeout_field(self) -> bool:
		"""Whether the user can set a timeout for this action in a field."""
		action_type = _get_action(self._action.type)
		return action_type is not None and (
			action_type.supportsTimeout or any(f.name == "timeout" for f in action_type.fields)
		)

	def _check_depth(self) -> None:
		if self._depth >= _MAX_DEPTH:
			# Translators: error when workflows or blocks are nested too many levels deep.
			raise RuntimeError(_("Workflows and blocks are nested too deeply."))

	def run_workflow_inline(self, workflow: Workflow) -> None:
		"""Run another workflow's actions inline, sharing this run's variables.

		Honours the recursion guard. Used by the built-in "Run another workflow"
		action and available to community actions for composition. If the workflow
		fails, the calling action fails too, and its on-error policy applies.
		"""
		if workflow is None:
			return
		self._check_depth()
		self._state.begin(workflow)
		try:
			with _inside(self._run, workflow), self._state.inside():
				_run_action_list(workflow.actions, self._state, self._depth + 1)
		except WorkflowCancelled:
			raise  # stops the whole run, not only this sub-workflow
		except WorkflowFailed:
			raise _SubWorkflowFailed() from None
		except StopWorkflow:
			pass  # "Stop or go back" ends this called sub-workflow, not its caller

	def run_children(self, slot: str, meanwhile: bool = False) -> None:
		"""Run this action's inline block `slot` (its child actions) in place, sharing
		this run's variables and results. Honours the recursion guard. Used by control
		actions (If/Repeat/While) to execute their bodies. A StopWorkflow raised
		inside propagates out, ending the whole run. In a loop, this returns early if the user wants
		to go on with the next round.

		With ``meanwhile``, the ``meanwhileBlock`` of the action begins at the same time. It is stopped when the
		block ``slot`` ends, in whatever way. It sees the variables of now, and nothing of what it sets stays. An error
		in it is spoken and ends only that block. If it stops the workflow, the block ``slot`` is stopped too."""
		if not meanwhile:
			self._run_block(self._action, slot)
			return
		action_obj = _get_action(self._action.type)
		if not action_obj.meanwhileBlock or slot == action_obj.meanwhileBlock:
			raise ValueError("no meanwhileBlock beside %r" % slot)  # a mistake of a developer
		with self._running_meanwhile(action_obj.meanwhileBlock, slot):
			self._run_block(self._action, slot)

	@contextlib.contextmanager
	def _running_meanwhile(self, slot: str, main_slot: str) -> Iterator[None]:
		"""While the block ``main_slot`` runs on this thread, run the block ``slot`` on another one."""
		blocks = self._action.children or {}
		actions, main = blocks.get(slot), blocks.get(main_slot)
		if not actions or not main:
			yield
			return
		self._check_depth()
		run, level = self._run, len(self._run.steps)

		def progress() -> str:
			from ..running import doing

			# The other block may not have come to its first action yet.
			return doing(run.steps[level:] or run.latest_steps[level:] or [_Step(_name_of_type(main[0].type))])

		part, stopped = run.begin_part(), False
		thread = threading.Thread(
			target=_run_part,
			args=(actions, self._state.for_part(part, progress), self._depth + 1),
			name="Keycubes-meanwhile",
			daemon=True,
		)
		try:
			try:
				thread.start()
				yield
			finally:
				stopped = run.end_part(part)
				_cut_off_soon()
				if thread.ident is not None:  # else it could not start
					thread.join(_PART_END_S)
		except StopWorkflow:
			# In most cases a WorkflowCancelled, by which the block has ended because of the part.
			if not stopped:
				raise
		if stopped:
			self.check_cancelled()  # the user, or a part further outside, may have stopped more than this
			raise StopWorkflow()

	def run_item_block(self, slot: str, index: int, item_slot: str) -> None:
		"""Run the block ``item_slot`` of an item in the block `slot`, in the same way as
		``run_children``. For items that are data but have actions of their own, such as the choices of
		a menu. ``index`` is the position of the item in what ``block_items`` returns."""
		self._run_block(self._action.children[slot][index], item_slot)

	def _run_block(self, owner: Action, slot: str) -> None:
		children = (owner.children or {}).get(slot, [])
		if not children:
			return
		self._check_depth()
		try:
			_run_action_list(children, self._state, self._depth + 1)
		except _Jump as jump:
			if jump.target is not self or jump.to != NEXT_ROUND:
				raise

	def block_items(self, slot: str) -> list[tuple[str, dict]]:
		"""The actions in a block as ``(type id, params)`` pairs, for an action that uses
		them as data instead of running them (see KeycubesAction.blockTypes)."""
		return [
			(item.type, _effective_params(item_type, item) if (item_type := _get_action(item.type)) else item.params)
			for item in (self._action.children or {}).get(slot, [])
		]


def _finite(name: str, value: Any) -> Optional[float]:
	"""A number from another add-on as a float, or None. Raises TypeError or ValueError for anything else."""
	if value is None:
		return None
	if not isinstance(value, numbers.Real):
		raise TypeError("%s must be a number, not %r" % (name, type(value).__name__))
	try:
		number = float(value)
	except OverflowError:  # an int can be larger than any float
		number = math.inf
	if not math.isfinite(number):
		raise ValueError("%s must be a finite number" % name)
	return number


def refused_meanwhile() -> str:
	"""Why an action that takes the focus does not run meanwhile. For the engine and the editor."""
	# Translators: error for an action that opens a window, asks something or records, if it is in the block Meanwhile
	# of the action "Do something meanwhile". Meanwhile and Do are the names of its two blocks.
	return _("This action takes the focus, so it cannot run in Meanwhile. Put it in Do.")


def _name_of_type(type_id: str) -> str:
	action_obj = _get_action(type_id)
	return action_obj.displayName if action_obj else type_id


def _no_place_for(jump: str) -> str:
	"""Why the user cannot go there from where the action is."""
	if jump == PREVIOUS_MENU:
		# Translators: error when the action "Stop or go back" should go back to the previous menu.
		return _("This action is not in a menu that is inside another menu.")
	if jump == SAME_MENU:
		# Translators: error when the action "Stop or go back" should show the menu again.
		return _("This action is not in a menu.")
	if jump in (END_LOOP, NEXT_ROUND):
		# Translators: error when the action "Stop or go back" should end a repetition or go on with the next item.
		return _("This action is not inside a repetition.")
	return "unknown jump %r" % jump  # a mistake of a developer


# ---------------------------------------------------------------------------
# inputFrom / outputTo plumbing
# ---------------------------------------------------------------------------
def _resolve_input(state: _RunState, action: Action) -> str:
	src = action.inputFrom or "none"
	if src == "none":
		return _input_for_main_field(state, action)
	if src == "previous":
		return state.previous or ""
	if src == "clipboard":
		return _read_clipboard(state)
	if src.startswith("var:"):
		return str(state.variables.get(src[4:], ""))
	return ""


def _input_for_main_field(state: _RunState, action: Action) -> str:
	"""The previous result, if the user left the main field of the action blank; else "".

	Only the saved text counts. A field with a placeholder that turns out empty stays empty:
	the user has said what belongs there, and anything else instead would be a surprise.
	"""
	action_obj = _get_action(action.type)
	main = next((f for f in action_obj.fields if f.name == action_obj.mainField), None) if action_obj else None
	if main is None or action.params.get(main.name, main.default) not in ("", None):
		return ""
	if main.name in _disabled_fields(action_obj, action):
		return ""
	if state.previous is None and not main.optional:
		from ..outline import field_name

		raise ValueError(
			# Translators: error when an action has nothing to work on. {field} is the label of its main
			# field, such as Message.
			_('The field "{field}" is blank, and no earlier action has given a result.').format(field=field_name(main.label))
		)
	return state.previous or ""


def _store_output(state: _RunState, action: Action, output: Optional[str]) -> None:
	if output is None:
		return
	output = str(output)
	state.previous = output  # the immediately-previous output
	# Action output: capture this action's output under its output name so any
	# later action can reference it by name, not just via `previous`.
	outputName = getattr(action, "outputName", "") or ""
	if outputName:
		state.variables[outputName] = output
	dest = action.outputTo or "none"
	if dest == "clipboard":
		_write_clipboard(output, state.run.cancelled)
	elif dest.startswith("var:"):
		state.variables[dest[4:]] = output


# ---------------------------------------------------------------------------
# The per-action runner and the workflow driver
# ---------------------------------------------------------------------------
def _disabled_fields(action_obj, action: Action) -> set:
	"""The names of the fields and options that the editor shows as unavailable."""
	try:
		return effective_state(action_obj, form_values(action_obj, action)).disabled
	except Exception:
		log.error("Keycubes: form_state of %r failed" % action.type, exc_info=True)
		return set()


def _effective_params(action_obj, action: Action) -> dict:
	"""The action's params, with a value for every field, and with the fields its editor shows as
	unavailable blanked: text becomes empty and other kinds go back to their default.

	A disabled field keeps its old content, so without this an empty input would make
	actions fall back to text the user believes is not in use.
	"""
	disabled = _disabled_fields(action_obj, action)
	blank = {
		f.name: f.default if f.kind in ("choice", "bool", "int", "count") else ""
		for f in action_obj.fields
		if f.name in disabled
	}
	return {**all_params(action_obj, action.params), **blank}


def _perform(state: _RunState, action_obj, action: Action, depth: int) -> Optional[str]:
	"""Run an action and return its output. If it lacks something that the user can set up, the user
	is asked, and it runs again. A menu also runs again if the user goes back to it. Raises what the
	action raises."""
	if state.run.is_part and action_obj.takes_focus(_effective_params(action_obj, action)):
		raise RuntimeError(refused_meanwhile())
	input_str = None
	shown = 0
	while True:
		since = setup_needed.answers()
		if input_str is None:
			input_str = _resolve_input(state, action)
		ctx = ActionContext(state, action, input_str, depth)
		ctx._step.name = action_obj.displayName
		with state.run.carrying_out(ctx._step), state.inside((action_obj, ctx)):
			try:
				return action_obj.run(ctx, _effective_params(action_obj, action), input_str)
			except _Jump as jump:
				if jump.target is not ctx:
					raise
				if jump.to == END_LOOP:
					return None  # the last result of the block stays the previous result
				ctx.check_cancelled()
				shown += 1
				if shown >= MAX_ROUNDS:
					# Translators: error when a menu has been shown again and again. {limit} is always 10000.
					raise RuntimeError(_("The menu was shown {limit} times.").format(limit=MAX_ROUNDS)) from None
				continue  # with the same input: the menu can be made from it
			except SetupNeeded as e:
				input_str = None  # it can have changed while the user was busy with the window
				# Setting something up takes a window, so a block that runs meanwhile only says what is missing.
				if state.automatic or state.run.is_part or str(e) in state.set_up:
					raise
				needed = e
			if setup_needed.ask(ctx, needed, since):
				state.set_up.add(str(needed))


def _log_failure(state: _RunState, what: str) -> None:
	"""Log the exception that is being handled, without secrets."""
	log.error("Keycubes: %s\n%s" % (what, state.secrets.hide(traceback.format_exc())))


def _error_text(state: _RunState, error: Exception) -> str:
	"""What an error says, without secrets."""
	return state.secrets.hide(str(error)) or type(error).__name__


def _report(state: _RunState, message: str) -> None:
	"""Say that something went wrong. If that was in a block that runs meanwhile, the user hears the message to its
	end, also if the other block is done right after it."""
	if not state.run.cancelled.is_set():
		_speak(state.run.whole, message)


def _run_one_action(state: _RunState, action: Action, depth: int) -> None:
	"""Execute a single action. On failure, either continue or raise StopWorkflow
	(per the on-error policy); StopWorkflow propagates to the workflow boundary so a
	'stop' inside an inline block ends the whole workflow, not just that block."""
	if state.run.cancelled.is_set():
		raise WorkflowCancelled()
	action_obj = _get_action(action.type)
	if action_obj is None:
		# Unknown type (e.g. the providing add-on was uninstalled). Report, don't crash.
		# Translators: spoken and shown in the tree for an action whose add-on is not installed. {type} is its id.
		message = _("Unavailable action: {type}").format(type=action.type)
		_report(state, message)
		state.error = (action.type, message)
		log.warning("Keycubes: no registered action for type %r" % action.type)
		if action.onError == ON_ERROR_STOP:
			raise WorkflowFailed()
		return
	try:
		_store_output(state, action, _perform(state, action_obj, action, depth))
	except StopWorkflow:
		raise  # propagate up through any inline blocks to the workflow boundary
	except _SubWorkflowFailed:
		if action.onError == ON_ERROR_STOP:
			raise WorkflowFailed() from None
	except Exception as e:
		_log_failure(state, "action %r failed" % action.type)
		state.error = (action_obj.displayName, _error_text(state, e))
		# Translators: spoken when an action fails. {action} is the action's name and
		# {error} describes the problem.
		_report(state, _("Error in {action}: {error}").format(action=state.error[0], error=state.error[1]))
		if action.onError == ON_ERROR_STOP:
			raise WorkflowFailed() from None


def _run_action_list(actions: list, state: _RunState, depth: int) -> None:
	"""Run a sequence of actions in order. A StopWorkflow (from the Stop action or an
	on-error=stop failure) propagates out to the nearest workflow boundary."""
	for action in actions:
		_run_one_action(state, action, depth)


def _crashed(error: str) -> str:
	# Translators: spoken when a workflow ends because of an unexpected error. {error} describes it.
	return _("Workflow error: {error}").format(error=error)


def _run_part(actions: list, state: _RunState, depth: int) -> None:
	"""The thread of a block that runs meanwhile. The workflow goes on without it, unless the block stops it."""
	try:
		_run_action_list(actions, state, depth)
	except (WorkflowCancelled, WorkflowFailed):
		pass  # it was stopped, has ended itself, or an action has failed, which the user has heard
	except StopWorkflow:
		state.run.stop_workflow()  # "Stop or go back" ends the workflow from here too
	except Exception as e:
		_log_failure(state, "a block that ran meanwhile crashed")
		_report(state, _crashed(_error_text(state, e)))


def _run_recorded(
	workflow: Workflow, state: _RunState, depth: int, get_input: Optional[Callable[[], str]] = None
) -> bool:
	"""Run a workflow with its start and finish feedback, and record it in the history.
	Returns False if it failed. A cancelled run returns True: it did not go wrong. Neither did
	one that does not start because ``get_input`` finds nothing; that is not recorded."""
	state.workflow_name = workflow.name
	entry = history.begin(workflow.name)
	result, error = history.FAILED, ""
	# Until the first action runs, this stands for the name of the action that failed, in the failure workflow.
	# Translators: what the workflow starts with. Also said instead of the name of an action if it could not be read.
	preparing = _("Workflow input")
	try:
		try:
			if get_input is not None:
				state.snapshot["shortcutInput"] = get_input()
			_start_feedback(workflow, state.run)
			# The workflow input counts as a result, so the first action works on it.
			state.previous = state.snapshot.get("shortcutInput") or None
			# Translators: variables that workflows have remembered from an earlier run. Also said instead of the name
			# of an action if they could not be read.
			preparing = _("Remembered variables")
			state.begin(workflow)
			try:
				_run_action_list(workflow.actions, state, depth)
			finally:
				# Not waiting for it: that could time out. The main thread gets to it after
				# everything the actions have queued.
				_run_on_main(_clean_up, state.run)
		except WorkflowCancelled:
			result = history.STOPPED
			return True
		except WorkflowFailed:
			error = state.error[1]
			return False  # already reported; "done" would be a lie
		except StopWorkflow:
			pass  # the action "Stop or go back" (possibly deep in a block) ended the run
		result = history.DONE
		_finish_feedback(workflow, state.run)
		return True
	except NoInput as e:
		history.discard(entry)
		# Translators: spoken when a workflow does not run because it has nothing to work on. {name} is the name of
		# the workflow, and {problem} a sentence such as "No text is selected or copied."
		_speak(state.run, _("{name}: {problem}").format(name=workflow.name, problem=e))
		return True
	except Exception as e:
		_log_failure(state, "workflow %r crashed" % workflow.name)
		error = _error_text(state, e)
		state.error = (preparing, error)
		_speak(state.run, _crashed(error))
		return False
	finally:
		history.finish(entry, result, error)


def _run_failure_workflow(failed: Workflow, state: _RunState) -> None:
	"""Run the workflow chosen for when ``failed`` fails. It starts with fresh variables
	that describe the failure. If it fails too, that is the end of it: its own failure
	workflow is not run, so two workflows can never keep each other going."""
	handler = ActionContext(state, Action(type=""), "", 0).find_workflow(failed.onFailure)
	if handler is None:
		log.warning("Keycubes: the failure workflow of %r no longer exists" % failed.name)
		return
	fresh = _RunState({**state.snapshot, "shortcutInput": state.error[1]}, state.run, state.store, state.automatic)
	fresh.secrets = state.secrets
	fresh.variables = dict(zip(FAILURE_VARIABLES, (failed.name, *state.error), strict=True))
	with _inside(state.run, handler):
		_run_recorded(handler, fresh, 0)


def _worker(workflow: Workflow, depth: int, state: _RunState, place) -> None:
	def get_input() -> str:
		ctx = ActionContext(state, Action(type=""), "", depth)
		return read_input(ctx, workflow, state.snapshot["selectedText"], place, state.snapshot["copiedText"])

	try:
		if not _run_recorded(workflow, state, depth, get_input) and workflow.onFailure:
			_run_failure_workflow(workflow, state)
	finally:
		if state.store is not None:
			config.unfollow(state.store)
		with _runs_lock:
			_runs.discard(state.run)
			_finished[state.run.workflow_id] = time.monotonic()


def _mentions_selection(workflow: Workflow, store, seen: set) -> bool:
	"""Whether a workflow, or one it can run, refers to the selected text."""
	if workflow.id in seen:
		return False
	seen.add(workflow.id)
	text = json.dumps(asdict(workflow), default=str)
	# Workflow and category ids are long random strings, so finding one in the text means
	# the workflow can run it.
	return "selectedText" in text or any(
		_mentions_selection(other, store, seen)
		for category, other in store.iter_workflows()
		if other.id in text or category.id in text
	)


def run_workflow(
	workflow: Workflow, _depth: int = 0, store=None, automatic: bool = False, copied_text: Optional[str] = None
) -> None:
	"""Run a workflow asynchronously on a single background daemon thread.

	Public entry point used by the layer/menu and the direct-shortcut path. Call it on
	the main thread. Returns immediately; progress and completion are spoken.

	``store`` is where the run looks up other workflows; it defaults to the saved store.
	The manager passes its unsaved working copy, so "Run now" tests what is on screen.
	``automatic`` marks a run started by a trigger rather than by the user. It never asks the
	user to set up what an action lacks, and gets nothing from the clipboard that is marked as private.
	``copied_text`` is the text that has started it, if that was the trigger. A workflow that starts with the
	clipboard gets exactly this, because something else can be there by the time it runs.

	If a run of this workflow has an action that ends when the user starts the workflow again, such as a
	recording, that action ends, and no other run begins.
	"""
	if workflow is None or _shut_down:
		return
	if not automatic and _finish_instead(workflow.id):
		return
	if _depth > _MAX_DEPTH:
		# Translators: error when workflows or blocks are nested too many levels deep.
		_speak(_Run(""), _("Workflows and blocks are nested too deeply."))
		return
	# Capture selection/focus NOW, on the caller's (main) thread, before the work
	# moves to a background thread where TextInfos can't be read reliably.
	snapshot = {**read_focus(), "window": _foreground_window()}
	if automatic:
		# Reading a large selection holds up speech. That must not happen every few
		# minutes for a workflow that has no use for it.
		from ..config import get_store

		wantsSelection = reads_selected_text(workflow) or _mentions_selection(
			workflow, store or get_store(), set()
		)
	else:
		wantsSelection = True
	snapshot["selectedText"] = _read_selection() if wantsSelection else ""
	snapshot["copiedText"] = copied_text
	# The rest of the workflow input is read on the other thread, because it can take a while.
	place = place_of_selection(workflow)
	run = _Run(workflow.id, workflow.name)
	if store is not None:
		config.follow(store)  # what the user sets up while a workflow waits gets into it too
	with _runs_lock:
		_runs.add(run)
	thread = threading.Thread(
		target=_worker,
		args=(workflow, _depth, _RunState(snapshot, run, store, automatic), place),
		name="Keycubes-%s" % (workflow.name or "workflow"),
		daemon=True,
	)
	try:
		thread.start()
	except RuntimeError:
		with _runs_lock:
			_runs.discard(run)
		raise
