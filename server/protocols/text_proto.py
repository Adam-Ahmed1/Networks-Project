"""Protocol B: custom text, "<TYPE> key=value ...\\n<body>" with len=<body bytes>. Owner: M2."""
import re
from urllib.parse import quote, unquote

from server.core.frame import (
    BODY_FIELD, Frame, INT_FIELDS, LIST_FIELDS, REQUIRED_FIELDS,
)
from server.protocols.base import Protocol, ProtocolError, build_frame

_INTEGER = re.compile(r"-?[0-9]{1,16}")   # stricter than int(), same as the JS decoder
_LENGTH = re.compile(r"[0-9]{1,9}")
_BAD_ESCAPE = re.compile(r"%(?![0-9A-Fa-f]{2})")


def _quote(value):
    return quote(value, safe="-_.~")


def _unquote(value):
    if _BAD_ESCAPE.search(value):
        raise ProtocolError("bad percent-encoding")
    try:
        return unquote(value, errors="strict")
    except UnicodeError as error:
        raise ProtocolError("percent-encoding is not valid UTF-8") from error


class TextProtocol(Protocol):
    name = "text"

    def encode(self, frame: Frame) -> str:
        header = [frame.type]
        for name in REQUIRED_FIELDS[frame.type]:
            if name == BODY_FIELD:
                continue
            value = frame[name]
            if name in INT_FIELDS:
                encoded = str(value)
            elif name in LIST_FIELDS:
                encoded = ",".join(_quote(item) for item in value)
            else:
                encoded = _quote(value)
            header.append(f"{name}={encoded}")

        body = frame.get(BODY_FIELD)
        if body is None:
            return " ".join(header) + "\n"
        header.append(f"len={len(body.encode('utf-8'))}")   # bytes, not characters
        return " ".join(header) + "\n" + body

    def decode(self, raw: str) -> Frame:
        header, newline, body = raw.partition("\n")   # the body may contain newlines
        if not newline:
            raise ProtocolError("missing newline after the header")

        frame_type, *pairs = header.split(" ")
        values = {}
        for pair in pairs:
            key, equals, value = pair.partition("=")
            if not key or not equals:
                raise ProtocolError(f"header part {pair!r} is not key=value")
            if key in values:
                raise ProtocolError(f"field {key!r} appears twice")
            values[key] = value
        if BODY_FIELD in values:
            raise ProtocolError("text must be sent as the body, not in the header")

        length = values.pop("len", None)
        fields = {}
        for key, value in values.items():
            if key in INT_FIELDS:
                if not _INTEGER.fullmatch(value):
                    raise ProtocolError(f"field {key!r} must be an integer")
                fields[key] = int(value)
            elif key in LIST_FIELDS:
                fields[key] = [_unquote(item) for item in value.split(",")] if value else []
            else:
                fields[key] = _unquote(value)

        if length is None:
            if body:
                raise ProtocolError("body without len")
        else:
            if not _LENGTH.fullmatch(length) or int(length) != len(body.encode("utf-8", "replace")):
                raise ProtocolError("len does not match the body")
            fields[BODY_FIELD] = body

        return build_frame(frame_type, fields)
