# -*- coding: UTF-8 -*-
# Keycubes - built-in action: make pictures smaller, or save them as another type. The results are
# new files in the temporary folder for pictures.

from __future__ import annotations

from ... import temp_files
from ...translation import _
from ..base import Field, KeycubesAction
from ..registry import register
from ._file_list import files_in_text
from ._images import changed, not_saved
from ._numbers import whole_number
from ._util import empty_field, unknown_choice

JPEG, PNG = "jpeg", "png"
_EXTENSIONS = {JPEG: ".jpg", PNG: ".png"}
FORMATS = [
	# Translators: the type of file in which the Change image action saves a picture.
	(JPEG, _("JPEG, for photos")),
	# Translators: the type of file in which the Change image action saves a picture.
	(PNG, _("PNG, for screenshots and transparent images")),
]
_LONGEST_SIDE = 1600
# Fewer than the folder for pictures keeps, or the first results would be gone at the end.
_MAX_IMAGES = 100


class ChangeImageAction(KeycubesAction):
	id = "changeImage"
	# Translators: the action-picker category for actions that read or use what is on the screen.
	category = _("Screen")
	# Translators: display name of the action that makes pictures smaller or converts them.
	displayName = _("Change image")
	consumesInput = True
	producesOutput = True
	mainField = "files"
	fields = [
		# Translators: the main field of the Change image action, for the pictures to work on.
		Field("files", _("&Image files, one path per line"), "multiline", optional=False),
		# Translators: a field of the Change image action: how wide or high the new picture is at most.
		Field("longestSide", _("&Longest side at most (pixels)"), "int", default=_LONGEST_SIDE),
		# Translators: a field of the Change image action: the type of the new file.
		Field("format", _("&Save as"), "choice", choices=FORMATS, default=JPEG),
	]
	summaryTemplate = "{files}"

	def run(self, ctx, params, input):
		text = input if input else ctx.interpolate(params.get("files", ""))
		files = files_in_text(text, ctx._run.cancelled)
		ctx.check_cancelled()
		if not files:
			raise empty_field(self, "files")
		if len(files) > _MAX_IMAGES:
			raise RuntimeError(
				# Translators: error when the Change image action gets too many files. {limit} is a number.
				_("There are more than {limit} images. Choose fewer.").format(limit=_MAX_IMAGES)
			)
		longest_side = whole_number(params.get("longestSide"), _LONGEST_SIDE)
		if longest_side < 1:
			# Translators: error when a picture should be made smaller than one pixel.
			raise ValueError(_("The longest side must have at least 1 pixel."))
		chosen = params.get("format", JPEG)
		if chosen not in _EXTENSIONS:
			raise unknown_choice(chosen)
		results = []
		for number, path in enumerate(files, 1):
			ctx.check_cancelled()
			try:
				results.append(_change(path, longest_side, chosen))
			except RuntimeError as e:
				if len(files) == 1:
					raise
				raise RuntimeError(
					# Translators: an error about one of several pictures. {number} is its position in the list, and
					# {error} a sentence about the problem.
					_("Image {number}: {error}").format(number=number, error=e)
				) from None
		return "\n".join(results)


def _change(path: str, longest_side: int, kind: str) -> str:
	"""The path of a new file with the changed picture. Raises RuntimeError with a message for the user."""
	data = changed(path, longest_side, as_png=kind == PNG)
	try:
		result = temp_files.new_path(_EXTENSIONS[kind])
		with open(result, "wb") as f:
			f.write(data)
	except OSError:
		raise not_saved() from None
	return result


register(ChangeImageAction)
