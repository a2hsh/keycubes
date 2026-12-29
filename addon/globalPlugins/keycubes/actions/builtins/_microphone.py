# -*- coding: UTF-8 -*-
# Keycubes - records from a microphone, and lists the microphones (not an action).
#
# NVDA can only play sounds. This uses the waveIn functions of Windows, which convert what the
# microphone gives to the format asked for. Windows fills a few buffers in turn, and the thread of the
# workflow looks at them often enough. There is no callback: Windows would call it on a thread of its
# own, where Python code can block the whole audio system.
#
# waveIn numbers the devices, and the numbers change when one is connected. So a microphone is known by the
# name that the sound settings of Windows show. waveIn cuts that name off after 31 characters, but it
# says the id by which the newer audio functions of Windows know the same device, and they have all of it.

from __future__ import annotations

import ctypes
import re
import wave
from ctypes import wintypes
from typing import NamedTuple

from logHandler import log

from ...translation import _

#: One channel with 16 bits is what speech recognition works with, and small: 32,000 bytes per second.
RATE, SAMPLE_BYTES = 16000, 2
BYTES_PER_SECOND = RATE * SAMPLE_BYTES

# Together they hold two seconds. So nothing is lost if the thread is held up for a while.
_BUFFERS, _BUFFER_BYTES = 10, BYTES_PER_SECOND // 5

_FORMAT_PCM = 1
_DEFAULT_DEVICE = 0xFFFFFFFF
_NO_CALLBACK = 0
_BUFFER_IS_DONE = 1
# Error codes of Windows.
_NO_SUCH_DEVICE, _IN_USE, _NO_DRIVER = 2, 4, 6
# Questions to a device, from mmddk.h: its id in the newer audio functions, and how many bytes that has.
_GET_ID, _GET_ID_SIZE = 0x0811, 0x0812
# Asks which number the default device has.
_GET_DEFAULT = 0x2015
# What Windows puts in front of the name of a device that it has seen at another USB port, as in "Microphone (2- Yeti)".
_PORT_RE = re.compile(r"(?<=\()\d+- ?")


class _Format(ctypes.Structure):
	# Windows WAVEFORMATEX.
	_pack_ = 1
	_fields_ = [
		("wFormatTag", wintypes.WORD),
		("nChannels", wintypes.WORD),
		("nSamplesPerSec", wintypes.DWORD),
		("nAvgBytesPerSec", wintypes.DWORD),
		("nBlockAlign", wintypes.WORD),
		("wBitsPerSample", wintypes.WORD),
		("cbSize", wintypes.WORD),
	]


class _Header(ctypes.Structure):
	# Windows WAVEHDR.
	_fields_ = [
		("lpData", ctypes.c_void_p),
		("dwBufferLength", wintypes.DWORD),
		("dwBytesRecorded", wintypes.DWORD),
		("dwUser", ctypes.c_size_t),
		("dwFlags", wintypes.DWORD),
		("dwLoops", wintypes.DWORD),
		("lpNext", ctypes.c_void_p),
		("reserved", ctypes.c_size_t),
	]


class _Capabilities(ctypes.Structure):
	# Windows WAVEINCAPSW.
	_pack_ = 1
	_fields_ = [
		("wMid", wintypes.WORD),
		("wPid", wintypes.WORD),
		("vDriverVersion", wintypes.UINT),
		("szPname", wintypes.WCHAR * 32),
		("dwFormats", wintypes.DWORD),
		("wChannels", wintypes.WORD),
		("wReserved1", wintypes.WORD),
	]


def _functions():
	# A private instance, so these signatures affect nobody else.
	winmm = ctypes.WinDLL("winmm")
	winmm.waveInOpen.argtypes = [
		ctypes.POINTER(wintypes.HANDLE),
		wintypes.UINT,
		ctypes.POINTER(_Format),
		ctypes.c_size_t,
		ctypes.c_size_t,
		wintypes.DWORD,
	]
	for name in ("waveInPrepareHeader", "waveInUnprepareHeader", "waveInAddBuffer"):
		getattr(winmm, name).argtypes = [wintypes.HANDLE, ctypes.POINTER(_Header), wintypes.UINT]
	for name in ("waveInStart", "waveInReset", "waveInClose"):
		getattr(winmm, name).argtypes = [wintypes.HANDLE]
	winmm.waveInGetNumDevs.argtypes = []
	winmm.waveInGetDevCapsW.argtypes = [ctypes.c_size_t, ctypes.POINTER(_Capabilities), wintypes.UINT]
	winmm.waveInMessage.argtypes = [ctypes.c_size_t, wintypes.UINT, ctypes.c_void_p, ctypes.c_size_t]
	return winmm


_winmm = _functions()
# Buffers that Windows did not give back. It could still write to them, so they must stay in memory.
_not_returned: list = []


def where_to_allow() -> str:
	"""Where the user finds out why there is no sound."""
	return _(
		# Translators: added to an error message about the microphone. Use the names of Windows in your language.
		"Look in the Settings of Windows, under Privacy and then Microphone, whether desktop apps can use the "
		"microphone."
	)


def _open_error(code: int) -> RuntimeError:
	if code in (_NO_SUCH_DEVICE, _NO_DRIVER):
		# Translators: error when the computer has no microphone that could be used.
		return RuntimeError(_("There is no microphone. Connect one, and choose it in the sound settings of Windows."))
	if code == _IN_USE:
		# Translators: error when a recording is not possible at the moment.
		return RuntimeError(_("Another program is using the microphone."))
	# Translators: error when Windows refuses to record.
	return RuntimeError(_("The microphone could not be used.") + " " + where_to_allow())


# ---------------------------------------------------------------------------
# Which microphone
# ---------------------------------------------------------------------------
class Device(NamedTuple):
	number: int
	name: str
	is_default: bool


def devices() -> list[Device]:
	"""The microphones that are there. Opens none of them. Not for the main thread, because the audio service of
	Windows answers when it can."""
	default, flags = wintypes.DWORD(_DEFAULT_DEVICE), wintypes.DWORD()
	_winmm.waveInMessage(_DEFAULT_DEVICE, _GET_DEFAULT, ctypes.addressof(default), ctypes.addressof(flags))
	found = []
	for number in range(_winmm.waveInGetNumDevs()):
		about = _Capabilities()
		if not _winmm.waveInGetDevCapsW(number, ctypes.byref(about), ctypes.sizeof(about)):
			found.append((number, about.szPname, _id_of(number)))
	names = _full_names([id_ for _number, _name, id_ in found if id_])
	return [Device(number, names.get(id_) or name, number == default.value) for number, name, id_ in found]


def _id_of(number: int) -> str:
	size = wintypes.DWORD()
	if _winmm.waveInMessage(number, _GET_ID_SIZE, ctypes.addressof(size), 0) or not size.value:
		return ""
	text = ctypes.create_unicode_buffer(size.value // ctypes.sizeof(wintypes.WCHAR) + 1)
	return "" if _winmm.waveInMessage(number, _GET_ID, ctypes.addressof(text), size.value) else text.value


def _full_names(ids: list[str]) -> dict[str, str]:
	"""``{id: name}``, without those that Windows does not say."""
	import comtypes

	comtypes.CoInitialize()
	try:
		return _ask_for_names(ids)
	except Exception:
		log.debugWarning("Keycubes: could not get the full names of the microphones", exc_info=True)
		return {}
	finally:
		comtypes.CoUninitialize()


def _ask_for_names(ids: list[str]) -> dict[str, str]:
	# A function of its own, so that its objects are gone before CoUninitialize.
	from pycaw.utils import AudioUtilities

	enumerator = AudioUtilities.GetDeviceEnumerator()
	return {id_: AudioUtilities.CreateDevice(enumerator.GetDevice(id_)).FriendlyName or "" for id_ in ids}


def names() -> list[str]:
	"""The names of the microphones that are there, each only once. Not for the main thread."""
	return list(dict.fromkeys(device.name for device in devices()))


def find(name: str) -> int:
	"""The number of the microphone that has ``name``, or a part of it, in its name. Without a name, the default one of
	Windows. If several have it, the default one comes first. Raises RuntimeError with a message for the user if
	there is none. Not for the main thread."""
	name = " ".join(name.split())
	if not name:
		return _DEFAULT_DEVICE
	there = sorted(devices(), key=lambda device: not device.is_default)
	part = _without_port(name)
	for fits in (lambda other: other.casefold() == name.casefold(), lambda other: part in _without_port(other)):
		for device in there:
			if fits(" ".join(device.name.split())):
				return device.number
	raise RuntimeError(
		# Translators: error when the microphone that was chosen for a recording is not there. {name} is its name.
		_("There is no microphone with the name {name}. Connect it, or choose another one in the action.").format(name=name)
	)


def _without_port(name: str) -> str:
	return _PORT_RE.sub("", name).casefold()


class Microphone:
	"""The microphone that ``find`` gave the ``number`` of. It records from the start until ``close``. Use it on one
	thread, which can wait: some devices take a second to start. Raises RuntimeError with a message for the user."""

	def __init__(self, number: int = _DEFAULT_DEVICE) -> None:
		#: Whether the device has stopped working, for example because it was unplugged.
		self.lost = False
		self._handle = wintypes.HANDLE()
		self._buffers: list[tuple[_Header, ctypes.Array]] = []
		self._next = 0
		format_ = _Format(_FORMAT_PCM, 1, RATE, BYTES_PER_SECOND, SAMPLE_BYTES, 8 * SAMPLE_BYTES, 0)
		error = _winmm.waveInOpen(
			ctypes.byref(self._handle), number, ctypes.byref(format_), 0, 0, _NO_CALLBACK
		)
		if error:
			raise _open_error(error)
		try:
			for _number in range(_BUFFERS):
				memory = ctypes.create_string_buffer(_BUFFER_BYTES)
				header = _Header(lpData=ctypes.addressof(memory), dwBufferLength=_BUFFER_BYTES)
				self._call(_winmm.waveInPrepareHeader, header)
				self._buffers.append((header, memory))
				self._call(_winmm.waveInAddBuffer, header)
			error = _winmm.waveInStart(self._handle)
			if error:
				raise _open_error(error)
		except BaseException:
			self.close()
			raise

	def _call(self, function, header: _Header) -> None:
		error = function(self._handle, ctypes.byref(header), ctypes.sizeof(header))
		if error:
			raise _open_error(error)

	def _take(self) -> bytes:
		"""What the next buffer in turn has. Empties the buffer."""
		header, memory = self._buffers[self._next]
		self._next = (self._next + 1) % len(self._buffers)
		data = memory.raw[: header.dwBytesRecorded] if header.dwFlags & _BUFFER_IS_DONE else b""
		header.dwFlags &= ~_BUFFER_IS_DONE
		header.dwBytesRecorded = 0
		return data

	def read(self) -> bytes:
		"""What was recorded since the last call. Does not wait."""
		found = []
		while not self.lost:
			header = self._buffers[self._next][0]
			if not header.dwFlags & _BUFFER_IS_DONE:
				break
			found.append(self._take())
			self.lost = bool(_winmm.waveInAddBuffer(self._handle, ctypes.byref(header), ctypes.sizeof(header)))
		return b"".join(found)

	def close(self) -> bytes:
		"""Stop, release the microphone, and return the rest of what was recorded."""
		_winmm.waveInReset(self._handle)  # gives back all buffers, also those that are not full
		rest = b"".join(self._take() for _buffer in self._buffers)
		for header, _memory in self._buffers:
			_winmm.waveInUnprepareHeader(self._handle, ctypes.byref(header), ctypes.sizeof(header))
		if _winmm.waveInClose(self._handle):
			_not_returned.append(self._buffers)
		self._buffers = []
		return rest


def save(sound: bytes, path: str) -> None:
	"""Write what was recorded to a WAV file. Raises OSError."""
	with wave.open(path, "wb") as f:
		f.setnchannels(1)
		f.setsampwidth(SAMPLE_BYTES)
		f.setframerate(RATE)
		f.writeframes(sound)
