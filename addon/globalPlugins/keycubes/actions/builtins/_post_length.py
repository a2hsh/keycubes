# -*- coding: UTF-8 -*-
# Keycubes - how long X considers a text to be (not an action). Imports nothing from NVDA.
#
# X does not count characters. It gives each one a weight, and counts links and emoji in a way of
# their own. The numbers come from the configuration that X publishes with its library
# twitter-text, version 3. That library knows every top-level domain. Here, an address without
# http:// is only taken for a link if it ends in a country code or one of the usual endings.

from __future__ import annotations

import re

from ...normalization import normalized

_LINK_LENGTH = 23
_EMOJI_LENGTH = 2
# Most alphabets, and the usual punctuation. Everything else counts twice, such as Chinese.
_SINGLE = ((0, 4351), (8192, 8205), (8208, 8223), (8242, 8247))

# ---------------------------------------------------------------------------
# Links
# ---------------------------------------------------------------------------
_COUNTRIES = (
	"ac ad ae af ag ai al am ao aq ar as at au aw ax az ba bb bd be bf bg bh bi bj bm bn bo br bs bt bw by bz "
	"ca cc cd cf cg ch ci ck cl cm cn co cr cu cv cw cx cy cz de dj dk dm do dz ec ee eg er es et eu fi fj fk "
	"fm fo fr ga gb gd ge gf gg gh gi gl gm gn gp gq gr gs gt gu gw gy hk hm hn hr ht hu id ie il im in io iq "
	"ir is it je jm jo jp ke kg kh ki km kn kp kr kw ky kz la lb lc li lk lr ls lt lu lv ly ma mc md me mg mh "
	"mk ml mm mn mo mp mq mr ms mt mu mv mw mx my mz na nc ne nf ng ni nl no np nr nu nz om pa pe pf pg ph pk "
	"pl pm pn pr ps pt pw py qa re ro rs ru rw sa sb sc sd se sg sh si sk sl sm sn so sr ss st su sv sx sy sz "
	"tc td tf tg th tj tk tl tm tn to tr tt tv tw tz ua ug uk us uy uz va vc ve vg vi vn vu wf ws ye yt za zm zw"
)
_OTHERS = (
	"academy agency app art asia biz blog business cafe center chat city cloud club codes com community company "
	"consulting design dev digital edu education email events fm foundation fun game games global gov group guide "
	"help host info int international jobs lab land law legal life link live ltd market media mil mobi money museum "
	"name net network news one online org page photos plus press pro review run school science services shop show "
	"site social software solutions space store studio support team tech technology tel tips today tools top travel "
	"video wiki work works world xyz zone"
)
_ENDINGS = "|".join(sorted({*_COUNTRIES.split(), *_OTHERS.split()}, key=len, reverse=True))
_LATIN = r"\u00c0-\u00d6\u00d8-\u00f6\u00f8-\u024f"
_LABELS = r"(?:[a-z0-9%s](?:[a-z0-9_%s-]*[a-z0-9%s])?\.)+" % (_LATIN, _LATIN, _LATIN)
_PATH = r"[a-z\u0400-\u04ff0-9!*';:=+,.$/%%#\[\]\-\u2013_~@|&%s]" % _LATIN
_PATH_END = r"[a-z\u0400-\u04ff0-9=_#/+\-%s]" % _LATIN
_LINK_RE = re.compile(
	# What comes before it: not a letter, and not the @ of an e-mail address. This also means that no
	# word is searched more than once, however long it is.
	r"(?<![a-z0-9" + _LATIN + r"@\uff20$#\uff03\u202a-\u202e])"
	r"(?:https?://(?:[\w-]+\.)+[^\W\d_]{2,}|(?<![-_./])" + _LABELS + "(?:" + _ENDINGS + "))"
	r"(?![a-z0-9@+-])"
	r"(?::\d+)?"
	r"(?:/(?:(?:" + _PATH + r"|\(" + _PATH + r"+\))*(?:" + _PATH_END + r"|\(" + _PATH + r"+\)))?)?"
	r"(?:\?[a-z0-9!?*'@();:&=+$/%#\[\]\-_.,~|]*[a-z0-9\-_&=#/])?",
	re.IGNORECASE,
)

# ---------------------------------------------------------------------------
# Emoji
# ---------------------------------------------------------------------------
# Only those of several parts need a pattern: a single one has the weight 2 anyway.
_PICTURE = (
	r"[\u00a9\u00ae\u203c\u2049\u2122\u2139\u2194-\u21aa\u231a-\u23ff\u24c2\u25aa-\u25fe\u2600-\u27bf"
	r"\u2934\u2935\u2b05-\u2b55\u3030\u303d\u3297\u3299\U0001f000-\U0001faff]"
)
_VARIATION = r"[\ufe0e\ufe0f]"
_SKIN = r"[\U0001f3fb-\U0001f3ff]"
_PART = _PICTURE + "(?:" + _SKIN + "|" + _VARIATION + ")?"
_EMOJI_RE = re.compile(
	r"[\U0001f1e6-\U0001f1ff]{2}"  # the flag of a country
	r"|[0-9#*]\ufe0f?\u20e3"  # a key, such as 1 in a square
	r"|\U0001f3f4[\U000e0020-\U000e007e]+\U000e007f"  # the flag of a region, such as Scotland
	r"|" + _PART + r"(?:\u200d" + _PART + r")+"  # a family, for example
	r"|" + _PICTURE + "(?:" + _SKIN + "|" + _VARIATION + ")"
)


def post_length(text: str) -> int:
	"""The length of ``text`` as X counts it for a post."""
	text = normalized("NFC", text.replace("\r\n", "\n"))
	text, links = _LINK_RE.subn("", text)
	text, emoji = _EMOJI_RE.subn("", text)
	return links * _LINK_LENGTH + emoji * _EMOJI_LENGTH + sum(map(_weight, text))


def _weight(character: str) -> int:
	code = ord(character)
	return 1 if any(first <= code <= last for first, last in _SINGLE) else 2
