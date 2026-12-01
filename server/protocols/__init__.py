"""Registry of the application-layer protocols the server understands.

A client picks one when it connects: ws://<server>/ws?proto=json  or  ?proto=text
Different clients may use different protocols at the same time; they can still
chat with each other because the hub only sees Frames.
"""
from server.protocols.base import Protocol, ProtocolError
from server.protocols.json_proto import JsonProtocol
from server.protocols.text_proto import TextProtocol

PROTOCOLS = {p.name: p for p in (JsonProtocol(), TextProtocol())}


def get_protocol(name):
    """Return the protocol called `name`, or None if there is no such protocol."""
    return PROTOCOLS.get(name)


__all__ = ["Protocol", "ProtocolError", "PROTOCOLS", "get_protocol"]
