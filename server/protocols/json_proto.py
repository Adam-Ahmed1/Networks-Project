"""Protocol A: JSON. Owner: member 2 (protocols).

Wire format (docs/PROTOCOL.md section 3): one flat JSON object per WebSocket
message, "type" plus the fields, e.g.
    {"type":"ACK","id":"9b1c0e7a4f2d4c61","seq":42}
"""
from server.core.frame import Frame
from server.protocols.base import Protocol, ProtocolError  # noqa: F401  (used once implemented)


class JsonProtocol(Protocol):
    name = "json"

    def encode(self, frame: Frame) -> str:
        # TODO(M2): return one JSON object: {"type": frame.type, **frame.data}.
        #   Use json.dumps(..., ensure_ascii=False, separators=(",", ":")) so
        #   Arabic/emoji text stays readable and no bytes are wasted on spaces.
        raise NotImplementedError("TODO(M2): JsonProtocol.encode")

    def decode(self, raw: str) -> Frame:
        # TODO(M2):
        #   1. json.loads(raw); on json.JSONDecodeError raise ProtocolError.
        #   2. The result must be a dict with a string "type"; else ProtocolError.
        #   3. frame = Frame(type, the other keys).
        #   4. return validate(frame) - turn a FrameError into a ProtocolError.
        raise NotImplementedError("TODO(M2): JsonProtocol.decode")
