"""Small builders shared by the tests."""

import os
import types

# The computers that run the tests on GitHub are shared. The same test can take several times longer there than an hour
# before. What these limits are for is far beyond that: something that hangs, or a time that grows with the square of
# the length.
_ROOM = 5 if os.environ.get("CI") else 1


def at_most(seconds):
	"""The longest time that something may take in a test. Use it for every limit that is measured by the clock."""
	return seconds * _ROOM


def action(type_, **params):
	from keycubes.model import Action

	return Action(type=type_, params=params)


def run_from(category_id):
	"""An action that runs the workflows of a category. Keycubes has none itself, but other add-ons can have fields
	of the kind "category"."""
	from keycubes.actions import registry
	from keycubes.actions.base import Field, KeycubesAction

	class RunFromCategory(KeycubesAction):
		id = displayName = "test.runFrom"
		category = "Flow"
		fields = [Field("categoryId", "Category", "category")]

	# As if it were one of Keycubes, because the actions of others always count as powerful.
	RunFromCategory.__module__ = "keycubes.actions.builtins.test"
	if registry.get(RunFromCategory.id) is None:
		registry.register(RunFromCategory)
	return action(RunFromCategory.id, categoryId=category_id)


class RecogImageInfo:
	"""As in NVDA 2026.1, which refuses positions left of or above the main screen."""

	def __init__(self, left, top, width, height, factor):
		if left < 0 or top < 0 or width <= 0 or height <= 0:
			raise ValueError("Image not visible (invalid screen coordinates)")
		self.screenLeft, self.screenTop, self.screenWidth, self.screenHeight = left, top, width, height
		self.recogWidth, self.recogHeight = int(width * factor), int(height * factor)


class Items:
	"""FolderItems of the shell."""

	def __init__(self, items):
		self._items = items
		self.Count = len(items)

	def Item(self, index):
		return self._items[index]


def _item(path):
	return types.SimpleNamespace(Name=os.path.basename(path), Path=str(path))


class Explorer:
	"""A folder window as Shell.Application lists it."""

	def __init__(self, title, focused=None, selected=(), window=100):
		self.HWND, self.LocationName = window, title
		self.Document = types.SimpleNamespace(
			FocusedItem=focused and _item(focused),
			SelectedItems=lambda: Items([_item(path) for path in selected]),
		)
