# -*- coding: UTF-8 -*-
# Keycubes - the add-on's translation functions.
#
# addonHandler.initTranslation() only affects the module that calls it. Any other module
# would silently use the `_` builtin, which looks strings up in NVDA's own catalogue and
# never finds this add-on's translations. So it is called once here, and every module
# with user-facing strings imports the functions from this one.

from __future__ import annotations

import builtins
from typing import Iterable

import addonHandler
from logHandler import log

try:
	addonHandler.initTranslation()  # defines _, ngettext, pgettext in this module
except addonHandler.AddonError:
	# Running from the scratchpad: there is no add-on, so there is no catalogue.
	log.debug("Keycubes: not running as an installed add-on; strings stay in English")

_ = globals().get("_", builtins._)
ngettext = globals().get("ngettext", builtins.ngettext)
pgettext = globals().get("pgettext", builtins.pgettext)


def language() -> str:
	"""The language of NVDA's interface, such as "en", "ar" or "pt_BR"."""
	import languageHandler

	return languageHandler.getLanguage()


def join_list(items: Iterable[str]) -> str:
	"""``items`` as a list within a sentence. Arabic, for one, has a comma of its own."""
	# Translators: separates the items of a list within a sentence, such as the names of apps or workflows.
	return _(", ").join(items)
