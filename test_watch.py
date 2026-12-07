import watch


def test_digest_stable():
    assert watch.digest("a") == watch.digest("a")
    assert watch.digest("a") != watch.digest("b")


def test_clean():
    assert watch.clean("  a   b \t c ") == "a b c"


def test_summarize_empty():
    assert watch.summarize({}) == ""
    assert watch.summarize({"track_info": {}}) == ""


def test_summarize_event():
    item = {"track_info": {
        "latest_status": {"status": "InTransit"},
        "latest_event": {"time_iso": "2026-12-05T08:06:00+02:00",
                         "location": "Frankfurt",
                         "description": "Booked on air transport"}}}
    s = watch.summarize(item)
    assert "InTransit" in s and "Frankfurt" in s and "air transport" in s
