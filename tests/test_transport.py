"""Exercise loopback HTTP connection expiry with no model or network calls."""

import json

import pytest

from viewtrace.agent import LocalVLM


class Reply:
    status = 200

    def read(self):
        return b'{"choices":[{"message":{"content":"[]"}}],"usage":{"completion_tokens":2}}'


class OneShot:
    def __init__(self, host, port, timeout):
        assert host == "127.0.0.1" and port == 18747 and timeout > 0
        self.sent = 0
        self.closed = False

    def request(self, method, path, body, headers):
        assert method == "POST" and path == "/v1/chat/completions"
        if self.sent:
            raise ConnectionAbortedError("simulated idle socket closure")
        self.sent += 1
        self.headers = headers
        self.payload = json.loads(body)

    def getresponse(self):
        return Reply()

    def close(self):
        self.closed = True


def test_only_the_goal_and_rgb_leave_the_controller(monkeypatch):
    records = []

    def factory(*args, **kwargs):
        c = OneShot(*args, **kwargs)
        records.append(c)
        return c

    monkeypatch.setattr("viewtrace.agent.http.client.HTTPConnection", factory)
    service = LocalVLM()
    for _ in range(2):
        raw, elapsed, tokens = service.infer(b"rgb", "stop sign")
        assert raw == "[]" and tokens == 2 and elapsed >= 0
    assert len(records) == 2 and records[0] is not records[1]
    for c in records:
        assert c.closed and c.headers["Connection"] == "close"
        msgs = c.payload["messages"]
        assert len(msgs) == 1
        img, goal = msgs[0]["content"]
        assert img == {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64,cmdi"}}
        assert "stop sign" in goal["text"]
        assert not any(
            key in json.dumps(c.payload)
            for key in ["fixture", "actor_id", "stamp", "yaw", "mask_sha256", "regime"]
        )


def test_timeout_propagates_without_a_second_sample(monkeypatch):
    class Stalled(OneShot):
        def getresponse(self):
            raise TimeoutError("model timeout")

    record = Stalled("127.0.0.1", 18747, 3)
    monkeypatch.setattr("viewtrace.agent.http.client.HTTPConnection", lambda *a, **kw: record)
    with pytest.raises(TimeoutError):
        LocalVLM().infer(b"rgb", "bench")
    assert record.sent == 1 and record.closed


def test_non_ok_does_not_become_empty_detection(monkeypatch):
    class Busy(OneShot):
        def getresponse(self):
            r = Reply()
            r.status = 503
            return r

    monkeypatch.setattr("viewtrace.agent.http.client.HTTPConnection", Busy)
    with pytest.raises(RuntimeError, match="503"):
        LocalVLM().infer(b"rgb", "car")
