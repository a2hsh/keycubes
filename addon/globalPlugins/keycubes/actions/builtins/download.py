# -*- coding: UTF-8 -*-
# Keycubes - built-in action: download a URL to a file.

from __future__ import annotations

from ..base import Field, KeycubesAction
from ..registry import register
from ...translation import _
from ._util import clean_path, empty_field
from ._web import fetch_to_file, request_timeout, timeout_field

# For the whole download. A connection that stops sending data fails much sooner.
_TIMEOUT_S = 1800


class DownloadAction(KeycubesAction):
	id = "download"
	# Translators: the action-picker category for web actions.
	category = _("Web")
	# Translators: display name of the download-file action.
	displayName = _("Download file")
	consumesInput = True
	producesOutput = True
	mainField = "url"
	fields = [
		# Translators: the URL field of the download action.
		Field("url", _("&URL"), "text", optional=False),
		# Translators: the destination path field of the download action.
		Field("path", _("Save to &path"), "path", optional=False, pathMode="save"),
		timeout_field(_TIMEOUT_S),
	]
	summaryTemplate = "{url}"

	def run(self, ctx, params, input):
		url = (input if input else ctx.interpolate(params.get("url", ""))).strip()
		path = clean_path(ctx.interpolate(params.get("path", "")))
		if not url:
			raise empty_field(self, "url")
		if not path:
			raise empty_field(self, "path")
		timeout = request_timeout(ctx, params, _TIMEOUT_S)
		fetch_to_file(ctx, url, path, timeout=timeout, on_percent=lambda percent: ctx.set_status(percent=percent))
		return path  # the saved path flows on as the result


register(DownloadAction)
