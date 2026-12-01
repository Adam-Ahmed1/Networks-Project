"""The interface every application-layer protocol implements.

A protocol only answers two questions:
  - decode: "this text arrived on the socket - which Frame is it?"
  - encode: "I want to send this Frame - what text do I put on the socket?"

It never touches sockets, the database or other clients. That is the hub's job.
Because of that, a protocol can be tested on its own (see tests/test_protocols.py).
"""
from abc import ABC, abstractmethod

from server.core.frame import Frame


class ProtocolError(Exception):
    """Raw text could not be turned into a valid Frame.

    decode() must raise this (and only this) for ANY bad input: broken syntax,
    unknown type, missing fields, wrong length... The server catches it, replies
    with an ERROR frame and keeps the connection open.
    """


class Protocol(ABC):
    #: Short name used in the URL: ws://<server>/ws?proto=<name>
    name: str = ""

    @abstractmethod
    def encode(self, frame: Frame) -> str:
        """Frame -> text to send in one WebSocket message."""

    @abstractmethod
    def decode(self, raw: str) -> Frame:
        """Text from one WebSocket message -> validated Frame, or raise ProtocolError."""
