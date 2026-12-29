#!/usr/bin/env bash
# Puts the current code into the NVDA of this computer, without a new installation. Then press
# NVDA+Control+F3 there: NVDA loads its plugins again. This cannot be done from here.
#
# If the add-on is installed, its files are replaced, translations included. Otherwise the plugin
# goes to the scratchpad, where NVDA does not load translations.
#
# Install a package instead when something outside globalPlugins, locale and doc has changed, such
# as the manifest, and always before a release: only that tests what users get.
set -euo pipefail
cd "$(dirname "$0")"
nvda="$(cygpath "$APPDATA")/nvda"
# NVDA runs an add-on only if its folder has the name from the manifest, and says nothing if it has another one.
installed="$nvda/addons/keycubes"

replace() {  # replace <source folder> <target folder>
	mkdir -p "$(dirname "$2")"
	rm -rf "$2.new"
	cp -r "$1" "$2.new"
	find "$2.new" -name __pycache__ -prune -exec rm -rf {} +
	rm -rf "$2"
	mv "$2.new" "$2"
}

if [[ -d "$installed.pendingInstall" ]]; then
	echo "An installation is waiting for a restart of NVDA. Restart NVDA first."
	exit 1
elif [[ -d $installed ]]; then
	replace addon/globalPlugins/keycubes "$installed/globalPlugins/keycubes"
	replace addon/locale "$installed/locale"
	replace addon/doc "$installed/doc"
	echo "Replaced the files of the installed add-on."
else
	replace addon/globalPlugins/keycubes "$nvda/scratchpad/globalPlugins/keycubes"
	echo "Copied the plugin to the scratchpad."
fi
echo "Press NVDA+Control+F3 in NVDA soon: until then, old and new files are mixed."
