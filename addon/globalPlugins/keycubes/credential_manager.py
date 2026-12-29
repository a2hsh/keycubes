# -*- coding: UTF-8 -*-
# Keycubes - a thin wrapper around Windows Credential Manager (generic credentials).
#
# This module can reach every generic credential of the current user, including those of
# other applications. Only secret_store.py may use it: that module decides which ones a
# workflow is allowed to see.

from __future__ import annotations

import ctypes
import re
import unicodedata
from ctypes import wintypes
from dataclasses import dataclass
from typing import Optional

_CRED_TYPE_GENERIC = 1
# Kept on this computer; the alternative roams with the account in some companies.
_CRED_PERSIST_LOCAL_MACHINE = 2
_ERROR_NOT_FOUND = 1168
#: The most a credential can hold (CRED_MAX_CREDENTIAL_BLOB_SIZE), in bytes.
MAX_BYTES = 2560


class _Credential(ctypes.Structure):
	_fields_ = [
		("Flags", wintypes.DWORD),
		("Type", wintypes.DWORD),
		("TargetName", wintypes.LPWSTR),
		("Comment", wintypes.LPWSTR),
		("LastWritten", wintypes.FILETIME),
		("CredentialBlobSize", wintypes.DWORD),
		("CredentialBlob", ctypes.POINTER(ctypes.c_ubyte)),
		("Persist", wintypes.DWORD),
		("AttributeCount", wintypes.DWORD),
		("Attributes", ctypes.c_void_p),
		("TargetAlias", wintypes.LPWSTR),
		("UserName", wintypes.LPWSTR),
	]


_CredentialPtr = ctypes.POINTER(_Credential)

_advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)
_advapi32.CredReadW.argtypes = [
	wintypes.LPCWSTR,
	wintypes.DWORD,
	wintypes.DWORD,
	ctypes.POINTER(_CredentialPtr),
]
_advapi32.CredReadW.restype = wintypes.BOOL
_advapi32.CredWriteW.argtypes = [_CredentialPtr, wintypes.DWORD]
_advapi32.CredWriteW.restype = wintypes.BOOL
_advapi32.CredDeleteW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD]
_advapi32.CredDeleteW.restype = wintypes.BOOL
_advapi32.CredEnumerateW.argtypes = [
	wintypes.LPCWSTR,
	wintypes.DWORD,
	ctypes.POINTER(wintypes.DWORD),
	ctypes.POINTER(ctypes.POINTER(_CredentialPtr)),
]
_advapi32.CredEnumerateW.restype = wintypes.BOOL
_advapi32.CredFree.argtypes = [ctypes.c_void_p]
_advapi32.CredFree.restype = None


@dataclass(frozen=True)
class CredentialInfo:
	"""A stored credential without its value."""

	target: str
	user: str


def _error() -> OSError:
	return ctypes.WinError(ctypes.get_last_error())


# What UTF-16 text without a byte order mark may consist of: characters found in every
# language, and those of one script. Two random bytes are a valid UTF-16 character more
# often than not, usually a Chinese or Korean one, but they rarely stay within a script.
_COMMON = "\t\r\n -~\xa0-\xff\u2000-\u206f\u20a0-\u20cf\U0001f000-\U0001faff"
_SCRIPTS = (
	"\u0100-\u024f\u0300-\u036f\u1e00-\u1eff",  # Latin
	"\u0370-\u03ff\u1f00-\u1fff",  # Greek
	"\u0400-\u052f",  # Cyrillic
	"\u0530-\u058f",  # Armenian
	"\u0590-\u05ff",  # Hebrew
	"\u0600-\u06ff\u0750-\u077f\u08a0-\u08ff\ufb50-\ufdff\ufe70-\ufefc",  # Arabic
	"\u0900-\u0dff",  # the scripts of India and Sri Lanka
	"\u0e00-\u0eff",  # Thai, Lao
	"\u10a0-\u10ff",  # Georgian
)
# These scripts are so large that short random data often falls into them.
_LARGE_SCRIPTS = (
	"\u3000-\u30ff\u4e00-\u9fff\uff00-\uffef",  # Chinese, Japanese
	"\u1100-\u11ff\u3130-\u318f\uac00-\ud7a3",  # Korean
)
_LARGE_SCRIPT_MIN = 8
_PLAUSIBLE_RE = re.compile(
	"|".join(
		["[%s%s]*" % (_COMMON, script) for script in _SCRIPTS]
		+ ["[%s%s]{%d,}" % (_COMMON, script, _LARGE_SCRIPT_MIN) for script in _LARGE_SCRIPTS]
	)
)


def _decode(data: bytes) -> str:
	"""The text of a credential. Windows does not record an encoding: this add-on and many
	command-line tools write UTF-8, while Windows' own dialog writes UTF-16 without a byte
	order mark. Some programs add one or more NUL characters at the end.

	Raises ValueError if it is not text, as with applications that store binary data.
	"""
	for mark, encoding in ((b"\xff\xfe", "utf-16-le"), (b"\xfe\xff", "utf-16-be")):
		if data.startswith(mark):
			return _text(_without_end_nuls(data[2:]).decode(encoding))
	try:
		# First, because text in UTF-16 is hardly ever valid here: its high bytes are control
		# characters in UTF-8, or no UTF-8 at all.
		return _text(data.rstrip(b"\0").decode("utf-8"))
	except ValueError:
		pass
	text = _text(_without_end_nuls(data).decode("utf-16-le"))
	if not _PLAUSIBLE_RE.fullmatch(text):
		raise ValueError("the credential does not contain text")
	return text


def _without_end_nuls(data: bytes) -> bytes:
	"""UTF-16 ``data`` without NUL characters at its end. The single zero byte at the end of
	a letter such as "a" belongs to the letter, and stays."""
	if len(data) % 2 and data.endswith(b"\0"):
		data = data[:-1]
	while data.endswith(b"\0\0"):
		data = data[:-2]
	return data


def _text(text: str) -> str:
	"""``text``, or ValueError if it has characters that no text contains: control, private
	use and unassigned ones, and halves of surrogate pairs."""
	if any(c not in "\t\r\n" and unicodedata.category(c) in ("Cc", "Cn", "Co", "Cs") for c in text):
		raise ValueError("the credential does not contain text")
	return text


def encode(value: str) -> bytes:
	"""``value`` as ``write`` stores it. Raises ValueError if it is too long, or if ``read``
	would not return the same text."""
	data = value.encode("utf-8")
	if len(data) > MAX_BYTES:
		raise ValueError("the value is longer than %d bytes" % MAX_BYTES)
	if _decode(data) != value:
		raise ValueError("the value cannot be read back")
	return data


def _check_names(*names: str) -> None:
	"""Raise ValueError for a NUL character. Windows would take what comes before it as the
	whole name, and so read, replace or delete another credential."""
	if any("\0" in name for name in names):
		raise ValueError("the name of a credential cannot contain a NUL character")


def read(target: str) -> Optional[str]:
	"""The value of a credential, or None if it does not exist.

	Raises ValueError if the value is not text, and OSError if Windows refuses.
	"""
	_check_names(target)
	found = _CredentialPtr()
	if not _advapi32.CredReadW(target, _CRED_TYPE_GENERIC, 0, ctypes.byref(found)):
		if ctypes.get_last_error() == _ERROR_NOT_FOUND:
			return None
		raise _error()
	try:
		data = ctypes.string_at(found.contents.CredentialBlob, found.contents.CredentialBlobSize)
	finally:
		_advapi32.CredFree(found)
	return _decode(data)


def write(target: str, value: str, user: str, comment: str) -> None:
	"""Create or replace a credential. Raises ValueError if the value cannot be stored (see
	``encode``), and OSError if Windows refuses."""
	_check_names(target, user, comment)
	data = encode(value)
	credential = _Credential(
		Type=_CRED_TYPE_GENERIC,
		TargetName=target,
		Comment=comment,
		CredentialBlobSize=len(data),
		CredentialBlob=(ctypes.c_ubyte * len(data)).from_buffer_copy(data),
		Persist=_CRED_PERSIST_LOCAL_MACHINE,
		UserName=user,
	)
	if not _advapi32.CredWriteW(ctypes.byref(credential), 0):
		raise _error()


def delete(target: str) -> bool:
	"""Delete a credential. Returns False if it did not exist."""
	_check_names(target)
	if _advapi32.CredDeleteW(target, _CRED_TYPE_GENERIC, 0):
		return True
	if ctypes.get_last_error() == _ERROR_NOT_FOUND:
		return False
	raise _error()


def list_all() -> list[CredentialInfo]:
	"""Every generic credential of the current user that holds a value, by name."""
	count = wintypes.DWORD(0)
	items = ctypes.POINTER(_CredentialPtr)()
	if not _advapi32.CredEnumerateW(None, 0, ctypes.byref(count), ctypes.byref(items)):
		if ctypes.get_last_error() == _ERROR_NOT_FOUND:
			return []
		raise _error()
	try:
		found = [
			CredentialInfo(item.TargetName or "", item.UserName or "")
			for item in (items[i].contents for i in range(count.value))
			if item.Type == _CRED_TYPE_GENERIC and item.CredentialBlobSize
		]
	finally:
		_advapi32.CredFree(items)
	return sorted(found, key=lambda info: info.target.casefold())
