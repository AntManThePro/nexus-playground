import io
import unittest
from contextlib import redirect_stderr
from pathlib import Path
from unittest.mock import patch

from nexus_handoff_kit.bridge import PrivacyBlockedError
from nexus_handoff_kit.cli import main
from nexus_handoff_kit.git_context import GitContext
from nexus_handoff_kit.scanner import Finding


class CliTests(unittest.TestCase):
    def test_bridge_privacy_block_exits_two(self):
        finding = Finding(
            code="blocked-term",
            source="bridge",
            line=1,
            column=1,
            detail="Private value detected",
        )
        argv = [
            "bridge",
            "prepare",
            "--messages",
            "messages.json",
            "--doorbell",
            "doorbell.json",
            "--from",
            "relay",
            "--at",
            "2026-12-07T09:00:00-06:00",
            "--text",
            "Build started.",
            "--output-dir",
            "prepared",
        ]
        with (
            patch("nexus_handoff_kit.cli.read_git_context"),
            patch("nexus_handoff_kit.cli.require_write_preflight"),
            patch(
                "nexus_handoff_kit.cli.prepare_pair",
                side_effect=PrivacyBlockedError([finding]),
            ),
            redirect_stderr(io.StringIO()),
        ):
            self.assertEqual(2, main(argv))

    def test_json_handoff_scans_unescaped_fields(self):
        context = GitContext(
            root=Path("."),
            repository="owner/repository",
            branch="feature/kit",
            commit="0123456789abcdef0123456789abcdef01234567",
            upstream="origin/feature/kit",
            ahead=0,
            behind=0,
            clean=True,
            commit_messages="Clean commit message",
        )
        argv = [
            "handoff",
            "--pull-request",
            "Not opened",
            "--summary",
            "123 Main\nStreet",
            "--test-check",
            "python -m unittest",
            "--test-result",
            "PASS",
            "--environment",
            "Python 3",
            "--open",
            "Independent review",
            "--owner",
            "Independent checker",
            "--gate",
            "Review required",
            "--next-step",
            "Review the change.",
            "--format",
            "json",
        ]
        with (
            patch("nexus_handoff_kit.cli.read_git_context", return_value=context),
            redirect_stderr(io.StringIO()),
        ):
            self.assertEqual(2, main(argv))


if __name__ == "__main__":
    unittest.main()
