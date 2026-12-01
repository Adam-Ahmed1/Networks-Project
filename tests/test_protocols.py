"""Checks that both protocols follow docs/PROTOCOL.md. Owner: member 2.

Run from the repository root:
    python -m unittest discover tests

These tests FAIL until json_proto.py and text_proto.py are implemented.
"Done" for the protocols means every test here passes.
"""
import unittest

from server.core.frame import Frame
from server.protocols import PROTOCOLS, ProtocolError

# One example of every frame type (the same ones as docs/PROTOCOL.md).
SAMPLE_FRAMES = [
    Frame("REGISTER", {"user": "alice", "password": "p@ss word=1"}),
    Frame("HELLO", {"user": "alice", "password": "secret", "last_seq": 41}),
    Frame("WELCOME", {"user": "alice", "rooms": ["#general", "#team"]}),
    Frame("SEND", {"id": "9b1c0e7a4f2d4c61", "to": "bob", "text": "hi bob", "ts": 1764547200000}),
    Frame("SEND", {"id": "0d2e5c8a1b7f4e39", "to": "#general", "text": "multi\nline = ok", "ts": 1}),
    Frame("SEND", {"id": "a1", "to": "bob", "text": "مرحبا 👋", "ts": 2}),   # non-ASCII text
    Frame("ACK", {"id": "9b1c0e7a4f2d4c61", "seq": 42}),
    Frame("DELIVER", {"seq": 42, "id": "9b1c", "from": "alice", "to": "bob", "text": "hi", "ts": 3}),
    Frame("RECEIVED", {"seq": 42}),
    Frame("JOIN", {"room": "#general"}),
    Frame("PRESENCE", {"users": ["alice", "bob"]}),
    Frame("PRESENCE", {"users": []}),
    Frame("ERROR", {"code": "AUTH_FAILED", "text": "wrong password"}),
]


class RoundTripTest(unittest.TestCase):
    """decode(encode(frame)) must give back exactly the same frame, for both protocols."""

    def test_round_trip(self):
        for protocol in PROTOCOLS.values():
            for frame in SAMPLE_FRAMES:
                with self.subTest(protocol=protocol.name, frame=frame):
                    self.assertEqual(protocol.decode(protocol.encode(frame)), frame)

    def test_garbage_is_rejected(self):
        bad_inputs = ["", "hello", "{", "[]", '{"type": "SEND"}', "SEND\n", "NOPE x=1\n"]
        for protocol in PROTOCOLS.values():
            for raw in bad_inputs:
                with self.subTest(protocol=protocol.name, raw=raw):
                    with self.assertRaises(ProtocolError):
                        protocol.decode(raw)


class TextFormatTest(unittest.TestCase):
    """The exact bytes of the custom protocol (docs/PROTOCOL.md section 4)."""

    text = PROTOCOLS["text"]

    def test_encode_examples(self):
        self.assertEqual(
            self.text.encode(SAMPLE_FRAMES[3]),
            "SEND id=9b1c0e7a4f2d4c61 to=bob ts=1764547200000 len=6\nhi bob",
        )
        self.assertEqual(self.text.encode(SAMPLE_FRAMES[6]), "ACK id=9b1c0e7a4f2d4c61 seq=42\n")
        self.assertEqual(self.text.encode(SAMPLE_FRAMES[10]), "PRESENCE users=alice,bob\n")

    def test_room_names_are_percent_encoded(self):
        self.assertIn("to=%23general", self.text.encode(SAMPLE_FRAMES[4]))

    def test_len_counts_utf8_bytes(self):
        # "مرحبا 👋" is 7 characters but 15 bytes in UTF-8 (5 x 2 + 1 + 4)
        self.assertIn("len=15\n", self.text.encode(SAMPLE_FRAMES[5]))

    def test_wrong_len_is_rejected(self):
        with self.assertRaises(ProtocolError):
            self.text.decode("SEND id=1 to=bob ts=1 len=99\nshort")


if __name__ == "__main__":
    unittest.main()
