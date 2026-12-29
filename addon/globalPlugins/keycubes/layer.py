# -*- coding: UTF-8 -*-
# Keycubes - the runtime leader-key menu.
#
# A leader key opens a spoken menu that captures keypresses WITHOUT stealing
# keyboard focus from the current application, using inputCore's single global
# capture slot (inputCore.manager._captureFunc) - the same primitive NVDA's lock
# screen and "capture next gesture" dialog use. A capture function runs for EVERY
# gesture before its script; returning False swallows the key (the app never sees
# it) and does NOT move focus.
#
# THREADING: the capture function runs on NVDA's winInputHook thread, NOT the main
# thread. NVDA speech is main-thread-only, so EVERY announcement goes through
# self._speak, which marshals ui.message onto the main thread via queueHandler.
# (Calling ui.message directly from the hook thread is silently dropped.)
#
# SAFETY (a stuck captor swallows even NVDA+Ctrl+F3, forcing a reboot). Three
# guarantees:
#   1. We store our bound captor ONCE (self._captureBound) and install/compare/
#      restore that exact object (a fresh `self._capture` is a new bound method
#      each access, so `is` against it is always False).
#   2. We only swallow PLAIN keys; any command-modified gesture (Control/Alt/
#      Windows/NVDA) is passed through, so NVDA+Ctrl+F3 always works.
#   3. _capture is wrapped in try/except and force-closes on any error.

from __future__ import annotations

import gui
import inputCore
import keyboardHandler
import queueHandler
import ui
import wx
import winUser
from logHandler import log
from winAPI.sessionTracking import isLockScreenModeActive

from . import actions, config, keys, running
from .actions.engine import read_focus
from .model import category_matches
from .translation import _

# How many workflows Page Up / Page Down jump over within a category.
_PAGE_SIZE = 10


class LeaderMenu:
	"""A focus-preserving spoken menu over the workflow tree.

	One instance is owned by the GlobalPlugin; its leader script calls toggle().
	Plain keys drive the menu (arrows navigate, enter/space run, escape cancels,
	a bound key runs its workflow directly); any modified gesture passes through.
	"""

	def __init__(self):
		self._open = False
		# The captor installed before us (usually None). Restored on close.
		self._prevCaptureFunc = None
		# Bind our captor ONCE so install/compare/restore all use the same object.
		self._captureBound = self._capture
		# Navigation state.
		self._categories = []  # list[Category] - only those with >=1 workflow
		self._catIndex = 0
		self._wfIndex = 0
		# Context-scoped shortcut map, rebuilt each open() from the visible categories.
		self._shortcutMap = {}
		# Whether Left Arrow moves forward; see open().
		self._mirrored = False
		# The window the layer was opened over; see _contextChanged.
		self._foregroundWindow = 0

	# -- speech (main-thread-safe from any thread) -------------------------

	def _speak(self, text):
		"""Speak a message on NVDA's main thread. The captor runs on the input
		hook thread, where a direct ui.message call is silently dropped."""
		if not text:
			return
		queueHandler.queueFunction(queueHandler.eventQueue, ui.message, text)

	# -- lifecycle ---------------------------------------------------------

	def toggle(self):
		"""Leader behaviour: open the layer, or close it if already open."""
		# Input help, the lock screen and the Input Gestures dialog take over the capture
		# slot without telling us, so "open" also requires that we still hold it.
		if self._open and inputCore.manager._captureFunc is self._captureBound:
			self.close()
			# Translators: spoken when the leader menu is dismissed.
			self._speak(_("Cancelled"))
		else:
			self._open = False
			self.open()

	def open(self):
		"""Enter the layer: install the captor and announce the current item."""
		if self._open:
			self._announceIntro()
			return
		store = config.get_store()
		focus = read_focus()
		appName, title = focus["focusedApp"], focus["windowTitle"]
		# Only enabled workflows appear (enabled = master on/off), and only categories
		# that apply to the focused app (a category with no app filter is global).
		self._categories = [
			c
			for c in store.categories
			if any(w.enabled for w in c.workflows) and category_matches(c, appName, title)
		]
		# Context-scoped shortcut map: the same key can run different workflows in
		# different apps, because only the visible categories contribute here. Global
		# categories go first, so an app-specific one overrides them in its app.
		self._shortcutMap = {}
		for c in sorted(self._categories, key=lambda c: bool(c.apps)):
			for w in c.workflows:
				if w.enabled and w.shortcut:
					self._shortcutMap[w.shortcut] = w
		if not self._categories:
			if next(store.iter_workflows(), None) is None:
				# Translators: spoken instead of opening the Keycubes menu when there are no workflows at all.
				problem = _("Keycubes: you have no workflows yet. Add some from the Tools menu, Keycubes.")
			else:
				# Translators: spoken when the leader menu has nothing to show for this app.
				problem = _("Keycubes: no workflows for this app. Add some from the Tools menu, Keycubes.")
			self._speak(problem)
			return
		# Save whatever captor was installed before us, then install ours - but
		# never save our own captor as the "previous" one (that would make close
		# a no-op and trap the keyboard).
		current = inputCore.manager._captureFunc
		if current is not self._captureBound:
			self._prevCaptureFunc = current
		self._catIndex = 0
		self._wfIndex = 0
		# Windows swaps Left and Right in the menus and trees of a right-to-left window, so
		# with NVDA in Arabic, Left Arrow opens a submenu of the NVDA menu. This menu follows.
		self._mirrored = gui.mainFrame.GetLayoutDirection() == wx.Layout_RightToLeft
		self._foregroundWindow = winUser.getForegroundWindow()
		self._open = True
		inputCore.manager._captureFunc = self._captureBound
		self._announceIntro()

	def close(self):
		"""Leave the layer: restore the previous captor. Idempotent; always
		attempts removal so we can never stay installed."""
		self._open = False
		try:
			if inputCore.manager._captureFunc is self._captureBound:
				inputCore.manager._captureFunc = self._prevCaptureFunc
				self._prevCaptureFunc = None
		except Exception:
			log.error("Keycubes: error restoring capture function", exc_info=True)

	# -- current selection helpers ----------------------------------------

	def _currentCategory(self):
		return self._categories[self._catIndex]

	def _wfList(self, cat):
		"""Enabled workflows of a category (the ones shown / navigable)."""
		return [w for w in cat.workflows if w.enabled]

	def _currentWorkflow(self):
		return self._wfList(self._currentCategory())[self._wfIndex]

	def _nameOf(self, wf):
		"""What is said for a workflow: its name, and what it is doing if it is running."""
		status = running.short_status(wf.id)
		if not status:
			return wf.name
		# Translators: a workflow in the Keycubes menu that is running, as in "Timer, running" or "Dictate, recording".
		return _("{workflow}, {status}").format(workflow=wf.name, status=status)

	def _announceIntro(self):
		cat = self._currentCategory()
		wf = self._currentWorkflow()
		self._speak(
			# Translators: spoken when the leader menu opens. {category}/{workflow} are the selection.
			_("Keycubes. {category}, {workflow}. Arrows to move, Enter to run, Escape to cancel.").format(
				category=cat.name,
				workflow=self._nameOf(wf),
			)
		)

	def _announceCategory(self):
		cat = self._currentCategory()
		wf = self._currentWorkflow()
		self._speak(
			# Translators: spoken after moving between categories. n of m is the workflow position.
			_("{category}, {workflow} ({n} of {m})").format(
				category=cat.name,
				workflow=self._nameOf(wf),
				n=self._wfIndex + 1,
				m=len(self._wfList(cat)),
			)
		)

	def _announceWorkflow(self):
		cat = self._currentCategory()
		wf = self._currentWorkflow()
		self._speak(
			# Translators: spoken after moving between workflows within a category.
			_("{workflow} ({n} of {m})").format(
				workflow=self._nameOf(wf),
				n=self._wfIndex + 1,
				m=len(self._wfList(cat)),
			)
		)

	def _announceHelp(self):
		parts = []
		# Translators: heading spoken before the Keycubes help list.
		parts.append(_("Keycubes help"))
		for cat in self._categories:
			parts.append(cat.name)
			for wf in self._wfList(cat):
				if wf.enabled and wf.shortcut:
					parts.append(
						# Translators: a workflow line in help; {workflow} is its name, {key} its shortcut.
						_("{workflow}, shortcut {key}").format(
							workflow=wf.name, key=keys.display_shortcut(wf.shortcut)
						)
					)
				else:
					parts.append(wf.name)
		self._speak(". ".join(parts))

	# -- the captor --------------------------------------------------------

	def _contextChanged(self) -> bool:
		"""True once the user has left the window the layer was opened over (Alt+Tab, the
		Start menu, a dialog popping up) or locked the computer. Plain keys then belong
		to whatever they are typing in, and the app-specific categories are stale."""
		return winUser.getForegroundWindow() != self._foregroundWindow or isLockScreenModeActive()

	def foregroundChanged(self) -> None:
		"""Close the layer if the user has left its window. Without this it would only notice
		on the next key, and stay open if the user came back first."""
		if self._open and self._contextChanged():
			self.close()

	def _hasCommandModifier(self, gesture) -> bool:
		"""True if the gesture carries Control/Alt/Windows/NVDA (not a plain key or
		a mere Shift+key). Such gestures are passed through untouched."""
		try:
			mods = {m.lower() for m in (gesture.modifierNames or [])}
		except Exception:
			return False
		mods.discard("shift")
		return bool(mods)

	def _capture(self, gesture):
		"""Intercept gestures while the layer is open. Runs on the winInputHook
		thread - use self._speak (never ui.message) for any output.

		Returns False ONLY to swallow a plain key we handle; returns None to let
		everything else through. Any exception force-closes the layer.
		"""
		try:
			# Defensive: if we're somehow still installed while closed, uninstall
			# ourselves and let the key through.
			if not self._open:
				self.close()
				return None

			# Only act on plain keyboard keys. Everything else passes through:
			# non-keyboard, pure modifiers, and any command-modified gesture - the
			# last is the safety hatch that keeps NVDA+Ctrl+F3 and NVDA commands alive.
			if not isinstance(gesture, keyboardHandler.KeyboardInputGesture):
				return None
			if gesture.vkCode in (winUser.VK_LWIN, winUser.VK_RWIN):
				# It opens the Start menu, and pressing it again returns to the same window. So
				# waiting for another window is not enough: the menu would still be open then.
				self.close()
				return None
			if gesture.isModifier or self._hasCommandModifier(gesture):
				return None
			if self._contextChanged():
				self.close()
				return None

			name = gesture.mainKeyName
			vk = gesture.vkCode

			# --- navigation: category (left/right) ---
			isLeft = name == "leftArrow" or vk == winUser.VK_LEFT
			if isLeft or name == "rightArrow" or vk == winUser.VK_RIGHT:
				step = 1 if isLeft == self._mirrored else -1
				self._catIndex = (self._catIndex + step) % len(self._categories)
				self._wfIndex = 0
				self._announceCategory()
				return False

			# --- navigation: workflow (up/down) ---
			count = len(self._wfList(self._currentCategory()))
			if name == "upArrow" or vk == winUser.VK_UP:
				self._wfIndex = (self._wfIndex - 1) % count
				self._announceWorkflow()
				return False
			if name == "downArrow" or vk == winUser.VK_DOWN:
				self._wfIndex = (self._wfIndex + 1) % count
				self._announceWorkflow()
				return False

			# --- jump within the workflow list: home / end / page up / page down
			# (these clamp at the ends rather than wrapping) ---
			if name == "home" or vk == winUser.VK_HOME:
				self._wfIndex = 0
				self._announceWorkflow()
				return False
			if name == "end" or vk == winUser.VK_END:
				self._wfIndex = count - 1
				self._announceWorkflow()
				return False
			if name == "pageUp" or vk == winUser.VK_PRIOR:
				self._wfIndex = max(0, self._wfIndex - _PAGE_SIZE)
				self._announceWorkflow()
				return False
			if name == "pageDown" or vk == winUser.VK_NEXT:
				self._wfIndex = min(count - 1, self._wfIndex + _PAGE_SIZE)
				self._announceWorkflow()
				return False

			# --- run the selected workflow ---
			if name in ("return", "space") or vk in (winUser.VK_RETURN, winUser.VK_SPACE):
				wf = self._currentWorkflow()
				self.close()
				wx.CallAfter(actions.run_workflow, wf)
				return False

			# --- cancel ---
			if name == "escape" or vk == winUser.VK_ESCAPE:
				self.close()
				# Translators: spoken when the leader menu is dismissed with escape.
				self._speak(_("Cancelled"))
				return False

			sc = keys.shortcut_from_gesture(gesture)

			# --- help list ---
			# "?" is Shift plus the "/" key; NVDA never reports "?" as a key name.
			if name == "f1" or sc == "shift+/":
				self._announceHelp()
				return False

			# --- direct shortcut: a plain OR shifted key bound to an enabled workflow.
			# Shift is part of the identity, so "a" and Shift+"a" are different. ---
			if sc:
				wf = self._shortcutMap.get(sc)
				if wf is not None:
					self.close()
					wx.CallAfter(actions.run_workflow, wf)
					return False

			# Any other plain key: swallow and stay (the menu is modal to plain keys).
			return False
		except Exception:
			log.error("Keycubes: error in capture function; force-closing layer", exc_info=True)
			try:
				self.close()
			except Exception:
				try:
					inputCore.manager._captureFunc = self._prevCaptureFunc
				except Exception:
					inputCore.manager._captureFunc = None
				self._open = False
			return None
