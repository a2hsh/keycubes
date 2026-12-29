"""This tool allows generation of gettext .mo compiled files, pot files from source code files
and pot files for merging.

Three new builders are added into the constructed environment:

- gettextMoFile: generates .mo file from .pot file using msgfmt.
- gettextPotFile: Generates .pot file from source code files.
- gettextMergePotFile: Creates a .pot file appropriate for merging into existing .po files.

To properly configure get text, define the following variables:

- gettext_package_bugs_address
- gettext_package_name
- gettext_package_version


"""

import subprocess

from SCons.Action import Action


def exists(env):
	return True


def _xgettext(*options):
	"""An action that collects the strings of all sources. Their names go in through a pipe, because there are too
	many of them for a command line of Windows, which can have 8191 characters."""

	def run(target, source, env):
		command = [
			"xgettext",
			*options,
			env.subst("--msgid-bugs-address=$gettext_package_bugs_address"),
			env.subst("--package-name=$gettext_package_name"),
			env.subst("--package-version=$gettext_package_version"),
			"--keyword=pgettext:1c,2",
			"-c",
			"-o",
			str(target[0]),
			"--files-from=-",
		]
		names = "\n".join(str(node) for node in source)
		return subprocess.run(command, input=names, text=True, encoding="utf-8").returncode

	return Action(run, "Generating pot file $TARGET")


def generate(env):
	env.SetDefault(gettext_package_bugs_address="example@example.com")
	env.SetDefault(gettext_package_name="")
	env.SetDefault(gettext_package_version="")

	env["BUILDERS"]["gettextMoFile"] = env.Builder(
		action=Action("msgfmt -o $TARGET $SOURCE", "Compiling translation $SOURCE"),
		suffix=".mo",
		src_suffix=".po",
	)

	env["BUILDERS"]["gettextPotFile"] = env.Builder(
		action=_xgettext(),
		suffix=".pot",
	)

	env["BUILDERS"]["gettextMergePotFile"] = env.Builder(
		action=_xgettext("--omit-header", "--no-location"),
		suffix=".pot",
	)
