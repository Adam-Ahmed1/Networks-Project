"""Protocol B: our custom text protocol. Owner: member 2 (protocols).

Wire format (docs/PROTOCOL.md section 4):

    <TYPE> <key>=<value> <key>=<value> ...\\n<body>

    SEND id=9b1c0e7a4f2d4c61 to=bob ts=1764547200000 len=6\\nhi bob
    ACK id=9b1c0e7a4f2d4c61 seq=42\\n

- values are percent-encoded: urllib.parse.quote(value, safe="-_.~")
- integers in decimal; lists = encoded items joined with ","
- the `text` field is the raw body; the header then has len=<UTF-8 byte count>
"""
from server.core.frame import Frame
from server.protocols.base import Protocol, ProtocolError  # noqa: F401  (used once implemented)


class TextProtocol(Protocol):
    name = "text"

    def encode(self, frame: Frame) -> str:
        # TODO(M2):
        #   1. Start with frame.type.
        #   2. For each field in REQUIRED_FIELDS[frame.type] order (skip BODY_FIELD):
        #        int  -> str(value)
        #        list -> ",".join(quote(item, safe="-_.~") for item in value)
        #        str  -> quote(value, safe="-_.~")
        #      and add " key=value".
        #   3. If the frame has `text`: add " len=<len(text.encode('utf-8'))>".
        #   4. Add "\n", then the text (or nothing).
        raise NotImplementedError("TODO(M2): TextProtocol.encode")

    def decode(self, raw: str) -> Frame:
        # TODO(M2):
        #   1. Split once on "\n" -> header, body. No "\n" at all -> ProtocolError.
        #   2. header.split(" "): first part is the type, the rest are key=value.
        #      A part without "=" or a repeated key -> ProtocolError.
        #   3. unquote() every value; turn INT_FIELDS into int (ValueError ->
        #      ProtocolError). For LIST_FIELDS split on "," FIRST, then unquote
        #      each item (an item may contain an encoded comma); "" -> [].
        #   4. If "len" is present: the body must be exactly that many UTF-8 bytes,
        #      then it becomes the `text` field. If "len" is absent the body must be "".
        #   5. return validate(Frame(type, fields)) - FrameError -> ProtocolError.
        raise NotImplementedError("TODO(M2): TextProtocol.decode")
