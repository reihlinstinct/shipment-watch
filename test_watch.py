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


def _item(number, status="InTransit"):
    return {"number": number, "track_info": {"latest_status": {"status": status}}}


def _response(items):
    return {"code": 0, "data": {"accepted": items}}


def _setup(monkeypatch, tmp_path):
    monkeypatch.setenv("SHIPMENTS", "one\ntwo\nthree")
    monkeypatch.setenv("STATE_KEY", "synthetic-only")
    monkeypatch.setenv("TRACK17_TOKEN", "synthetic-only")
    monkeypatch.setattr(watch.time, "sleep", lambda seconds: None)
    monkeypatch.setattr(watch, "STATE_FILE", tmp_path / "state")
    monkeypatch.setattr(watch, "gpg_encrypt", lambda data, key: data)
    monkeypatch.setattr(watch, "gpg_decrypt", lambda data, key: data)
    sent = []
    monkeypatch.setattr(watch, "send_mail", sent.append)
    return sent


def test_http_401_does_not_retry_or_touch_state(monkeypatch, tmp_path, capsys):
    sent = _setup(monkeypatch, tmp_path)
    watch.STATE_FILE.write_bytes(b"{}")
    calls = []
    def post(*args, **kwargs):
        calls.append(None)
        response = watch.requests.Response()
        response.status_code = 401
        return response
    monkeypatch.setattr(watch.requests, "post", post)
    assert watch.main() == 1
    assert len(calls) == 1 and not sent
    assert watch.STATE_FILE.read_bytes() == b"{}"
    assert capsys.readouterr().out.strip() == "parcels=3 read=0 unknown=3 changed=0 auth_failure=1"


def test_malformed_response_fails_without_printing_body(monkeypatch, tmp_path, capsys):
    sent = _setup(monkeypatch, tmp_path)
    def post(*args, **kwargs):
        response = watch.requests.Response()
        response.status_code = 200
        response._content = b'{"code":0,"data":{"accepted":{"private":"value"}}}'
        return response
    monkeypatch.setattr(watch.requests, "post", post)
    assert watch.main() == 1
    assert not sent and not watch.STATE_FILE.exists()
    assert capsys.readouterr().out.strip() == "parcels=3 read=0 unknown=3 changed=0 auth_failure=0"


def test_partial_keeps_missing_and_repeated_sends_once(monkeypatch, tmp_path, capsys):
    import json
    sent = _setup(monkeypatch, tmp_path)
    previous = {"hash": watch.digest("InfoReceived"), "text": "InfoReceived"}
    watch.STATE_FILE.write_text(json.dumps({"two": previous}))
    # First pass returns one parcel; retry can be empty without erasing it.
    responses = iter([_response([]), _response([_item("one")]), _response([])] * 2)
    monkeypatch.setattr(watch, "api_post", lambda *args: next(responses))
    assert watch.main() == 0 and watch.main() == 0
    state = json.loads(watch.STATE_FILE.read_bytes())
    assert state["two"] == previous and state["one"]["text"] == "InTransit"
    assert sent == ["one\nInTransit"]
    assert "parcels=3 read=1 unknown=2 changed=0 auth_failure=0" in capsys.readouterr().out


def test_provider_auth_code_on_retry_aborts_partial_run(monkeypatch, tmp_path, capsys):
    sent = _setup(monkeypatch, tmp_path)
    import json
    responses = iter([_response([]), _response([_item("one")]), {"code": -18010002}])
    def post(*args, **kwargs):
        response = watch.requests.Response()
        response.status_code = 200
        response._content = json.dumps(next(responses)).encode()
        return response
    monkeypatch.setattr(watch.requests, "post", post)
    assert watch.main() == 1
    assert not sent and not watch.STATE_FILE.exists()
    assert capsys.readouterr().out.strip().endswith("changed=0 auth_failure=1")
