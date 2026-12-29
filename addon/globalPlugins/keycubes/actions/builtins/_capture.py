# -*- coding: UTF-8 -*-
# Keycubes - shared helper: takes a picture of a part of the screen the way NVDA does (not an action).

from __future__ import annotations

import ctypes
from typing import Any, Optional

from ...translation import _
from ._screen import OBJECTS, WHOLE_SCREEN, WINDOW, ask, chosen_object

#: What pictures can be taken of: the values of these choices.
PICTURES = tuple(value for value, _label in (*OBJECTS, WINDOW, WHOLE_SCREEN))

# GetSystemMetrics: left, top, width and height of the area of all screens together.
_SM_VIRTUAL_SCREEN = (76, 77, 78, 79)

_user32 = ctypes.WinDLL("user32")  # private, so other add-ons cannot change its signatures


def _all_screens() -> tuple[int, int, int, int]:
	return tuple(_user32.GetSystemMetrics(number) for number in _SM_VIRTUAL_SCREEN)


def visible_part(location) -> Optional[tuple[int, int, int, int]]:
	"""The part of ``(left, top, width, height)`` that is on a screen, or None. A document can be
	many screens long, and capturing all of it would take a long time."""
	if not location:
		return None
	left, top, width, height = location
	screen_left, screen_top, screen_width, screen_height = _all_screens()
	right = min(left + width, screen_left + screen_width)
	bottom = min(top + height, screen_top + screen_height)
	left, top = max(left, screen_left), max(top, screen_top)
	return (left, top, right - left, bottom - top) if right > left and bottom > top else None


def area_of(choice: str) -> tuple[int, int, int, int]:
	"""Where the picture of ``choice`` is, a value of PICTURES. Raises RuntimeError if it is not on a
	screen. Main thread."""
	area = _find_area(choice)
	if area is None:
		# Translators: error when a picture is to be taken of something that is not visible.
		raise RuntimeError(_("The item is not visible on the screen."))
	return area


def _find_area(choice: str) -> Optional[tuple[int, int, int, int]]:
	"""Does not raise while it holds an NVDA object: the error would take the object to the thread
	of the workflow."""
	if choice == WHOLE_SCREEN[0]:
		return _all_screens()
	obj = chosen_object(choice)
	return None if ask(obj, "hasIrrelevantLocation", True) else visible_part(ask(obj, "location"))


def image_info(area: tuple[int, int, int, int], recognizer=None) -> Any:
	"""NVDA's description of a picture of ``area``, in the size that ``recognizer`` wants."""
	from contentRecog import RecogImageInfo

	left, top, width, height = area
	factor = recognizer.getResizeFactor(width, height) if recognizer is not None else 1
	info = RecogImageInfo(0, 0, width, height, factor)
	# Set afterwards, because NVDA 2026.1 refuses the negative positions of a screen to the left
	# of the main one or above it.
	info.screenLeft, info.screenTop = left, top
	return info


def capture(image_info) -> Any:
	"""The pixels of the part of the screen that an NVDA ``RecogImageInfo`` describes. Raises
	RuntimeError if Screen Curtain prevents it. Main thread."""
	from contentRecog import recogUi
	from screenCurtain import screenCurtain

	# NVDA 2026.3 and later can see through Screen Curtain, if Windows supports it.
	nvda_capture = getattr(recogUi, "_captureImage", None)
	sees_through = getattr(recogUi, "_isWgcCaptureSupported", None)
	if screenCurtain is not None and screenCurtain.enabled:
		if nvda_capture is None or sees_through is None or not sees_through():
			raise RuntimeError(
				# Translators: error when an action needs a picture of the screen. Screen Curtain is
				# a feature of NVDA.
				_("The screen cannot be captured while Screen Curtain is on.")
			)
	if nvda_capture is not None:
		return nvda_capture(image_info)
	import screenBitmap

	bitmap = screenBitmap.ScreenBitmap(image_info.recogWidth, image_info.recogHeight)
	return bitmap.captureImage(
		image_info.screenLeft, image_info.screenTop, image_info.screenWidth, image_info.screenHeight
	)
