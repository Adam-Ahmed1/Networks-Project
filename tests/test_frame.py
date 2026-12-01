"""Checks the shared frame contract in server/core/frame.py. These pass already."""
import unittest

from server.core.frame import Frame, FrameError, validate


class ValidateTest(unittest.TestCase):
    def test_valid_frame_passes(self):
        frame = Frame("ACK", {"id": "x", "seq": 1})
        self.assertIs(validate(frame), frame)

    def test_unknown_type(self):
        with self.assertRaises(FrameError):
            validate(Frame("HUG", {}))

    def test_missing_field(self):
        with self.assertRaises(FrameError):
            validate(Frame("ACK", {"id": "x"}))

    def test_wrong_types(self):
        for data in (
            {"id": "x", "seq": "1"},     # seq must be an int
            {"id": "x", "seq": True},    # bool is not accepted as int
            {"id": 5, "seq": 1},         # id must be a string
        ):
            with self.subTest(data=data), self.assertRaises(FrameError):
                validate(Frame("ACK", data))
        with self.assertRaises(FrameError):
            validate(Frame("PRESENCE", {"users": "alice"}))   # must be a list

    def test_text_too_long(self):
        with self.assertRaises(FrameError):
            validate(Frame("SEND", {"id": "x", "to": "bob", "text": "a" * 2001, "ts": 1}))


if __name__ == "__main__":
    unittest.main()
