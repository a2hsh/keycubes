# -*- coding: UTF-8 -*-
# Keycubes - shared helper: the files that go along with a question to an AI service (not an action).

from __future__ import annotations

import base64

from ...translation import _
from ._images import data_address, type_of
from ._util import os_error_text

#: The most that a request may have, in bytes. Common services accept 20 million, but not all.
MAX_REQUEST_BYTES = 15_000_000
# Base64 makes a file larger by a third.
_MAX_AUDIO_BYTES = MAX_REQUEST_BYTES // 4 * 3
_START_BYTES = 32

#: The types of the parts of a message.
PICTURE, RECORDING = "image_url", "input_audio"


def too_large() -> RuntimeError:
	return RuntimeError(
		# Translators: error when the files sent to an AI service are too large together.
		_("The attachments are too large. All of them together can have about 11 megabytes.")
	)


def _audio_format(start: bytes) -> str:
	"""The name that services have for the format of a recording, or "" if it is none of those that
	they all know."""
	if start[:4] == b"RIFF" and start[8:12] == b"WAVE":
		return "wav"
	# An MP3 file starts with tags, or right away with a frame of the type "layer 3".
	if start[:3] == b"ID3" or (len(start) > 1 and start[0] == 0xFF and start[1] & 0xE6 == 0xE2):
		return "mp3"
	return ""


def _part(path: str) -> dict:
	"""A file as a part of a message. Its content decides what it is, not its name. Raises
	RuntimeError with a message for the user."""
	try:
		with open(path, "rb") as f:
			start = f.read(_START_BYTES)
			kind = _audio_format(start)
			data = start + f.read(_MAX_AUDIO_BYTES) if kind else b""
	except (FileNotFoundError, ValueError):  # ValueError: characters that no path can have
		# Translators: error when a file that should be sent to an AI service does not exist.
		raise RuntimeError(_("The file does not exist.")) from None
	except OSError as e:  # also if it is a folder
		raise RuntimeError(
			# Translators: error when a file that should be sent to an AI service cannot be opened. {reason}
			# comes from Windows.
			_("The file could not be opened: {reason}.").format(reason=os_error_text(e))
		) from None
	if kind:
		if len(data) > _MAX_AUDIO_BYTES:
			raise RuntimeError(
				# Translators: error when a recording is too large to send to an AI service.
				_("The recording is too large. Use a shorter one, or save it as an MP3 file.")
			)
		return {
			"type": RECORDING,
			RECORDING: {"data": base64.b64encode(data).decode("ascii"), "format": kind},
		}
	if not type_of(start):
		raise RuntimeError(
			# Translators: error when a file of another type should be sent to an AI service.
			_("This type of file cannot be attached. Use a picture, or a recording in the format WAV or MP3.")
		)
	return {"type": PICTURE, PICTURE: {"url": data_address(path)}}


def _size(part: dict) -> int:
	return len(part[PICTURE]["url"] if part["type"] == PICTURE else part[RECORDING]["data"])


def attachment_parts(paths: list[str]) -> list[dict]:
	"""The files as parts of a message. Slow. Raises RuntimeError with a message for the user, which
	says the number of the file but not its name."""
	parts: list[dict] = []
	size = 0
	for number, path in enumerate(paths, 1):
		try:
			parts.append(_part(path))
		except RuntimeError as e:
			if len(paths) == 1:
				raise
			raise RuntimeError(
				# Translators: an error about one of several files. {number} is its position in the list, and {error}
				# a sentence about the problem.
				_("Attachment {number}: {error}").format(number=number, error=e)
			) from None
		size += _size(parts[-1])
		if size > MAX_REQUEST_BYTES:
			raise too_large()
	return parts
