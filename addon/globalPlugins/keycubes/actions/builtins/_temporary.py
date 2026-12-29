# -*- coding: UTF-8 -*-
# Keycubes - settings of NVDA that are changed only until a workflow ends (not an action).
#
# Several workflows can change the same setting at once. The latest wish counts, and the original
# value returns with the end of the last of them. If somebody else changes the setting meanwhile,
# most likely the user, all wishes for it end. The classes of the loans know how: Loan in
# _setting_base.py, and SynthLoan in _synthesizer.py.
#
# Everything here needs NVDA's main thread.

from __future__ import annotations

from typing import Any, Callable

from logHandler import log

from . import _synthesizer
from ._setting_base import Loan, Setting

_loans: list[Loan] = []


def change(setting: Setting, place: Any, raw: Any, run: Any, at_end: Callable) -> None:
	"""Change a setting until ``run`` ends. ``run`` is any object that stands for the run.
	``at_end(fn, *args)`` arranges for a call at its end, however it ends; if it raises, nothing
	is changed."""
	loan = _find(setting, place) or setting.borrow(place)
	if run not in loan.runs:
		at_end(_end, loan, run)
	if loan not in _loans:
		_add(loan)
	try:
		loan.wish(run, setting, raw)
	finally:
		_forget_if_done(loan)


def settle(setting: Setting, place: Any) -> None:
	"""End what workflows wish for a setting, because it is about to be changed for good."""
	loan = _find(setting, place)
	if loan is not None:
		try:
			loan.settle(setting)
		finally:
			_forget_if_done(loan)


def _end(loan: Loan, run: Any) -> None:
	"""``run`` has ended."""
	if loan in _loans:
		try:
			loan.end(run)
		finally:
			_forget_if_done(loan)


def _find(setting: Setting, place: Any) -> Loan | None:
	return next((loan for loan in _loans if loan.covers(setting, place)), None)


def _add(loan: Loan) -> None:
	import config

	if not _loans:
		config.post_configProfileSwitch.register(_before_profile_switch)
		# Before the synthesizer reacts, and after it.
		config.post_configProfileSwitch.moveToEnd(_before_profile_switch, last=False)
		config.post_configProfileSwitch.register(_after_profile_switch)
		# These two stay: a synthesizer can be late, so that there is something to hide after the
		# last loan. The first one has to come before those of the synthesizers.
		config.pre_configSave.register(_before_save)
		config.pre_configSave.moveToEnd(_before_save, last=False)
		config.post_configSave.register(_after_save)
	_loans.append(loan)


def _forget_if_done(loan: Loan) -> None:
	import config

	if loan.runs or loan not in _loans:
		return
	_loans.remove(loan)
	if not _loans:
		config.post_configProfileSwitch.unregister(_before_profile_switch)
		config.post_configProfileSwitch.unregister(_after_profile_switch)


def _tell_all(*functions: Callable) -> None:
	for function in functions:
		try:
			function()
		except Exception:
			log.error("Keycubes: a temporary change of a setting may stay", exc_info=True)


# These do not forget loans, which could unregister a function while NVDA calls it: up to NVDA
# 2026.2, that would keep NVDA from calling the remaining ones.
def _before_profile_switch() -> None:
	_tell_all(*(loan.before_profile_switch for loan in _loans))


def _after_profile_switch() -> None:
	_tell_all(*(loan.after_profile_switch for loan in _loans))


def _before_save() -> None:
	_tell_all(_synthesizer.before_save, *(loan.before_save for loan in _loans))


def _after_save() -> None:
	_tell_all(_synthesizer.after_save, *(loan.after_save for loan in _loans))
