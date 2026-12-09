"""Protocol A: JSON, one flat object per message. Owner: M2."""
import json

from server.core.frame import Frame
from server.protocols.base import Protocol, ProtocolError, build_frame


class JsonProtocol(Protocol):
    name = "json"

    def encode(self, frame: Frame) -> str:
        # ensure_ascii=False: Arabic stays UTF-8 instead of \uXXXX escapes.
        return json.dumps(
            {"type": frame.type, **frame.data}, ensure_ascii=False, separators=(",", ":")
        )

    def decode(self, raw: str) -> Frame:
        try:
            message = json.loads(raw)
        except (ValueError, RecursionError) as error:
            raise ProtocolError("not valid JSON") from error
        if not isinstance(message, dict):
            raise ProtocolError("expected a JSON object")
        return build_frame(message.pop("type", None), message)
