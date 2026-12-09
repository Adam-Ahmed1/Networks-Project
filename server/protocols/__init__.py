"""Protocols the server understands, chosen per client with /ws?proto=<name>. Owner: M2."""
from server.protocols.base import Protocol, ProtocolError
from server.protocols.json_proto import JsonProtocol
from server.protocols.text_proto import TextProtocol

PROTOCOLS = {p.name: p for p in (JsonProtocol(), TextProtocol())}


def get_protocol(name):
    return PROTOCOLS.get(name)


__all__ = ["Protocol", "ProtocolError", "PROTOCOLS", "get_protocol"]
