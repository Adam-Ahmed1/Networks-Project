"""Protocol interface (encode/decode only, no sockets) and the shared final decode step. Owner: M2."""
from abc import ABC, abstractmethod

from server.core.frame import (
    Frame, FrameError, INT_FIELDS, LIST_FIELDS, REQUIRED_FIELDS, validate,
)

MAX_SAFE_INT = 2**53 - 1   # largest integer JavaScript holds exactly


class ProtocolError(Exception):
    """Any bad input to decode(). The server replies ERROR and keeps the connection."""


def build_frame(frame_type, fields) -> Frame:
    """Last step of both decoders, so they accept and reject exactly the same frames."""
    if not isinstance(frame_type, str) or frame_type not in REQUIRED_FIELDS:
        raise ProtocolError(f"unknown frame type {frame_type!r}")
    data = {name: fields[name] for name in REQUIRED_FIELDS[frame_type] if name in fields}
    try:
        frame = validate(Frame(frame_type, data))
    except FrameError as error:
        raise ProtocolError(str(error)) from error
    for name, value in frame.data.items():
        if name in INT_FIELDS:
            if abs(value) > MAX_SAFE_INT:
                raise ProtocolError(f"field {name!r} is out of range")
            continue
        for item in value if name in LIST_FIELDS else [value]:
            # JSON can carry half a surrogate pair, which is not valid UTF-8.
            try:
                item.encode("utf-8")
            except UnicodeEncodeError as error:
                raise ProtocolError(f"field {name!r} is not valid Unicode") from error
    return frame


class Protocol(ABC):
    name: str = ""   # used in the URL: /ws?proto=<name>

    @abstractmethod
    def encode(self, frame: Frame) -> str:
        ...

    @abstractmethod
    def decode(self, raw: str) -> Frame:
        ...
