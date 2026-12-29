"""Makes the help pages as the build does, for the tests and the dialog checks."""
import sys
import types
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCES = {"en": ROOT / "docs" / "user-guide.md", "ar": ROOT / "addon" / "doc" / "ar" / "readme.md"}


def _build_tools():
	"""The converter of the build and its settings. Their package imports SCons, which nothing here needs."""
	names = ("SCons", "SCons.Script")
	added = [name for name in names if name not in sys.modules]
	for name in added:
		sys.modules[name] = types.ModuleType(name)
	if added:
		sys.modules["SCons.Script"].Environment = sys.modules["SCons.Script"].Builder = object
	sys.path.insert(0, str(ROOT))
	try:
		import buildVars
		from site_scons.site_tools.NVDATool.docs import md2html
	finally:
		sys.path.remove(str(ROOT))
		for name in added:
			del sys.modules[name]
	return buildVars, md2html


def build(folder: Path) -> None:
	"""Create ``folder``/<language>/readme.html for every language."""
	buildVars, md2html = _build_tools()
	for language, source in SOURCES.items():
		target = folder / language
		target.mkdir(parents=True)
		(target / "readme.md").write_text(source.read_text(encoding="utf-8"), encoding="utf-8")
		md2html(
			target / "readme.md",
			target / "readme.html",
			moFile=None,
			mdExtensions=buildVars.markdownExtensions,
			addon_info=buildVars.addon_info,
		)
