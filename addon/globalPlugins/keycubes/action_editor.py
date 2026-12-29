# -*- coding: UTF-8 -*-
# Keycubes - the dialog that edits one action.
#
# The upper part picks the action type; the lower part is rebuilt for every type from the
# fields it declares. The check box "More options" then shows the fields that few users need
# and the options every action shares (input, output, waiting, errors). Values live in an
# ActionDraft and in self._common, so that rebuilding the controls never loses or mixes them.

from __future__ import annotations

from dataclasses import dataclass, field as dataclass_field
from typing import Callable, Optional, Union

import wx
from gui import guiHelper
from logHandler import log

from . import guide, guide_dialog
from .action_draft import ActionDraft, is_suggested_name, suggest_output_name, takes_variables
from .actions.base import NVDA_COMMAND, Field, FormState, effective_state
from .actions.device_values import DEVICE_VALUES
from .actions.engine import FAILURE_VARIABLES, refused_meanwhile
from .actions.registry import get as get_action
from .command_dialog import NvdaCommandDialog
from .dialogs import (
	MULTILINE_STYLE,
	EditorDialog,
	SearchTree,
	add_browse_button,
	confirm,
	field_values,
	is_enter,
	literal_label,
	popup_menu,
	show_info,
	unify_access_keys,
)
from .form_checks import FormError, check_variable, clean_output_name, parse_count
from .model import ON_ERROR_CONTINUE, ON_ERROR_STOP, Action, Store, Workflow
from .nvda_commands import name_of
from .outline import (
	ACTION,
	WORKFLOW,
	Node,
	action_groups,
	action_types,
	actions_before,
	display_name,
	field_name,
	first_items,
	handles_failures,
	jumps_at,
	parent_of,
	place_name,
	produced_names,
	remembered_placeholders,
	reference_label,
	runs_meanwhile,
	search_words,
	unknown_option,
	walk_actions,
	workflow_options,
)
from .secret_store import SecretError, list_secrets
from .services import capability_of, service_options
from .translation import _, ngettext

_VARIABLE = "var"
_INPUT_MODES = ["none", "previous", "clipboard", _VARIABLE]
_OUTPUT_MODES = ["none", "clipboard", _VARIABLE]
_ON_ERROR_MODES = [ON_ERROR_STOP, ON_ERROR_CONTINUE]


class _UnavailableType:
	"""Stands in for an action type that is not registered, because the add-on that
	provides it is missing. It has no fields, and accepting the dialog with it selected
	changes nothing, so the action works again when its add-on returns."""

	def __init__(self, type_id: str):
		self.id = type_id
		self.displayName = type_id
		# Translators: the group of an action whose add-on is not installed.
		self.category = _("Unavailable")
		self.fields: list = []
		self.blocks: list = []
		self.supportsWait = self.supportsTimeout = self.consumesInput = self.producesOutput = False
		self.mainField = ""

	def form_state(self, values: dict) -> FormState:
		return FormState()


@dataclass
class _FieldControl:
	"""A control on screen for one field, and the value it was filled with."""

	field: Field
	control: wx.Window
	read: Callable
	initial: object = None
	#: The values of the other fields for which its suggestions were made.
	suggestedFor: Optional[dict] = None
	#: The button that fills in the control, if there is one.
	button: Optional[wx.Button] = None
	#: For a drop-down list: all of its ``(value, label)`` pairs, and the values it offers at the moment.
	options: list = dataclass_field(default_factory=list)
	offered: list = dataclass_field(default_factory=list)
	#: The value that was chosen last among those that were on offer, by all of these.
	lastChosen: dict = dataclass_field(default_factory=dict)

	def __post_init__(self):
		self.initial = self.read()

	def offer(self, allowed: Optional[list]) -> bool:
		"""Leave only the ``allowed`` choices in a drop-down list, or show all with None. Returns whether that
		has changed anything. What the user chose is selected again as soon as it is back: they may only be on
		their way through the list that decides what is allowed."""
		known = [value for value, _label in self.field.choices or []]
		# A stored value that this version does not know stays there, or it would change silently.
		options = [o for o in self.options if allowed is None or o[0] in allowed or o[0] not in known]
		values = [value for value, _label in options]
		if values == self.offered or not values:
			return False
		chosen = self.read()
		self.lastChosen[tuple(self.offered)] = chosen
		self.offered[:] = values
		self.control.Set([label for _value, label in options])
		chosen = self.lastChosen.get(tuple(values), chosen)
		self.control.SetSelection(values.index(chosen) if chosen in values else 0)
		return True


def _split_mode(raw: str) -> tuple:
	"""Split an inputFrom / outputTo value into ``(mode, variable name)``."""
	mode, colon, name = raw.partition(":")
	return (_VARIABLE, name) if colon and mode == _VARIABLE else (raw, "")


class ActionDialog(EditorDialog):
	# The button for help is the last one, after Cancel. So nobody has to pass it on the way to OK, and Shift+Tab leads
	# to it from the first control.
	dismissButtons = wx.OK | wx.CANCEL | wx.HELP

	def __init__(
		self,
		parent: wx.Window,
		action: Action,
		store: Store,
		workflow: Workflow,
		isNew: bool = False,
		origin: tuple = (None, None),
	):
		"""``origin`` is where the user was before the manager opened, from
		nvda_commands.origin(). It decides which NVDA commands can be chosen."""
		self.action = action
		self.store = store
		self.workflow = workflow
		self._isNew = isNew
		container = parent_of(store, Node(ACTION, action))
		if container is None:
			container = Node(WORKFLOW, workflow)
		types = action_types(container)
		self._type = next((t for t in types if t.id == action.type), None) or get_action(action.type)
		if self._type is None:
			self._type = _UnavailableType(action.type)
		if self._type not in types:
			types.append(self._type)
		# In a block for one type only, such as Questions, there is nothing to choose. Its items
		# are data, so they cannot fail either.
		self._isFixed = len(types) == 1
		# Not needed there either: a new question can only be in the item that is for questions.
		self._place = "" if self._isFixed else place_name(container, store)
		# The guide explains the items of such a block together with the action that holds them.
		self._holder = get_action(container.obj.type) if self._isFixed else None
		self._types = types
		#: Whether "Stop or go back" can find a menu or a repetition around the action.
		self._jumps = jumps_at(workflow, action)
		self._runsMeanwhile = runs_meanwhile(workflow, action)
		self._origin = origin
		self._draft = ActionDraft(self._type, action.params)
		self._common = {
			"input": action.inputFrom,
			"output": action.outputTo,
			"timeout": "" if action.timeoutMs is None else str(action.timeoutMs),
			"onError": action.onError,
		}
		# Type id -> whether the workflow waits for the action, as far as that differs from the default of the type.
		self._waits: dict = {} if action.waitUntilFinished is None else {action.type: action.waitUntilFinished}
		# None means "use the suggestion for the type"; a string is the user's own choice,
		# which may be empty.
		self._outputName: Optional[str] = None
		if not isNew and self._type.producesOutput and not is_suggested_name(action.outputName, action.type):
			self._outputName = action.outputName
		# Whether the user has checked or unchecked "More options"; None until then.
		self._wantsMore: Optional[bool] = None
		self._fields: dict = {}  # field name -> _FieldControl
		self._options: dict = {}  # option name -> control
		self._variableTarget: Union[wx.TextCtrl, wx.ComboBox, None] = None
		super().__init__(parent, self._title())
		self.Bind(wx.EVT_CHAR_HOOK, self._onCharHook)
		self.aboutButton.Bind(wx.EVT_BUTTON, lambda evt: self.onHelp())
		self._updateAbout()
		self.fitToScreen()

	def _title(self) -> str:
		if self._isNew and self._place:
			# Translators: title of the dialog for a new action that goes into another one, as in "New action in Repeat:
			# Announce message". {place} is the action, the choice in a menu or the block, such as Then, that it goes
			# into. {type} is the kind of action chosen in the dialog.
			return _("New action in {place}: {type}").format(place=self._place, type=self._type.displayName)
		if self._isNew:
			# Translators: title of the dialog for a new action. {type} is the kind of action chosen in it.
			return _("New action: {type}").format(type=self._type.displayName)
		# Translators: title of the dialog that edits an action. {type} is the kind of action chosen in it.
		return _("Edit action: {type}").format(type=self._type.displayName)

	# -- controls -------------------------------------------------------------
	def nameButtons(self) -> None:
		self.aboutButton = self.FindWindow(wx.ID_HELP)
		# Translators: a button in the editor of an action. It opens a window that explains the action. F1 is the key that
		# does the same.
		self.aboutButton.SetLabel(_("Hel&p (F1)"))

	def makeContent(self, sHelper):
		self._chooser: Optional[SearchTree] = None
		self.searchCtrl = self.typeTree = None
		if not self._isFixed:
			self._makeTypeChooser(sHelper)
		self.fieldsPanel = wx.Panel(self.body)
		sHelper.addItem(self.fieldsPanel, flag=wx.EXPAND)
		# Translators: a check box in the editor of an action. It shows the options that few users need.
		self.moreCheckBox = sHelper.addItem(wx.CheckBox(self.body, label=_("&More options")))
		self.moreCheckBox.Bind(wx.EVT_CHECKBOX, self._onMoreOptions)
		self.morePanel = wx.Panel(self.body)
		sHelper.addItem(self.morePanel, flag=wx.EXPAND)
		# Translators: a button that inserts a placeholder such as {clipboard} into a text field.
		self.insertVariableButton = wx.Button(self.body, label=_("Insert &variable..."))
		self.insertVariableButton.Bind(wx.EVT_BUTTON, self._onInsertVariable)
		sHelper.addItem(self.insertVariableButton)
		self._buildFields()

	def _makeTypeChooser(self, sHelper) -> None:
		groups = {
			group: [(action_type.displayName, action_type) for action_type in types]
			for group, types in action_groups(self._types).items()
		}
		self._chooser = SearchTree(
			sHelper,
			# Translators: the label of the field that filters the list of action types.
			_("&Search actions"),
			# Translators: the label of the tree of action types, grouped by category.
			_("Action &type"),
			groups,
			# Translators: spoken when no action type matches the search.
			_("No matching actions"),
			self._type,
			moreWords=search_words,
		)
		self._chooser.onChosen = self._onTypeChosen
		self.searchCtrl, self.typeTree = self._chooser.search, self._chooser.tree

	def enteredValues(self):
		# Without the search field and "More options", which change nothing.
		return self._type.id, field_values(self.fieldsPanel), field_values(self.morePanel)

	def initialFocus(self):
		if self._isNew and not self._isFixed:
			return self.searchCtrl
		first = next((f.control for f in self._fields.values() if self._isUsable(f.control)), None)
		return first or self.searchCtrl

	# -- Help about this action --------------------------------------------------------
	def _about(self) -> Optional[guide.Section]:
		return guide.about_action(self._type, self._holder)

	def _updateAbout(self) -> None:
		self.aboutButton.Enable(self._about() is not None)

	def onHelp(self) -> None:
		guide_dialog.show(self, self._about())

	# -- the type of action -----------------------------------------------------
	def _onTypeChosen(self) -> None:
		self._storeValues()
		self._type = self._chooser.chosen
		self.SetTitle(self._title())
		self._updateAbout()
		self._buildFields()
		self.fitToScreen()

	def _onCharHook(self, evt):
		"""Enter while choosing a type goes one step on: from the search field to the first
		match, then to the fields. Everywhere else wx does the right thing: a button is
		pressed, a multi-line field gets a new line, any other control accepts the dialog."""
		focus = wx.Window.FindFocus() if is_enter(evt) else None
		if focus is None or self._chooser is None:
			evt.Skip()
		elif self._chooser.onEnter(focus):
			pass
		elif focus is self.typeTree:
			self.typeTree.Navigate()
		else:
			evt.Skip()

	# -- values that outlive the controls -----------------------------------------
	def _storeValues(self) -> None:
		"""Read the controls back before they are destroyed or the dialog is accepted."""
		for shown in self._fields.values():
			value = shown.read()
			if value != shown.initial:
				self._draft.edit(self._type, shown.field, value)
				shown.initial = value
		if "input" in self._options:
			self._common["input"] = self._readMode("input", _INPUT_MODES)
		if "output" in self._options:
			self._common["output"] = self._readMode("output", _OUTPUT_MODES)
			name = self._options["outputName"].GetValue()
			if self._outputName is not None or name != self._suggestedOutputName():
				self._outputName = name
		if "wait" in self._options:
			self._waits[self._type.id] = self._options["wait"].GetValue()
		if "timeout" in self._options:
			self._common["timeout"] = self._options["timeout"].GetValue()
		if "onError" in self._options:
			self._common["onError"] = _ON_ERROR_MODES[self._options["onError"].GetSelection()]

	def _readMode(self, option: str, modes: list) -> str:
		mode = modes[self._options[option].GetSelection()]
		if mode != _VARIABLE:
			return mode
		return "%s:%s" % (_VARIABLE, self._options[option + "Variable"].GetValue().strip())

	def _suggestedOutputName(self) -> str:
		taken = (
			action.outputName
			for _category, workflow in self.store.iter_workflows()
			for action in walk_actions(workflow.actions)
			if action is not self.action and action.outputName
		)
		if not self._isNew and self._type.id == self.action.type:
			return self.action.outputName  # already suggested, and maybe already referred to
		return suggest_output_name(self._type, taken)

	# -- building the fields ------------------------------------------------------
	def _buildFields(self) -> None:
		self._variableTarget = None
		self._fields = {}
		self._options = {}
		self._fillPanel(self.fieldsPanel, self._makeOwnFields)
		self._fillPanel(self.morePanel, self._makeMoreOptions)
		# With the hidden controls, so that an access key does not change when they appear.
		unify_access_keys(self)
		self._showMoreOptions(self._usesMoreOptions() if self._wantsMore is None else self._wantsMore)
		self._updateEnabled()

	@staticmethod
	def _fillPanel(panel: wx.Panel, make: Callable) -> None:
		"""Replace the controls in ``panel`` with those that ``make(helper)`` adds."""
		panel.Freeze()
		try:
			panel.DestroyChildren()
			sizer = wx.BoxSizer(wx.VERTICAL)
			make(guiHelper.BoxSizerHelper(panel, sizer=sizer))
			panel.SetSizer(sizer, True)
			panel.Layout()  # nothing else does it if the panel keeps its size
		finally:
			panel.Thaw()

	def _makeOwnFields(self, helper) -> None:
		values = self._draft.values(self._type)
		for field in self._type.fields:
			if not field.more:
				self._makeField(helper, field, values[field.name])
		if self._type.supportsWait:
			self._makeWaitOption(helper)

	def _makeMoreOptions(self, helper) -> None:
		values = self._draft.values(self._type)
		for field in self._type.fields:
			if field.more:
				self._makeField(helper, field, values[field.name])
		if self._type.consumesInput:
			self._makeInputOptions(helper)
		if self._type.producesOutput:
			self._makeOutputOptions(helper)
		if self._type.supportsTimeout:
			self._makeTimeoutOption(helper)
		if not self._isFixed:
			self._makeErrorOption(helper)

	# -- More options -----------------------------------------------------------------
	def _usesMoreOptions(self) -> bool:
		"""Whether the action differs from the default in anything that belongs to "More options"."""
		values, common = self._draft.values(self._type), self._common
		# As text: a number may be stored as one or the other.
		changed = [str(values[f.name]) != str(f.default) for f in self._type.fields if f.more]
		if self._type.consumesInput:
			changed.append(common["input"] != "none")
		if self._type.producesOutput:
			changed += [common["output"] != "none", bool(self._outputName)]
		if self._type.supportsTimeout:
			changed.append(bool(common["timeout"]))
		if not self._isFixed:
			changed.append(common["onError"] != ON_ERROR_STOP)
		return any(changed)

	def _showMoreOptions(self, show: bool) -> None:
		hasOptions = bool(self.morePanel.GetChildren())
		self.moreCheckBox.Show(hasOptions)
		self.moreCheckBox.SetValue(show)
		self.morePanel.Show(hasOptions and show)

	def _onMoreOptions(self, evt) -> None:
		self._wantsMore = self.moreCheckBox.GetValue()
		self._showMoreOptions(self._wantsMore)
		self._updateEnabled()
		self.fitToScreen()

	def _isHidden(self, control: wx.Window) -> bool:
		return control.GetParent() is self.morePanel and not self.morePanel.IsShown()

	def _isUsable(self, control: wx.Window) -> bool:
		return control.IsEnabled() and not self._isHidden(control)

	def reject(self, message: str, control: wx.Window) -> bool:
		if self._isHidden(control):
			# The user could not get to what the message is about.
			self._showMoreOptions(True)
			self._updateEnabled()
			self.fitToScreen()
		return super().reject(message, control)

	def _makeErrorOption(self, helper) -> None:
		self._options["onError"] = helper.addLabeledControl(
			# Translators: the label of the choice of what happens when an action fails.
			_("On &error"),
			wx.Choice,
			choices=[
				# Translators: a choice of what happens when an action fails.
				_("Stop the workflow"),
				# Translators: a choice of what happens when an action fails.
				_("Continue to next action"),
			],
		)
		self._options["onError"].SetSelection(_ON_ERROR_MODES.index(self._common["onError"]))

	def _fieldLabel(self, field: Field) -> str:
		if field.name != self._type.mainField:
			return field.label
		# Translators: the label of the main field of an action, such as "Message (blank = previous result)". If the
		# user leaves it blank, the action works on the result of the action before it.
		return _("{label} (blank = previous result)").format(label=field.label)

	def _makeModeOption(self, helper, option: str, label: str, modes: list, labels: list) -> None:
		"""A choice of where data comes from or goes to, plus the name of the variable."""
		mode, variable = _split_mode(self._common[option])
		choice = helper.addLabeledControl(label, wx.Choice, choices=labels)
		choice.SetSelection(modes.index(mode) if mode in modes else 0)
		choice.Bind(wx.EVT_CHOICE, self._updateEnabled)
		self._options[option] = choice
		if option == "input":
			# Translators: the label of the name of the variable an action reads its input from.
			variableLabel = _("Input varia&ble name")
		else:
			# Translators: the label of the name of the variable an action stores its output in.
			variableLabel = _("Output va&riable name")
		control = helper.addLabeledControl(variableLabel, wx.TextCtrl)
		control.SetValue(variable)
		self._options[option + "Variable"] = control

	def _makeInputOptions(self, helper) -> None:
		labels = [
			# Translators: a choice of where an action gets its input from: nowhere.
			_("None"),
			# Translators: a choice of where an action gets its input from: the result of the action before it.
			_("Previous result"),
			# Translators: a choice of where an action gets its input from.
			_("Clipboard"),
			# Translators: a choice of where an action gets its input from.
			_("Variable"),
		]
		# Translators: the label of the choice of where an action gets its input from.
		self._makeModeOption(helper, "input", _("&Input from"), _INPUT_MODES, labels)

	def _makeOutputOptions(self, helper) -> None:
		labels = [
			# Translators: a choice of where an action sends its output: nowhere.
			_("None"),
			# Translators: a choice of where an action sends its output.
			_("Clipboard"),
			# Translators: a choice of where an action sends its output.
			_("Variable"),
		]
		# Translators: the label of the choice of where an action sends its output.
		self._makeModeOption(helper, "output", _("&Output to"), _OUTPUT_MODES, labels)
		# Translators: the label of the name later actions use, in braces, to refer to an action's output.
		control = helper.addLabeledControl(_("Output &name (for later actions)"), wx.TextCtrl, size=(250, -1))
		name = self._outputName
		control.SetValue(self._suggestedOutputName() if name is None else name)
		self._options["outputName"] = control

	def _makeWaitOption(self, helper) -> None:
		# Translators: a check box: whether the workflow waits until what an action has started is done, such as a script,
		# a sound or a message that NVDA speaks, or until the window that it has opened is closed.
		wait = helper.addItem(wx.CheckBox(self.fieldsPanel, label=_("&Wait until this is done")))
		wait.SetValue(self._waits.get(self._type.id, self._type.waitsByDefault))
		wait.Bind(wx.EVT_CHECKBOX, self._updateEnabled)
		self._options["wait"] = wait

	def _makeTimeoutOption(self, helper) -> None:
		# Translators: the label of the longest time to wait for an action, in milliseconds.
		timeout = helper.addLabeledControl(_("Time&out (ms, blank = default)"), wx.TextCtrl)
		timeout.SetValue(self._common["timeout"])
		self._options["timeout"] = timeout

	def _makeField(self, helper, field: Field, value) -> None:
		panel = self.morePanel if field.more else self.fieldsPanel
		label = self._fieldLabel(field)
		if field.kind == "bool":
			control = helper.addItem(wx.CheckBox(panel, label=label))
			control.SetValue(bool(value))
			control.Bind(wx.EVT_CHECKBOX, self._updateEnabled)
			self._fields[field.name] = _FieldControl(field, control, control.GetValue)
			return
		if field.kind in ("choice", "workflow", "category") or capability_of(field.kind):
			options = self._optionsFor(field, value)
			control = helper.addLabeledControl(label, wx.Choice, choices=[text for _value, text in options])
			ids = [option for option, _text in options]
			# Only an empty value of a plain choice is not listed; its first option applies.
			control.SetSelection(ids.index(value) if value in ids or not ids else 0)
			control.Bind(wx.EVT_CHOICE, self._updateEnabled)
			self._fields[field.name] = _FieldControl(
				field, control, lambda: self._chosen(control, ids), options=options, offered=ids
			)
			return
		if field.kind == NVDA_COMMAND:
			self._makeCommandField(helper, field, value)
			return
		if field.kind == "multiline":
			size = (450, 90)
			style = MULTILINE_STYLE
		else:
			size = (100 if field.kind == "int" else 450, -1)
			style = 0
		if field.kind == "text" and field.suggestions:
			control = helper.addLabeledControl(label, wx.ComboBox, style=wx.CB_DROPDOWN, size=size)
			control.Bind(wx.EVT_COMBOBOX, self._updateEnabled)
			control.Bind(wx.EVT_SET_FOCUS, lambda evt: self._onSuggestionsFocus(evt, field.name))
		else:
			control = helper.addLabeledControl(label, wx.TextCtrl, style=style, size=size)
		control.SetValue("" if value is None else str(value))
		control.Bind(wx.EVT_TEXT, self._updateEnabled)
		if takes_variables(field):
			control.Bind(wx.EVT_SET_FOCUS, self._onTextFocus)
		self._fields[field.name] = _FieldControl(field, control, control.GetValue)
		if field.kind == "path":
			self._fields[field.name].button = add_browse_button(helper, control, field_name(field.label), field.pathMode)

	def _makeCommandField(self, helper, field: Field, value) -> None:
		"""The name of the chosen command, which can only be read, and a button to choose one."""
		chosen = {"value": str(value or "")}
		control = helper.addLabeledControl(field.label, wx.TextCtrl, style=wx.TE_READONLY, size=(450, -1))
		control.SetValue(name_of(chosen["value"]))
		self._fields[field.name] = _FieldControl(field, control, lambda: chosen["value"])
		# Translators: a button to choose an NVDA command from a list.
		button = helper.addItem(wx.Button(control.GetParent(), label=_("C&hoose a command...")))
		self._fields[field.name].button = button

		def choose(evt):
			dialog = NvdaCommandDialog(self, chosen["value"], self._origin)
			if dialog.run():
				chosen["value"] = str(dialog.command)
				control.SetValue(dialog.command.name)
				control.SetFocus()  # NVDA reads the new name
				self._updateEnabled()

		button.Bind(wx.EVT_BUTTON, choose)

	def _suggestions(self, field: Field, values: Optional[dict] = None) -> list:
		"""What the action offers for a field, given the values on screen or the stored ones."""
		if not field.suggestions:
			return []
		values = values or dict(self._draft.values(self._type))
		live = getattr(self._type, "_suggestions_from", None)
		try:
			if live is not None:
				# The services in the manager may not be saved yet, and their models arrive later.
				return list(live(self.store, field.name, values, lambda: self._onSuggestionsReady(field.name)))
			return list(self._type.suggestions(field.name, values))
		except Exception:
			# suggestions() may come from another add-on; the user can still type.
			log.error("Keycubes: suggestions failed for %r" % self._type.id, exc_info=True)
			return []

	def _onSuggestionsFocus(self, evt, name: str) -> None:
		"""Fill the list of a combo box, unless it is up to date. Only when the user gets there:
		some lists take a while, such as the voices of a synthesizer."""
		evt.Skip()
		self._fillSuggestions(name)

	def _onSuggestionsReady(self, name: str) -> None:
		"""Called later, so the dialog may be closed or show another type of action by now."""
		if self and name in self._fields:
			self._fields[name].suggestedFor = None
			if wx.Window.FindFocus() is self._fields[name].control:
				self._fillSuggestions(name)

	def _fillSuggestions(self, name: str) -> None:
		shown = self._fields[name]
		values = self._valuesOnScreen()
		others = {other: value for other, value in values.items() if other != name}
		if others == shown.suggestedFor:
			return
		shown.suggestedFor = others
		items = [str(item) for item in self._suggestions(shown.field, values)]
		control = shown.control
		if items == control.GetItems():
			return
		text = control.GetValue()
		if control.GetCount():
			control.Clear()  # also the text
		control.Append(items)
		if text in items:
			control.SetSelection(items.index(text))  # so that the arrow keys go on from there
		elif control.GetValue() != text:
			control.ChangeValue(text)

	@staticmethod
	def _chosen(control: wx.Choice, ids: list) -> str:
		index = control.GetSelection()
		return ids[index] if index != wx.NOT_FOUND else ""

	def _optionsFor(self, field: Field, value) -> list:
		"""The ``(value, label)`` pairs of a drop-down field.

		A stored value that is not on offer, such as the id of a deleted workflow, gets an
		entry of its own. Selecting something else instead would silently change what the
		action does.
		"""
		if capability_of(field.kind):
			return service_options(self.store, capability_of(field.kind), value)
		if field.kind == "choice":
			options = self._suggestions(field) or list(field.choices or [])
			missing = unknown_option(value)
		elif field.kind == WORKFLOW:
			options = workflow_options(self.store, value, self._chooseOne(), exclude=self.workflow)
			return options if not value else [option for option in options if option[0]]
		else:
			options = [(category.id, display_name(category.name)) for category in self.store.categories]
			missing = reference_label(self.store, field.kind, value)
		if value in [option for option, _label in options]:
			return options
		if value:
			return [(value, missing)] + options
		if field.kind == "choice":
			return options
		return [("", self._chooseOne())] + options

	@staticmethod
	def _chooseOne() -> str:
		# Translators: the first entry of a drop-down list, while the user has not chosen anything yet.
		return _("(choose one)")

	# -- which controls apply -------------------------------------------------------
	def _valuesOnScreen(self) -> dict:
		"""The values as the methods of an action get them."""
		values = {name: shown.read() for name, shown in self._fields.items()}
		values["inputFrom"] = self._readMode("input", _INPUT_MODES) if "input" in self._options else "none"
		values["outputTo"] = self._readMode("output", _OUTPUT_MODES) if "output" in self._options else "none"
		values["waitUntilFinished"] = self._options["wait"].GetValue() if "wait" in self._options else True
		values["jumps"] = self._jumps
		return values

	def _formState(self) -> FormState:
		"""What applies to the values on screen."""
		values = self._valuesOnScreen()
		try:
			state = effective_state(self._type, values)
			disabled, literal, choices = set(state.disabled), set(state.literal), dict(state.choices)
		except Exception:
			# form_state() may come from another add-on; without it everything stays usable.
			log.error("Keycubes: form_state failed for %r" % self._type.id, exc_info=True)
			disabled, literal, choices = set(), set(), {}
		if not values["waitUntilFinished"] and "waitUntilFinished" not in disabled:
			# An action nobody waits for cannot time out or hand over its output.
			disabled |= {"timeout", "outputTo"}
		return FormState(disabled, literal, choices)

	def _updateEnabled(self, evt=None) -> None:
		state = self._formState()
		if any([shown.offer(state.choices.get(name)) for name, shown in self._fields.items() if shown.options]):
			state = self._formState()  # another choice can make other fields apply
		disabled = state.disabled
		for name, shown in self._fields.items():
			shown.control.Enable(name not in disabled)
			if shown.button is not None:
				shown.button.Enable(name not in disabled)
		for option, envelope, modes in (
			("input", "inputFrom", _INPUT_MODES),
			("output", "outputTo", _OUTPUT_MODES),
		):
			if option in self._options:
				enabled = envelope not in disabled
				usesVariable = modes[self._options[option].GetSelection()] == _VARIABLE
				self._options[option].Enable(enabled)
				self._options[option + "Variable"].Enable(enabled and usesVariable)
		if "outputName" in self._options:
			self._options["outputName"].Enable("outputTo" not in disabled)
		if "timeout" in self._options:
			self._options["timeout"].Enable("timeout" not in disabled)
		if "wait" in self._options:
			self._options["wait"].Enable("waitUntilFinished" not in disabled)
		takers = [
			shown.control
			for name, shown in self._fields.items()
			if takes_variables(shown.field) and name not in state.literal
		]
		#: The text fields that can hold placeholders at the moment.
		self._variableTargets = [control for control in takers if self._isUsable(control)]
		# Enabled as long as another choice in the form could make a field usable: pressing it explains.
		self.insertVariableButton.Enable(any(not self._isHidden(control) for control in takers))

	# -- Insert variable ----------------------------------------------------------------
	def _onTextFocus(self, evt):
		self._variableTarget = evt.GetEventObject()
		evt.Skip()

	def _insertionTarget(self) -> Union[wx.TextCtrl, wx.ComboBox, None]:
		"""The text field last in focus, or else the first one that can be used."""
		if self._variableTarget in self._variableTargets:
			return self._variableTarget
		return next(iter(self._variableTargets), None)

	@staticmethod
	def _secretVariables() -> list:
		"""The secrets as ``(label, placeholder name)`` pairs."""
		try:
			return [(secret.name, "secret:" + secret.name) for secret in list_secrets()]
		except SecretError:
			# The other variables can still be inserted.
			log.error("Keycubes: could not list the secrets", exc_info=True)
			return []

	def _variableGroups(self) -> list:
		"""The placeholders that mean something at this point of the workflow, as
		``[(group label, [(label, name), ...]), ...]``."""
		earlier = actions_before(self.workflow, self.action)
		# Translators: a placeholder: what the workflow started with.
		pipeline = [(_("Workflow input"), "shortcutInput")]
		if earlier:
			# Translators: a placeholder: the result of the action before this one.
			pipeline.append((_("Previous result"), "previous"))
		if self._runsMeanwhile:
			# Translators: a placeholder: what the block Do is doing at the moment, such as "Download file, 40 percent". For
			# the actions in the block Meanwhile of the action "Do something meanwhile".
			pipeline.append((_("Progress of Do"), "progress"))
		names = dict.fromkeys(name for action in earlier for name in produced_names(action))
		remembered = [pair for pair in remembered_placeholders(self.store, self.workflow) if pair[1] not in names]
		failure = []
		if handles_failures(self.store, self.workflow):
			labels = (
				# Translators: a placeholder: the name of the workflow that failed.
				_("Workflow that failed"),
				# Translators: a placeholder: the name of the action that failed.
				_("Action that failed"),
				# Translators: a placeholder: the error message of the action that failed.
				_("Error message"),
			)
			failure = list(zip(labels, FAILURE_VARIABLES, strict=True))
		groups = [
			# Translators: a group of placeholders: data passed along the workflow.
			(_("Pipeline"), pipeline),
			# Translators: a group of placeholders: named results of earlier actions.
			(_("Action outputs"), [(name, name) for name in names]),
			# Translators: a group of placeholders: variables that workflows have remembered from an earlier run.
			(_("Remembered variables"), remembered),
			# Translators: a group of placeholders, in a workflow that runs when another one fails.
			(_("Failure"), failure),
			# Translators: a group of placeholders: passwords and keys that workflows can use by name.
			(_("Secrets"), self._secretVariables()),
			(
				# Translators: a group of placeholders: what the user is working with.
				_("Context"),
				[
					# Translators: a placeholder: the text on the clipboard.
					(_("Clipboard"), "clipboard"),
					# Translators: a placeholder: the text selected when the workflow started.
					(_("Selected text"), "selectedText"),
					# Translators: a placeholder: the name of the app that had focus.
					(_("Focused app"), "focusedApp"),
					# Translators: a placeholder: the title of the window that had focus.
					(_("Window title"), "windowTitle"),
				],
			),
			(
				# Translators: a group of placeholders.
				_("Date and time"),
				[
					# Translators: a placeholder: today's date.
					(_("Date"), "date"),
					# Translators: a placeholder: the current time.
					(_("Time"), "time"),
				],
			),
			(
				# Translators: a group of placeholders.
				_("System"),
				[
					# Translators: a placeholder: the battery percentage.
					(_("Battery"), "battery"),
					*((value.label, name) for name, value in DEVICE_VALUES.items()),
				],
			),
		]
		return [group for group in groups if group[1]]

	def _onInsertVariable(self, evt):
		target = self._insertionTarget()
		if target is None:
			show_info(
				self,
				# Translators: shown when a variable cannot be inserted because no text field is usable.
				_("None of the text fields can be used with the current options."),
				# Translators: title of a message about inserting a variable.
				_("Insert variable"),
			)
			return
		menu = wx.Menu()
		names: dict = {}
		for groupLabel, variables in self._variableGroups():
			submenu = wx.Menu()
			for label, name in variables:
				text = label if label == name else "%s  {%s}" % (label, name)
				names[submenu.Append(wx.ID_ANY, literal_label(text)).GetId()] = name
			menu.AppendSubMenu(submenu, literal_label(groupLabel))
		button = self.insertVariableButton
		name = names.get(popup_menu(button, menu, wx.Point(0, button.GetSize().height)))
		menu.Destroy()
		if name is None:
			return
		# Tabbing into a field selects all of its text, and WriteText replaces a selection,
		# so collapse it to its end first. GetSelection of a combo box is about its list.
		isCombo = isinstance(target, wx.ComboBox)
		target.SetInsertionPoint((target.GetTextSelection() if isCombo else target.GetSelection())[1])
		target.WriteText("{%s}" % name)
		caret = target.GetInsertionPoint()
		target.SetFocus()
		target.SetInsertionPoint(caret)

	# -- accepting ------------------------------------------------------------------------
	def _readField(self, shown: _FieldControl):
		"""The checked value of a field. Raises FormError."""
		field = shown.field
		value = shown.read()
		if field.kind == "bool":
			return value
		if field.kind == "int":
			text = value.strip()
			if not text and field.optional:
				return field.default if field.default != "" else 0
			try:
				return int(text)
			except ValueError:
				raise FormError(
					# Translators: error when a field needs a number. {field} is the label of the field.
					_("{field}: type a whole number.").format(field=field_name(field.label)),
				) from None
		if field.kind == "count":
			count = parse_count(value)
			if count is None:
				raise FormError(
					# Translators: error when a field needs a number, and has neither that nor a variable in braces.
					# {field} is the label of the field.
					_("{field}: type a whole number of 0 or more, or insert a variable.").format(
						field=field_name(field.label)
					),
				)
			return count
		# A blank main field is not empty: it stands for the previous result.
		if not field.optional and not value.strip() and not (field.name == self._type.mainField and not value):
			if isinstance(shown.control, wx.Choice):
				# Translators: error when nothing is chosen in a required list. {field} is the label of the list.
				raise FormError(_("{field}: choose an item from the list.").format(field=field_name(field.label)))
			# Translators: error when a required field is empty. {field} is the label of the field.
			raise FormError(_("{field}: this field cannot be empty.").format(field=field_name(field.label)))
		return value

	def _readParams(self, disabled: set) -> Optional[dict]:
		"""The checked params, or None after reporting an error."""
		params = {}
		for name, shown in self._fields.items():
			try:
				params[name] = self._readField(shown)
			except FormError as e:
				if name not in disabled:
					self.reject(str(e), shown.control)
					return None
				# The field does not apply and cannot be corrected, so it must not block OK.
				params[name] = shown.field.default
		return params

	def _checkVariables(self) -> bool:
		for option in ("input", "output"):
			control = self._options.get(option + "Variable")
			if control is not None and control.IsEnabled():
				try:
					check_variable(control.GetValue())
				except FormError as e:
					return self.reject(str(e), control)
		return True

	def _readTimeout(self) -> tuple:
		"""``(ok, milliseconds or None)``."""
		text = self._common["timeout"].strip() if self._type.supportsTimeout else ""
		if not text:
			return True, None
		try:
			timeout = int(text)
		except ValueError:
			timeout = 0
		if timeout > 0:
			return True, timeout
		if not self._options["timeout"].IsEnabled():
			return True, None
		self.reject(
			# Translators: error when the longest time to wait for an action is not valid.
			_("The timeout must be a whole number of milliseconds greater than 0, or blank."),
			self._options["timeout"],
		)
		return False, None

	def _confirmLostBlocks(self) -> Optional[dict]:
		"""The nested actions to keep, or None if the user does not want to lose any."""
		slots = {slot for slot, _label in self._type.blocks or []}
		kept = {slot: nested for slot, nested in self.action.children.items() if slot in slots}
		lost = [nested for slot, nested in self.action.children.items() if slot not in slots]
		count = sum(1 for nested in lost for _action in walk_actions(nested))
		if count and not confirm(
			self,
			ngettext(
				# Translators: asked when a new action type has no place for the actions nested in the old one.
				"Changing the type to {type} deletes the {n} action nested in this one. Do you want to continue?",
				"Changing the type to {type} deletes the {n} actions nested in this one. Do you want to continue?",
				count,
			).format(type=self._type.displayName, n=count),
			# Translators: title of a question about deleting nested actions.
			_("Nested actions"),
		):
			return None
		return kept

	def _takesFocus(self, params: dict) -> bool:
		try:
			return self._type.takes_focus(params)
		except Exception:
			# The action may come from another add-on. The engine asks again when the workflow runs.
			log.error("Keycubes: takes_focus failed for %r" % self._type.id, exc_info=True)
			return False

	def onOk(self) -> bool:
		if isinstance(self._type, _UnavailableType):
			return True
		self._storeValues()
		params = self._readParams(self._formState().disabled)
		if params is None or not self._checkVariables():
			return False
		if self._runsMeanwhile and self._takesFocus(params):
			return self.reject(refused_meanwhile(), self.typeTree or self.moreCheckBox)
		ok, timeout = self._readTimeout()
		if not ok:
			return False
		action = self.action
		children = action.children
		if self._type.id != action.type:
			children = self._confirmLostBlocks()
			if children is None:
				self.typeTree.SetFocus()
				return False
		if self._isNew or self._type.id != action.type:
			children = {**first_items(self._type), **{slot: nested for slot, nested in children.items() if nested}}
		outputName = clean_output_name(self._options["outputName"].GetValue()) if self._type.producesOutput else ""
		action.type = self._type.id
		action.params = params
		action.children = children
		action.inputFrom = self._common["input"] if self._type.consumesInput else "none"
		action.outputTo = self._common["output"] if self._type.producesOutput else "none"
		action.outputName = outputName
		action.waitUntilFinished = self._waits[self._type.id] if self._type.supportsWait else None
		action.timeoutMs = timeout
		action.onError = self._common["onError"]
		return True
