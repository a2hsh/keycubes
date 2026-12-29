# -*- coding: UTF-8 -*-
# Keycubes - built-in action: send a web (HTTP) request, described by fields or by a cURL
# command. A cURL command is read by _curl.py and sent like any other request; curl itself is
# not used.
#
# There is no main field: "Input from" is the body of the request, and a blank body has to
# stay blank rather than send a result somewhere that nobody meant to send.

from __future__ import annotations

import json

from ..base import FormState, KeycubesAction, Field
from ..registry import register
from ...translation import _
from ._curl import parse_curl
from ._util import empty_field, interpolate_json, unknown_choice
from ._web import Response, fetch, has_header, parse_headers, request_timeout, timeout_field

FIELDS, CURL = "fields", "curl"


def _is_json_document(text: str) -> bool:
	if not text.lstrip().startswith(("{", "[")):
		return False
	try:
		json.loads(text)
		return True
	except (ValueError, RecursionError):
		return False


class WebRequestAction(KeycubesAction):
	id = "webRequest"
	# Translators: the action-picker category for web actions.
	category = _("Web")
	# Translators: display name of the action that sends an HTTP request.
	displayName = _("Web request")
	fields = [
		Field(
			"how",
			# Translators: the field of the Web request action for how the request is described.
			_("&How"),
			"choice",
			choices=[
				# Translators: a choice of the Web request action for how the request is described.
				(FIELDS, _("Fill in the fields")),
				# Translators: a choice of the Web request action for how the request is described.
				(CURL, _("Paste a cURL command")),
			],
			default=FIELDS,
			optional=False,
		),
		# Translators: the field for a cURL command that the user has copied from a browser or a guide.
		Field("command", _("&cURL command"), "multiline", optional=False),
		Field(
			"method",
			# Translators: the method field of the Web request action.
			_("&Method"),
			"choice",
			choices=[("GET", "GET"), ("POST", "POST"), ("PUT", "PUT"), ("DELETE", "DELETE")],
			default="GET",
			optional=False,
		),
		# Translators: the URL field of the Web request action.
		Field("url", _("&URL"), "text", optional=False),
		# Translators: the body field of the Web request action.
		Field("body", _("&Body"), "multiline"),
		# Translators: the headers field of the Web request action.
		Field("headers", _("Hea&ders (one 'Name: value' per line)"), "multiline", more=True),
		timeout_field(),
	]
	consumesInput = True
	producesOutput = True

	def summarize(self, params):
		from ...outline import placeholders_in

		if params.get("how") == CURL:
			detail = params.get("command", "")
		else:
			# The query, the headers and the body are long, and say less than where the request goes. The tree names the
			# placeholders in them by itself.
			address, _mark, query = params.get("url", "").strip().removeprefix("https://").partition("?")
			more = [query, params.get("headers", ""), params.get("body", "") if params.get("method") != "GET" else ""]
			detail = address + "…" * (any(map(str.strip, more)) and not any(map(placeholders_in, more)))
		return "%s: %s" % (self.displayName, detail) if detail else self.displayName

	def form_state(self, values):
		if values.get("how") == CURL:
			return FormState(disabled={"method", "url", "body", "headers"})
		disabled = {"command"}
		# A GET request has no body; otherwise the input, when set, supplies it.
		if values.get("method") == "GET" or values.get("inputFrom", "none") != "none":
			disabled.add("body")
		return FormState(disabled=disabled)

	def run(self, ctx, params, input):
		how = params.get("how", FIELDS)
		if how == CURL:
			return self._run_curl(ctx, params, input)
		if how != FIELDS:
			raise unknown_choice(how)
		return self._run_fields(ctx, params, input).text()

	@staticmethod
	def _run_curl(ctx, params, input) -> str:
		command = params.get("command", "")
		if not command.strip():
			raise empty_field(WebRequestAction, "command")
		request = parse_curl(command, ctx)
		response = fetch(
			ctx,
			request.url,
			method=request.method,
			headers=request.headers,
			body=request.body,
			timeout=request.max_time or request_timeout(ctx, params),
			private=[*request.private, input],
		)
		if request.method == "HEAD":
			# There is no body; like curl -I, return the headers.
			lines = ["%d %s" % (response.status, response.reason)]
			return "\n".join(lines + ["%s: %s" % item for item in response.headers.items()])
		return response.text()

	@staticmethod
	def _run_fields(ctx, params, input) -> Response:
		url = ctx.interpolate(params.get("url", "")).strip()
		if not url:
			raise empty_field(WebRequestAction, "url")
		method = (params.get("method") or "GET").strip().upper()
		headers = parse_headers(ctx, params.get("headers", ""))
		data = None
		if method != "GET":
			# The input, if the user chose one, replaces the body.
			body = input if input else interpolate_json(ctx, params.get("body", ""))
			if body:
				data = body.encode("utf-8", "replace")
				if not has_header(headers, "Content-Type") and _is_json_document(body):
					headers["Content-Type"] = "application/json"
		return fetch(
			ctx,
			url,
			method=method,
			headers=headers,
			body=data,
			timeout=request_timeout(ctx, params),
			private=[input, *ctx.inserted_values],
		)


register(WebRequestAction)
