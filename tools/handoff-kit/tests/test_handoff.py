import unittest
from pathlib import Path

from nexus_handoff_kit.git_context import GitContext
from nexus_handoff_kit.handoff import HandoffError, build_handoff


def context() -> GitContext:
    return GitContext(
        root=Path("."),
        repository="owner/repository",
        branch="feature/kit",
        commit="0123456789abcdef0123456789abcdef01234567",
        upstream="origin/feature/kit",
        ahead=0,
        behind=0,
        clean=True,
        commit_messages="Build privacy checks",
    )


class HandoffTests(unittest.TestCase):
    def test_builds_required_sections(self):
        handoff = build_handoff(
            context(),
            pull_request="Not opened",
            summary="Added offline validation.",
            test_check="python -m unittest",
            test_result="PASS",
            environment="Python 3",
            open_item="Independent check",
            owner="Independent checker",
            gate="Review required",
            next_step="Run the independent check.",
        )
        output = handoff.markdown()
        self.assertIn("## What Changed", output)
        self.assertIn("## What Was Tested", output)
        self.assertIn("## What's Open / Blocked", output)
        self.assertIn("## Next Step", output)

    def test_rejects_placeholders(self):
        with self.assertRaises(HandoffError):
            build_handoff(
                context(),
                pull_request="Not opened",
                summary="TODO",
                test_check="python -m unittest",
                test_result="PASS",
                environment="Python 3",
                open_item="None",
                owner="None",
                gate="None",
                next_step="Publish.",
            )


if __name__ == "__main__":
    unittest.main()
