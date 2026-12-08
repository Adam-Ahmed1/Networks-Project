"""The interface every application-layer protocol implements.

A protocol only answers two questions:
  - decode: "this text arrived on the socket - which Frame is it?"
  - encode: "I want to send this Frame - what text do I put on the socket?"

It never touches sockets, the database or other clients. That is the hub's job.
Because of that, a protocol can be tested on its own (see tests/test_protocols.py).
"""
from abc import ABC, abstractmethod

from server.core.frame import (
    Frame, FrameError, INT_FIELDS, LIST_FIELDS, REQUIRED_FIELDS, validate,
)

# The biggest integer JavaScript can hold exactly. A bigger one would be silently
# rounded on the phone (and a huge one would overflow SQLite on the server).
MAX_SAFE_INT = 2**53 - 1


class ProtocolError(Exception):
    """Raw text could not be turned into a valid Frame.

    decode() must raise this (and only this) for ANY bad input: broken syntax,
    unknown type, missing fields, wrong length... The server catches it, replies
    with an ERROR frame and keeps the connection open.
    """


def build_frame(frame_type, fields) -> Frame:
    """The last step of every decode(): parsed values -> validated Frame.

    Shared so that both protocols accept and reject exactly the same frames.
    """
    if not isinstance(frame_type, str) or frame_type not in REQUIRED_FIELDS:
        raise ProtocolError(f"unknown frame type {frame_type!r}")
    # The contract says extra fields are ignored, so drop them before validating.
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
            # JSON can express half of a surrogate pair ("\\ud800"), which is not
            # real text and would crash later when stored or sent as UTF-8.
            try:
                item.encode("utf-8")
            except UnicodeEncodeError as error:
                raise ProtocolError(f"field {name!r} is not valid Unicode") from error
    return frame


class Protocol(ABC):
    #: Short name used in the URL: ws://<server>/ws?proto=<name>
    name: str = ""

    @abstractmethod
    def encode(self, frame: Frame) -> str:
        """Frame -> text to send in one WebSocket message."""

    @abstractmethod
    def decode(self, raw: str) -> Frame:
        """Text from one WebSocket message -> validated Frame, or raise ProtocolError."""
