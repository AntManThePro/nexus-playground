import json
import hashlib
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from nexus_handoff_kit.bridge import (
    BridgeError,
    PrivacyBlockedError,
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

    def test_rejects_timezone_naive_timestamps(self):
        messages = json.loads(self.messages.read_text(encoding="utf-8"))
        doorbell = json.loads(self.doorbell.read_text(encoding="utf-8"))
        messages["messages"][0]["at"] = doorbell["at"] = "2026-12-07-06:00"
        with self.assertRaises(BridgeError):
            validate_pair(messages, doorbell)
        with self.assertRaises(BridgeError):
            prepare_pair(
                self.messages,
                self.doorbell,
                handle="relay",
                at="2026-12-07-06:00",
                text="Build started.",
                note="New message on the bridge.",
            )

    def test_accepts_both_central_offsets(self):
        for offset in ("-05:00", "-06:00"):
            with self.subTest(offset=offset):
                prepared = prepare_pair(
                    self.messages,
                    self.doorbell,
                    handle="relay",
                    at=f"2026-12-07T09:00:00{offset}",
                    text="Build started.",
                    note="New message on the bridge.",
                )
                self.assertTrue(prepared.doorbell["at"].endswith(offset))

    def test_rejects_private_quoted_metadata(self):
        data = json.loads(self.messages.read_text(encoding="utf-8"))
        data["metadata"] = {"project_id": "sample-project-123"}
        self.messages.write_text(json.dumps(data), encoding="utf-8")
        with self.assertRaises(PrivacyBlockedError):
            prepare_pair(
                self.messages,
                self.doorbell,
                handle="relay",
                at="2026-12-07T09:00:00-06:00",
                text="Build started.",
                note="New message on the bridge.",
            )

    def test_rejects_invalid_existing_pair_before_preparing(self):
        self.doorbell.write_text("{}", encoding="utf-8")
        with self.assertRaises(BridgeError):
            prepare_pair(
                self.messages,
                self.doorbell,
                handle="relay",
                at="2026-12-07T09:00:00-06:00",
                text="Build started.",
                note="New message on the bridge.",
            )

    def test_scans_top_level_metadata(self):
        data = json.loads(self.messages.read_text(encoding="utf-8"))
        data["metadata"] = {"contact": "person@example.invalid"}
        self.messages.write_text(json.dumps(data), encoding="utf-8")
        with self.assertRaises(PrivacyBlockedError):
            prepare_pair(
                self.messages,
                self.doorbell,
                handle="relay",
                at="2026-12-07T09:00:00-06:00",
                text="Build started.",
                note="New message on the bridge.",
            )

    def test_scans_earlier_messages(self):
        data = json.loads(self.messages.read_text(encoding="utf-8"))
        data["messages"][0]["text"] = "credential ghp_" + ("A" * 24)
        data["messages"].append(
            {
                "id": 9,
                "from": "relay",
                "at": "2026-12-07T08:30:00-06:00",
                "text": "Latest message is clean.",
            }
        )
        self.messages.write_text(json.dumps(data), encoding="utf-8")
        self.doorbell.write_text(
            json.dumps(
                {
                    "rang_by": "relay",
                    "at": "2026-12-07T08:30:00-06:00",
                    "note": "New message on the bridge.",
                    "message_id": 9,
                }
            ),
            encoding="utf-8",
        )
        with self.assertRaises(PrivacyBlockedError):
            prepare_pair(
                self.messages,
                self.doorbell,
                handle="relay",
                at="2026-12-07T09:00:00-06:00",
                text="Build started.",
                note="New message on the bridge.",
            )

    def test_scans_unescaped_string_fields(self):
        data = json.loads(self.messages.read_text(encoding="utf-8"))
        data["messages"][0]["text"] = "line one\nPrivate Name"
        self.messages.write_text(json.dumps(data), encoding="utf-8")
        with self.assertRaises(PrivacyBlockedError):
            prepare_pair(
                self.messages,
                self.doorbell,
                handle="relay",
                at="2026-12-07T09:00:00-06:00",
                text="Build started.",
                note="New message on the bridge.",
                blocked_terms=("Private Name",),
            )

    def test_hashes_exact_snapshot_used_for_parsing(self):
        original = self.messages.read_bytes()
        original_validate = validate_pair
        calls = 0

        def mutate_after_first_validation(messages, doorbell, blocked_terms=()):
            nonlocal calls
            calls += 1
            findings = original_validate(messages, doorbell, blocked_terms)
            if calls == 1:
                self.messages.write_text('{"changed": true}', encoding="utf-8")
            return findings

        with patch(
            "nexus_handoff_kit.bridge.validate_pair",
            side_effect=mutate_after_first_validation,
        ):
            prepared = prepare_pair(
                self.messages,
                self.doorbell,
                handle="relay",
                at="2026-12-07T09:00:00-06:00",
                text="Build started.",
                note="New message on the bridge.",
            )
        self.assertEqual(hashlib.sha256(original).hexdigest(), prepared.base_messages_sha256)
        output = self.root / "prepared"
        write_prepared(prepared, output)
        with self.assertRaises(BridgeError):
            verify_baseline(
                output / "ready-to-post.json",
                self.messages,
                self.doorbell,
            )


if __name__ == "__main__":
    unittest.main()
