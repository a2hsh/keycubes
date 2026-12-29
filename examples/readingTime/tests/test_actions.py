import builtins
import sys
import types
import unittest
from pathlib import Path
from unittest import mock

# Stand-ins for what the module needs from NVDA and from Keycubes.
builtins._ = lambda text: text
builtins.ngettext = lambda one, many, n: one if n == 1 else many
sys.modules["addonHandler"] = mock.Mock(AddonError=Exception)
interface = types.SimpleNamespace(KeycubesAction=object, Field=mock.Mock())
sys.modules["globalPlugins.keycubes"] = types.SimpleNamespace(api=interface)

FOLDER = Path(__file__).parent.parent / "addon" / "globalPlugins" / "readingTime"
sys.path.insert(0, str(FOLDER))
import actions  # noqa: E402


def result(text="", speed=200, input=""):
	ctx = mock.Mock()
	ctx.interpolate = lambda text: text.replace("{clipboard}", "copied text")
	return actions.ReadingTime().run(ctx, {"text": text, "speed": speed}, input)


class ReadingTimeTest(unittest.TestCase):
	def test_rounds_up(self):
		self.assertEqual(result("one two three", speed=2), "2 minutes")

	def test_the_input_comes_first(self):
		self.assertEqual(result("one two", speed=1, input="one"), "1 minute")

	def test_placeholders(self):
		self.assertEqual(result("{clipboard}", speed=1), "2 minutes")

	def test_a_wrong_speed(self):
		with self.assertRaises(ValueError):
			result("one", speed=0)
