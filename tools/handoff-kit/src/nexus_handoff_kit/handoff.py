from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass

from .git_context import GitContext


class HandoffError(ValueError):
    pass


_PLACEHOLDER = re.compile(r"(?i)(?:\bTBD\b|\bTODO\b|<[^>]+>|\{\{[^}]+\}\})")


@dataclass(frozen=True)
class Handoff:
    repository: str
    branch: str
    commit: str
    pull_request: str
    summary: str
    test_check: str
    test_result: str
    environment: str
    open_item: str
    owner: str
    gate: str
    next_step: str

    def markdown(self) -> str:
        return "\n".join(
            (
                "# Handoff",
                "",
                "## What Changed",
                f"- Repository: `{self.repository}`",
                f"- Branch: `{self.branch}`",
                f"- Commit: `{self.commit}`",
                f"- Pull request: {self.pull_request}",
                f"- Summary: {self.summary}",
                "",
                "## What Was Tested",
                f"- Command/check: `{self.test_check}`",
                f"- Result: **{self.test_result}**",
                f"- Environment: {self.environment}",
                "",
                "## What's Open / Blocked",
                f"- Item: {self.open_item}",
                f"- Owner: {self.owner}",
                f"- Gate: {self.gate}",
                "",
                "## Next Step",
                self.next_step,
                "",
            )
        )

    def json(self) -> str:
        return json.dumps(asdict(self), indent=2, ensure_ascii=False) + "\n"


def _required(name: str, value: str) -> str:
    clean = value.strip()
    if not clean:
        raise HandoffError(f"{name} must not be empty")
    if _PLACEHOLDER.search(clean):
        raise HandoffError(f"{name} contains a placeholder")
    return clean


def build_handoff(
    context: GitContext,
    *,
    pull_request: str,
    summary: str,
    test_check: str,
    test_result: str,
    environment: str,
    open_item: str,
    owner: str,
    gate: str,
    next_step: str,
) -> Handoff:
    result = test_result.upper()
    if result not in {"PASS", "FAIL"}:
        raise HandoffError("test_result must be PASS or FAIL")
    return Handoff(
        repository=context.repository,
        branch=context.branch,
        commit=context.commit,
        pull_request=_required("pull_request", pull_request),
        summary=_required("summary", summary),
        test_check=_required("test_check", test_check),
        test_result=result,
        environment=_required("environment", environment),
        open_item=_required("open_item", open_item),
        owner=_required("owner", owner),
        gate=_required("gate", gate),
        next_step=_required("next_step", next_step),
    )
