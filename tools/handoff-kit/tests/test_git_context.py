import subprocess
import tempfile
import unittest
from pathlib import Path

from nexus_handoff_kit.git_context import _repository_from_remote, read_git_context


class GitContextTests(unittest.TestCase):
    def test_parses_scheme_and_scp_ssh_remotes(self):
        self.assertEqual(
            "owner/repository",
            _repository_from_remote(
                "ssh://git@github.com/owner/repository.git",
                "fallback",
            ),
        )
        self.assertEqual(
            "owner/repository",
            _repository_from_remote(
                "git@github.com:owner/repository.git",
                "fallback",
            ),
        )

    def test_scans_head_message_when_branch_matches_upstream(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            remote = root / "remote.git"
            work = root / "work"
            subprocess.run(
                ["git", "init", "--bare", "-b", "main", str(remote)],
                check=True,
                capture_output=True,
            )
            subprocess.run(
                ["git", "clone", str(remote), str(work)],
                check=True,
                capture_output=True,
            )
            subprocess.run(
                ["git", "-C", str(work), "config", "user.name", "Relay"],
                check=True,
            )
            subprocess.run(
                [
                    "git",
                    "-C",
                    str(work),
                    "config",
                    "user.email",
                    "relay@users.noreply.github.com",
                ],
                check=True,
            )
            (work / "file.txt").write_text("content", encoding="utf-8")
            subprocess.run(["git", "-C", str(work), "add", "."], check=True)
            subprocess.run(
                ["git", "-C", str(work), "commit", "-m", "Scan this HEAD message"],
                check=True,
                capture_output=True,
            )
            subprocess.run(
                ["git", "-C", str(work), "push", "-u", "origin", "main"],
                check=True,
                capture_output=True,
            )
            context = read_git_context(work)
            self.assertEqual(0, context.ahead)
            self.assertIn("Scan this HEAD message", context.commit_messages)


if __name__ == "__main__":
    unittest.main()
