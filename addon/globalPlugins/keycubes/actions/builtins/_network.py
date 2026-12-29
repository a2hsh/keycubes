# -*- coding: UTF-8 -*-
# Keycubes - whether there is an internet connection, and whether a computer answers. For conditions. Not
# itself an action.
#
# Every check runs in a helper thread, because looking up a name and connecting cannot be interrupted. So a
# workflow can be stopped meanwhile.

from __future__ import annotations

import ctypes
import socket
import urllib.parse
from ctypes import wintypes
from typing import Optional

from ...translation import _
from ._util import call_in_thread

_TIMEOUT_S = 5
# A public server that always answers, by its address, so that no name has to be looked up.
_INTERNET = ("1.1.1.1", 53)
# With these, a computer is there even if nothing is at the port.
_WEB_PORTS = {"http": 80, "https": 443}
_ECHO_REPLY_SIZE = 256

# Private, so these signatures affect nobody else.
_iphlpapi = ctypes.WinDLL("iphlpapi")
_iphlpapi.IcmpCreateFile.restype = wintypes.HANDLE
_iphlpapi.IcmpCloseHandle.argtypes = [wintypes.HANDLE]
_iphlpapi.IcmpSendEcho.argtypes = [
	wintypes.HANDLE,
	wintypes.DWORD,
	ctypes.c_void_p,
	wintypes.WORD,
	ctypes.c_void_p,
	ctypes.c_void_p,
	wintypes.DWORD,
	wintypes.DWORD,
]


def is_online(ctx) -> bool:
	"""Whether the internet can be reached."""
	return _connects(ctx, *_INTERNET)


def answers(ctx, address: str) -> bool:
	"""Whether a computer can be reached. ``address`` is its name or IP address, with a port as in "nas:8080" if a
	certain service has to answer, or a web address. Raises ValueError if the port is not possible."""
	host, port = _split(address)
	if not host:
		return False
	if port is not None:
		return _connects(ctx, host, port)
	# Some computers answer no ping, and others have no web server.
	return _in_time(ctx, lambda: _ping(host)) or _connects(ctx, host, _WEB_PORTS["https"], refused=True)


def _split(address: str) -> tuple[str, Optional[int]]:
	"""The host and the port in ``address``, or None for the port."""
	if address.count(":") > 1 and "://" not in address and "[" not in address:
		return address, None  # an IPv6 address
	try:
		parts = urllib.parse.urlsplit(address if "://" in address else "//" + address)
		port = parts.port
	except ValueError:
		port = 0
	if port == 0:
		# Translators: error when a network port is out of range.
		raise ValueError(_("The port must be a number from 1 to 65535.")) from None
	return parts.hostname or "", port or _WEB_PORTS.get(parts.scheme.lower())


def _in_time(ctx, check) -> bool:
	try:
		return call_in_thread(ctx, lambda _abandoned: check(), _TIMEOUT_S + 1)
	except (OSError, UnicodeError):  # also TimeoutError; UnicodeError: the name cannot be a host name
		return False


def _connects(ctx, host: str, port: int, refused: bool = False) -> bool:
	"""Whether a TCP connection can be made. With ``refused``, it is enough that the computer says no."""

	def connect() -> bool:
		try:
			socket.create_connection((host, port), timeout=_TIMEOUT_S).close()
		except ConnectionRefusedError:
			return refused
		return True

	return _in_time(ctx, connect)


def _ping(host: str) -> bool:
	"""Whether a computer answers a ping. Not with the program ping, which also reports success if a router
	answers that there is no such computer."""
	address = int.from_bytes(socket.inet_aton(socket.gethostbyname(host)), "little")
	handle = _iphlpapi.IcmpCreateFile()
	if handle in (None, ctypes.c_void_p(-1).value):
		return False
	try:
		reply = (wintypes.DWORD * (_ECHO_REPLY_SIZE // 4))()
		count = _iphlpapi.IcmpSendEcho(
			handle, address, None, 0, None, reply, ctypes.sizeof(reply), int(_TIMEOUT_S * 1000)
		)
		return bool(count) and reply[1] == 0  # the second member of ICMP_ECHO_REPLY is the status
	finally:
		_iphlpapi.IcmpCloseHandle(handle)
