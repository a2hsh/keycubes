# -*- coding: UTF-8 -*-
# Keycubes - the manager: one tree of categories, workflows and actions, and the
# commands that work on it. The editors are separate dialogs (workflow_editor.py,
# action_editor.py), and the operations on the data live in outline.py and transfer.py.
#
# Editing model: the dialog works on a deep copy of the store. Every edit changes that
# copy, and only OK saves it, so Cancel drops everything (after asking).

from __future__ import annotations

import copy
import os
import weakref
from typing import Iterator

import wx
from gui import guiHelper
from gui.settingsDialogs import SettingsDialog
from logHandler import log

from . import config, guide, guide_dialog, history, nvda_commands, outline, running_dialog, transfer
from .action_editor import ActionDialog
from .actions import run_workflow
from .actions.registry import get as get_action
from .dialogs import (
	TREE_STYLE,
	CheckListDialog,
	FormDialog,
	NameList,
	Passage,
	PickDialog,
	announce,
	announce_after_focus,
	ask,
	ask_to_save,
	close_when_idle,
	confirm,
	confirm_names,
	empty_tree,
	has_unsaved_edits,
	is_enter,
	keep_on_screen,
	nvda_is_exiting,
	offer,
	popup_menu,
	show_error,
	show_info,
	show_modal,
	unify_access_keys,
)
from .keys import display_shortcut
from .model import Action, Category, Workflow
from .outline import ACTION, CATEGORY, FIXED, INPUT, SLOT, WORKFLOW, Node, name_list, workflow_path
from .secret_store import SecretError, delete_added
from .secrets_dialog import SecretsDialog, settle_imported_secrets
from .services_dialog import ServicesDialog, settle_imported_services
from .translation import _, join_list, language, ngettext
from .workflow_editor import CategoryDialog, InputDialog, WorkflowDialog

# The size of the tree, unless the display is too small for it.
_TREE_SIZE = (800, 480)
_TREE_MIN_SIZE = (300, 100)

# How long the user has to stop typing in the filter before NVDA says how many workflows match.
_TYPING_PAUSE_MS = 600

# The filter opens the items around its matches, unless it finds more than this. Nobody goes through
# so many, and each item in the tree costs time with every letter that the user types.
_MOST_OPENED = 500

# What there is to read about an item of the tree that is neither a workflow nor an action or a part of one.
_HELP_SECTIONS = {
	CATEGORY: guide.CATEGORY_SETTINGS,
	INPUT: guide.WORKFLOW_INPUT,
}

# Whether the starter workflows have been offered since the plugin was loaded.
_starter_offered = False


class KeycubesDialog(SettingsDialog):
	# Translators: the title of the Keycubes manager.
	title = _("Keycubes")
	helpId = ""  # there is nothing about this window in the guide of NVDA, see _onHelpEvent

	def __init__(self, parent):
		super().__init__(parent, resizeable=True)
		# SettingsDialog turns every Enter into OK. This handler is bound later, so it runs
		# first and only passes on what the base class should still see.
		self.Bind(wx.EVT_CHAR_HOOK, self._onCharHook)
		self.Bind(wx.EVT_HELP, self._onHelpEvent)
		self.Bind(wx.EVT_ACTIVATE, self._onActivate)
		# The dialog opens with room for a tree of the full size. On a small display it is the
		# tree that gives way, so that the buttons stay visible.
		self._tree.SetMinSize(_TREE_MIN_SIZE)
		self.SetMinSize(self.mainSizer.GetMinSize())
		keep_on_screen(self)
		self.Layout()
		self.CentreOnScreen()
		# After the dialog has been shown, so that the question comes after its title.
		wx.CallAfter(self._offerStarterPack)

	# -- controls -------------------------------------------------------------
	def makeSettings(self, settingsSizer):
		# What a workflow sets up while the manager is open is added to both, so that it is neither
		# lost nor counts as a change of the user.
		self._original = config.follow(config.get_store())
		self._store = config.follow(copy.deepcopy(self._original))
		self._amendments = config.amendments()
		self._origin = nvda_commands.origin()
		self._fillingTree = False
		self._items: dict = {}  # node key -> tree item, see _appendBranch
		self._words: list = []  # of the filter; without any, the tree shows everything
		self._matches = outline.matches(self._store, [], {})
		self._typed = 0  # counts the changes of the filter, see _onFilter
		# The item the user is on. The filter can hide it, but does not change it.
		self._chosen: Node | None = None
		self._open: set = set()  # the keys of the items that are open, see _expanded
		self._openBefore: set = set()  # the same from before the user typed a filter

		sHelper = guiHelper.BoxSizerHelper(self, sizer=settingsSizer)
		sHelper.addItem(
			wx.StaticText(
				self,
				# Translators: a description at the top of the Keycubes manager.
				label=_("Build workflows from actions, group them in categories, and give them keys to run them."),
			),
		)
		# Translators: the label of the field that filters the tree of categories, workflows and actions.
		self._filterCtrl = sHelper.addLabeledControl(_("&Filter workflows"), wx.TextCtrl, size=(250, -1))
		self._filterCtrl.Bind(wx.EVT_TEXT, self._onFilter)
		self._filterCtrl.Bind(wx.EVT_KILL_FOCUS, self._onFilterLeft)
		self._tree = sHelper.addLabeledControl(
			# Translators: the label of the tree of categories, workflows and actions.
			_("&Workflows"),
			wx.TreeCtrl,
			size=_TREE_SIZE,
			style=TREE_STYLE,
		)
		self._makeButtons(sHelper)

		self._tree.Bind(wx.EVT_TREE_SEL_CHANGED, self._onTreeSelection)
		self._tree.Bind(wx.EVT_SET_FOCUS, self._onTreeFocus)
		# Double-click. Enter never gets here; see _onCharHook.
		self._tree.Bind(wx.EVT_TREE_ITEM_ACTIVATED, self.onEdit)
		self._tree.Bind(wx.EVT_TREE_ITEM_EXPANDING, self._onTreeExpanding)
		self._tree.Bind(wx.EVT_TREE_ITEM_MENU, self.onTreeContextMenu)
		self._tree.Bind(wx.EVT_TREE_KEY_DOWN, self.onTreeKeyDown)
		self._refreshTree()
		self._chosen = self._selected()
		unify_access_keys(self)

	def _makeButtons(self, sHelper) -> None:
		self._buttons: dict = {}
		for row in (
			(
				# Translators: a button in the manager.
				("newCategory", _("New &category..."), self.onNewCategory),
				("add", outline.add_label(None), self.onAdd),  # see _nameButtons
				# Translators: a button in the manager: edits the selected item.
				("edit", _("&Edit..."), self.onEdit),
				# Translators: a button in the manager: removes the selected item.
				("remove", _("&Remove"), self.onRemove),
				# Translators: a button in the manager: copies the selected item.
				("duplicate", _("Dup&licate"), self.onDuplicate),
				# Translators: a button in the manager: runs the selected workflow, to test it.
				("run", _("Ru&n now"), self.onRunNow),
			),
			(
				# Translators: a button in the manager: moves the selected item up among its neighbours.
				("moveUp", _("Move &up"), self.onMoveUp),
				# Translators: a button in the manager: moves the selected item down among its neighbours.
				("moveDown", _("Move &down"), self.onMoveDown),
				# Translators: a button in the manager: moves the selected item to another category, workflow or block.
				("moveTo", _("Mo&ve to..."), self.onMoveTo),
				# Translators: a button in the manager: opens a menu with less common commands.
				("more", _("&More..."), self.onMore),
			),
			(
				# Translators: a button in the manager: opens the user guide in the browser. F1 is the key that does the same.
				("help", _("&Help (F1)"), self.onHelp),
				("info", outline.info_label(None), self.onInfo),  # see _nameButtons
			),
		):
			helper = guiHelper.ButtonHelper(wx.HORIZONTAL)
			for name, label, handler in row:
				button = helper.addButton(self, label=label)
				button.Bind(wx.EVT_BUTTON, handler)
				self._buttons[name] = button
			sHelper.addItem(helper)

	def _nameButtons(self) -> None:
		"""Say on the buttons what they add and explain. NVDA reads a change of the name only on the button that has the
		focus. So it waits there until the user is back in the tree: _onTreeFocus calls this too."""
		self._nameButton("add", outline.add_label(self._addsTo()))
		self._nameButton("info", outline.info_label(self._selected()))

	def _nameButton(self, name: str, label: str) -> None:
		button = self._buttons[name]
		if label == button.GetLabel() or button.HasFocus():
			return
		button.SetLabel(label)
		width = button.GetBestSize().width
		if width > button.GetSize().width:
			button.SetMinSize((width, -1))
			self.Layout()

	def _addsTo(self) -> Node | None:
		"""The container of what Add adds, as in outline.place_for_new. From the tree, because a search of all
		workflows would take time on every key press."""
		node = self._selected()
		if node is None or outline.holds_items(node):
			return node
		return self._tree.GetItemData(self._tree.GetItemParent(self._tree.GetSelection()))

	def postInit(self):
		self._tree.SetFocus()

	def _onCharHook(self, evt):
		"""Enter acts on what has focus. Buttons get it from wx, which presses them."""
		focus = wx.Window.FindFocus()
		if focus is self._filterCtrl and self._onFilterKey(evt):
			return
		if not is_enter(evt):
			evt.Skip()  # the base class handles the rest
		elif focus is self._tree:
			self.onEdit(evt)
		else:
			# Past the base class, which would turn it into OK, to the default wx handling.
			evt.DoAllowNextEvent()

	def _onHelpEvent(self, evt) -> None:
		"""F1, also in a menu. Windows sends this event even if a handler of EVT_CHAR_HOOK takes the key. It is not
		skipped, because the handler of the base class would say that there is no help."""
		wx.CallAfter(self.onHelp, None)

	def onHelp(self, evt) -> None:
		"""Open the user guide at its beginning, with the quick start for new users."""
		guide_dialog.open_guide()

	def onInfo(self, evt) -> None:
		"""Explain the selected item of the tree."""
		node = self._selected()
		if node is not None:
			guide_dialog.show(self, self._sectionAbout(node))

	def _sectionAbout(self, node: Node) -> guide.Section | None:
		if node.kind == WORKFLOW:
			return guide.about_workflow(node.obj.description)
		if node.kind in _HELP_SECTIONS:
			return guide.section_at(_HELP_SECTIONS[node.kind])
		holder = outline.parent_of(self._store, node) if node.kind == ACTION else None
		holds_data = holder is not None and outline.only_type(holder) is not None
		return guide.about_action(get_action(node.obj.type), get_action(holder.obj.type) if holds_data else None)

	# -- the filter -------------------------------------------------------------
	def _onFilterKey(self, evt) -> bool:
		"""Enter and Down Arrow go to the first match, and Escape clears the filter. Returns whether
		the key was one of them."""
		if is_enter(evt) or (evt.GetKeyCode() == wx.WXK_DOWN and evt.GetModifiers() == wx.MOD_NONE):
			self._goToMatch()
			return True
		if evt.GetKeyCode() == wx.WXK_ESCAPE and self._filterCtrl.GetValue():
			self._filterCtrl.SetValue("")
			return True
		return False

	def _onFilter(self, evt) -> None:
		"""Show what matches at once, and say how much it is as soon as the user stops typing."""
		words = outline.search_key(self._filterCtrl.GetValue()).split()
		if words != self._words:
			if not self._words:
				self._openBefore = self._expanded()
			self._words = words
			if self._searchTexts is None:
				self._searchTexts = outline.search_texts(self._store, self._labels)
			self._matches = outline.matches(self._store, words, self._searchTexts)
			if words:
				self._fillTree(self._matches.opened if len(self._matches.found) <= _MOST_OPENED else set())
			else:
				self._fillTree(self._openBefore)
		self._typed += 1
		# With a weak reference: NVDA refuses to open a second manager while this one is in memory.
		wx.CallLater(_TYPING_PAUSE_MS, _after_typing, weakref.ref(self), self._typed)

	def _onFilterLeft(self, evt) -> None:
		evt.Skip()
		self._typed += 1  # it is too late to say how much matches

	def reportMatches(self, typed: int) -> None:
		"""Say how many workflows match, unless something has happened since the change ``typed``."""
		if typed != self._typed or wx.Window.FindFocus() is not self._filterCtrl:
			return
		if not self._matches.found and self._words:
			self._announceNoMatch()
			return
		count = self._matches.workflows
		# Translators: spoken after typing in the filter of the manager: how many workflows the tree shows.
		announce(ngettext("{n} workflow", "{n} workflows", count).format(n=count))

	@staticmethod
	def _announceNoMatch() -> None:
		# Translators: spoken when no category, workflow or action matches the filter of the manager.
		announce(_("No matches"))

	def _goToMatch(self) -> None:
		if self._words:
			match = next(self._existing(self._matches.found), None)
			if match is None:  # none, or they have been removed since, but something can have been added
				item = self._tree.GetFirstChild(self._tree.GetRootItem())[0]
				match = self._tree.GetItemData(item) if item.IsOk() else None
			if match is None:
				self._announceNoMatch()
				return
			self._select(match)
		self._tree.SetFocus()

	# -- the tree ---------------------------------------------------------------
	def _refreshTree(self, select: Node | None = None) -> None:
		"""Rebuild the tree after a change of the store, keeping what the user had expanded.

		Selects ``select``, or else what was selected before, or else the first item. The filter goes
		on hiding what it hides, but nothing else: what was added or changed stays visible.
		"""
		if select is not None:
			self._chosen = select
			for node in outline.path_to(self._store, select):
				self._matches.hidden.pop(node.key, None)
		self._updateLabels()
		self._fillTree(self._expanded())

	def _updateLabels(self) -> None:
		self._labels = outline.labels(self._store)
		self._searchTexts: dict | None = None  # made when the user types a filter

	def _expanded(self) -> set:
		"""The keys of the items that are open, also inside of closed ones."""
		tree = self._tree
		return {key for key in self._open if key not in self._items} | {
			key for key, item in self._items.items() if tree.IsExpanded(item)
		}

	def _fillTree(self, expanded: set) -> None:
		tree = self._tree
		# The first match stands in for an item that is hidden or gone.
		candidates = [self._chosen] if self._chosen is not None else []
		wanted = next(self._existing(candidates + self._matches.found), None)
		self._items = {}
		self._open = expanded | self._parentKeys(wanted)
		self._fillingTree = True
		tree.Freeze()
		try:
			empty_tree(tree)
			root = tree.AddRoot("")
			for node in outline.roots(self._store):
				self._appendBranch(root, node)
			item = self._items[wanted.key] if wanted is not None else tree.GetFirstChild(root)[0]
			if item.IsOk():
				tree.SelectItem(item)
				tree.EnsureVisible(item)
		finally:
			tree.Thaw()
			self._fillingTree = False
		self._updateButtons()

	def _parentKeys(self, node: Node | None) -> set:
		return {parent.key for parent in outline.path_to(self._store, node)[1:]} if node is not None else set()

	def _existing(self, nodes: list) -> Iterator[Node]:
		"""Those of the ``nodes`` that are in the store and not hidden by the filter."""
		return (n for n in nodes if n.key in self._labels and n.key not in self._matches.hidden)

	def _shownChildren(self, node: Node) -> Iterator[Node]:
		return (child for child in outline.children(node) if child.key not in self._matches.hidden)

	def _appendBranch(self, parentItem, node: Node) -> None:
		"""Add ``node`` unless the filter hides it, and what is in it if it is open. The rest follows
		when the user opens it: Windows tells NVDA about every single item that is removed later, and
		thousands of them would block NVDA for seconds while the user types a filter."""
		if node.key in self._matches.hidden:
			return
		item = self._tree.AppendItem(parentItem, self._labels[node.key], data=node)
		self._items[node.key] = item
		if next(self._shownChildren(node), None) is None:
			return
		self._tree.SetItemHasChildren(item)
		if node.key in self._open:
			self._tree.Expand(item)  # which calls _onTreeExpanding

	def _onTreeExpanding(self, evt) -> None:
		item = evt.GetItem()
		if not self._tree.GetFirstChild(item)[0].IsOk():
			for child in self._shownChildren(self._tree.GetItemData(item)):
				self._appendBranch(item, child)

	def _onActivate(self, evt) -> None:
		"""A workflow may have changed something while another window was in front."""
		evt.Skip()
		if not evt.GetActive() or self._amendments == config.amendments():
			return
		self._amendments = config.amendments()
		self._updateLabels()
		for key, item in self._items.items():
			if self._labels[key] != self._tree.GetItemText(item):
				self._tree.SetItemText(item, self._labels[key])

	def _selected(self) -> Node | None:
		item = self._tree.GetSelection()
		return self._tree.GetItemData(item) if item.IsOk() else None

	def _select(self, node: Node) -> None:
		if node.key not in self._items:
			for parent in reversed(outline.path_to(self._store, node)[1:]):
				self._tree.Expand(self._items[parent.key])
		self._chosen = node
		item = self._items[node.key]
		self._tree.SelectItem(item)
		self._tree.EnsureVisible(item)
		self._tree.SetFocus()

	def _onTreeSelection(self, evt):
		# wx also sends this while the tree is being rebuilt or destroyed.
		if not self._fillingTree and self._tree and not self.IsBeingDeleted():
			self._chosen = self._selected()
			self._updateButtons()

	def _onTreeFocus(self, evt) -> None:
		"""Now the user is on the selected item, also if only the filter has selected it."""
		evt.Skip()
		self._chosen = self._selected() or self._chosen
		self._nameButtons()

	def _applicable(self, node: Node | None) -> set:
		"""The names of the commands that can do something with ``node``."""
		commands = {"newCategory", "more", "help"}
		if node is None:
			return commands
		commands |= {"add", "info"}
		if node.kind == ACTION and outline.holds_items(node):
			commands.add("addAfter")  # for all others, that is what Add does
		if node.kind == INPUT:
			commands.add("edit")
		if node.kind in FIXED:
			return commands
		commands |= {"edit", "remove", "duplicate"}
		if node.kind == WORKFLOW:
			commands.add("run")
		holder = outline.siblings(self._store, node)
		index = outline.index_of(holder, node.obj)
		if index > 0:
			commands.add("moveUp")
		if index < len(holder) - 1:
			commands.add("moveDown")
		if outline.can_move(self._store, node):
			commands.add("moveTo")
		return commands

	def _updateButtons(self) -> None:
		applicable = self._applicable(self._selected())
		focus = wx.Window.FindFocus()
		for name, button in self._buttons.items():
			if button is focus and name not in applicable:
				self._tree.SetFocus()  # a disabled button would leave focus nowhere
			button.Enable(name in applicable)
		self._nameButtons()

	def _dialogFailed(self) -> None:
		log.error("Keycubes: could not open an editor", exc_info=True)
		# Translators: error when a dialog of the manager could not be opened.
		show_error(self, _("This item could not be opened. The NVDA log has the details."))

	# -- add and edit -----------------------------------------------------------
	def _openEditor(self, node: Node, isNew: bool = False) -> bool:
		"""Edit an item in its own dialog. Returns True if the user accepted it."""
		try:
			if node.kind == CATEGORY:
				dialog = CategoryDialog(self, node.obj, isNew)
			elif node.kind == WORKFLOW:
				dialog = WorkflowDialog(self, node.obj, self._store, isNew)
			elif node.kind == INPUT:
				dialog = InputDialog(self, node.obj)
			else:
				workflow = outline.workflow_of(self._store, node)
				dialog = ActionDialog(self, node.obj, self._store, workflow, isNew, self._origin)
		except Exception:
			self._dialogFailed()
			return False
		return dialog.run()

	def _addNew(self, container: Node, node: Node, index: int | None = None) -> None:
		"""Add ``node`` to ``container``, at the end unless ``index`` is given, and edit it; take it
		out again if cancelled.

		It is added first because the editor needs its position, for example to know which
		variables earlier actions define.
		"""
		block = outline.block_in(container)
		isFirst = block is not None and block not in container.obj.children
		outline.add_item(container, node.obj, index)
		if self._openEditor(node, isNew=True):
			# A new menu has choices already, and the user goes on with the first one.
			inside = outline.items(node) if node.kind == ACTION else []
			self._refreshTree(Node(ACTION, inside[0]) if inside else node)
		else:
			outline.remove(self._store, node)
			if isFirst:
				del container.obj.children[block]  # as if nothing had been touched
			self._refreshTree()
		self._tree.SetFocus()

	def onNewCategory(self, evt):
		category = Category()
		if CategoryDialog(self, category, isNew=True).run():
			self._store.categories.append(category)
			self._refreshTree(Node(CATEGORY, category))
		self._tree.SetFocus()

	def onAdd(self, evt):
		node = self._selected()
		if node is not None:
			self._addAt(*outline.place_for_new(self._store, node))

	def onAddAfter(self, evt):
		node = self._selected()
		if node is not None and node.kind == ACTION:
			self._addAt(*outline.place_after(self._store, node))

	def _addAt(self, container: Node, index: int | None) -> None:
		if container.kind == CATEGORY:
			self._addNew(container, Node(WORKFLOW, Workflow()))
		else:
			self._addNew(container, Node(ACTION, Action(type=outline.default_type(container).id)), index)

	def onEdit(self, evt):
		node = self._selected()
		if node is None:
			return
		if node.kind == SLOT:
			if outline.only_type(node) is not None:
				# Translators: spoken when the user presses Enter on a block for items of one type, such as Questions, in
				# the tree.
				announce(_("This block only groups its items. Use Add to put another one in it."))
			else:
				# Translators: spoken when the user presses Enter on a block, such as Then, in the tree.
				announce(_("This block only groups actions. Use Add to put an action in it."))
			return
		apps = list(node.obj.apps) if node.kind == CATEGORY else None
		if self._openEditor(node):
			if apps is not None and apps != node.obj.apps:
				self._settleCategoryShortcuts(node.obj)
			self._refreshTree(node)
		self._tree.SetFocus()

	# -- shortcut clashes ---------------------------------------------------------
	def _settleShortcuts(self, clashes: list, message: str) -> None:
		# Translators: title of a question about a shortcut key that is already used.
		keep = confirm(self, message, _("Shortcut in use"))
		outline.settle_shortcuts(clashes, keep)
		# Cut off by the focus change if spoken at once.
		if keep:
			# Translators: spoken after the user gave a workflow's shortcut priority over the same one elsewhere.
			announce_after_focus(_("Shortcuts removed from the other workflows"))
		else:
			# Translators: spoken after the user let other workflows keep a shortcut.
			announce_after_focus(_("The other workflows keep their shortcuts"))

	def _settleCategoryShortcuts(self, category: Category) -> None:
		"""Ask about shortcuts that clash because of the apps a category is now for."""
		clashes = outline.shortcut_clashes(self._store, category.workflows)
		if not clashes:
			return
		lines = [
			# Translators: a line in a list of shortcut keys used more than once. {workflow} and {others} are names.
			_("{key}: {workflow}, and also {others}").format(
				key=display_shortcut(workflow.shortcut),
				workflow=outline.display_name(workflow.name),
				others=join_list(workflow_path(cat, other) for cat, other in others),
			)
			for workflow, others in clashes
		]
		message = ngettext(
			# Translators: asked after the apps of a category have changed. {shortcuts} is a list of shortcut
			# keys and workflows, one key per line.
			"In the apps now chosen for {category}, a shortcut runs more than one workflow:\n{shortcuts}\n\n"
			"Should {category} keep it? The other workflows then lose it. "
			"If you choose No, the workflow in {category} loses it.",
			"In the apps now chosen for {category}, some shortcuts run more than one workflow:\n{shortcuts}\n\n"
			"Should {category} keep them? The other workflows then lose them. "
			"If you choose No, the workflows in {category} lose them.",
			len(clashes),
		)
		self._settleShortcuts(
			clashes,
			message.format(category=outline.display_name(category.name), shortcuts=name_list(lines)),
		)

	def _settleMovedShortcut(self, workflow: Workflow, place: str) -> bool:
		"""Ask about a shortcut that clashes in ``place``, where a workflow has moved to.
		Returns whether there was anything to ask."""
		clashes = outline.shortcut_clashes(self._store, [workflow])
		if not clashes:
			return False
		((_workflow, others),) = clashes
		message = ngettext(
			# Translators: asked after moving a workflow. {place} is where it is now, {key} its shortcut key and
			# {others} a list of workflows, one per line.
			"Moved {workflow} to {place}. There, its shortcut {key} already runs this workflow:\n{others}\n\n"
			"Should {workflow} keep it? The other workflow then loses it. "
			"If you choose No, {workflow} loses it.",
			"Moved {workflow} to {place}. There, its shortcut {key} already runs these workflows:\n{others}\n\n"
			"Should {workflow} keep it? The other workflows then lose it. "
			"If you choose No, {workflow} loses it.",
			len(others),
		)
		self._settleShortcuts(
			clashes,
			message.format(
				key=display_shortcut(workflow.shortcut),
				workflow=outline.display_name(workflow.name),
				place=place,
				others=name_list([workflow_path(cat, other) for cat, other in others]),
			),
		)
		return True

	# -- remove, move, duplicate --------------------------------------------------
	def _removalQuestion(self, node: Node) -> str:
		name = outline.name(node, self._store)
		if node.kind != ACTION:
			if node.kind == CATEGORY:
				# Translators: asked before removing a category.
				question = _("Remove the category {name} and all of its workflows?").format(name=name)
			else:
				# Translators: asked before removing a workflow.
				question = _("Remove the workflow {name} and all of its actions?").format(name=name)
			users = [workflow_path(cat, wf) for cat, wf in outline.users_of(self._store, node)]
			if not users:
				return question
			warning = ngettext(
				# Translators: added to the question about removing a workflow or category that is still used. A
				# list of workflows follows on the next lines.
				"This workflow runs it and will not work fully without it:",
				"These workflows run it and will not work fully without it:",
				len(users),
			)
			return "%s\n\n%s\n%s" % (question, warning, name_list(users))
		# Translators: asked before removing an action.
		parts = [_("Remove the action {name}?").format(name=name)]
		nested = sum(1 for _action in outline.walk_actions([node.obj])) - 1
		if nested:
			parts.append(
				ngettext(
					# Translators: added to the question about removing an action that has actions in its blocks.
					"This also removes the {n} action nested in it.",
					"This also removes the {n} actions nested in it.",
					nested,
				).format(n=nested),
			)
		readers = outline.dependents(outline.workflow_of(self._store, node), node.obj)
		if readers:
			parts.append(
				# Translators: added to the question about removing an action. A list of actions follows on the next lines.
				_("These actions use its output and will get nothing instead:")
				+ "\n"
				+ name_list([outline.action_label(action, self._store) for action in readers]),
			)
		return "\n\n".join(parts)

	def onRemove(self, evt):
		node = self._selected()
		if node is None or node.kind in FIXED:
			return
		# Translators: title of the question before removing an item.
		if confirm(self, self._removalQuestion(node), _("Remove")):
			self._refreshTree(outline.remove(self._store, node, self._matches.hidden))
		self._tree.SetFocus()

	def onMoveUp(self, evt):
		self._move(-1)

	def onMoveDown(self, evt):
		self._move(1)

	def _move(self, delta: int) -> None:
		node = self._selected()
		if node is None:
			return
		if node.kind in FIXED:
			# Translators: spoken when the user tries to move the input of a workflow, or a block such as Then.
			announce(_("This item cannot be moved"))
		elif outline.shift(self._store, node, delta):
			self._refreshTree(node)
			self._tree.SetFocus()
			self._reportHiddenNeighbour(node, delta)
		elif delta < 0:
			# Translators: spoken when an item cannot move up because it is the first one.
			announce(_("Already at the top"))
		else:
			# Translators: spoken when an item cannot move down because it is the last one.
			announce(_("Already at the bottom"))

	def _reportHiddenNeighbour(self, node: Node, delta: int) -> None:
		"""Say where ``node`` is after a move past an item that the filter hides. The tree looks as
		before then."""
		holder = outline.siblings(self._store, node)
		passed = Node(node.kind, holder[outline.index_of(holder, node.obj) - delta])
		if passed.key not in self._matches.hidden:
			return
		if delta < 0:
			# Translators: spoken after moving an item up past one that the filter hides. {name} is the hidden one.
			message = _("Before {name}")
		else:
			# Translators: spoken after moving an item down past one that the filter hides. {name} is the hidden one.
			message = _("After {name}")
		announce_after_focus(message.format(name=outline.name(passed, self._store)))

	def onMoveTo(self, evt):
		node = self._selected()
		choices = outline.destinations(self._store, node) if node is not None else []
		if not choices:
			return
		name = outline.name(node, self._store)
		index = PickDialog.ask(
			self,
			# Translators: title of the dialog for moving an item. {name} is the item.
			_("Move {name}").format(name=name),
			# Translators: the label of the list of places an item can move to.
			_("&Move to"),
			[label for _container, label in choices],
		)
		if index is not None:
			container, label = choices[index]
			outline.move_to(self._store, node, container)
			asked = node.kind == WORKFLOW and self._settleMovedShortcut(node.obj, label)
			self._refreshTree(node)
			if not asked:  # the question already said so
				# Translators: spoken after moving an item. {name} is the item and {place} is where it is now.
				announce_after_focus(_("Moved {name} to {place}").format(name=name, place=label))
		self._tree.SetFocus()

	def onDuplicate(self, evt):
		node = self._selected()
		if node is None or node.kind in FIXED:
			return
		dup, cleared = transfer.duplicate(node, self._store)
		holder = outline.siblings(self._store, node)
		holder.insert(outline.index_of(holder, node.obj) + 1, dup)
		self._refreshTree(Node(node.kind, dup))
		self._tree.SetFocus()
		if node.kind == ACTION and dup.outputName:
			# Translators: spoken after copying an action. {name} is how later actions refer to the copy's output.
			message = _("Duplicated. The output of the copy is named {name}.").format(name=dup.outputName)
		elif not cleared:
			# Translators: spoken after copying an item in the tree.
			message = _("Duplicated")
		elif node.kind == CATEGORY:
			# Translators: spoken after copying a category whose workflows had keys or ran automatically.
			message = _("Duplicated. The copied workflows have no shortcut, global gesture or automatic trigger.")
		else:
			# Translators: spoken after copying a workflow that had a key or ran automatically.
			message = _("Duplicated. The copy has no shortcut, global gesture or automatic trigger.")
		announce_after_focus(message)

	def onRunNow(self, evt):
		node = self._selected()
		if node is None or node.kind != WORKFLOW:
			return
		# The run happens on another thread while editing goes on here, so it gets its own
		# copy; the memo maps each original object to its copy.
		memo: dict = {}
		snapshot = copy.deepcopy(self._store, memo)
		run_workflow(memo[id(node.obj)], store=snapshot)

	# -- keyboard and menu ------------------------------------------------
	def onTreeKeyDown(self, evt):
		"""Control+Up and Control+Down move the selected item."""
		key = evt.GetKeyEvent()
		delta = {wx.WXK_UP: -1, wx.WXK_DOWN: 1}.get(key.GetKeyCode())
		if delta and key.GetModifiers() == wx.MOD_CONTROL:
			self._move(delta)
		else:
			evt.Skip()

	def onTreeContextMenu(self, evt):
		"""The commands that work on the selected item."""
		if evt.GetItem().IsOk():  # not in an empty tree
			self._tree.SelectItem(evt.GetItem())
		node = self._selected()
		applicable = self._applicable(node)
		commands = (
			("add", outline.add_label(self._addsTo()), self.onAdd),
			# Translators: a context-menu item in the manager: adds an action right after the selected item, and not
			# inside it. If the selected item is a choice in a menu, it adds another choice.
			("addAfter", _("Add a&fter this..."), self.onAddAfter),
			# Translators: a context-menu item in the manager.
			("edit", _("Edit..."), self.onEdit),
			# Translators: a context-menu item in the manager.
			("remove", _("Remove"), self.onRemove),
			# Translators: a context-menu item in the manager.
			("duplicate", _("Duplicate"), self.onDuplicate),
			# Translators: a context-menu item in the manager.
			("run", _("Run now"), self.onRunNow),
			# Translators: a context-menu item in the manager. Keep the part from \t on as it is.
			("moveUp", _("Move up\tCtrl+Up"), self.onMoveUp),
			# Translators: a context-menu item in the manager. Keep the part from \t on as it is.
			("moveDown", _("Move down\tCtrl+Down"), self.onMoveDown),
			# Translators: a context-menu item in the manager.
			("moveTo", _("Move to..."), self.onMoveTo),
			# Translators: a context-menu item in the manager.
			("newCategory", _("New category..."), self.onNewCategory),
		)
		self._runMenu(self._tree, evt, evt.GetPoint(), [c[1:] for c in commands if c[0] in applicable])

	def onMore(self, evt):
		"""The commands that are about all workflows rather than the selected item."""
		button = self._buttons["more"]
		self._runMenu(
			button,
			evt,
			wx.Point(0, button.GetSize().height),
			[
				# Translators: an item in the More menu of the manager: adds workflows from a file.
				(_("&Import..."), self.onImport),
				# Translators: an item in the More menu of the manager: saves workflows to a file.
				(_("&Export..."), self.onExport),
				# Translators: an item in the More menu of the manager: adds ready-made workflows.
				(_("Add &starter workflows..."), self.onAddStarterPack),
				# Translators: an item in the More menu of the manager: passwords and keys for workflows.
				(_("Se&crets..."), self.onSecrets),
				# Translators: an item in the More menu of the manager: web services for actions such as Ask AI.
				(_("Ser&vices..."), self.onServices),
				# Translators: an item in the More menu of the manager: shows which workflows are running, to stop them.
				(_("Running &workflows..."), self.onRunning),
				# Translators: an item in the More menu of the manager: shows which workflows ran.
				(_("Run &history"), self.onRunHistory),
			],
		)

	@staticmethod
	def _runMenu(window: wx.Window, evt, position: wx.Point, commands: list) -> None:
		"""Show a menu of ``(label, handler)`` commands and run the chosen one."""
		menu = wx.Menu()
		handlers = {menu.Append(wx.ID_ANY, label).GetId(): handler for label, handler in commands}
		chosen = handlers.get(popup_menu(window, menu, position))
		menu.Destroy()
		if chosen is not None:
			chosen(evt)

	def onSecrets(self, evt):
		try:
			dialog = SecretsDialog(self, self._store)
		except SecretError as e:
			show_error(self, str(e))
			return
		dialog.run()

	def onServices(self, evt):
		ServicesDialog(self, self._store).run()

	def onRunning(self, evt):
		running_dialog.show()

	def onRunHistory(self, evt):
		# NVDA opens the document in a window of its own that does not block this one.
		try:
			history.show()
		except Exception:
			log.error("Keycubes: could not show the run history", exc_info=True)
			# Translators: error when the list of workflows that ran could not be shown.
			show_error(self, _("The run history could not be opened. The NVDA log has the details."))

	# -- export ---------------------------------------------------------------------
	def onExport(self, evt):
		try:
			self._export()
		except (OSError, ValueError, TypeError) as e:
			if isinstance(e, transfer.ExportRefused):
				# Without the reason: users share the log, and it names things from the workflows.
				log.warning("Keycubes: export refused")
			else:
				log.error("Keycubes: export failed", exc_info=True)
			reason = getattr(e, "strerror", None) or e
			# Translators: error when workflows could not be written to a file. {error} is the reason.
			show_error(self, _("The workflows could not be exported: {error}").format(error=reason))

	def _export(self) -> None:
		# Translators: title of the dialogs for exporting workflows.
		title = _("Export workflows")
		workflows = list(self._store.iter_workflows())
		if not workflows:
			# Translators: shown when there is nothing to export.
			show_info(self, _("There are no workflows to export."), title)
			return
		picked = CheckListDialog.ask(
			self,
			title,
			# Translators: the label of the list of workflows to export.
			_("&Workflows to export"),
			[outline.workflow_path(category, workflow) for category, workflow in workflows],
			checked=range(len(workflows)),
		)
		if picked is None:
			self._reportExportCancelled()
			return
		if not picked:
			# Translators: shown when the user accepts a list of workflows without ticking any.
			show_info(self, _("No workflows were selected."), title)
			return
		chosen = self._withTargets(self._store, [workflows[i][1] for i in picked], title)
		if chosen is None:
			self._reportExportCancelled()
			return
		subset = transfer.subset(self._store, chosen)
		pack = transfer.add_questions(subset, self._chooseSecrets, self._askPrompts)
		if pack is None:
			self._reportExportCancelled()
			return
		with wx.FileDialog(
			self,
			title,
			# Translators: the file type shown when picking a file to import or export.
			wildcard=_("JSON files (*.json)|*.json"),
			style=wx.FD_SAVE | wx.FD_OVERWRITE_PROMPT,
		) as dialog:
			if show_modal(dialog) != wx.ID_OK:
				self._reportExportCancelled()
				return
			path = dialog.GetPath()
		transfer.write_pack(path, pack)
		announce_after_focus(
			ngettext(
				# Translators: spoken after saving workflows to a file.
				"Exported {n} workflow to {file}",
				"Exported {n} workflows to {file}",
				len(chosen),
			).format(n=len(chosen), file=os.path.basename(path)),
		)

	def _withTargets(self, store, picked: list, title: str) -> list | None:
		"""``picked`` plus the other workflows they run, if the user wants those too. None if
		the user cancels."""
		missing = transfer.missing_targets(store, picked)
		if not missing:
			return picked
		message = ngettext(
			# Translators: asked when exporting or importing workflows that run others which were not selected.
			# {names} is a list of workflows, one per line.
			"The selected workflows run another workflow that is not selected:\n{names}\n\n"
			"They will not work fully without it. Include it?",
			"The selected workflows run {n} other workflows that are not selected:\n{names}\n\n"
			"They will not work fully without them. Include them?",
			len(missing),
		).format(n=len(missing), names=name_list([workflow_path(cat, wf) for cat, wf in missing]))
		include = ask(self, message, title)
		if include is None:
			return None
		return picked + [workflow for _category, workflow in missing] if include else picked

	@staticmethod
	def _reportExportCancelled() -> None:
		# Translators: spoken when the user cancels an export at any step.
		announce_after_focus(_("Export cancelled. No file was written."))

	def _chooseSecrets(self, candidates: list) -> list | None:
		picked = CheckListDialog.ask(
			self,
			# Translators: title of the dialog for choosing values that an exported file asks for.
			_("Import questions"),
			# Translators: the label of a list of values from the workflows being exported.
			_("&Private values, such as API keys and paths, to leave out and ask for on import"),
			[transfer.candidate_label(candidate) for candidate in candidates],
			checked=(),
		)
		return None if picked is None else [candidates[i] for i in picked]

	def _askPrompts(self, candidates: list) -> list | None:
		return FormDialog.ask(
			self,
			# Translators: title of the dialog for writing the questions an exported file asks.
			_("Import questions"),
			[
				(
					# Translators: the label of a field for a question. {value} is the value it replaces.
					_("Question that replaces {value}").format(value=outline.shorten(candidate.value, 50)),
					candidate.field_label,
				)
				for candidate in candidates
			],
		)

	# -- import -----------------------------------------------------------------------
	def onImport(self, evt):
		self._runImport(self._importFile)

	def onAddStarterPack(self, evt):
		self._runImport(self._importStarterPack)

	def _runImport(self, importer) -> None:
		try:
			importer()
		except (transfer.PackError, SecretError) as e:
			log.warning("Keycubes: import refused", exc_info=True)
			show_error(self, str(e))
		except Exception:
			log.error("Keycubes: import failed", exc_info=True)
			# Translators: error when importing workflows fails for an unknown reason.
			show_error(self, _("The workflows could not be imported. The NVDA log has the details."))

	def _offerStarterPack(self) -> None:
		"""Suggest the starter workflows to someone who has none, once per session."""
		global _starter_offered
		if not self or self.IsBeingDeleted() or _starter_offered:
			return
		# After a damaged file the user has other worries than ready-made workflows.
		if config.problem() or next(self._store.iter_workflows(), None) is not None:
			return
		_starter_offered = True
		if offer(
			self,
			_(
				# Translators: asked when the manager opens and there are no workflows yet. "More" is a button there.
				"You have no workflows yet. Do you want to add some ready-made ones? "
				"You can choose which, and you can also add them later with the More button."
			),
			# Translators: title of the dialogs for adding the workflows that come with the add-on.
			_("Starter workflows"),
		):
			self.onAddStarterPack(None)

	def _importStarterPack(self) -> None:
		# Translators: title of the dialogs for adding the workflows that come with the add-on.
		self._importPack(transfer.read_pack(transfer.starter_pack_path(language())), _("Starter workflows"), trusted=True)

	def _importFile(self) -> None:
		# Translators: title of the dialogs for importing workflows.
		title = _("Import workflows")
		with wx.FileDialog(
			self,
			title,
			# Translators: the file type shown when picking a file to import or export.
			wildcard=_("JSON files (*.json)|*.json"),
			style=wx.FD_OPEN | wx.FD_FILE_MUST_EXIST,
		) as dialog:
			if show_modal(dialog) != wx.ID_OK:
				self._reportImportCancelled()
				return
			path = dialog.GetPath()
		self._importPack(transfer.read_pack(path), title)

	@staticmethod
	def _reportImportCancelled() -> None:
		# Translators: spoken when the user cancels adding workflows, from a file or the starter workflows, at any step.
		announce_after_focus(_("Cancelled. No workflows were added."))

	def _importPack(self, pack: transfer.Pack, title: str, trusted: bool = False) -> None:
		"""Add workflows from ``pack``: choose them, confirm the risk unless the pack is
		``trusted``, answer its questions, and settle which secrets they use."""
		workflows = list(pack.store.iter_workflows())
		if not workflows:
			# Translators: shown when a file chosen for import is valid but empty.
			show_info(self, _("This file has no workflows."), title)
			return
		picked: list | None = [0]
		if len(workflows) > 1:
			picked = CheckListDialog.ask(
				self,
				title,
				# Translators: the label of the list of workflows to import.
				_("&Workflows to import"),
				[outline.workflow_path(category, workflow) for category, workflow in workflows],
				checked=self._firstStarter(workflows) if trusted else range(len(workflows)),
				passages=self._descriptions([workflow for _category, workflow in workflows], trusted),
			)
			if picked is None:
				self._reportImportCancelled()
				return
			if not picked:
				# Translators: shown when the user accepts a list of workflows without ticking any.
				show_info(self, _("No workflows were selected."), title)
				return
		wanted = self._withTargets(pack.store, [workflows[i][1] for i in picked], title)
		if wanted is None:
			self._reportImportCancelled()
			return
		chosen = transfer.subset(pack.store, wanted)
		if not trusted and not confirm_names(self, self._importWarning(chosen, len(wanted)), title):
			self._reportImportCancelled()
			return
		answers = {}
		questions = transfer.pending_questions(pack, chosen)
		if questions:
			values = FormDialog.ask(
				self,
				# Translators: title of the dialog with the questions of an imported file.
				_("Set up imported workflows"),
				[(question.prompt, question.default) for question in questions],
			)
			if values is None:
				self._reportImportCancelled()
				return
			answers = {question.token: value for question, value in zip(questions, values, strict=True)}
		added = transfer.prepare_import(chosen, answers)
		# Only now: an answer, or its default from the file, can be a {secret:name} too.
		imported = [workflow for category in added for workflow in category.workflows]
		settled = settle_imported_secrets(self, imported, self._store, title)
		if settled is None:
			self._reportImportCancelled()
			return
		stored, services = list(settled.stored), None
		before = [(category, list(category.workflows)) for category in self._store.categories]
		servicesBefore = list(self._store.services)
		try:
			services = settle_imported_services(self, chosen, self._store, title)
			if services is not None:
				stored += services.stored
				self._store.services.extend(services.added)
				if trusted:
					transfer.add_to_categories(self._store, added)
				else:
					self._store.categories.extend(added)
				isNew = outline.index_of(self._store.categories, added[0]) >= 0
				self._refreshTree(Node(CATEGORY, added[0]) if isNew else Node(WORKFLOW, imported[0]))
		except Exception:
			for category, workflowsBefore in before:
				category.workflows[:] = workflowsBefore
			self._store.categories[:] = [category for category, _workflows in before]
			self._store.services[:] = servicesBefore
			delete_added(stored)
			raise
		if services is None:
			delete_added(stored)
			self._reportImportCancelled()
			return
		self._tree.SetFocus()
		message = ngettext(
			# Translators: spoken after adding workflows from a file.
			"Added {n} workflow",
			"Added {n} workflows",
			len(wanted),
		).format(n=len(wanted))
		if settled.missing:
			message += ". " + ngettext(
				# Translators: spoken after adding workflows that use secrets which do not exist yet.
				"{n} secret is still missing",
				"{n} secrets are still missing",
				settled.missing,
			).format(n=settled.missing)
		if transfer.lacks_service(imported, self._store):
			# Translators: spoken after adding workflows that need a service, while there is none. "More" and "Services"
			# are commands of the manager.
			message += ". " + _("Some actions need a service. Add one with More, Services.")
		# Translators: spoken after adding workflows from a file, at the end of a sentence with a full stop or without. OK is
		# the button of the manager.
		message = message.rstrip(".") + ". " + _("Press OK to save.")
		announce_after_focus(message)

	def _firstStarter(self, workflows: list) -> list[int]:
		"""Which of the starter workflows are checked at first: only the first one, unless the user has it. With all of them,
		someone who just accepts the list would have to answer questions about their city and folders."""
		own = {outline.workflow_path(category, workflow) for category, workflow in self._store.iter_workflows()}
		return [] if outline.workflow_path(*workflows[0]) in own else [0]

	@staticmethod
	def _descriptionLabel(trusted: bool) -> str:
		if trusted:
			# Translators: the label of the field for what a workflow does and needs, which its author can fill in.
			return _("Descr&iption")
		# Translators: the label of a field with what the author of an imported file says about the workflows in it.
		# These are not the words of Keycubes, and the label has to make that clear.
		return _("&Description by the author of the file")

	def _descriptions(self, workflows: list, trusted: bool) -> list:
		"""A Passage for each workflow of a file, or none if the file describes none of them."""
		if not any(workflow.description for workflow in workflows):
			return []
		label = self._descriptionLabel(trusted)
		return [Passage(label, transfer.readable_description(workflow)) for workflow in workflows]

	def _importWarning(self, chosen, count: int) -> list:
		"""What the user should know before importing ``count`` workflows, for confirm_names."""
		parts: list = [
			ngettext(
				# Translators: the warning before importing workflows.
				"This workflow can control your computer. Import it only if you trust where it comes from.",
				"These {n} workflows can control your computer. "
				"Import them only if you trust where they come from.",
				count,
			).format(n=count),
		]
		powerful = transfer.powerful_imports(chosen, self._store)
		if powerful:
			parts.append(
				ngettext(
					# Translators: added to the warning before importing workflows that contain actions such as Run
					# a script, Press keys, Download file, or actions of other add-ons.
					"{n} workflow could do everything that you can do, such as running programs or reading your "
					"saved passwords, and Keycubes cannot check what it does.",
					"{n} workflows could do everything that you can do, such as running programs or reading your "
					"saved passwords, and Keycubes cannot check what they do.",
					len(powerful),
				).format(n=len(powerful)),
			)
			parts.append(
				NameList(
					_(
						# Translators: the label of a list of workflows, when importing them.
						"Workflows that run or control programs, change files, contact other computers, or record from "
						"the microphone:"
					),
					[workflow_path(category, workflow) for category, workflow in powerful],
				),
			)
		variables = transfer.changed_variables(chosen, self._store)
		if variables:
			# Translators: the label of a list of remembered variables, when importing workflows.
			parts.append(NameList(_("Variables of your own workflows that they can change:"), variables))
		automatic = transfer.automatic_count(chosen)
		if automatic:
			parts.append(
				ngettext(
					# Translators: added to the warning before importing workflows with an automatic trigger.
					"{n} workflow runs automatically. It is added disabled, so you can check it first.",
					"{n} workflows run automatically. They are added disabled, so you can check them first.",
					automatic,
				).format(n=automatic),
			)
		described = transfer.descriptions(chosen)
		if described:
			parts.append(
				ngettext(
					# Translators: added to the warning before importing workflows, if the file describes them. NVDA reads
					# this, but not the field with the description, which comes next.
					"What the author of the file says about it is in the next field.",
					"What the author of the file says about them is in the next field.",
					count,
				)
			)
			parts.append(Passage(self._descriptionLabel(trusted=False), described))
		# Translators: the question at the end of the warning before importing workflows.
		parts.append(_("Do you want to continue?"))
		return parts

	# -- closing ------------------------------------------------------------------------
	def _hasChanges(self) -> bool:
		return self._store.to_dict() != self._original.to_dict()

	def _save(self) -> bool:
		"""Save the store, or say that it did not work. The dialog may close only if this is True."""
		if config.set_store(copy.deepcopy(self._store)):  # a copy, because the plugin uses it from now on
			return True
		show_error(
			self,
			_(
				# Translators: error when the workflows could not be written to disk. OK is the button that saves them and
				# closes the manager.
				"Your workflows could not be saved, so the ones from before stay in use. Your changes are still "
				"here. Press OK in the manager to try again."
			),
		)
		return False

	def onOk(self, evt):
		if self._save():
			self._forgetCopies()
			super().onOk(evt)

	def onCancel(self, evt):
		if self._hasChanges() and not nvda_is_exiting():
			save = ask_to_save(
				self,
				# Translators: asked when the user closes the manager without saving.
				_("Do you want to save the changes to your workflows?"),
				# Translators: title of the question about unsaved changes.
				_("Unsaved changes"),
			)
			if save is None:
				return
			if save:
				self.onOk(evt)
				return
		self._forgetCopies()
		super().onCancel(evt)

	def _forgetCopies(self) -> None:
		config.unfollow(self._store)
		config.unfollow(self._original)

	def closeForReload(self) -> None:
		"""Close because the plugin is being unloaded. There is no time to ask."""
		if self._hasChanges() or has_unsaved_edits(self):
			# Translators: spoken when reloading NVDA's plugins closes the manager.
			announce_after_focus(_("Keycubes was closed. Unsaved changes were lost."), closing=self)
		close_when_idle(self)


def _after_typing(manager: weakref.ref, typed: int) -> None:
	dialog = manager()
	if dialog:  # neither released nor destroyed
		dialog.reportMatches(typed)


def close_manager() -> None:
	"""Close the manager if it is open. Call this when the plugin terminates: a dialog
	left behind would run the old code and overwrite whatever the new code saves."""
	if nvda_is_exiting():
		return  # NVDA closes every window itself
	for window in wx.GetTopLevelWindows():
		if isinstance(window, KeycubesDialog):
			window.closeForReload()
