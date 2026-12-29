# -*- coding: UTF-8 -*-
# Keycubes - built-in action: read / edit parts of a URL.

from __future__ import annotations

import re
import urllib.parse

from ..base import Field, FormState, KeycubesAction
from ..registry import register
from ...translation import _
from ._util import empty_field, unknown_choice

MODES = [
	# Translators: URL mode: read a query parameter's value.
	("getQuery", _("Get query parameter")),
	# Translators: URL mode: set/add a query parameter.
	("setQuery", _("Set query parameter")),
	# Translators: URL mode: remove a query parameter.
	("removeQuery", _("Remove query parameter")),
	# Translators: URL mode: the host part.
	("host", _("Host")),
	# Translators: URL mode: the path part.
	("path", _("Path")),
]

_NEEDS_NAME = {"getQuery", "setQuery", "removeQuery"}


class UrlToolAction(KeycubesAction):
	id = "urlTool"
	# Translators: the action-picker category for web actions.
	category = _("Web")
	# Translators: display name of the URL tool action.
	displayName = _("URL tool")
	consumesInput = True
	producesOutput = True
	mainField = "url"
	fields = [
		# Translators: the URL field of the URL tool action.
		Field("url", _("&URL"), "text", optional=False),
		# Translators: the mode field of the URL tool action.
		Field("mode", _("&Mode"), "choice", choices=MODES, default="getQuery", optional=False),
		# Translators: the parameter-name field of the URL tool action.
		Field("name", _("&Parameter name"), "text"),
		# Translators: the parameter-value field of the URL tool action.
		Field("value", _("&Value (for set)"), "text"),
	]
	summaryTemplate = "{mode}"

	def form_state(self, values):
		disabled = set()
		mode = values.get("mode")
		if mode not in _NEEDS_NAME:
			disabled.add("name")
		if mode != "setQuery":
			disabled.add("value")
		return FormState(disabled=disabled)

	def run(self, ctx, params, input):
		url = (input if input else ctx.interpolate(params.get("url", ""))).strip()
		if not url:
			raise empty_field(self, "url")
		mode = params.get("mode", "getQuery")
		if mode not in dict(MODES):
			raise unknown_choice(mode)
		name = ctx.interpolate(params.get("name", "")).strip()
		if mode in _NEEDS_NAME and not name:
			raise empty_field(self, "name")
		# Without a scheme, "example.com/page" would be read as a path with no host.
		prefix = "" if re.match(r"[A-Za-z][A-Za-z0-9+.-]*:(?!\d)|//|/", url) else "//"
		try:
			parts = urllib.parse.urlsplit(prefix + url)
		except ValueError:
			# Translators: error when a web address is not valid.
			raise ValueError(_("The web address is not valid.")) from None
		if mode == "host":
			return parts.netloc.rpartition("@")[2]  # without any user name and password
		if mode == "path":
			return parts.path
		query = urllib.parse.parse_qsl(parts.query, keep_blank_values=True)
		if mode == "getQuery":
			for key, value in query:
				if key == name:
					return value
			return ""
		if mode == "setQuery":
			value = ctx.interpolate(params.get("value", ""))
			query = [(k, v) for k, v in query if k != name] + [(name, value)]
		else:  # removeQuery
			query = [(k, v) for k, v in query if k != name]
		new_query = urllib.parse.urlencode(query)
		return urllib.parse.urlunsplit(parts._replace(query=new_query)).removeprefix(prefix)


register(UrlToolAction)
