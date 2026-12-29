# -*- coding: UTF-8 -*-
# Keycubes - runs a program for an action and collects its output. Not itself an
# action. Every action that starts a program and waits for it uses run_process().
#
# The program runs in a Windows job object, which also contains everything it starts.
# Ending only the program itself would leave its children running: "cmd /c ping ..." is
# two processes, and the second one keeps the output pipes open.
#
# A program the user works in may hold unsaved work: "notepad x.txt" only ends when the user
# closes it. Such a program is recognized by its window, and is left running unless the user
# set the timeout. For the same reason the job does not end its programs when NVDA exits.

from __future__ import annotations

import ctypes
import math
import re
import subprocess
import threading
import time
from ctypes import wintypes
from typing import Callable, NamedTuple, Optional, Union

from logHandler import log

from ...translation import _, ngettext
from ._util import decode_text, os_error_text

#: How long an action waits for a program when the user set no timeout.
DEFAULT_TIMEOUT_S = 60.0
#: After the program itself has ended, how long to wait for the last of its output. A
#: program it started may hold the pipes open for as long as it runs.
_DRAIN_S = 1.0
#: How often the wait looks for a stop request.
_POLL_S = 0.1
_MAX_OUTPUT_BYTES = 50 * 1024 * 1024

_CREATE_SUSPENDED = 0x00000004
_JOB_PROCESS_LIST_CLASS = 3  # JobObjectBasicProcessIdList
_MAX_LISTED_PROCESSES = 1024
#: How long to wait for programs to be gone after they were ended.
_TERMINATION_S = 2.0


class _ProcessIdList(ctypes.Structure):
	_fields_ = [
		("NumberOfAssignedProcesses", wintypes.DWORD),
		("NumberOfProcessIdsInList", wintypes.DWORD),
		("ProcessIdList", ctypes.c_size_t * _MAX_LISTED_PROCESSES),
	]


# Private library objects: ctypes.windll is shared with NVDA and every other add-on, and
# so would be the signatures set here. Without them, 64-bit handles are cut to 32 bits.
_kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
_kernel32.CreateJobObjectW.argtypes = (ctypes.c_void_p, wintypes.LPCWSTR)
_kernel32.CreateJobObjectW.restype = wintypes.HANDLE
_kernel32.QueryInformationJobObject.argtypes = (
	wintypes.HANDLE,
	ctypes.c_int,
	ctypes.c_void_p,
	wintypes.DWORD,
	ctypes.c_void_p,
)
_kernel32.QueryInformationJobObject.restype = wintypes.BOOL
_kernel32.AssignProcessToJobObject.argtypes = (wintypes.HANDLE, wintypes.HANDLE)
_kernel32.AssignProcessToJobObject.restype = wintypes.BOOL
_kernel32.TerminateJobObject.argtypes = (wintypes.HANDLE, wintypes.UINT)
_kernel32.TerminateJobObject.restype = wintypes.BOOL
_kernel32.CloseHandle.argtypes = (wintypes.HANDLE,)
_kernel32.CloseHandle.restype = wintypes.BOOL
_ntdll = ctypes.WinDLL("ntdll")
_ntdll.NtResumeProcess.argtypes = (wintypes.HANDLE,)
_ntdll.NtResumeProcess.restype = ctypes.c_long
_user32 = ctypes.WinDLL("user32")
_WindowCallback = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
_user32.EnumWindows.argtypes = (_WindowCallback, wintypes.LPARAM)
_user32.EnumWindows.restype = wintypes.BOOL
_user32.IsWindowVisible.argtypes = (wintypes.HWND,)
_user32.IsWindowVisible.restype = wintypes.BOOL
_user32.GetWindowThreadProcessId.argtypes = (wintypes.HWND, ctypes.POINTER(wintypes.DWORD))
_user32.GetWindowThreadProcessId.restype = wintypes.DWORD


class _Job:
	"""A program and everything it starts. Closing it leaves them running."""

	def __init__(self) -> None:
		self._handle = _kernel32.CreateJobObjectW(None, None)
		if not self._handle:
			raise ctypes.WinError(ctypes.get_last_error())

	def add(self, process_handle: int) -> None:
		if not _kernel32.AssignProcessToJobObject(self._handle, process_handle):
			raise ctypes.WinError(ctypes.get_last_error())

	def process_ids(self) -> set[int]:
		"""The programs in the job that are running."""
		found = _ProcessIdList()
		# With more programs than fit, the call reports failure but still fills the list.
		_kernel32.QueryInformationJobObject(
			self._handle, _JOB_PROCESS_LIST_CLASS, ctypes.byref(found), ctypes.sizeof(found), None
		)
		return set(found.ProcessIdList[: found.NumberOfProcessIdsInList])

	def terminate(self) -> None:
		_kernel32.TerminateJobObject(self._handle, 1)

	def close(self) -> None:
		if self._handle:
			_kernel32.CloseHandle(self._handle)
			self._handle = None


def _has_visible_window(process_ids: set[int]) -> bool:
	"""Whether any of these programs shows a window."""
	found = False

	@_WindowCallback
	def _check(hwnd, _param):
		nonlocal found
		owner = wintypes.DWORD()
		_user32.GetWindowThreadProcessId(hwnd, ctypes.byref(owner))
		found = owner.value in process_ids and bool(_user32.IsWindowVisible(hwnd))
		return not found  # False ends the enumeration

	_user32.EnumWindows(_check, 0)
	return found


class _Reader(threading.Thread):
	"""Drains one output pipe, so the program never blocks on a full pipe.

	If a program outlives the wait, its reader stays blocked until that program ends.
	Closing the pipe from another thread would block that thread instead.
	"""

	def __init__(self, pipe) -> None:
		super().__init__(name="Keycubes-output", daemon=True)
		self._pipe = pipe
		self._chunks: list[bytes] = []
		self.size = 0
		self._keep = True
		self.start()

	def run(self) -> None:
		try:
			while chunk := self._pipe.read(65536):
				if self._keep and self.size <= _MAX_OUTPUT_BYTES:
					self._chunks.append(chunk)
					self.size += len(chunk)
		except OSError:
			pass
		finally:
			self._pipe.close()

	def take(self) -> bytes:
		"""Return the output so far, and ignore any that follows."""
		self._keep = False
		chunks, self._chunks = self._chunks, []
		return b"".join(chunks)


def _write_input(pipe, data: bytes) -> None:
	view = memoryview(data)
	try:
		while view:
			view = view[pipe.write(view) :]
	except OSError:
		pass  # the program ended or closed its input without reading all of it
	finally:
		try:
			pipe.close()
		except OSError:
			pass


class ProcessResult(NamedTuple):
	#: None if a program with a window was left running, so there is no exit code.
	returncode: Optional[int]
	stdout: str
	stderr: str


def _popen(args, **options) -> subprocess.Popen:
	try:
		return subprocess.Popen(args, **options)
	except (OSError, ValueError) as e:
		reason = os_error_text(e) if isinstance(e, OSError) else type(e).__name__
		raise RuntimeError(
			# Translators: error when a program could not be started. {reason} comes from Windows.
			_("The program could not be started: {reason}.").format(reason=reason)
		) from None


def _when_ended(proc: Optional[subprocess.Popen], callback: Callable[[], None]) -> None:
	"""Call ``callback`` once the program has ended, without waiting for that here."""
	if proc is None or proc.poll() is not None:
		callback()
		return

	def _wait() -> None:
		proc.wait()
		callback()

	threading.Thread(target=_wait, name="Keycubes-cleanup", daemon=True).start()


def start_process(
	args: Union[str, list],
	*,
	shell: bool = False,
	env: Optional[dict] = None,
	on_ended: Optional[Callable[[], None]] = None,
) -> None:
	"""Start a program with no console window, and do not wait for it. ``on_ended`` is as for
	run_process()."""
	proc = None
	try:
		proc = _popen(
			args,
			shell=shell,
			env=env,
			stdin=subprocess.DEVNULL,
			stdout=subprocess.DEVNULL,
			stderr=subprocess.DEVNULL,
			creationflags=subprocess.CREATE_NO_WINDOW,
		)
	finally:
		if on_ended:
			_when_ended(proc, on_ended)


def _start_in_job(job: _Job, args, shell: bool, env, with_input: bool) -> subprocess.Popen:
	# Started suspended, so it cannot start a child before it is in the job.
	proc = _popen(
		args,
		shell=shell,
		env=env,
		bufsize=0,
		stdin=subprocess.PIPE if with_input else subprocess.DEVNULL,
		stdout=subprocess.PIPE,
		stderr=subprocess.PIPE,
		creationflags=subprocess.CREATE_NO_WINDOW | _CREATE_SUSPENDED,
	)
	handle = int(proc._handle)
	try:
		job.add(handle)
	except OSError:
		# It still runs and can still be ended, but its children cannot.
		log.warning("Keycubes: could not add a program to a job object", exc_info=True)
	if _ntdll.NtResumeProcess(handle) < 0:
		proc.kill()
		# Translators: error when Windows created a program but did not let it run.
		raise RuntimeError(_("The program could not be started."))
	return proc


def _end(job: _Job, proc: subprocess.Popen) -> None:
	"""End a program and everything it started."""
	job.terminate()
	proc.kill()  # in case it could not be added to the job
	try:
		proc.wait(_TERMINATION_S)  # until then it may keep files open
	except subprocess.TimeoutExpired:
		pass


def run_process(
	ctx,
	args: Union[str, list],
	*,
	shell: bool = False,
	input: str = "",
	env: Optional[dict] = None,
	timeout: Optional[float] = None,
	on_ended: Optional[Callable[[], None]] = None,
) -> ProcessResult:
	"""Run a program to its end and return its exit code and output.

	``input`` is sent to its standard input as UTF-8. The program and everything it
	started are ended if it exceeds ``timeout`` (default: the action's timeout, else
	DEFAULT_TIMEOUT_S) or if the user stops the workflow. There are two exceptions:

	- Programs that it started and left running when it ended normally, such as "start
	  notepad", keep running.
	- If one of the programs shows a window, stopping the workflow ends only the wait. So
	  does DEFAULT_TIMEOUT_S; the result is then the output so far.

	``on_ended`` is called once the program itself no longer runs, or could not be started.
	That may be after this function has returned, and in another thread.
	"""
	set_timeout = timeout or ctx.timeout_seconds()
	timeout = set_timeout or DEFAULT_TIMEOUT_S
	deadline = time.monotonic() + timeout
	job = proc = None
	readers: list[_Reader] = []

	def _in_use() -> bool:
		running = job.process_ids()
		if proc.poll() is None:
			running.add(proc.pid)  # in case it could not be added to the job
		return _has_visible_window(running)

	try:
		job = _Job()
		proc = _start_in_job(job, args, shell, env, bool(input))
		try:
			readers += [_Reader(proc.stdout), _Reader(proc.stderr)]
			if input:
				data = re.sub(r"\r?\n", "\r\n", input).encode("utf-8", "replace")
				threading.Thread(
					target=_write_input, args=(proc.stdin, data), name="Keycubes-input", daemon=True
				).start()
			while True:
				ctx.check_cancelled()
				if any(reader.size > _MAX_OUTPUT_BYTES for reader in readers):
					# Translators: error when a program was ended because it wrote too much text.
					raise RuntimeError(_("The program produced too much output and was stopped."))
				remaining = deadline - time.monotonic()
				if remaining <= 0:
					if not set_timeout and _in_use():
						break
					raise TimeoutError(
						ngettext(
							# Translators: error when a program was ended because it took too long.
							"The program did not finish within {seconds} second and was stopped. "
							"You can set a longer timeout in the action.",
							"The program did not finish within {seconds} seconds and was stopped. "
							"You can set a longer timeout in the action.",
							math.ceil(timeout),
						).format(seconds="%g" % timeout)
					)
				try:
					proc.wait(min(_POLL_S, remaining))
					break
				except subprocess.TimeoutExpired:
					pass
			drain_until = min(deadline, time.monotonic() + _DRAIN_S)
			for reader in readers:
				while reader.is_alive() and time.monotonic() < drain_until:
					ctx.check_cancelled()
					reader.join(_POLL_S)
		except BaseException:
			if not (ctx.cancelled and _in_use()):
				_end(job, proc)
			raise
		stdout, stderr = (_to_text(reader.take()) for reader in readers)
		return ProcessResult(proc.returncode, stdout, stderr)
	finally:
		for reader in readers:
			reader.take()  # so that a program left running does not fill the memory
		if job is not None:
			job.close()
		if on_ended:
			_when_ended(proc, on_ended)


def _to_text(data: bytes) -> str:
	"""Decode console output, with line endings as Python programs expect them."""
	return decode_text(data, "oem").replace("\r\n", "\n").replace("\r", "\n")
