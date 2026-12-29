"""The run history."""


def test_newest_first_with_results(nvda):
	from keycubes import history

	history.finish(history.begin("First"), history.DONE)
	history.finish(history.begin("<Second>"), history.FAILED, "a & b")
	history.begin("Third")
	assert [e.name for e in history.entries()] == ["Third", "<Second>", "First"]
	page = history.to_html()
	assert "&lt;Second&gt;" in page and "Failed: a &amp; b" in page and "Running" in page


def test_history_is_bounded(nvda):
	from keycubes import history

	for i in range(history._MAX_ENTRIES + 5):
		history.begin(str(i))
	assert len(history.entries()) == history._MAX_ENTRIES


def test_empty_history_says_so(nvda):
	from keycubes import history

	assert "No workflow has run" in history.to_html()
