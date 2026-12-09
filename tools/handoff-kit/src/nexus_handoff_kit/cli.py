from __future__ import annotations

import argparse
import json
import sys
from dataclasses import asdict
from pathlib import Path

from . import __version__
from .bridge import (
    BridgeError,
    PrivacyBlockedError,
    load_json,
    prepare_pair,
    validate_pair,
    verify_baseline,
    write_prepared,
)
from .git_context import GitError, read_git_context, require_write_preflight
from .handoff import HandoffError, build_handoff
from .scanner import load_blocked_terms, scan_paths, scan_text, scan_value


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="handoff-kit",
        description="Offline handoff, privacy, and bridge preparation tools.",
    )
    parser.add_argument("--version", action="version", version=__version__)
    subcommands = parser.add_subparsers(dest="command", required=True)

    scan = subcommands.add_parser("scan", help="scan local text without sending it anywhere")
    scan.add_argument("paths", nargs="*", type=Path)
    scan.add_argument("--stdin", action="store_true")
    scan.add_argument("--blocked-terms", type=Path)

    handoff = subcommands.add_parser("handoff", help="build a required-section repository handoff")
    handoff.add_argument("--repo", type=Path, default=Path("."))
    handoff.add_argument("--pull-request", required=True)
    handoff.add_argument("--summary", required=True)
    handoff.add_argument("--test-check", required=True)
    handoff.add_argument("--test-result", required=True, choices=("PASS", "FAIL"))
    handoff.add_argument("--environment", required=True)
    handoff.add_argument("--open", dest="open_item", required=True)
    handoff.add_argument("--owner", required=True)
    handoff.add_argument("--gate", required=True)
    handoff.add_argument("--next-step", required=True)
    handoff.add_argument("--format", choices=("markdown", "json"), default="markdown")
    handoff.add_argument("--output", type=Path)
    handoff.add_argument("--blocked-terms", type=Path)

    bridge = subcommands.add_parser("bridge", help="prepare and validate bridge JSON locally")
    bridge_subcommands = bridge.add_subparsers(dest="bridge_command", required=True)

    prepare = bridge_subcommands.add_parser(
        "prepare", help="prepare plain JSON without posting or pushing"
    )
    prepare.add_argument("--messages", type=Path, required=True)
    prepare.add_argument("--doorbell", type=Path, required=True)
    prepare.add_argument("--from", dest="handle", required=True)
    prepare.add_argument("--at", required=True)
    prepare.add_argument("--text", required=True)
    prepare.add_argument("--note", default="New message on the bridge.")
    prepare.add_argument("--output-dir", type=Path, required=True)
    prepare.add_argument("--blocked-terms", type=Path)

    validate = bridge_subcommands.add_parser("validate", help="validate an existing JSON pair")
    validate.add_argument("--messages", type=Path, required=True)
    validate.add_argument("--doorbell", type=Path, required=True)
    validate.add_argument("--blocked-terms", type=Path)

    baseline = bridge_subcommands.add_parser(
        "verify-baseline", help="refuse stale prepared bridge artifacts"
    )
    baseline.add_argument("--manifest", type=Path, required=True)
    baseline.add_argument("--messages", type=Path, required=True)
    baseline.add_argument("--doorbell", type=Path, required=True)

    return parser


def _print_findings(findings: list) -> int:
    for finding in findings:
        print(finding.render(), file=sys.stderr)
    return 2 if findings else 0


def _scan_command(args: argparse.Namespace) -> int:
    blocked_terms = load_blocked_terms(args.blocked_terms)
    findings = scan_paths(args.paths, blocked_terms=blocked_terms)
    if args.stdin:
        findings.extend(
            scan_text(sys.stdin.read(), source="<stdin>", blocked_terms=blocked_terms)
        )
    if not args.paths and not args.stdin:
        raise ValueError("scan requires at least one path or --stdin")
    return _print_findings(findings)


def _handoff_command(args: argparse.Namespace) -> int:
    context = read_git_context(args.repo)
    handoff = build_handoff(
        context,
        pull_request=args.pull_request,
        summary=args.summary,
        test_check=args.test_check,
        test_result=args.test_result,
        environment=args.environment,
        open_item=args.open_item,
        owner=args.owner,
        gate=args.gate,
        next_step=args.next_step,
    )
    output = handoff.markdown() if args.format == "markdown" else handoff.json()
    blocked_terms = load_blocked_terms(args.blocked_terms)
    findings = scan_value(
        asdict(handoff),
        source="handoff-fields",
        blocked_terms=blocked_terms,
    )
    findings.extend(scan_text(output, source="handoff", blocked_terms=blocked_terms))
    findings.extend(
        scan_text(
            context.commit_messages,
            source="git-commit-messages",
            blocked_terms=blocked_terms,
        )
    )
    if findings:
        return _print_findings(findings)
    if args.output:
        args.output.write_text(output, encoding="utf-8")
    else:
        print(output, end="")
    return 0


def _bridge_command(args: argparse.Namespace) -> int:
    if args.bridge_command == "prepare":
        contexts = {}
        for path in (args.messages, args.doorbell):
            context = read_git_context(path.parent)
            contexts[context.root] = context
        for context in contexts.values():
            require_write_preflight(context)
        blocked_terms = load_blocked_terms(args.blocked_terms)
        prepared = prepare_pair(
            args.messages,
            args.doorbell,
            handle=args.handle,
            at=args.at,
            text=args.text,
            note=args.note,
            blocked_terms=blocked_terms,
        )
        write_prepared(prepared, args.output_dir)
        print(json.dumps(prepared.manifest(), indent=2, ensure_ascii=False))
        return 0
    if args.bridge_command == "validate":
        blocked_terms = load_blocked_terms(args.blocked_terms)
        findings = validate_pair(
            load_json(args.messages),
            load_json(args.doorbell),
            blocked_terms,
        )
        return _print_findings(findings)
    if args.bridge_command == "verify-baseline":
        verify_baseline(args.manifest, args.messages, args.doorbell)
        print("Baseline verified.")
        return 0
    raise ValueError(f"unknown bridge command: {args.bridge_command}")


def main(argv: list[str] | None = None) -> int:
    parser = _parser()
    args = parser.parse_args(argv)
    try:
        if args.command == "scan":
            return _scan_command(args)
        if args.command == "handoff":
            return _handoff_command(args)
        if args.command == "bridge":
            return _bridge_command(args)
        parser.error(f"unknown command: {args.command}")
    except PrivacyBlockedError as error:
        return _print_findings(list(error.findings))
    except (BridgeError, GitError, HandoffError, OSError, ValueError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
