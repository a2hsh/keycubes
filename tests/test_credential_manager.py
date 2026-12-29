"""The Credential Manager wrapper, against a fake of the Windows functions.

No test may reach the real Credential Manager: it holds the passwords of whoever runs them.
"""

import ctypes
import random

import pytest

_NOT_FOUND = 1168


class FakeAdvapi32:
	"""The four functions with the behaviour the wrapper relies on. Like the real ones, they
	see a name only up to its first NUL character."""

	def __init__(self, module):
		self._cm = module
		self.items = {}  # name -> (bytes, user)
		self.calls = 0
		self._alive = []

	def _native(self, name):
		self.calls += 1
		return ctypes.c_wchar_p(name).value

	def _missing(self):
		ctypes.set_last_error(_NOT_FOUND)
		return 0

	def _pointer(self, name):
		data, user = self.items[name]
		credential = self._cm._Credential(
			Type=1,
			TargetName=name,
			CredentialBlobSize=len(data),
			CredentialBlob=(ctypes.c_ubyte * len(data)).from_buffer_copy(data),
			UserName=user,
		)
		self._alive.append(credential)
		return ctypes.pointer(credential)

	def CredReadW(self, target, _type, _flags, found):
		name = self._native(target)
		if name not in self.items:
			return self._missing()
		found._obj.contents = self._pointer(name).contents
		return 1

	def CredWriteW(self, credential, _flags):
		item = credential._obj
		self.calls += 1
		data = ctypes.string_at(item.CredentialBlob, item.CredentialBlobSize)
		self.items[item.TargetName] = (data, item.UserName)
		return 1

	def CredDeleteW(self, target, _type, _flags):
		return 1 if self.items.pop(self._native(target), None) else self._missing()

	def CredEnumerateW(self, _filter, _flags, count, items):
		if not self.items:
			return self._missing()
		array = (self._cm._CredentialPtr * len(self.items))(*map(self._pointer, self.items))
		self._alive.append(array)
		count._obj.value = len(self.items)
		ctypes.memmove(items, ctypes.byref(ctypes.pointer(array)), ctypes.sizeof(ctypes.c_void_p))
		return 1

	def CredFree(self, _pointer):
		pass


@pytest.fixture
def cm(nvda, monkeypatch):
	from keycubes import credential_manager

	monkeypatch.setattr(credential_manager, "_advapi32", FakeAdvapi32(credential_manager))
	return credential_manager


@pytest.mark.parametrize("value", ["sk-123", "كلمة سر", "a" * 2560, "line\nbreak"])
def test_round_trip(cm, value):
	cm.write("target", value, "user", "comment")
	assert cm.read("target") == value


def test_replace_list_and_delete(cm):
	assert cm.list_all() == []
	cm.write("target", "one", "someone", "")
	cm.write("target", "two", "someone", "")
	cm.write("Another", "x", "", "")
	assert cm.read("target") == "two"
	assert cm.list_all() == [cm.CredentialInfo("Another", ""), cm.CredentialInfo("target", "someone")]
	assert cm.delete("target")
	assert cm.read("target") is None
	assert not cm.delete("target")


@pytest.mark.parametrize("value", ["ع" * 1281, "nul\0", "\x1b[0m", "half \ud83d", "\ue000"])
def test_values_that_could_not_be_read_back_are_refused(cm, value):
	with pytest.raises(ValueError):
		cm.write("target", value, "", "")
	assert cm._advapi32.items == {}


def test_a_nul_in_a_name_never_reaches_windows(cm):
	cm.write("Keycubes/key", "value", "", "")
	before = cm._advapi32.calls
	name = "Keycubes/key\0x"
	for call in (
		lambda: cm.read(name),
		lambda: cm.delete(name),
		lambda: cm.write(name, "other", "", ""),
		lambda: cm.write("a", "other", "user\0", ""),
		lambda: cm.write("a", "other", "", "comment\0"),
	):
		with pytest.raises(ValueError, match="NUL"):
			call()
	assert cm._advapi32.calls == before
	assert cm.read("Keycubes/key") == "value"


@pytest.mark.parametrize("ending", [b"", b"\0", b"\0\0"])
@pytest.mark.parametrize("encoding", ["utf-8", "utf-16-le"])
@pytest.mark.parametrize(
	"text",
	["token-123", "token12", "a", "ab", "é", "pässwörd", "س", "سر", "كلمة سر ١٢٣", "مرحبا😀", "пароль", "日本語のパスワード"],
)
def test_decodes_what_other_programs_write(cm, text, encoding, ending):
	assert cm._decode(text.encode(encoding) + ending) == text


def test_a_byte_order_mark_settles_the_encoding(cm):
	for text in ("ab", "سر", "密码"):
		assert cm._decode(b"\xff\xfe" + text.encode("utf-16-le")) == text
		assert cm._decode(b"\xfe\xff" + text.encode("utf-16-be")) == text


@pytest.mark.parametrize(
	"data",
	[
		b"\x01\x00\x00\x00\xd0\x8c\x9d\xdf",
		"密码".encode("utf-16-le"),  # as likely to be two random numbers
		"\ue000ab".encode(),  # private use
		"\u0378ab".encode(),  # unassigned
		"سa\u0378".encode("utf-16-le"),
	],
)
def test_binary_values_are_refused(cm, data):
	with pytest.raises(ValueError):
		cm._decode(data)


@pytest.mark.parametrize(("length", "most"), [(8, 0.01), (16, 0.001), (32, 0.001), (64, 0), (256, 0)])
def test_random_data_is_hardly_ever_taken_for_text(cm, length, most):
	source, accepted = random.Random(length), 0
	for _attempt in range(5000):
		try:
			cm._decode(source.randbytes(length))
			accepted += 1
		except ValueError:
			pass
	assert accepted / 5000 <= most
