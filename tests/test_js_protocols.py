"""Checks that the JavaScript protocols speak exactly like the Python ones. Owner: member 2.

Python encodes every sample frame, Node decodes and re-encodes it, and Python
decodes the result. Skipped if Node.js is not installed.
"""
import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from server.core.frame import Frame
from server.protocols import PROTOCOLS
from tests.test_protocols import SAMPLE_FRAMES

JS_DIR = Path(__file__).resolve().parent.parent / "client" / "static" / "js"

RUNNER = """
import { readFileSync } from "node:fs";
import { getProtocol } from "./protocols/index.js";

const cases = JSON.parse(readFileSync(0, "utf8"));
const out = cases.map(([name, raw]) => {
  const protocol = getProtocol(name);
  try { return protocol.encode(protocol.decode(raw)); } catch { return null; }
});
process.stdout.write(JSON.stringify(out));
"""


@unittest.skipUnless(shutil.which("node"), "Node.js is not installed")
class JavaScriptTest(unittest.TestCase):
    def run_js(self, cases):
        # Work on a copy marked as ES modules, so the app folder needs no package.json.
        with tempfile.TemporaryDirectory() as tmp:
            shutil.copytree(JS_DIR, tmp, dirs_exist_ok=True)
            Path(tmp, "package.json").write_text('{"type":"module"}', encoding="utf-8")
            Path(tmp, "runner.js").write_text(RUNNER, encoding="utf-8")
            result = subprocess.run(
                ["node", "runner.js"], cwd=tmp, input=json.dumps(cases),
                capture_output=True, encoding="utf-8", check=True,
            )
        return json.loads(result.stdout)

    def test_same_wire_format(self):
        tricky = Frame("REGISTER", {"user": "a", "password": "!'()* ,=%#&+/?مرحبا"})
        pairs = [(p, f) for p in PROTOCOLS.values() for f in [*SAMPLE_FRAMES, tricky]]
        sent = [[p.name, p.encode(f)] for p, f in pairs]
        for (protocol, frame), (_, raw), back in zip(pairs, sent, self.run_js(sent)):
            with self.subTest(protocol=protocol.name, frame=frame):
                self.assertIsNotNone(back, "JavaScript rejected the frame")
                self.assertEqual(protocol.decode(back), frame)
                if protocol.name == "text":
                    self.assertEqual(back, raw)   # byte-for-byte identical

    def test_javascript_rejects_bad_input(self):
        bad = ["", "hello", "{", "[]", "null", '{"type":"toString"}', '{"type":"SEND"}',
               "SEND\n", "NOPE x=1\n", "ACK id=%zz seq=2\n", "ACK id=1 id=2 seq=2\n",
               "SEND id=1 to=bob ts=1 len=99\nshort"]
        cases = [[name, raw] for name in PROTOCOLS for raw in bad]
        for case, back in zip(cases, self.run_js(cases)):
            with self.subTest(case=case):
                self.assertIsNone(back)


if __name__ == "__main__":
    unittest.main()
