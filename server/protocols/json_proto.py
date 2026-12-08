"""Protocol A: JSON. Owner: member 2 (protocols).

Wire format (docs/PROTOCOL.md section 3): one flat JSON object per WebSocket
message, "type" plus the fields, e.g.
    {"type":"ACK","id":"9b1c0e7a4f2d4c61","seq":42}
"""
import json

from server.core.frame import Frame
from server.protocols.base import Protocol, ProtocolError, build_frame


class JsonProtocol(Protocol):
    name = "json"

    def encode(self, frame: Frame) -> str:
        # ensure_ascii=False keeps Arabic/emoji as UTF-8 instead of 6-byte \\uXXXX
        # escapes; the separators remove the spaces json.dumps adds by default.
        return json.dumps(
            {"type": frame.type, **frame.data}, ensure_ascii=False, separators=(",", ":")
        )

    def decode(self, raw: str) -> Frame:
        try:
            message = json.loads(raw)
        except (ValueError, RecursionError) as error:
            # RecursionError: thousands of nested brackets. It must not escape,
            # because the server only expects ProtocolError for bad input.
            raise ProtocolError("not valid JSON") from error
        if not isinstance(message, dict):
            raise ProtocolError("expected a JSON object")
        return build_frame(message.pop("type", None), message)
