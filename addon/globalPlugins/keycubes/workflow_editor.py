# -*- coding: UTF-8 -*-
# Keycubes - the dialogs that edit a category, a workflow's settings and its input.
#
# A workflow's actions are not here: they are branches of the manager's tree.

from __future__ import annotations

from typing import Optional

import config as nvdaConfig  # NVDA's configuration, for the profile names
import wx
from gui import guiHelper, nvdaControls

from . import guide
from .dialogs import MULTILINE_STYLE, EditorDialog, announce, announce_after_focus, confirm
from .form_checks import (
	FormError,
	check_days,
	check_description,
	check_extensions,
	check_minutes,
	check_name,
	check_time,
	check_time_window,
	minutes_for,
)
from .key_capture import Captured, KeyCapture, read_gesture, read_shortcut
from .keys import display_gesture, display_shortcut
from .model import (
	ACCEPT_FILES,
	ACCEPT_FOLDERS,
	ACCEPT_TEXT,
	FINISH_BEEP,
	FINISH_SPEAK,
	INPUT_CLIPBOARD,
	INPUT_SELECTION,
	TRIGGER_CLIPBOARD,
	TRIGGER_IDLE,
	TRIGGER_INTERVAL,
	TRIGGER_MANUAL,
	TRIGGER_PROFILE,
	TRIGGER_STARTUP,
	TRIGGER_TIME,
	Category,
	Store,
	Workflow,
)
from .outline import display_name, name_list, workflow_options, workflow_path
from .translation import _, join_list, ngettext, pgettext


class CategoryDialog(EditorDialog):
	"""Name and app filter of a category."""

	helpSection = guide.CATEGORY_SETTINGS

	def __init__(self, parent: wx.Window, category: Category, isNew: bool = False):
		self.category = category
		if isNew:
			# Translators: title of the dialog for a new category.
			title = _("New category")
		else:
			# Translators: title of the dialog that edits a category.
			title = _("Edit category")
		super().__init__(parent, title)

	def makeContent(self, sHelper):
		# Translators: the label of the name field of a category.
		self.nameCtrl = sHelper.addLabeledControl(_("&Name"), wx.TextCtrl, size=(400, -1))
		self.nameCtrl.SetValue(self.category.name)
		self.appsCtrl = sHelper.addLabeledControl(
			# Translators: the label of the field that limits a category to some apps.
			_("Show only in these &apps (one app name or part of a window title per line, blank = everywhere)"),
			wx.TextCtrl,
			style=MULTILINE_STYLE,
			size=(300, 80),
		)
		self.appsCtrl.SetValue("\n".join(self.category.apps))

	def initialFocus(self):
		return self.nameCtrl

	def onOk(self) -> bool:
		try:
			name = check_name(self.nameCtrl.GetValue())
		except FormError as e:
			return self.reject(str(e), self.nameCtrl)
		self.category.name = name
		self.category.apps = [ln.strip() for ln in self.appsCtrl.GetValue().splitlines() if ln.strip()]
		return True


class WorkflowDialog(EditorDialog):
	"""Settings of a workflow: name, description, triggers, feedback, shortcut and gesture."""

	helpSection = guide.WORKFLOW_SETTINGS

	def __init__(self, parent: wx.Window, workflow: Workflow, store: Store, isNew: bool = False):
		self.workflow = workflow
		self.store = store
		self._shortcut = workflow.shortcut
		self._gesture = workflow.gesture
		# The gesture the user agreed to take from another workflow, if any. Taking it
		# happens on OK, so cancelling this dialog leaves the other workflow alone.
		self._reassignedGesture: Optional[str] = None
		self._capture: Optional[KeyCapture] = None
		if isNew:
			# Translators: title of the dialog for a new workflow.
			title = _("New workflow")
		else:
			# Translators: title of the dialog that edits a workflow.
			title = _("Edit workflow")
		super().__init__(parent, title)
		self.Bind(wx.EVT_ACTIVATE, self._onActivate)

	# -- controls -----------------------------------------------------------
	def makeContent(self, sHelper):
		# Translators: the label of the name field of a workflow.
		self.nameCtrl = sHelper.addLabeledControl(_("&Name"), wx.TextCtrl, size=(400, -1))
		self.nameCtrl.SetValue(self.workflow.name)
		self.descriptionCtrl = sHelper.addLabeledControl(
			# Translators: the label of the field for what a workflow does and needs, which its author can fill in.
			_("Descr&iption"),
			wx.TextCtrl,
			style=MULTILINE_STYLE,
			size=(400, 60),
		)
		self.descriptionCtrl.SetValue(self.workflow.description)
		# Translators: a check box; a disabled workflow does not run and is not in the menu.
		self.enabledCheckBox = sHelper.addItem(wx.CheckBox(self.body, label=_("&Enable workflow")))
		self.enabledCheckBox.SetValue(self.workflow.enabled)
		self._makeTriggerControls(sHelper)
		self._startList = self._makeFeedbackList(
			sHelper,
			# Translators: the label of the list of things to do when a workflow starts.
			_("When the workflow &starts"),
			[
				# Translators: an option for when a workflow starts.
				_("Speak when starting"),
				# Translators: an option for when a workflow starts.
				_("Beep when starting"),
			],
			self.workflow.onStart,
		)
		self._finishList = self._makeFeedbackList(
			sHelper,
			# Translators: the label of the list of things to do when a workflow finishes.
			_("When the workflow finis&hes"),
			[
				# Translators: an option for when a workflow finishes.
				_("Speak when finished"),
				# Translators: an option for when a workflow finishes.
				_("Beep when finished"),
			],
			self.workflow.onFinish,
		)
		self._makeFailureControl(sHelper)
		self._makeKeyControls(sHelper)

	def initialFocus(self):
		return self.nameCtrl

	def _makeTriggerControls(self, sHelper) -> None:
		self._triggers = [
			# Translators: a choice for when a workflow runs automatically: never.
			(TRIGGER_MANUAL, _("Manually only")),
			# Translators: a choice for when a workflow runs automatically.
			(TRIGGER_STARTUP, _("On NVDA startup")),
			# Translators: a choice for when a workflow runs automatically: a configuration profile is activated.
			(TRIGGER_PROFILE, _("On profile activation")),
			# Translators: a choice for when a workflow runs automatically: at a fixed interval.
			(TRIGGER_INTERVAL, _("Every N minutes")),
			# Translators: a choice for when a workflow runs automatically: the computer is not used for a while.
			(TRIGGER_IDLE, _("When idle for N minutes")),
			# Translators: a choice for when a workflow runs automatically.
			(TRIGGER_TIME, _("At a time of day")),
			# Translators: a choice for when a workflow runs automatically: text is copied to the clipboard.
			# The part in parentheses matters for privacy.
			(TRIGGER_CLIPBOARD, _("When I copy text (ignores text that password managers mark as private)")),
		]
		self.triggerChoice = sHelper.addLabeledControl(
			# Translators: the label of the choice of when a workflow runs without being asked.
			_("Run &automatically"),
			wx.Choice,
			choices=[label for _value, label in self._triggers],
		)
		values = [value for value, _label in self._triggers]
		self.triggerChoice.SetSelection(values.index(self.workflow.triggerType))
		self.triggerChoice.Bind(wx.EVT_CHOICE, self._onTriggerChoice)
		params = self.workflow.triggerParams
		self.profileCtrl = sHelper.addLabeledControl(
			# Translators: the label of the field for the configuration profile that starts a workflow.
			_("Trigger on &profile (blank = any)"),
			wx.ComboBox,
			choices=sorted(nvdaConfig.conf.listProfiles(), key=str.casefold),
			value=str(params.get("profile") or ""),
		)
		# Translators: the label of the number of minutes for the interval and idle triggers.
		self.minutesCtrl = self._makeTriggerField(sHelper, _("&Minutes"), "minutes")
		# False while the field holds a suggestion; see form_checks.minutes_for.
		self._minutesEdited = bool(self.minutesCtrl.GetValue())
		self.minutesCtrl.Bind(wx.EVT_TEXT, self._onMinutesEdited)
		# Translators: the label of the time of day at which a workflow runs.
		self.timeCtrl = self._makeTriggerField(sHelper, _("At &what time (HH:MM)"), "time")
		self.fromCtrl = self._makeTriggerField(
			sHelper,
			# Translators: the label of the earliest time of day the idle trigger may run a workflow.
			_("Only a&fter this time (HH:MM, blank = no limit)"),
			"from",
		)
		self.toCtrl = self._makeTriggerField(
			sHelper,
			# Translators: the label of the latest time of day the idle trigger may run a workflow.
			_("Only &before this time (HH:MM, blank = no limit)"),
			"to",
		)
		self.daysCtrl = self._makeTriggerField(
			sHelper,
			# Translators: the label of the days on which a workflow may run. Keep the day names in English.
			_("Only on these &days (such as Sun-Thu, blank = every day)"),
			"days",
		)
		self._updateTriggerControls()

	def _makeTriggerField(self, sHelper, label: str, param: str) -> wx.TextCtrl:
		control = sHelper.addLabeledControl(label, wx.TextCtrl)
		value = self.workflow.triggerParams.get(param)
		control.SetValue("" if value is None else str(value))
		return control

	def _makeFailureControl(self, sHelper) -> None:
		self._failureOptions = workflow_options(
			self.store,
			self.workflow.onFailure,
			# Translators: a choice of the workflow to run when this one fails: do not run any.
			_("None"),
			exclude=self.workflow,
		)
		self.failureChoice = sHelper.addLabeledControl(
			# Translators: the label of the choice of another workflow that runs when this one fails.
			_("If it fails, r&un"),
			wx.Choice,
			choices=[label for _id, label in self._failureOptions],
		)
		ids = [workflow_id for workflow_id, _label in self._failureOptions]
		self.failureChoice.SetSelection(ids.index(self.workflow.onFailure))

	def _makeFeedbackList(self, sHelper, label: str, options: list, current: list):
		control = sHelper.addLabeledControl(label, nvdaControls.CustomCheckListBox, choices=options)
		for i, mode in enumerate((FINISH_SPEAK, FINISH_BEEP)):
			control.Check(i, mode in current)
		control.SetSelection(0)
		return control

	def _makeKeyControls(self, sHelper) -> None:
		self.shortcutDisplay = sHelper.addLabeledControl(
			# Translators: the label of the read-only field showing a workflow's shortcut key in the menu.
			_("Shortcut &key"),
			wx.TextCtrl,
			style=wx.TE_READONLY,
		)
		buttons = guiHelper.ButtonHelper(wx.HORIZONTAL)
		# Translators: a button to press a new shortcut key for a workflow.
		self.changeShortcutButton = buttons.addButton(self.body, label=_("&Change shortcut..."))
		# Translators: a button to remove a workflow's shortcut key.
		self.clearShortcutButton = buttons.addButton(self.body, label=_("C&lear shortcut"))
		sHelper.addItem(buttons)
		self.changeShortcutButton.Bind(wx.EVT_BUTTON, self.onChangeShortcut)
		self.clearShortcutButton.Bind(wx.EVT_BUTTON, self.onClearShortcut)

		self.gestureDisplay = sHelper.addLabeledControl(
			# Translators: the label of the read-only field showing the gesture that runs a workflow from anywhere.
			_("&Global gesture (runs the workflow without the menu)"),
			wx.TextCtrl,
			style=wx.TE_READONLY,
			size=(250, -1),
		)
		buttons = guiHelper.ButtonHelper(wx.HORIZONTAL)
		# Translators: a button to press a new global gesture for a workflow.
		self.changeGestureButton = buttons.addButton(self.body, label=_("Change gl&obal gesture..."))
		# Translators: a button to remove a workflow's global gesture.
		self.clearGestureButton = buttons.addButton(self.body, label=_("Clear global ges&ture"))
		sHelper.addItem(buttons)
		self.changeGestureButton.Bind(wx.EVT_BUTTON, self.onChangeGesture)
		self.clearGestureButton.Bind(wx.EVT_BUTTON, self.onClearGesture)
		self._updateKeyControls()

	# -- which controls apply -----------------------------------------------
	def _trigger(self) -> str:
		return self._triggers[self.triggerChoice.GetSelection()][0]

	def _onMinutesEdited(self, evt) -> None:
		self._minutesEdited = True
		evt.Skip()

	def _onTriggerChoice(self, evt) -> None:
		minutes = minutes_for(self._trigger(), self.minutesCtrl.GetValue(), self._minutesEdited)
		if minutes != self.minutesCtrl.GetValue():
			self.minutesCtrl.ChangeValue(minutes)  # unlike SetValue, does not count as an edit
			self._minutesEdited = False
		self._updateTriggerControls()

	def _updateTriggerControls(self) -> None:
		trigger = self._trigger()
		self.profileCtrl.Enable(trigger == TRIGGER_PROFILE)
		self.minutesCtrl.Enable(trigger in (TRIGGER_INTERVAL, TRIGGER_IDLE))
		self.timeCtrl.Enable(trigger == TRIGGER_TIME)
		self.fromCtrl.Enable(trigger == TRIGGER_IDLE)
		self.toCtrl.Enable(trigger == TRIGGER_IDLE)
		self.daysCtrl.Enable(trigger in (TRIGGER_IDLE, TRIGGER_TIME))

	def _updateKeyControls(self) -> None:
		# Translators: shown when a workflow has no shortcut key or no global gesture.
		none = pgettext("shortcut or gesture", "None")
		self.shortcutDisplay.SetValue(display_shortcut(self._shortcut) or none)
		self.gestureDisplay.SetValue(display_gesture(self._gesture) or none)
		self.clearShortcutButton.Enable(bool(self._shortcut))
		self.clearGestureButton.Enable(bool(self._gesture))

	# -- shortcut and gesture -------------------------------------------------
	def _startCapture(self, interpret, onResult, takesCommands: bool) -> None:
		self._cancelCapture()
		self._capture = KeyCapture(self, interpret, onResult, takes_commands=takesCommands)
		self._capture.start()

	def _cancelCapture(self) -> None:
		if self._capture is not None:
			self._capture.cancel()
			self._capture = None

	def _onActivate(self, evt):
		if not evt.GetActive():
			self._cancelCapture()  # the next key press belongs to another window
		evt.Skip()

	def onDismissed(self) -> None:
		self._cancelCapture()

	def onChangeShortcut(self, evt):
		# Translators: spoken when the user is to press the new shortcut key of a workflow.
		announce(_("Press the key to use as the shortcut, or Escape to cancel."))
		self._startCapture(read_shortcut, self._onShortcutCaptured, takesCommands=False)

	def _onShortcutCaptured(self, result: Captured) -> None:
		if result.refusal:
			announce(result.refusal)
			return
		if result.value is None:
			# Translators: spoken when the user cancels choosing a new shortcut key.
			announce(_("Cancelled. The shortcut was not changed."))
			return
		self._shortcut = result.value
		self._updateKeyControls()
		# Translators: spoken when a shortcut key has been chosen. {key} is the key.
		announce(_("Shortcut set to {key}").format(key=display_shortcut(result.value)))

	def onClearShortcut(self, evt):
		self._shortcut = None
		# The button pressed is about to be disabled, which would leave focus nowhere.
		self.changeShortcutButton.SetFocus()
		self._updateKeyControls()
		# Translators: spoken when the user has removed a workflow's shortcut key.
		announce(_("Shortcut cleared"))

	def onChangeGesture(self, evt):
		# Translators: spoken when the user is to press the new global gesture of a workflow.
		announce(_("Press the gesture with its modifier keys, or Escape to cancel."))
		self._startCapture(read_gesture, self._onGestureCaptured, takesCommands=True)

	def _onGestureCaptured(self, result: Captured) -> None:
		if result.refusal:
			announce(result.refusal)
			return
		if result.value is None:
			# Translators: spoken when the user cancels choosing a new global gesture.
			announce(_("Cancelled. The global gesture was not changed."))
			return
		asked = False
		owner = self._gestureOwner(result.value)
		if owner is not None:
			if not self._confirmGestureOwner(result.value, owner):
				return
			asked = True
			self._reassignedGesture = result.value
		if result.command:
			if not self._confirmNvdaCommand(result):
				return
			asked = True
		self._gesture = result.value
		self._updateKeyControls()
		# A question that has just closed would cut off a message spoken at once.
		speak = announce_after_focus if asked else announce
		# Translators: spoken when a global gesture has been chosen.
		speak(_("Global gesture set to {gesture}").format(gesture=display_gesture(result.value)))

	def _confirmNvdaCommand(self, result: Captured) -> bool:
		return confirm(
			self,
			_(
				# Translators: asked when a new global gesture already runs an NVDA command. {command} describes it.
				"{gesture} already runs an NVDA command: {command}\n"
				"If you use it here, it will run this workflow instead. Use it anyway?"
			).format(gesture=display_gesture(result.value), command=result.command),
			# Translators: title of a question about a gesture that is already used.
			_("Gesture in use"),
		)

	def _confirmGestureOwner(self, gesture: str, owner: Workflow) -> bool:
		return confirm(
			self,
			# Translators: asked when a global gesture already belongs to another workflow. {other} is its name.
			_("{gesture} already runs the workflow {other}. Use it for this workflow instead?").format(
				gesture=display_gesture(gesture),
				other=display_name(owner.name),
			),
			# Translators: title of a question about a gesture that is already used.
			_("Gesture in use"),
		)

	def onClearGesture(self, evt):
		self._gesture = None
		self.changeGestureButton.SetFocus()
		self._updateKeyControls()
		# Translators: spoken when the user has removed a workflow's global gesture.
		announce(_("Global gesture cleared"))

	def _confirmShortcutOwners(self, owners: list) -> bool:
		names = [workflow_path(category, workflow) for category, workflow in owners]
		return confirm(
			self,
			ngettext(
				# Translators: asked when a shortcut key already belongs to other workflows. {others} are their
				# names, one per line.
				"The shortcut {key} already runs this workflow:\n{others}\n\n"
				"Use it for the workflow you are editing instead?",
				"The shortcut {key} already runs these workflows:\n{others}\n\n"
				"Use it for the workflow you are editing instead?",
				len(owners),
			).format(key=display_shortcut(self._shortcut), others=name_list(names)),
			# Translators: title of a question about a shortcut key that is already used.
			_("Shortcut in use"),
		)

	def _others(self):
		return (wf for _category, wf in self.store.iter_workflows() if wf is not self.workflow)

	def _gestureOwner(self, gesture: str) -> Optional[Workflow]:
		return next((wf for wf in self._others() if wf.gesture == gesture), None)

	# -- accepting ------------------------------------------------------------
	def _readTrigger(self) -> Optional[tuple]:
		"""The checked ``(type, params)`` of the trigger, or None after reporting an error."""
		trigger = self._trigger()
		params: dict = {}
		control = self.minutesCtrl
		try:
			if trigger == TRIGGER_PROFILE:
				params["profile"] = self.profileCtrl.GetValue().strip()
			if trigger in (TRIGGER_INTERVAL, TRIGGER_IDLE):
				params["minutes"] = check_minutes(control.GetValue())
			if trigger == TRIGGER_TIME:
				control = self.timeCtrl
				params["time"] = check_time(control.GetValue(), required=True)
			if trigger == TRIGGER_IDLE:
				control = self.fromCtrl
				params["from"] = check_time(control.GetValue())
				control = self.toCtrl
				params["to"] = check_time(control.GetValue())
				check_time_window(params["from"], params["to"])
			if trigger in (TRIGGER_IDLE, TRIGGER_TIME):
				control = self.daysCtrl
				params["days"] = check_days(control.GetValue())
		except FormError as e:
			self.reject(str(e), control)
			return None
		return trigger, params

	def onOk(self) -> bool:
		try:
			name = check_name(self.nameCtrl.GetValue())
		except FormError as e:
			return self.reject(str(e), self.nameCtrl)
		try:
			description = check_description(self.descriptionCtrl.GetValue())
		except FormError as e:
			return self.reject(str(e), self.descriptionCtrl)
		trigger = self._readTrigger()
		if trigger is None:
			return False
		enabled = self.enabledCheckBox.GetValue()

		shortcutOwners = []
		if enabled and self._shortcut:
			shortcutOwners = self.store.shortcut_owners(self.workflow, self._shortcut)
		if shortcutOwners and not self._confirmShortcutOwners(shortcutOwners):
			self.changeShortcutButton.SetFocus()
			return False
		gestureOwner = self._gestureOwner(self._gesture) if self._gesture else None
		if gestureOwner is not None and self._gesture != self._reassignedGesture:
			if not self._confirmGestureOwner(self._gesture, gestureOwner):
				self.changeGestureButton.SetFocus()
				return False

		# Everything is valid and agreed to; only now does any workflow change.
		for _category, owner in shortcutOwners:
			owner.shortcut = None
		if gestureOwner is not None:
			gestureOwner.gesture = None
		workflow = self.workflow
		workflow.name = name
		workflow.description = description
		workflow.enabled = enabled
		workflow.shortcut = self._shortcut
		workflow.gesture = self._gesture
		workflow.triggerType, workflow.triggerParams = trigger
		workflow.onStart = self._feedback(self._startList)
		workflow.onFinish = self._feedback(self._finishList)
		workflow.onFailure = self._failureOptions[self.failureChoice.GetSelection()][0]
		return True

	@staticmethod
	def _feedback(control) -> list:
		return [mode for i, mode in enumerate((FINISH_SPEAK, FINISH_BEEP)) if control.IsChecked(i)]


class InputDialog(EditorDialog):
	"""What a workflow starts with, and what it accepts."""

	helpSection = guide.WORKFLOW_INPUT

	def __init__(self, parent: wx.Window, workflow: Workflow):
		self.workflow = workflow
		# Translators: title of the dialog for what a workflow starts with: a text, files or folders.
		super().__init__(parent, _("Workflow input"))

	def makeContent(self, sHelper):
		sources = [
			# Translators: a choice of what a workflow starts with: nothing at all.
			([], _("Nothing")),
			# Translators: a choice of what a workflow starts with: the selected text, or the selected files or
			# folders in a file manager.
			([INPUT_SELECTION], _("Selection")),
			# Translators: a choice of what a workflow starts with.
			([INPUT_CLIPBOARD], _("Clipboard")),
			# Translators: a choice of what a workflow starts with: the clipboard if nothing suitable is selected.
			([INPUT_SELECTION, INPUT_CLIPBOARD], _("Selection, or clipboard")),
			# Translators: a choice of what a workflow starts with: the selection if nothing suitable is copied.
			([INPUT_CLIPBOARD, INPUT_SELECTION], _("Clipboard, or selection")),
		]
		self._chains = [chain for chain, _label in sources]
		self.sourceChoice = sHelper.addLabeledControl(
			# Translators: the label of the choice of where a workflow gets its input.
			_("&Start with"),
			wx.Choice,
			choices=[label for _chain, label in sources],
		)
		self.sourceChoice.SetSelection(self._chains.index(self.workflow.inputChain))
		self.sourceChoice.Bind(wx.EVT_CHOICE, lambda evt: self._updateControls())
		# Translators: a check box: the workflow can start with a text.
		self.textCheckBox = self._addCheckBox(sHelper, _("Accept &text"), ACCEPT_TEXT)
		# Translators: a check box: the workflow can start with the paths of files.
		self.filesCheckBox = self._addCheckBox(sHelper, _("Accept &files"), ACCEPT_FILES)
		self.filesCheckBox.Bind(wx.EVT_CHECKBOX, lambda evt: self._updateControls())
		self.extensionsCtrl = sHelper.addLabeledControl(
			# Translators: the label of a field for the types of files that a workflow accepts. The user types
			# extensions such as pdf, which are always in Latin letters.
			_("Allowed e&xtensions (such as pdf, jpg, blank = all files)"),
			wx.TextCtrl,
			value=join_list(self.workflow.inputExtensions),
		)
		# Translators: a check box: the workflow can start with the paths of folders.
		self.foldersCheckBox = self._addCheckBox(sHelper, _("Accept fol&ders"), ACCEPT_FOLDERS)
		self.requiredCheckBox = sHelper.addItem(
			# Translators: a check box: do not run the workflow if there is nothing that it accepts.
			wx.CheckBox(self.body, label=_("Do not run if it is &empty")),
		)
		self.requiredCheckBox.SetValue(self.workflow.inputRequired)
		self._updateControls()

	def _addCheckBox(self, sHelper, label: str, kind: str) -> wx.CheckBox:
		checkBox = sHelper.addItem(wx.CheckBox(self.body, label=label))
		checkBox.SetValue(kind in self.workflow.inputAccepts)
		return checkBox

	def initialFocus(self):
		return self.sourceChoice

	def _chain(self) -> list:
		return list(self._chains[self.sourceChoice.GetSelection()])

	def _updateControls(self) -> None:
		# Only disabled, not cleared: the user may just be passing "Nothing" in the list.
		hasInput = bool(self._chain())
		for control in (self.textCheckBox, self.filesCheckBox, self.foldersCheckBox, self.requiredCheckBox):
			control.Enable(hasInput)
		self.extensionsCtrl.Enable(hasInput and self.filesCheckBox.GetValue())

	def onOk(self) -> bool:
		chain = self._chain()
		boxes = {
			ACCEPT_TEXT: self.textCheckBox,
			ACCEPT_FILES: self.filesCheckBox,
			ACCEPT_FOLDERS: self.foldersCheckBox,
		}
		accepts = [kind for kind, box in boxes.items() if box.GetValue()] if chain else [ACCEPT_TEXT]
		if not accepts:
			# Translators: error when the user has checked neither text nor files nor folders.
			return self.reject(_("Check what the workflow accepts: text, files or folders."), self.textCheckBox)
		extensions = []
		if chain and ACCEPT_FILES in accepts:
			try:
				extensions = check_extensions(self.extensionsCtrl.GetValue())
			except FormError as e:
				return self.reject(str(e), self.extensionsCtrl)
		self.workflow.inputChain = chain
		self.workflow.inputAccepts = accepts
		self.workflow.inputExtensions = extensions
		self.workflow.inputRequired = bool(chain) and self.requiredCheckBox.GetValue()
		return True
