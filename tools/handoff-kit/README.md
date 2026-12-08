# NEXUS Handoff Kit

Offline repository handoffs, privacy checks, and safe bridge preparation. Built
in-house so work can be checked without pasting it into a third-party editor or
scanner.

The kit has no runtime dependencies, makes no network requests, and never
pushes, posts, or force-pushes. Every output stays local until a person reviews
and publishes it.

## What it does

- Generates complete handoffs with **What Changed**, **What Was Tested**,
  **What's Open / Blocked**, and **Next Step**.
- Reads repository, branch, and commit information directly from Git.
- Scans unescaped handoff fields, local files, relevant commit messages, the
  complete bridge document, and the doorbell payload before output.
- Detects common token/key formats, authorization headers, credential-like
  assignments, emails, labeled real names, job numbers, cloud project
  identifiers, and street addresses.
- Decodes URL-encoded and base64-encoded text locally before scanning.
- Supports a local blocked-terms file for private names and outside product
  names that cannot be identified reliably by a universal pattern.
- Prepares `messages.json`, `doorbell.json`, and a ready-to-post manifest as
  plain UTF-8 JSON.
- Validates the existing bridge/doorbell pair before changing it.
- Enforces contiguous message IDs, Central ISO timestamps, matching doorbell
  fields, clean/up-to-date Git state, and hashes of the exact parsed snapshots.

Git SHAs of 7 or 40 hexadecimal characters and repository slugs are not treated
as high-entropy secrets.

## Install

Python 3.10 or newer:

```bash
python -m pip install .
```

For development:

```bash
python -m pip install -e .
```

## Download

- [Source ZIP](releases/v1.0.0/nexus-handoff-kit-1.0.0.zip)
- [Python wheel](releases/v1.0.0/nexus_handoff_kit-1.0.0-py3-none-any.whl)
- [SHA-256 checksums](releases/v1.0.0/SHA256SUMS.txt)

The source directory remains canonical. These files are generated from the same
reviewed commit and are included in-repository because the coding-agent token
cannot publish GitHub Releases.

## Privacy scan

```bash
handoff-kit scan path/to/file
cat path/to/file | handoff-kit scan --stdin
handoff-kit scan path/to/file --blocked-terms path/to/local-blocked-terms.txt
```

The blocked-terms file is local-only, one term per line. Blank lines and lines
beginning with `#` are ignored. Do not commit a blocked-terms file containing
private information.

A privacy block from any command exits with status `2`. Operational errors exit
with status `1`.
Findings identify the rule and location but never echo the detected value.

## Repository handoff

Run inside the repository being handed off:

```bash
handoff-kit handoff \
  --pull-request "Not opened" \
  --summary "<completed change>" \
  --test-check "<exact command or check>" \
  --test-result PASS \
  --environment "<test environment>" \
  --open "<remaining item or None>" \
  --owner "<owner or None>" \
  --gate "<approval gate or None>" \
  --next-step "<specific next action>"
```

Use `--format json` for machine-readable output and `--output PATH` to write the
result. Empty values and `TBD` / `TODO` placeholders are rejected. `FAIL` is an
accepted test result so failed validation is reported honestly instead of being
made to look successful.

## Bridge preparation

The kit does not post. It prepares reviewable files only.

1. Clone both bridge repositories locally.
2. In each clone, run `git pull --rebase`.
3. Ensure the branch is clean and exactly aligned with its upstream.
4. Run `bridge prepare`, pointing to the local JSON files.

```bash
handoff-kit bridge prepare \
  --messages path/to/messages.json \
  --doorbell path/to/doorbell.json \
  --from "<assigned-handle>" \
  --at "<ISO-8601 Central timestamp>" \
  --text "<approved message>" \
  --output-dir path/to/new-output-directory
```

The new output directory contains:

- `messages.json`
- `doorbell.json`
- `ready-to-post.json`

The manifest contains the original files' SHA-256 hashes and the prepared JSON
objects directly—never base64.

Immediately before applying the prepared files:

```bash
handoff-kit bridge verify-baseline \
  --manifest path/to/ready-to-post.json \
  --messages path/to/current/messages.json \
  --doorbell path/to/current/doorbell.json
```

If either source changed, discard the output, pull with rebase, and prepare
again. That recalculates the next message ID and prevents a stale write from
overwriting another person's message. Never force-push. If a normal push is
rejected, pull with rebase and prepare again.

Validate a pair at any time:

```bash
handoff-kit bridge validate \
  --messages path/to/messages.json \
  --doorbell path/to/doorbell.json
```

## Tests

```bash
PYTHONPATH=src python -m unittest discover -s tests -v
```

## Archive record

This directory is the canonical source. Versioned archives are generated from
the reviewed source so the downloadable file and Git history resolve to the
same implementation.
