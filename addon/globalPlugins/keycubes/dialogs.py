# -*- coding: UTF-8 -*-
# Keycubes - building blocks shared by the manager and its editors.
#
# Every modal window the manager opens goes through show_modal / popup_menu / the message
# helpers below. They count how deep the nesting is, because the plugin can be terminated
# (NVDA+Control+F3) while any of them is open: destroying the manager underneath a running
# modal loop crashes, so close_when_idle() first lets the open windows return one by one.

from __future__ import annotations

import os
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Any, Callable, Collection, Optional, Sequence

import core
import ui
import wx
from gui import guiHelper, nvdaControls
from gui.message import DefaultButton, DefaultButtonSet, DialogType, MessageDialog, ReturnCode
from logHandler import log
from wx.lib.scrolledpanel import ScrolledPanel

from . import focus_settling
from .access_keys import make_unique
from .actions.base import PATH_FOLDER, PATH_SAVE
from .outline import MAX_NAMES, name_list, search_groups, search_key
from .translation import _

# How often to look whether the open modal windows have returned.
_CLOSE_POLL_MS = 30

# Pixels per step of a dialog's scroll bars.
_SCROLL_STEP = 10

# Where an explanation in a dialog wraps.
_TEXT_WIDTH = 500

_modal_depth = 0
_closing = False


# ---------------------------------------------------------------------------
# Speech
# ---------------------------------------------------------------------------
def announce(text: str) -> None:
	"""Report the result of a command that leaves focus where it is."""
	ui.message(text)


def announce_after_focus(text: str, closing: Optional[wx.Window] = None) -> None:
	"""Report the result of a command that also moves focus or closes a dialog. NVDA says it as soon
	as it has noticed the focus, and before it reads the window. ``closing`` is a window that is
	still on its way out."""
	# From here, because after a reload of the plugins the message still has to be spoken.
	from speech.priorities import Spri

	focus_settling.when_settled(lambda: ui.message(text, speechPriority=Spri.NOW), closing)


# ---------------------------------------------------------------------------
# Modal windows
# ---------------------------------------------------------------------------
def nvda_is_exiting() -> bool:
	return bool(core._hasShutdownBeenTriggered)


@contextmanager
def _modal():
	global _modal_depth
	_modal_depth += 1
	try:
		yield
	finally:
		_modal_depth -= 1


def show_modal(dialog: wx.Dialog) -> int:
	"""Show a dialog and return its result; wx.ID_CANCEL if the plugin is closing."""
	if _closing or nvda_is_exiting():
		return wx.ID_CANCEL
	with _modal():
		return dialog.ShowModal()


def popup_menu(window: wx.Window, menu: wx.Menu, position: wx.Point) -> int:
	"""Show a menu and return the id of the chosen item, or wx.ID_NONE."""
	if _closing:
		return wx.ID_NONE
	with _modal():
		return window.GetPopupMenuSelectionFromUser(menu, position)


def _show_message(parent, message: str, title: str, kind: DialogType, buttons) -> int:
	return show_modal(MessageDialog(parent, message, title, kind, buttons=buttons))


def show_error(parent: wx.Window, message: str) -> None:
	# Translators: the title of an error message.
	_show_message(parent, message, _("Error"), DialogType.ERROR, (DefaultButton.OK,))


def show_info(parent: wx.Window, message: str, title: str) -> None:
	_show_message(parent, message, title, DialogType.STANDARD, (DefaultButton.OK,))


def confirm(parent: wx.Window, message: str, title: str) -> bool:
	"""Ask about something that loses or takes over data. No is the default, and Escape
	also means No."""
	no = DefaultButton.NO.value._replace(defaultFocus=True, fallbackAction=True)
	answer = _show_message(parent, message, title, DialogType.WARNING, (DefaultButton.YES, no))
	return answer == ReturnCode.YES


def _yes_first() -> object:
	return DefaultButton.YES.value._replace(defaultFocus=True)


def offer(parent: wx.Window, message: str, title: str) -> bool:
	"""Suggest something harmless. Yes is the default, and Escape means No."""
	no = DefaultButton.NO.value._replace(fallbackAction=True)
	return _show_message(parent, message, title, DialogType.STANDARD, (_yes_first(), no)) == ReturnCode.YES


def ask(parent: wx.Window, message: str, title: str) -> Optional[bool]:
	"""Ask how to go on with a command. Returns True or False for Yes (the default) or
	No, and None if the user cancels the command."""
	buttons = (_yes_first(), DefaultButton.NO, DefaultButton.CANCEL)
	answer = _show_message(parent, message, title, DialogType.STANDARD, buttons)
	return {ReturnCode.YES: True, ReturnCode.NO: False}.get(answer)


def ask_to_save(parent: wx.Window, message: str, title: str) -> Optional[bool]:
	"""Offer Save, Don't save and Cancel. Returns True, False or None respectively."""
	answer = _show_message(parent, message, title, DialogType.WARNING, DefaultButtonSet.SAVE_NO_CANCEL)
	return {ReturnCode.SAVE: True, ReturnCode.NO: False}.get(answer)


def _is_inside(window: wx.Window, ancestor: wx.Window) -> bool:
	while window is not None and window is not ancestor:
		window = window.GetParent()
	return window is not None


def close_when_idle(dialog: wx.Dialog) -> None:
	"""Destroy ``dialog`` as soon as nothing it opened is still on screen.

	Modal windows are ended from the innermost out, as if the user had cancelled them. A
	file picker or menu belongs to Windows and has to be closed by the user first.
	"""
	global _closing
	_closing = True
	if not dialog:
		return
	modal = [
		window
		for window in wx.GetTopLevelWindows()
		if isinstance(window, wx.Dialog) and window.IsModal() and _is_inside(window, dialog)
	]
	if modal:
		# Not EndModal: NVDA's message dialogs would stay in NVDA's list of open dialogs,
		# which keeps it from exiting. A plain wx dialog treats Close as Cancel.
		modal[-1].Close(True)  # wx lists windows in the order they were opened
	if _modal_depth:
		wx.CallLater(_CLOSE_POLL_MS, close_when_idle, dialog)
	else:
		dialog.DestroyLater()


# ---------------------------------------------------------------------------
# Controls
# ---------------------------------------------------------------------------
#: A plain multi-line control breaks Arabic words in the middle when it wraps.
MULTILINE_STYLE = wx.TE_MULTILINE | wx.TE_RICH2

TREE_STYLE = (
	wx.TR_HAS_BUTTONS | wx.TR_HIDE_ROOT | wx.TR_LINES_AT_ROOT | wx.TR_SINGLE | wx.TR_FULL_ROW_HIGHLIGHT
)


def empty_tree(tree: wx.TreeCtrl) -> None:
	"""Remove all items. Without a selection: Windows would move it from item to item as they go, and
	take the focus to the tree with it, away from a field the user is typing in."""
	tree.Unselect()
	tree.DeleteAllItems()


class SearchTree:
	"""A search field above a tree of items in groups. The tree shows only what matches.

	An item can be in several groups. A search then shows it once, in the last group that matches.
	"""

	def __init__(
		self,
		sHelper: guiHelper.BoxSizerHelper,
		searchLabel: str,
		treeLabel: str,
		groups: dict,
		noMatch: str,
		chosen: Any = None,
		size: tuple = (450, 160),
		moreWords: Callable = lambda item: "",
	):
		"""``groups`` is ``{group label: [(item label, item), ...]}``, ``noMatch`` is what to say
		when nothing matches, and ``chosen`` is the item to select at first. ``moreWords(item)`` are
		words that nobody sees, by which the search finds an item too."""
		self._groups = groups
		self._moreWords = moreWords
		self._best: Optional[wx.TreeItemId] = None  # the match that fits best, during a search
		self._noMatch = noMatch
		self._filling = False
		#: The item chosen last. Filtering does not change it, even if it is not among the matches.
		self.chosen = chosen
		#: Called without arguments after the user has chosen another item.
		self.onChosen: Callable = lambda: None
		self.search = sHelper.addLabeledControl(searchLabel, wx.TextCtrl, size=(300, -1))
		self.search.Bind(wx.EVT_TEXT, lambda evt: self._fill())
		self.tree = sHelper.addLabeledControl(treeLabel, wx.TreeCtrl, size=size, style=TREE_STYLE)
		self._fill()
		self.tree.Bind(wx.EVT_TREE_SEL_CHANGED, self._onSelection)

	def _fill(self) -> None:
		"""Show the items that match every word of the search."""
		words = search_key(self.search.GetValue()).split()
		groups, best = search_groups(self._groups, words, self._moreWords)
		tree = self.tree
		self._filling = True
		try:
			empty_tree(tree)
			root = tree.AddRoot("")
			selected = self._best = None
			for group, shown in groups:
				groupItem = tree.AppendItem(root, group)
				for label, item in shown:
					treeItem = tree.AppendItem(groupItem, label, data=item)
					if selected is None and item == self.chosen:
						selected = treeItem
					if words and item is best:
						self._best = treeItem
				if words:
					tree.Expand(groupItem)
			if selected is not None:
				tree.SelectItem(selected)
				tree.EnsureVisible(selected)
		finally:
			self._filling = False

	def _onSelection(self, evt) -> None:
		# wx also sends this while the tree is being destroyed.
		if self._filling or not self.tree or self.tree.GetTopLevelParent().IsBeingDeleted():
			return
		item = evt.GetItem()
		data = self.tree.GetItemData(item) if item.IsOk() else None
		if data is not None and data != self.chosen:  # neither a group nor the same item
			self.chosen = data
			self.onChosen()

	def onEnter(self, focus: Optional[wx.Window]) -> bool:
		"""Handle Enter in the search field, which goes to the best match, and on a group, which
		opens or closes. Returns False if ``focus`` is on an item or somewhere else."""
		if focus is self.search:
			self._goToMatch()
			return True
		item = self.tree.GetSelection() if focus is self.tree else None
		if item is None or not item.IsOk() or not self.tree.ItemHasChildren(item):
			return False
		self.tree.Toggle(item)
		return True

	def _goToMatch(self) -> None:
		tree = self.tree
		group = tree.GetFirstChild(tree.GetRootItem())[0]
		if not group.IsOk():
			announce(self._noMatch)
			return
		selected = tree.GetSelection()
		if self._best is not None:
			tree.SelectItem(self._best)
		elif not selected.IsOk() or tree.GetItemData(selected) is None:
			tree.SelectItem(tree.GetFirstChild(group)[0])
		tree.SetFocus()


def literal_label(text: str) -> str:
	"""``text`` for use in a label or menu item without turning "&" into an access key."""
	return text.replace("&", "&&")


def add_browse_button(helper: guiHelper.BoxSizerHelper, control: wx.TextCtrl, field: str, mode: str) -> wx.Button:
	"""Add a button after a text field for a path, which opens the window of Windows to pick a file or folder.
	``field`` is the name of the text field, blank if there is only one, and ``mode`` what to pick, as in
	``Field.pathMode``."""
	# Translators: a button to pick a file or folder. {field} is the label of the field it fills in.
	label = _("Browse for {field}...").format(field=literal_label(field))
	if not field:
		# Translators: a button to pick a file or folder, in a dialog that asks for nothing else.
		label = _("&Browse...")
	button = helper.addItem(wx.Button(control.GetParent(), label=label))

	def browse(evt) -> None:
		with _path_dialog(control, mode) as dialog:
			if show_modal(dialog) == wx.ID_OK:
				control.SetValue(dialog.GetPath())
		control.SetFocus()

	button.Bind(wx.EVT_BUTTON, browse)
	return button


def _path_dialog(control: wx.TextCtrl, mode: str) -> wx.Dialog:
	parent = control.GetTopLevelParent()
	current = control.GetValue().strip().strip('"')
	# Windows refuses to open the picker on a name it cannot parse, such as a URL or a
	# {placeholder}, so only an existing folder is passed on.
	folder, name = os.path.split(current)
	if not os.path.isdir(folder):
		folder = name = ""
	if mode == PATH_FOLDER:
		start = current if os.path.isdir(current) else folder
		# Translators: title of the window for picking a folder.
		return wx.DirDialog(parent, _("Choose a folder"), defaultPath=start)
	if mode == PATH_SAVE:
		# Translators: title of the window for picking a file that may not exist yet.
		title, style = _("Choose or name a file"), wx.FD_SAVE
	else:
		# Translators: title of the window for picking an existing file.
		title, style = _("Choose a file"), wx.FD_OPEN | wx.FD_FILE_MUST_EXIST
	return wx.FileDialog(parent, title, defaultDir=folder, defaultFile=name, style=style)


def unify_access_keys(dialog: wx.Dialog) -> None:
	"""Make the access keys in ``dialog`` unique. The dialog's own controls take priority
	over those in nested panels, so theirs stay the same whatever a panel shows."""
	labelled = []
	level = [dialog]
	while level:
		level = [child for window in level for child in window.GetChildren() if not child.IsTopLevel()]
		labelled += [w for w in level if isinstance(w, (wx.StaticText, wx.Button, wx.CheckBox))]
	labels = [window.GetLabel() for window in labelled]
	for window, old, new in zip(labelled, labels, make_unique(labels), strict=True):
		if new != old:
			window.SetLabel(new)


def field_values(window: wx.Window) -> list:
	"""What the user has entered into the controls inside ``window``, in a form that can
	be compared with a later call."""
	values: list = []
	for child in window.GetChildren():
		if isinstance(child, wx.CheckListBox):
			values.append(tuple(child.GetCheckedItems()))
		elif isinstance(child, (wx.TextCtrl, wx.ComboBox, wx.CheckBox)):
			values.append(child.GetValue())
		elif isinstance(child, wx.Choice):
			values.append(child.GetSelection())
		else:
			values += field_values(child)
	return values


# ---------------------------------------------------------------------------
# Size and position
# ---------------------------------------------------------------------------
def available_area(window: wx.Window) -> wx.Rect:
	"""The display ``window`` is on, without the taskbar."""
	index = wx.Display.GetFromWindow(window)
	return wx.Display(0 if index == wx.NOT_FOUND else index).GetClientArea()


def keep_on_screen(window: wx.TopLevelWindow) -> None:
	"""Shrink and move ``window`` as far as needed to have all of it on the display."""
	area = available_area(window)
	size = window.GetSize()
	size.DecTo(area.GetSize())
	x, y = window.GetPosition()
	x = max(area.x, min(x, area.x + area.width - size.width))
	y = max(area.y, min(y, area.y + area.height - size.height))
	window.SetSize(x, y, size.width, size.height)


def is_enter(evt: wx.KeyEvent) -> bool:
	return evt.GetKeyCode() in (wx.WXK_RETURN, wx.WXK_NUMPAD_ENTER)


def is_help_key(evt: wx.KeyEvent) -> bool:
	"""F1 alone."""
	return evt.GetKeyCode() == wx.WXK_F1 and evt.GetModifiers() == wx.MOD_NONE


# ---------------------------------------------------------------------------
# Dialogs
# ---------------------------------------------------------------------------
class EditorDialog(wx.Dialog):
	"""A modal OK / Cancel dialog.

	Subclasses build their controls in ``makeContent``, as children of ``self.body``, and
	check every value in ``onOk`` before changing anything. Nothing is written until OK,
	so Cancel needs no undo.

	``body`` scrolls when the display is too small for all of it, and follows the focus.
	OK and Cancel are outside it, so they are always visible.
	"""

	#: The buttons at the bottom, as wx flags. A dialog whose commands work at once has only
	#: wx.CLOSE, which Escape then presses.
	dismissButtons = wx.OK | wx.CANCEL
	#: The part of the user guide that F1 opens, as an anchor from guide.py. Without one, F1 does nothing.
	helpSection = ""

	def __init__(self, parent: wx.Window, title: str):
		super().__init__(parent, title=title, style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
		self.Bind(wx.EVT_CHAR_HOOK, self._onHelpKey)  # the handlers of subclasses run before this one
		# Windows sends this event for F1 too, even if _onHelpKey takes the key. Unhandled, it would go on to the
		# window behind this one, up to the manager, which would open the user guide.
		self.Bind(wx.EVT_HELP, lambda evt: None)
		self._openedWith: Optional[tuple] = None  # nothing to lose until the dialog is complete
		try:
			self._build()
		except Exception:
			# Nobody has a reference to this window. Left behind, it would count as an open
			# editor and keep the manager from closing.
			self.Destroy()
			raise

	def _build(self) -> None:
		self.body = ScrolledPanel(self)
		self.body.SetScrollRate(_SCROLL_STEP, _SCROLL_STEP)
		contents = guiHelper.BoxSizerHelper(self.body, orientation=wx.VERTICAL)
		self.makeContent(contents)
		self.body.SetSizer(contents.sizer)
		sHelper = guiHelper.BoxSizerHelper(self, orientation=wx.VERTICAL)
		sHelper.addItem(self.body, flag=wx.EXPAND, proportion=1)
		sHelper.addDialogDismissButtons(self.dismissButtons, separated=True)
		if self.dismissButtons == wx.CLOSE:
			self.SetEscapeId(wx.ID_CLOSE)  # wx then lets Close, Escape and Close() end the dialog
		elif self.dismissButtons & wx.YES_NO:
			self.SetAffirmativeId(wx.ID_YES)
			self.SetEscapeId(wx.ID_NO)
		self.nameButtons()
		unify_access_keys(self)
		mainSizer = wx.BoxSizer(wx.VERTICAL)
		mainSizer.Add(sHelper.sizer, border=guiHelper.BORDER_FOR_DIALOGS, flag=wx.ALL | wx.EXPAND, proportion=1)
		self.SetSizer(mainSizer)
		self.fitToScreen()
		self.Bind(wx.EVT_BUTTON, self._onOkButton, id=wx.ID_OK)
		self.CentreOnScreen()
		self._openedWith = (self.enteredValues(),)
		focus = self.initialFocus()
		if focus is not None:
			focus.SetFocus()

	def makeContent(self, sHelper: guiHelper.BoxSizerHelper) -> None:
		raise NotImplementedError

	def nameButtons(self) -> None:
		"""Give buttons at the bottom another name. Called before the access keys are made unique."""

	def addText(self, sHelper: guiHelper.BoxSizerHelper, text: str) -> wx.StaticText:
		"""Add an explanation, and return its control. NVDA reads it when the dialog opens."""
		control = sHelper.addItem(wx.StaticText(self.body, label=literal_label(text)))
		control.Wrap(self.FromDIP(_TEXT_WIDTH))
		return control

	def initialFocus(self) -> Optional[wx.Window]:
		"""The control to focus when the dialog opens."""
		return None

	def fitToScreen(self) -> None:
		"""Give the dialog the size of its content, or of the display if that is smaller.
		Call this again when the content changes."""
		body = self.body
		content = body.GetSizer().CalcMin()
		body.SetMinSize(content)
		frame = self.GetSizer().CalcMin() - content + self.GetSize() - self.GetClientSize()
		room = available_area(self).GetSize() - frame
		size = wx.Size(content)
		if content.height > room.height:
			# Without this the vertical scroll bar would cover part of the fields.
			size.width += wx.SystemSettings.GetMetric(wx.SYS_VSCROLL_X, self)
		size.DecTo(room)
		body.SetMinSize(size)
		self.SetSize(size + frame)
		keep_on_screen(self)
		self.Layout()
		body.FitInside()
		focus = wx.Window.FindFocus()
		if focus is not None and _is_inside(focus, body):
			body.ScrollChildIntoView(focus)

	def enteredValues(self) -> object:
		"""What the user has entered, to compare with what the dialog opened with."""
		return field_values(self.body)

	def hasChanges(self) -> bool:
		return self._openedWith is not None and (self.enteredValues(),) != self._openedWith

	def onOk(self) -> bool:
		"""Check and store the values. Return False to keep the dialog open."""
		return True

	def onHelp(self) -> None:
		"""Explain the dialog. F1 calls this."""
		if self.helpSection:
			from . import guide, guide_dialog  # which needs this module

			guide_dialog.show(self, guide.section_at(self.helpSection))

	def _onHelpKey(self, evt: wx.KeyEvent) -> None:
		if is_help_key(evt):
			wx.CallAfter(self.onHelp)  # not within the event, because this can open a window
		else:
			evt.Skip()

	def onDismissed(self) -> None:
		"""Called after the dialog closed in any way, before it is destroyed."""

	def _onOkButton(self, evt):
		try:
			if self.onOk():
				evt.Skip()  # wx closes the dialog with ID_OK
		except Exception:
			log.error("Keycubes: error while accepting a dialog", exc_info=True)
			# Translators: error when a dialog could not be accepted for an unknown reason.
			show_error(self, _("Something went wrong. The NVDA log has the details."))

	def reject(self, message: str, control: wx.Window) -> bool:
		"""Show why a value is invalid and move to it. Returns False, for use in onOk."""
		show_error(self, message)
		control.SetFocus()
		return False

	def run(self) -> bool:
		"""Show the dialog, then destroy it. Returns True if it was accepted."""
		try:
			return show_modal(self) == self.GetAffirmativeId()
		finally:
			self.onDismissed()
			self.Destroy()


def has_unsaved_edits(dialog: wx.Dialog) -> bool:
	"""Whether the user has changed something in an editor opened from ``dialog``."""
	return any(
		isinstance(window, EditorDialog) and _is_inside(window, dialog) and window.hasChanges()
		for window in wx.GetTopLevelWindows()
	)


class FormDialog(EditorDialog):
	"""One labelled text field per question."""

	def __init__(self, parent: wx.Window, title: str, fields: list):
		"""``fields`` is a list of ``(label, initial value)``."""
		self._fields = fields
		self._controls: list = []
		self.values: list = []
		super().__init__(parent, title)

	def makeContent(self, sHelper):
		for label, value in self._fields:
			control = sHelper.addLabeledControl(literal_label(label), wx.TextCtrl, size=(400, -1))
			control.SetValue(value)
			self._controls.append(control)

	def initialFocus(self):
		return self._controls[0]

	def onOk(self) -> bool:
		self.values = [control.GetValue() for control in self._controls]
		return True

	@classmethod
	def ask(cls, parent, title: str, fields: list) -> Optional[list]:
		"""The answers in the order of ``fields``, or None if cancelled."""
		dialog = cls(parent, title, fields)
		return dialog.values if dialog.run() else None


@dataclass(frozen=True)
class Passage:
	"""A text by somebody else, to show in a read-only field. NVDA does not read such a field with the rest of the
	dialog, so the user decides whether to go there, and its label says whose words they are."""

	label: str
	text: str


def _add_passage(sHelper: guiHelper.BoxSizerHelper, passage: Passage, height: int) -> wx.TextCtrl:
	control = sHelper.addLabeledControl(
		passage.label, wx.TextCtrl, style=MULTILINE_STYLE | wx.TE_READONLY, size=(500, height)
	)
	control.SetValue(passage.text)
	return control


class CheckListDialog(EditorDialog):
	"""Pick any number of items from a list of check boxes. ``checked`` has the indices of those that are ticked at first.
	With ``passages``, one for each item and all with the same label, a field after the list shows the one of the selected
	item."""

	def __init__(
		self,
		parent: wx.Window,
		title: str,
		prompt: str,
		labels: list,
		checked: Collection[int],
		passages: Sequence[Passage] = (),
	):
		self._prompt = prompt
		self._labels = labels
		self._checked = checked
		self._passages = passages
		self.selection: list = []
		super().__init__(parent, title)

	def makeContent(self, sHelper):
		self._list = sHelper.addLabeledControl(
			self._prompt,
			nvdaControls.CustomCheckListBox,
			choices=self._labels,
			size=(500, 250),
		)
		for i in self._checked:
			self._list.Check(i)
		self._list.SetSelection(0)
		if self._passages:
			self._passageCtrl = _add_passage(sHelper, self._passages[0], 90)
			self._list.Bind(wx.EVT_LISTBOX, self._onSelection)
		buttons = guiHelper.ButtonHelper(wx.HORIZONTAL)
		# Translators: a button that ticks every item of a list.
		selectAll = buttons.addButton(self.body, label=_("Select &all"))
		# Translators: a button that unticks every item of a list.
		selectNone = buttons.addButton(self.body, label=_("Select &none"))
		selectAll.Bind(wx.EVT_BUTTON, lambda evt: self._onSetAll(True))
		selectNone.Bind(wx.EVT_BUTTON, lambda evt: self._onSetAll(False))
		sHelper.addItem(buttons)

	def initialFocus(self):
		return self._list

	def _onSelection(self, evt) -> None:
		evt.Skip()
		selected = self._list.GetSelection()
		if selected != wx.NOT_FOUND:
			self._passageCtrl.SetValue(self._passages[selected].text)

	def _setAll(self, state: bool) -> None:
		for i in range(self._list.GetCount()):
			self._list.Check(i, state)

	def hasChanges(self) -> bool:
		return False  # ticks are a step of a command, not something the user wrote

	def _onSetAll(self, state: bool) -> None:
		self._setAll(state)
		if state:
			# Translators: spoken after ticking every item of a list.
			announce(_("All items selected"))
		else:
			# Translators: spoken after unticking every item of a list.
			announce(_("No items selected"))

	def onOk(self) -> bool:
		self.selection = [i for i in range(self._list.GetCount()) if self._list.IsChecked(i)]
		return True

	@classmethod
	def ask(
		cls, parent, title: str, prompt: str, labels: list, checked: Collection[int], passages: Sequence[Passage] = ()
	) -> Optional[list]:
		"""The indices of the ticked items, or None if cancelled."""
		dialog = cls(parent, title, prompt, labels, checked, passages)
		return dialog.selection if dialog.run() else None


@dataclass(frozen=True)
class NameList:
	"""Names to show in a question, under a heading."""

	heading: str
	names: list


class NamesQuestionDialog(EditorDialog):
	"""A question with names that are too many to listen to in one message, or with a Passage. No is the
	default, and Escape also means No."""

	dismissButtons = wx.YES_NO | wx.NO_DEFAULT

	def __init__(self, parent: wx.Window, parts: list, title: str):
		self._parts = parts
		self._lists: list = []
		super().__init__(parent, title)

	def makeContent(self, sHelper):
		for part in self._parts:
			if isinstance(part, str):
				self.addText(sHelper, part)
				continue
			if isinstance(part, Passage):
				_add_passage(sHelper, part, 120)
				continue
			names = sHelper.addLabeledControl(
				literal_label(part.heading),
				wx.ListBox,
				choices=part.names,
				size=(500, 150),
			)
			names.SetSelection(0)
			self._lists.append(names)

	def initialFocus(self):
		return self._lists[0] if self._lists else self.FindWindow(wx.ID_NO)

	def hasChanges(self) -> bool:
		return False  # the selection means nothing


def confirm_names(parent: wx.Window, parts: list, title: str) -> bool:
	"""Like ``confirm``, for a message made of paragraphs, NameLists and Passages. No name is left out:
	when there are many, the names are in lists to move through."""
	if not any(isinstance(part, NameList) and len(part.names) > MAX_NAMES for part in parts):
		parts = [
			part.heading + "\n" + name_list(part.names) if isinstance(part, NameList) else part for part in parts
		]
	if all(isinstance(part, str) for part in parts):
		return confirm(parent, "\n\n".join(parts), title)
	return NamesQuestionDialog(parent, parts, title).run()


class PickDialog(EditorDialog):
	"""Pick one item from a list."""

	def __init__(self, parent: wx.Window, title: str, prompt: str, labels: list):
		self._prompt = prompt
		self._labels = labels
		self.selection = -1
		super().__init__(parent, title)

	def makeContent(self, sHelper):
		self._list = sHelper.addLabeledControl(
			self._prompt,
			wx.ListBox,
			choices=self._labels,
			size=(500, 250),
		)
		self._list.SetSelection(0)

	def initialFocus(self):
		return self._list

	def onOk(self) -> bool:
		self.selection = self._list.GetSelection()
		return True

	@classmethod
	def ask(cls, parent, title: str, prompt: str, labels: list) -> Optional[int]:
		"""The index of the chosen item, or None if cancelled."""
		dialog = cls(parent, title, prompt, labels)
		return dialog.selection if dialog.run() and dialog.selection >= 0 else None
