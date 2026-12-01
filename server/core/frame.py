"""The Frame: the one internal message format the whole server works with.

Every application-layer protocol (JSON, custom text, ...) is only a different
way of writing a Frame as text on the wire. Protocol adapters turn raw text
into a Frame (decode) and back (encode). Everything after that point - the
hub, the database, the metrics - only ever sees Frame objects, so it does not
care which protocol a client chose.

This file is part of the shared contract (see docs/PROTOCOL.md).
Changing a frame type or a field here needs the whole team's agreement,
because the JavaScript client (client/static/js/frame.js) must match it.
"""
import re
from dataclasses import dataclass, field


class FrameType:
    """All frame types. The arrow shows who sends it."""

    # client -> server
    REGISTER = "REGISTER"   # create an account, then you are logged in
    HELLO = "HELLO"         # log in (also sent again after every reconnect)
    SEND = "SEND"           # send a chat message to a user or a room
    RECEIVED = "RECEIVED"   # "I got the DELIVER with this seq"
    JOIN = "JOIN"           # join a room (creates it if it does not exist)

    # server -> client
    WELCOME = "WELCOME"     # login worked; tells you your name and rooms
    ACK = "ACK"             # "your SEND is stored", carries the seq it got
    DELIVER = "DELIVER"     # a stored message that you should display
    PRESENCE = "PRESENCE"   # the list of users who are online right now
    ERROR = "ERROR"         # something went wrong; `code` says what


class ErrorCode:
    """Values for the `code` field of an ERROR frame."""

    BAD_FRAME = "BAD_FRAME"                 # could not decode, or fields missing
    NOT_LOGGED_IN = "NOT_LOGGED_IN"         # frame needs a login first
    AUTH_FAILED = "AUTH_FAILED"             # wrong username or password
    USER_EXISTS = "USER_EXISTS"             # REGISTER with a taken name
    BAD_NAME = "BAD_NAME"                   # name breaks the naming rules below
    UNKNOWN_RECIPIENT = "UNKNOWN_RECIPIENT" # SEND to a user/room that does not exist
    SERVER_ERROR = "SERVER_ERROR"           # bug on our side


# Fields each frame type must carry. decode() must reject frames missing any.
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

# Field types. Any field not listed in one of these two sets is a string.
INT_FIELDS = {"seq", "last_seq", "ts"}   # ts = milliseconds since 1970 (Date.now())
LIST_FIELDS = {"rooms", "users"}         # lists of strings

# `text` is the only free-form field. The custom text protocol carries it as the
# frame body instead of inside the header line (see docs/PROTOCOL.md).
BODY_FIELD = "text"

# Naming rules. Rooms start with '#', users never do, so one look at `to`
# tells you whether a message goes to a person or to a room.
USERNAME_RE = re.compile(r"^[A-Za-z0-9_-]{1,24}$")
ROOM_RE = re.compile(r"^#[A-Za-z0-9_-]{1,24}$")
MAX_TEXT_LENGTH = 2000


class FrameError(ValueError):
    """A Frame breaks the contract (unknown type, missing or mistyped field)."""


@dataclass
class Frame:
    """One protocol-independent message, e.g. Frame("SEND", {"id": ..., "to": "bob", ...})."""

    type: str
    data: dict = field(default_factory=dict)

    def __getitem__(self, key):
        return self.data[key]

    def get(self, key, default=None):
        return self.data.get(key, default)


def validate(frame):
    """Raise FrameError if the frame does not follow the contract, else return it.

    Protocol adapters call this at the end of decode(), so the hub can trust
    every Frame it receives. Extra unknown fields are allowed and ignored.
    """
    if frame.type not in REQUIRED_FIELDS:
        raise FrameError(f"unknown frame type {frame.type!r}")
    for name in REQUIRED_FIELDS[frame.type]:
        if name not in frame.data:
            raise FrameError(f"{frame.type} is missing field {name!r}")
    for name, value in frame.data.items():
        if name in INT_FIELDS:
            # bool is a subclass of int in Python, so reject it explicitly
            if not isinstance(value, int) or isinstance(value, bool):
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
