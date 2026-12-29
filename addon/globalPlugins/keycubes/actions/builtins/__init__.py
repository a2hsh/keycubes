# -*- coding: UTF-8 -*-
# Keycubes - built-in actions.
#
# Importing this package imports every built-in action module, each of which
# registers its KeycubesAction subclass with the registry at import time.

from __future__ import annotations

from . import (  # noqa: F401 - imported for registration side effects
	open_item,
	announce,
	play_sound,
	press_keys,
	type_text,
	transform_text,
	show_document,
	run_script,
	change_setting,
	switch_profile,
	clipboard,
	file_operation,
	selected_files,
	csv_tool,

	datetime_tool,
	generate,
	secret,
	encode,
	web_request,
	web_page,
	url_tool,
	download,
	notification,
	ai_request,
	manage_window,
	press_control,
	screen_text,
	get_image,
	change_image,
	media_control,
	record_audio,
	power,
	wait,
	run_sub_workflow,
	conditional,
	while_loop,
	choose_from_menu,
	repeat,
	do_meanwhile,
	ask_question,
	ask_questions,
	stop_workflow,
	set_variable,
	calculate,
	nvda_command,
)
