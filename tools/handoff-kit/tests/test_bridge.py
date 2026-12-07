import json
import tempfile
import unittest
from pathlib import Path

from nexus_handoff_kit.bridge import (
    BridgeError,
    prepare_pair,
    validate_pair,
    verify_baseline,
    write_prepared,
)


class BridgeTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.messages = self.root / "messages.json"
        self.doorbell = self.root / "doorbell.json"
        self.messages.write_text(
            json.dumps(
                {
                    "bridge": "private-board",
                    "messages": [
                        {
                            "id": 8,
                            "from": "lil-ant",
                            "at": "2026-12-07T08:00:00-06:00",
                            "text": "Build approved.",
                        }
                    ],
                }
            ),
            encoding="utf-8",
        )
        self.doorbell.write_text(
            json.dumps(
                {
                    "rang_by": "lil-ant",
                    "at": "2026-12-07T08:00:00-06:00",
                    "note": "New message on the bridge.",
                    "message_id": 8,
                }
            ),
            encoding="utf-8",
        )

    def tearDown(self):
        self.temp.cleanup()

    def test_prepares_next_id_without_mutating_sources(self):
        original = self.messages.read_text(encoding="utf-8")
        prepared = prepare_pair(
            self.messages,
            self.doorbell,
            handle="relay",
            at="2026-12-07T09:00:00-06:00",
            text="Build started.",
            note="New message on the bridge.",
        )
        self.assertEqual(9, prepared.message_id)
        self.assertEqual(original, self.messages.read_text(encoding="utf-8"))
        self.assertEqual(9, prepared.doorbell["message_id"])

    def test_writes_plain_json_and_verifies_baseline(self):
        prepared = prepare_pair(
            self.messages,
            self.doorbell,
            handle="relay",
            at="2026-12-07T09:00:00-06:00",
            text="Build started.",
            note="New message on the bridge.",
        )
        output = self.root / "prepared"
        write_prepared(prepared, output)
        manifest = json.loads((output / "ready-to-post.json").read_text(encoding="utf-8"))
        self.assertIsInstance(manifest["messages"], dict)
        verify_baseline(output / "ready-to-post.json", self.messages, self.doorbell)

    def test_rejects_stale_baseline(self):
        prepared = prepare_pair(
            self.messages,
            self.doorbell,
            handle="relay",
            at="2026-12-07T09:00:00-06:00",
            text="Build started.",
            note="New message on the bridge.",
        )
        output = self.root / "prepared"
        write_prepared(prepared, output)
        self.messages.write_text('{"changed": true}', encoding="utf-8")
        with self.assertRaises(BridgeError):
            verify_baseline(output / "ready-to-post.json", self.messages, self.doorbell)

    def test_requires_matching_doorbell(self):
        messages = json.loads(self.messages.read_text(encoding="utf-8"))
        doorbell = json.loads(self.doorbell.read_text(encoding="utf-8"))
        doorbell["message_id"] = 7
        with self.assertRaises(BridgeError):
            validate_pair(messages, doorbell)


if __name__ == "__main__":
    unittest.main()
