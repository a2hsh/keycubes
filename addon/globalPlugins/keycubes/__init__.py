# -*- coding: UTF-8 -*-
# Keycubes - an Apple-Shortcuts-style workflow runner for NVDA.
#
# The leader gesture (default NVDA+shift+k, rebindable in Input Gestures) opens a
# focus-preserving navigable menu of user-built workflows; workflows can also be
# fired directly by a shortcut letter pressed after the leader. The manager UI
# lives in the NVDA Tools menu (and behind a configurable gesture). See SPEC.md.

import core
import globalPluginHandler
import globalVars
import gui
import inputCore
import ui
import wx
from scriptHandler import getLastScriptRepeatCount, script
from logHandler import log

from .translation import _
from . import actions, config, escape_key, running, running_dialog, sounds, storage, temp_files
from .manager import KeycubesDialog, close_manager
from .layer import LeaderMenu
from .history import show as show_history
from .triggers import TriggerManager


# How long to wait before reading the workflows again when another program has the file.
_STORE_RETRY_MS = 5000


class GlobalPlugin(globalPluginHandler.GlobalPlugin):
	# Translators: the category these commands appear under in Input Gestures.
	scriptCategory = _("Keycubes")

	def __init__(self, *args, **kwargs):
		super().__init__(*args, **kwargs)
		temp_files.start()
		self._layer = LeaderMenu()
		self._toolsMenuItem = None
		# Gesture ids we have dynamically bound to workflows (so we can rebind
		# without touching the leader binding).
		self._boundWorkflowGestures = set()
		self._addToolsMenuItem()
		# Bind workflow global gestures now, and again whenever the store changes.
		config.register_change_listener(self._rebindWorkflowGestures)
		self._rebindWorkflowGestures()
		# Automatic triggers (on startup / on profile activation / every N minutes).
		self._triggers = TriggerManager(actions.run_workflow)
		self._triggers.start()
		self._retryTimer = None
		if config.problem():
			wx.CallAfter(self._reportStoreProblem)

	def event_foreground(self, obj, nextHandler):
		try:
			self._layer.foregroundChanged()
		finally:
			nextHandler()

	def _reportStoreProblem(self):
		if config.problem() == storage.DAMAGED:
			message = _(
				# Translators: spoken when the saved workflows file is damaged.
				"The file with your Keycubes workflows is damaged, so the list starts empty. "
				"A copy of the file was kept in the NVDA configuration folder."
			)
		else:
			message = _(
				# Translators: spoken when the saved workflows file cannot be opened.
				"Keycubes cannot read your workflows at the moment. Another program may be using "
				"the file. Keycubes will keep trying."
			)
			self._scheduleRetry()
		ui.message(message)

	def _scheduleRetry(self):
		if self._retryTimer is None:
			self._retryTimer = wx.CallLater(_STORE_RETRY_MS, self._retryStore)

	def _retryStore(self):
		self._retryTimer = None
		if not config.retry():
			self._scheduleRetry()
		elif config.problem():
			self._reportStoreProblem()  # it could be opened, but turned out to be damaged
		else:
			# Translators: spoken when the workflows could be read after an earlier failure.
			ui.message(_("Your Keycubes workflows are available again"))

	def _addToolsMenuItem(self):
		try:
			toolsMenu = gui.mainFrame.sysTrayIcon.toolsMenu
			self._toolsMenuItem = toolsMenu.Append(
				wx.ID_ANY,
				# Translators: the Tools-menu item that opens the Keycubes manager.
				_("&Keycubes..."),
				# Translators: the help text for the Keycubes Tools-menu item.
				_("Create and manage Keycubes workflows"),
			)
			gui.mainFrame.sysTrayIcon.Bind(wx.EVT_MENU, self._onToolsMenu, self._toolsMenuItem)
		except Exception:
			log.error("Keycubes: could not add Tools menu item", exc_info=True)

	def _removeToolsMenuItem(self):
		if self._toolsMenuItem is None:
			return
		try:
			sysTrayIcon = gui.mainFrame.sysTrayIcon
			sysTrayIcon.Unbind(wx.EVT_MENU, source=self._toolsMenuItem)
			sysTrayIcon.toolsMenu.Delete(self._toolsMenuItem)
		except (AttributeError, RuntimeError):
			pass
		except Exception:
			log.error("Keycubes: could not remove Tools menu item", exc_info=True)
		self._toolsMenuItem = None

	def terminate(self, *args, **kwargs):
		try:
			self._triggers.stop()
		except Exception:
			log.error("Keycubes: error stopping triggers on terminate", exc_info=True)
		if self._retryTimer is not None:
			self._retryTimer.Stop()
		actions.shut_down(nvda_exiting=bool(core._hasShutdownBeenTriggered))
		escape_key.end()
		sounds.end()
		temp_files.end()
		try:
			self._layer.close()
		except Exception:
			log.error("Keycubes: error closing layer on terminate", exc_info=True)
		try:
			close_manager()
		except Exception:
			log.error("Keycubes: error closing the manager on terminate", exc_info=True)
		try:
			running_dialog.close()
		except Exception:
			log.error("Keycubes: error closing the list of running workflows on terminate", exc_info=True)
		try:
			config.unregister_change_listener(self._rebindWorkflowGestures)
		except Exception:
			pass
		self._removeToolsMenuItem()
		super().terminate(*args, **kwargs)

	# -- global (direct) gesture bindings for workflows --------------------

	def _rebindWorkflowGestures(self):
		"""(Re)bind every workflow that has a global gesture to the dispatcher,
		leaving the leader binding untouched."""
		for gestureId in list(self._boundWorkflowGestures):
			try:
				self.removeGestureBinding(gestureId)
			except LookupError:
				pass
			except Exception:
				log.error("Keycubes: could not remove gesture %r" % gestureId, exc_info=True)
		self._boundWorkflowGestures.clear()
		try:
			for _cat, wf in config.get_store().iter_workflows():
				if not wf.gesture or not wf.enabled:  # disabled = master off; no binding
					continue
				try:
					gestureId = inputCore.normalizeGestureIdentifier(wf.gesture)
					if gestureId in self._gestureMap:
						# Another workflow, or one of our own commands (the leader), has
						# it. Taking it over would unbind that command on the next change.
						log.warning("Keycubes: gesture %r is already in use" % gestureId)
						continue
					self.bindGesture(gestureId, "runBoundWorkflow")
					self._boundWorkflowGestures.add(gestureId)
				except Exception:
					# An invalid/duplicate gesture id must not break the others.
					log.error("Keycubes: could not bind gesture %r" % wf.gesture, exc_info=True)
		except Exception:
			log.error("Keycubes: rebinding workflow gestures failed", exc_info=True)

	def script_runBoundWorkflow(self, gesture):
		# Intentionally NO docstring: NVDA's Input Gestures dialog only lists
		# class-level scripts and hides those without a description, so leaving this
		# undocumented keeps every workflow's gesture out of that dialog (they'd all
		# show one generic entry). Gestures are managed by name in the Keycubes
		# manager instead.
		try:
			ids = set(gesture.normalizedIdentifiers)
			for _cat, wf in config.get_store().iter_workflows():
				if wf.gesture and wf.enabled and inputCore.normalizeGestureIdentifier(wf.gesture) in ids:
					actions.run_workflow(wf)
					return
		except Exception:
			log.error("Keycubes: error dispatching bound workflow", exc_info=True)

	def _openManager(self):
		if not config.retry():
			# Saving an edit of the empty store would replace the real workflows.
			self._reportStoreProblem()
			return
		try:
			gui.mainFrame.popupSettingsDialog(KeycubesDialog)
		except Exception:
			log.error("Keycubes: could not open manager dialog", exc_info=True)

	def _onToolsMenu(self, evt):
		self._openManager()

	@script(
		# Translators: description of the command that opens the Keycubes menu.
		description=_("Open the Keycubes menu"),
		gesture="kb:NVDA+shift+k",
	)
	def script_openLayer(self, gesture):
		self._layer.toggle()

	@script(
		# Translators: description of the command that stops all running workflows.
		description=_("Stop all running Keycubes workflows"),
	)
	def script_stopWorkflows(self, gesture):
		message = running.stop_all()
		if message:
			ui.message(message)

	@script(
		# Translators: description of the command that tells which workflows are running.
		description=_("Report the running Keycubes workflows. If pressed twice, opens them in a window"),
		speakOnDemand=True,
	)
	def script_reportRunning(self, gesture):
		if getLastScriptRepeatCount() and actions.running():
			wx.CallAfter(running_dialog.show)
		else:
			ui.message(running.report())

	@script(
		# Translators: description of the command that shows which workflows ran.
		description=_("Show the Keycubes run history"),
	)
	def script_showHistory(self, gesture):
		show_history()

	@script(
		# Translators: description of the command that opens the Keycubes manager.
		description=_("Open the Keycubes manager"),
	)
	def script_openManager(self, gesture):
		self._openManager()


# Workflows can run programs, scripts and web requests. On secure screens (sign-in, UAC)
# NVDA runs with system privileges, so an inert plugin takes this one's place there.
if globalVars.appArgs.secure:
	GlobalPlugin = globalPluginHandler.GlobalPlugin  # noqa: F811
