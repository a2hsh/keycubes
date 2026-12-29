"""Checks on what the user types, and their agreement with what the triggers accept."""

import pytest


@pytest.fixture
def checks(nvda):
	from keycubes import form_checks

	return form_checks


@pytest.mark.parametrize(("text", "result"), [("", ""), (" 9:05 ", "09:05"), ("23:59", "23:59"), ("٠٩:٣٠", "09:30")])
def test_valid_times(checks, text, result):
	assert checks.check_time(text) == result


@pytest.mark.parametrize("text", ["24:00", "12:60", "9", "9:5", "09.30", "9:30 PM", "x"])
def test_invalid_times(checks, text):
	with pytest.raises(checks.FormError):
		checks.check_time(text)


@pytest.mark.parametrize(
	("text", "result", "weekdays"),
	[
		("", "", None),
		("sun-THU", "Sun-Thu", {6, 0, 1, 2, 3}),
		("Monday, wed،Fri", "Mon, Wed, Fri", {0, 2, 4}),
	],
)
def test_valid_days_mean_the_same_to_the_trigger(checks, text, result, weekdays):
	from keycubes import triggers

	assert checks.check_days(text) == result
	assert triggers._parse_days(result) == weekdays


@pytest.mark.parametrize("text", ["Sunny", "su", "Mon-", "Mon-Wed-Fri", "Mon Tue", "1-5"])
def test_invalid_days(checks, text):
	with pytest.raises(checks.FormError):
		checks.check_days(text)


def test_identical_limits_are_refused(checks):
	checks.check_time_window("", "")
	checks.check_time_window("22:00", "06:00")
	with pytest.raises(checks.FormError):
		checks.check_time_window("09:00", "09:00")


def test_a_required_time(checks):
	assert checks.check_time("7:00", required=True) == "07:00"
	with pytest.raises(checks.FormError):
		checks.check_time(" ", required=True)


def test_suggested_minutes_follow_the_trigger_until_edited(checks):
	assert checks.minutes_for("interval", "", edited=False) == "5"
	assert checks.minutes_for("idle", "5", edited=False) == "30"
	assert checks.minutes_for("manual", "5", edited=False) == ""
	assert checks.minutes_for("idle", "7", edited=True) == "7"
	assert checks.minutes_for("idle", " ", edited=True) == "30"


def test_minutes(checks):
	assert checks.check_minutes(" 5 ") == 5
	for text in ("", "0", "-1", "1.5", "35001", "x"):
		with pytest.raises(checks.FormError):
			checks.check_minutes(text)


def test_names(checks):
	assert checks.check_name(" a ") == "a"
	assert checks.check_variable(" my result ") == "my result"
	assert checks.clean_output_name(" {a:b} ") == "ab"
	for check, text in ((checks.check_name, " "), (checks.check_variable, ""), (checks.check_variable, "{x}")):
		with pytest.raises(checks.FormError):
			check(text)
