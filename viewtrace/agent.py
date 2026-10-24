"""Policy inputs are the requested object class, the RGB JPEG, and camera pose.

The model cannot see segmentation IDs, the fixture's intended aim or any
oracle feedback. No engine object, file name or scenario ID is sent to it.
"""

import base64
from dataclasses import dataclass
import http.client
import json
import math
import re
import time


def prompt(noun):
    return (
        f"Locate the most prominent {noun} in the picture. If visible, output one tight "
        "bounding box [x1,y1,x2,y2] in 0-1000 coordinates. If absent, output []. "
        "Only output the JSON array."
    )


class InvalidPrediction(ValueError):
    pass


def parse(raw):
    text = raw.strip()
    fenced = re.fullmatch(r"\x60{3}(?:json)?\s*(.*?)\s*\x60{3}", text, flags=re.S | re.I)
    if fenced:
        text = fenced.group(1)
    try:
        obj = json.loads(text)
    except (ValueError, TypeError) as ex:
        raise InvalidPrediction("invalid JSON") from ex
    if obj == []:
        return None
    if isinstance(obj, list) and len(obj) == 1 and isinstance(obj[0], dict):
        obj = obj[0]
    if isinstance(obj, dict):
        obj = obj.get("bbox_2d")
    if (
        not isinstance(obj, list)
        or len(obj) != 4
        or any(
            type(v) not in (float, int) or not math.isfinite(v) or not 0 <= v <= 1000 for v in obj
        )
    ):
        raise InvalidPrediction("expected one normalized box")
    if obj[0] >= obj[2] or obj[1] >= obj[3]:
        raise InvalidPrediction("nonpositive box area")
    return obj


class LocalVLM:
    def __init__(self, port=18747):
        self.port = port

    def infer(self, jpeg, noun):
        request = {
            "model": "qwen3vl",
            "temperature": 0,
            "seed": 99,
            "max_tokens": 72,
            "cache_prompt": False,
            "messages": [
                {
                    "role": "user",
                    "content": [
                        {
                            "type": "image_url",
                            "image_url": {
                                "url": "data:image/jpeg;base64,"
                                + base64.b64encode(jpeg).decode("ascii")
                            },
                        },
                        {"type": "text", "text": prompt(noun)},
                    ],
                }
            ],
        }
        t = time.perf_counter()
        # The server may close idle persistent sockets between camera captures.
        # One connection per inference avoids reusing an expired socket. Transport
        # errors propagate to the batch log. Never silently resample a decision.
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=120)
        try:
            conn.request(
                "POST",
                "/v1/chat/completions",
                json.dumps(request),
                {"Content-Type": "application/json", "Connection": "close"},
            )
            response = conn.getresponse()
            payload = response.read()
        finally:
            conn.close()
        if response.status != 200:
            raise RuntimeError(f"model HTTP {response.status}")
        answer = json.loads(payload)
        return (
            answer["choices"][0]["message"]["content"],
            round(1000 * (time.perf_counter() - t), 2),
            answer["usage"]["completion_tokens"],
        )


@dataclass
class Controller:
    rules: object
    mode: str
    initial_yaw: float
    initial_pitch: float
    sweeps: int = 0

    def decide(self, box, yaw, pitch, final):
        if box is None:
            if final or self.sweeps >= 2:
                return {"kind": "give_up"}
            offset = (62.0, -62.0)[self.sweeps]
            self.sweeps += 1
            return {
                "kind": "search",
                "yaw": self.initial_yaw + offset,
                "pitch": self.initial_pitch,
            }
        shoot, dy, dp = self.rules.aim(box, pitch, self.mode == "step")
        if shoot:
            return {"kind": "shutter"}
        if final:
            return {"kind": "budget"}
        return {"kind": "aim", "yaw": yaw + dy, "pitch": min(60.0, max(-60.0, pitch + dp))}
