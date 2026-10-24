"""AirSim 1.8.1 over a loopback-only MessagePack RPC transport.

This small synchronous adapter avoids depending on the old Tornado RPC client.
Capture requests for RGB and labels go in the same engine call.
"""

import io
import math
import socket
from dataclasses import dataclass

import msgpack
import numpy as np
from PIL import Image


class EngineError(RuntimeError):
    pass


class Rpc:
    def __init__(self, port=41529, timeout=12):
        self.sock = socket.create_connection(("127.0.0.1", port), timeout=timeout)
        self.sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        self.stream = msgpack.Unpacker(raw=False, max_buffer_size=32 << 20)
        self.seq = 0

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.sock.close()

    def call(self, method, *args):
        self.seq += 1
        self.sock.sendall(msgpack.packb([0, self.seq, method, args], use_bin_type=True))
        while True:
            data = self.sock.recv(1 << 19)
            if not data:
                raise EngineError(f"{method}: simulator disconnected")
            self.stream.feed(data)
            for kind, seq, err, result in self.stream:
                if kind != 1 or seq != self.seq:
                    raise EngineError(f"{method}: response out of sequence")
                if err is not None:
                    raise EngineError(f"{method}: {err}")
                return result


def vector(x, y, z):
    return dict(x_val=float(x), y_val=float(y), z_val=float(z))


def pose(x, y, z, yaw=0.0, pitch=0.0):
    """AirSim north/east/down metres, positive yaw to the right, pitch up."""
    a, b = math.radians(yaw / 2), math.radians(pitch / 2)
    ca, sa, cb, sb = math.cos(a), math.sin(a), math.cos(b), math.sin(b)
    return {
        "position": vector(x, y, z),
        "orientation": dict(w_val=ca * cb, x_val=-sa * sb, y_val=ca * sb, z_val=sa * cb),
    }


def angles(q):
    w, x, y, z = (q[k + "_val"] for k in "wxyz")
    yaw = math.degrees(math.atan2(2 * (w * z + x * y), 1 - 2 * (y * y + z * z)))
    pitch = math.degrees(math.asin(max(-1.0, min(1.0, 2 * (w * y - z * x)))))
    return yaw, pitch


def xyz(p):
    return [p[k + "_val"] for k in "xyz"]


def decode_image(reply):
    if reply["message"] or reply["width"] * reply["height"] == 0:
        raise EngineError(reply["message"] or "empty camera frame")
    data = reply["image_data_uint8"]
    if reply["compress"]:
        with Image.open(io.BytesIO(data)) as img:
            return np.array(img.convert("RGB"))
    bgr = np.frombuffer(data, np.uint8).reshape(reply["height"], reply["width"], 3)
    return bgr[:, :, ::-1].copy()


@dataclass(frozen=True)
class Frame:
    rgb: np.ndarray
    labels: np.ndarray
    pos: list
    yaw: float
    pitch: float
    stamp: int
    label_stamp: int


class Engine(Rpc):
    def move(self, position, yaw, pitch):
        self.call("simSetVehiclePose", pose(*position, yaw, pitch), True, "")

    def label(self, name, value=1, regex=False):
        return self.call("simSetSegmentationObjectID", name, value, regex)

    def capture(self, compress=False):
        reqs = [
            dict(camera_name="0", image_type=kind, pixels_as_float=False, compress=compress)
            for kind in (0, 5)
        ]
        rgb, seg = self.call("simGetImages", reqs, "", False)
        if (rgb["image_type"], seg["image_type"]) != (0, 5):
            raise EngineError("unexpected image type")
        yaw, pitch = angles(rgb["camera_orientation"])
        return Frame(
            decode_image(rgb),
            decode_image(seg),
            xyz(rgb["camera_position"]),
            yaw,
            pitch,
            rgb["time_stamp"],
            seg["time_stamp"],
        )
