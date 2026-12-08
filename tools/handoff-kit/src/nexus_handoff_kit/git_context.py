from __future__ import annotations

import re
import subprocess
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit


class GitError(RuntimeError):
    pass


def _git(repo: Path, *args: str, check: bool = True) -> str:
    result = subprocess.run(
        ["git", "-C", str(repo), *args],
        capture_output=True,
        text=True,
        check=False,
    )
    if check and result.returncode:
        message = result.stderr.strip() or result.stdout.strip() or "git command failed"
        raise GitError(message)
    return result.stdout.strip()


@dataclass(frozen=True)
class GitContext:
    root: Path
    repository: str
    branch: str
    commit: str
    upstream: str | None
    ahead: int
    behind: int
    clean: bool
    commit_messages: str


def _repository_from_remote(remote: str, fallback: str) -> str:
    normalized = remote.strip().removesuffix(".git").rstrip("/")
    if not normalized:
        return fallback
    if "://" in normalized:
        parsed = urlsplit(normalized)
        if parsed.scheme == "file":
            return Path(parsed.path).name or fallback
        path = parsed.path
    elif normalized.startswith(("/", "./", "../")):
        return Path(normalized).name or fallback
    elif re.match(r"^[^/:]+@[^/:]+:", normalized):
        path = normalized.split(":", 1)[1]
    else:
        path = normalized
    parts = [part for part in path.split("/") if part]
    return "/".join(parts[-2:]) if len(parts) >= 2 else (parts[-1] if parts else fallback)


def read_git_context(repo: Path) -> GitContext:
    root = Path(_git(repo, "rev-parse", "--show-toplevel"))
    branch = _git(root, "branch", "--show-current")
    if not branch:
        raise GitError("detached HEAD is not supported")
    commit = _git(root, "rev-parse", "HEAD")
    remote = _git(root, "config", "--get", "remote.origin.url", check=False)
    repository = _repository_from_remote(remote, root.name)

    upstream = _git(root, "rev-parse", "--abbrev-ref", "@{upstream}", check=False) or None
    ahead = 0
    behind = 0
    if upstream:
        counts = _git(root, "rev-list", "--left-right", "--count", f"HEAD...{upstream}")
        ahead, behind = (int(value) for value in counts.split())
        commit_range = f"{upstream}..HEAD"
        commit_messages = _git(root, "log", "--format=%B%x00", commit_range, check=False)
        if not commit_messages:
            commit_messages = _git(root, "log", "-1", "--format=%B")
    else:
        commit_messages = _git(root, "log", "-1", "--format=%B")
    clean = not bool(_git(root, "status", "--porcelain"))

    return GitContext(
        root=root,
        repository=repository,
        branch=branch,
        commit=commit,
        upstream=upstream,
        ahead=ahead,
        behind=behind,
        clean=clean,
        commit_messages=commit_messages,
    )


def require_write_preflight(context: GitContext) -> None:
    if not context.clean:
        raise GitError("working tree is not clean")
    if context.upstream is None:
        raise GitError("branch has no upstream; configure one before preparing a bridge write")
    if context.behind:
        raise GitError(
            f"branch is {context.behind} commit(s) behind {context.upstream}; "
            "run git pull --rebase, then prepare again"
        )
    if context.ahead:
        raise GitError(
            f"branch is {context.ahead} commit(s) ahead of {context.upstream}; "
            "push or reset the local work before preparing a bridge write"
        )
