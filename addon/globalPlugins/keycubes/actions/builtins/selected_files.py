# -*- coding: UTF-8 -*-
# Keycubes - built-in action: the files that are selected in the file manager.

from __future__ import annotations

from ..base import KeycubesAction
from ..registry import register
from ...translation import _
from ._file_manager import selected_files


class SelectedFilesAction(KeycubesAction):
	id = "selectedFiles"
	# Translators: display name of the action that returns the paths of the selected files.
	displayName = _("Get selected files")
	# Translators: the action-picker category for data actions.
	category = _("Data")
	producesOutput = True

	def run(self, ctx, params, input):
		files = selected_files(ctx)
		if not files:
			# Translators: error when the selection in a file manager has no files, or only folders.
			raise RuntimeError(_("No file is selected."))
		return "\n".join(files)


register(SelectedFilesAction)
