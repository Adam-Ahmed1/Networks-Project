"""Protocol B: our custom text protocol. Owner: member 2 (protocols).

Wire format (docs/PROTOCOL.md section 4):

    <TYPE> <key>=<value> <key>=<value> ...\\n<body>

    SEND id=9b1c0e7a4f2d4c61 to=bob ts=1764547200000 len=6\\nhi bob
    ACK id=9b1c0e7a4f2d4c61 seq=42\\n

- values are percent-encoded: urllib.parse.quote(value, safe="-_.~")
- integers in decimal; lists = encoded items joined with ","
- the `text` field is the raw body; the header then has len=<UTF-8 byte count>
"""
import re
from urllib.parse import quote, unquote

from server.core.frame import (
    BODY_FIELD, Frame, INT_FIELDS, LIST_FIELDS, REQUIRED_FIELDS,
)
from server.protocols.base import Protocol, ProtocolError, build_frame

# int() alone would also accept "+5", "1_000" or Arabic-Indic digits, which the
# JavaScript decoder rejects.
_INTEGER = re.compile(r"-?[0-9]{1,16}")
_LENGTH = re.compile(r"[0-9]{1,9}")
# A "%" that is not followed by two hex digits. unquote() would keep it silently.
_BAD_ESCAPE = re.compile(r"%(?![0-9A-Fa-f]{2})")


def _quote(value):
    return quote(value, safe="-_.~")


def _unquote(value):
    if _BAD_ESCAPE.search(value):
        raise ProtocolError("bad percent-encoding")
    try:
        return unquote(value, errors="strict")   # default would insert U+FFFD
    except UnicodeError as error:
        raise ProtocolError("percent-encoding is not valid UTF-8") from error


class TextProtocol(Protocol):
    name = "text"

    def encode(self, frame: Frame) -> str:
        header = [frame.type]
        for name in REQUIRED_FIELDS[frame.type]:     # the order of the contract table
            if name == BODY_FIELD:
                continue
            value = frame[name]
            if name in INT_FIELDS:
                encoded = str(value)
            elif name in LIST_FIELDS:
                # Items are encoded one by one, so a "," inside an item becomes %2C
                # and cannot be mistaken for the separator.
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
        # Split at the FIRST newline only: the body may contain newlines.
        header, newline, body = raw.partition("\n")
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
            # errors="replace" so bad input cannot raise anything but ProtocolError;
            # build_frame rejects the invalid text afterwards.
            if not _LENGTH.fullmatch(length) or int(length) != len(body.encode("utf-8", "replace")):
                raise ProtocolError("len does not match the body")
            fields[BODY_FIELD] = body

        return build_frame(frame_type, fields)
