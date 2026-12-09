"""Frame: the one internal message format; protocols only change how it is written.

Shared contract with client/static/js/frame.js and docs/PROTOCOL.md. Owner: team.
"""
import re
from dataclasses import dataclass, field


class FrameType:
    # client -> server
    REGISTER = "REGISTER"
    HELLO = "HELLO"
    SEND = "SEND"
    RECEIVED = "RECEIVED"
    JOIN = "JOIN"

    # server -> client
    WELCOME = "WELCOME"
    ACK = "ACK"
    DELIVER = "DELIVER"
    PRESENCE = "PRESENCE"
    ERROR = "ERROR"


class ErrorCode:
    BAD_FRAME = "BAD_FRAME"
    NOT_LOGGED_IN = "NOT_LOGGED_IN"
    AUTH_FAILED = "AUTH_FAILED"
    USER_EXISTS = "USER_EXISTS"
    BAD_NAME = "BAD_NAME"
    UNKNOWN_RECIPIENT = "UNKNOWN_RECIPIENT"
    SERVER_ERROR = "SERVER_ERROR"


REQUIRED_FIELDS = {
    FrameType.REGISTER: ("user", "password"),
    FrameType.HELLO: ("user", "password", "last_seq"),
    FrameType.SEND: ("id", "to", "text", "ts"),
    FrameType.RECEIVED: ("seq",),
    FrameType.JOIN: ("room",),
    FrameType.WELCOME: ("user", "rooms"),
    FrameType.ACK: ("id", "seq"),
    FrameType.DELIVER: ("seq", "id", "from", "to", "text", "ts"),
    FrameType.PRESENCE: ("users",),
    FrameType.ERROR: ("code", "text"),
}

INT_FIELDS = {"seq", "last_seq", "ts"}
LIST_FIELDS = {"rooms", "users"}   # every other field is a string

BODY_FIELD = "text"   # the text protocol sends this as the body, not in the header

USERNAME_RE = re.compile(r"^[A-Za-z0-9_-]{1,24}$")
ROOM_RE = re.compile(r"^#[A-Za-z0-9_-]{1,24}$")
MAX_TEXT_LENGTH = 2000


class FrameError(ValueError):
    pass


@dataclass
class Frame:
    type: str
    data: dict = field(default_factory=dict)

    def __getitem__(self, key):
        return self.data[key]

    def get(self, key, default=None):
        return self.data.get(key, default)


def validate(frame):
    """Raise FrameError unless the frame follows the contract. Extra fields are ignored."""
    if frame.type not in REQUIRED_FIELDS:
        raise FrameError(f"unknown frame type {frame.type!r}")
    for name in REQUIRED_FIELDS[frame.type]:
        if name not in frame.data:
            raise FrameError(f"{frame.type} is missing field {name!r}")
    for name, value in frame.data.items():
        if name in INT_FIELDS:
            if not isinstance(value, int) or isinstance(value, bool):   # bool is an int in Python
                raise FrameError(f"field {name!r} must be an integer")
        elif name in LIST_FIELDS:
            if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
                raise FrameError(f"field {name!r} must be a list of strings")
        elif not isinstance(value, str):
            raise FrameError(f"field {name!r} must be a string")
    text = frame.data.get(BODY_FIELD)
    if text is not None and len(text) > MAX_TEXT_LENGTH:
        raise FrameError(f"text is longer than {MAX_TEXT_LENGTH} characters")
    return frame


def is_valid_username(name):
    return bool(USERNAME_RE.match(name))


def is_room(name):
    return name.startswith("#")
