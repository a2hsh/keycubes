# -*- coding: UTF-8 -*-
# Keycubes - shortcut key normalization (shared by the manager capture UI and
# the runtime layer, so both agree on what a stored shortcut means).
#
# A shortcut is identified by its PHYSICAL key plus whether Shift was held - never
# by the character the layout produced. NVDA's `mainKeyName` is derived from the
# virtual-key code, so the physical A key is always "a" whether the active layout
# types a, A, or Arabic sheen. We add a "shift+" prefix when Shift is held, which
# lets "a" and Shift+"a" (shown as "A") be two DIFFERENT shortcuts while staying
# fully layout-independent. Command modifiers (Control/Alt/Windows/NVDA) are not
# used for shortcuts.
#
# This module imports nothing from NVDA when it is loaded (it only reads duck-typed
# attributes off a gesture), so it is safe to import from anywhere in the package.

from __future__ import annotations

from typing import Optional

from .translation import language


# Punctuation keys by virtual-key code. NVDA names these after the character the
# active layout types, so the ";" key would change identity when the user switches to
# Arabic. Letters and digits do not need this: their key codes are fixed.
_OEM_KEY_NAMES = {
	0xBA: ";",
	0xBB: "=",
	0xBC: ",",
	0xBD: "-",
	0xBE: ".",
	0xBF: "/",
	0xC0: "`",
	0xDB: "[",
	0xDC: "\\",
	0xDD: "]",
	0xDE: "'",
}


def base_key_name(gesture) -> str:
	"""The layout-independent name of a gesture's main key ("" if it has none)."""
	name = _OEM_KEY_NAMES.get(getattr(gesture, "vkCode", None))
	return name or gesture.mainKeyName or ""


def shortcut_from_gesture(gesture) -> Optional[str]:
	"""Canonical, layout-independent shortcut id for a key gesture.

	Returns e.g. "a", "shift+a", "5", "shift+f2"; or None if the gesture has no
	usable base key (e.g. a bare modifier press).
	"""
	try:
		name = base_key_name(gesture)
	except Exception:
		return None
	if not name:
		return None
	try:
		mods = {m.lower() for m in (gesture.modifierNames or [])}
	except Exception:
		mods = set()
	return ("shift+" + name) if "shift" in mods else name


_GESTURE_MOD_ORDER = {
	"nvda": 0,
	"control": 1,
	"ctrl": 1,
	"windows": 2,
	"leftwindows": 2,
	"rightwindows": 2,
	"win": 2,
	"alt": 3,
	"shift": 4,
}


def _key_label(name: str) -> str:
	"""``name`` as NVDA's interface shows it in the user's language, such as "سهم أيسر left
	arrow" for "leftArrow". English keeps the names that are typed in the "Keys" fields."""
	if name.lower() == "nvda":
		return "NVDA"
	if language().partition("_")[0] == "en":
		return name
	from keyLabels import localizedKeyLabels

	return localizedKeyLabels.get(name.lower(), name)


def display_gesture(gesture_id: Optional[str]) -> str:
	"""Human-facing text for a stored gesture id. NVDA normalizes ids by lower-casing
	and sorting the parts alphabetically ("kb:a+alt+shift"), so reorder to the
	familiar modifiers-first form ("alt+shift+a") for display."""
	if not gesture_id:
		return ""
	idx = gesture_id.find(":")
	body = gesture_id[idx + 1:] if idx != -1 else gesture_id
	parts = [p for p in body.split("+") if p]
	mods = sorted(
		(p for p in parts if p.lower() in _GESTURE_MOD_ORDER),
		key=lambda p: _GESTURE_MOD_ORDER[p.lower()],
	)
	rest = [p for p in parts if p.lower() not in _GESTURE_MOD_ORDER]
	return "+".join(_key_label(part) for part in mods + rest)


def display_shortcut(shortcut: Optional[str]) -> str:
	"""Human-facing text for a stored shortcut. A shifted single letter reads as
	its uppercase form ("shift+a" -> "A"); a plain letter stays lowercase ("a"),
	so the two are visibly distinct. Other keys keep an explicit "shift+" prefix.
	"""
	if not shortcut:
		return ""
	shifted = shortcut.startswith("shift+")
	base = shortcut[len("shift+"):] if shifted else shortcut
	if len(base) == 1 and base.isalpha():
		return base.upper() if shifted else base
	return "+".join(_key_label(part) for part in (["shift", base] if shifted else [base]))
