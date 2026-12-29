# -*- coding: UTF-8 -*-
# Keycubes - built-in action: encode / decode / hash text.

from __future__ import annotations

from ..base import Field, KeycubesAction
from ..registry import register
from ...translation import _
from ._util import unknown_choice

MODES = [
	# Translators: encode mode: Base64 encode.
	("b64enc", _("Base64 encode")),
	# Translators: encode mode: Base64 decode.
	("b64dec", _("Base64 decode")),
	# Translators: encode mode: hex encode.
	("hexenc", _("Hex encode")),
	# Translators: encode mode: hex decode.
	("hexdec", _("Hex decode")),
	# Translators: encode mode: URL-encode (percent-encode).
	("urlenc", _("URL-encode")),
	# Translators: encode mode: URL-decode.
	("urldec", _("URL-decode")),
	# Translators: encode mode: MD5 hash.
	("md5", _("MD5 hash")),
	# Translators: encode mode: SHA-1 hash.
	("sha1", _("SHA-1 hash")),
	# Translators: encode mode: SHA-256 hash.
	("sha256", _("SHA-256 hash")),
]


class EncodeAction(KeycubesAction):
	id = "encode"
	# Translators: the action-picker category for data actions.
	category = _("Data")
	# Translators: display name of the encode/decode/hash action.
	displayName = _("Encode, decode or hash")
	consumesInput = True
	producesOutput = True
	mainField = "text"
	fields = [
		# Translators: the text field of the encode action.
		Field("text", _("&Text"), "multiline", optional=False),
		# Translators: the mode field of the encode action.
		Field("mode", _("&Mode"), "choice", choices=MODES, default="b64enc", optional=False),
	]
	summaryTemplate = "{mode}"

	def run(self, ctx, params, input):
		import base64
		import hashlib
		import urllib.parse

		text = input if input else ctx.interpolate(params.get("text", ""))
		mode = params.get("mode", "b64enc")
		data = text.encode("utf-8")
		try:
			if mode == "b64enc":
				return base64.b64encode(data).decode("ascii")
			if mode == "b64dec":
				# Accept the URL-safe alphabet, missing padding and line breaks as well.
				compact = "".join(text.split()).translate(str.maketrans("-_", "+/")).rstrip("=")
				padded = compact + "=" * (-len(compact) % 4)
				return base64.b64decode(padded, validate=True).decode("utf-8", "replace")
			if mode == "hexenc":
				return data.hex()
			if mode == "hexdec":
				return bytes.fromhex(text.strip()).decode("utf-8", "replace")
			if mode == "urlenc":
				return urllib.parse.quote(text, safe="")
			if mode == "urldec":
				return urllib.parse.unquote(text)
			if mode in ("md5", "sha1", "sha256"):
				return hashlib.new(mode, data).hexdigest()
		except ValueError:
			# Translators: error when text could not be decoded (it is not valid Base64 or hex).
			raise ValueError(_("The text is not valid for this kind of decoding.")) from None
		raise unknown_choice(mode)


register(EncodeAction)
