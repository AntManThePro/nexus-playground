from __future__ import annotations

import copy
import hashlib
import json
import re
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path

from .scanner import Finding, scan_text, scan_value


class BridgeError(ValueError):
    pass


class PrivacyBlockedError(ValueError):
    def __init__(self, findings: list[Finding]):
        super().__init__("privacy scan blocked the prepared payload")
        self.findings = tuple(findings)


_HANDLE = re.compile(r"^[a-z0-9][a-z0-9-]*$")
_CENTRAL_OFFSET = re.compile(r".*(?:-06:00|-05:00)$")


@dataclass(frozen=True)
class PreparedBridge:
    message_id: int
    base_messages_sha256: str
    base_doorbell_sha256: str
    messages: dict
    doorbell: dict

    def manifest(self) -> dict:
        return {
            "message_id": self.message_id,
            "base_messages_sha256": self.base_messages_sha256,
            "base_doorbell_sha256": self.base_doorbell_sha256,
            "messages": self.messages,
            "doorbell": self.doorbell,
            "manual_write_safety": [
                "Run git pull --rebase immediately before applying these files.",
                "Verify the baseline hashes still match.",
                "Commit without force-pushing.",
                "If the push is rejected, pull with rebase and prepare again so the id is renumbered.",
            ],
        }


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _parse_json(path: Path, raw: bytes) -> dict:
    try:
        value = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise BridgeError(f"{path}: invalid JSON: {error}") from error
    if not isinstance(value, dict):
        raise BridgeError(f"{path}: top-level JSON value must be an object")
    return value


def load_json(path: Path) -> dict:
    return _parse_json(path, path.read_bytes())


def _load_json_snapshot(path: Path) -> tuple[dict, str]:
    raw = path.read_bytes()
    return _parse_json(path, raw), _sha256(raw)


def file_sha256(path: Path) -> str:
    return _sha256(path.read_bytes())


def _validate_timestamp(value: object, field: str) -> str:
    if not isinstance(value, str) or not _CENTRAL_OFFSET.fullmatch(value):
        raise BridgeError(f"{field} must be ISO-8601 with Central offset -06:00 or -05:00")
    try:
        timestamp = datetime.fromisoformat(value)
    except ValueError as error:
        raise BridgeError(f"{field} is not a valid ISO-8601 timestamp") from error
    if timestamp.utcoffset() not in (timedelta(hours=-6), timedelta(hours=-5)):
        raise BridgeError(f"{field} must be ISO-8601 with Central offset -06:00 or -05:00")
    return value


def _messages_list(data: dict) -> list[dict]:
    messages = data.get("messages")
    if not isinstance(messages, list) or not messages:
        raise BridgeError("messages.json must contain a non-empty messages array")
    return messages


def validate_messages(data: dict) -> list[dict]:
    messages = _messages_list(data)
    previous_id: int | None = None
    for index, message in enumerate(messages):
        if not isinstance(message, dict):
            raise BridgeError(f"messages[{index}] must be an object")
        message_id = message.get("id")
        if not isinstance(message_id, int):
            raise BridgeError(f"messages[{index}].id must be an integer")
        if previous_id is not None and message_id != previous_id + 1:
            raise BridgeError(
                f"messages[{index}].id must be contiguous; expected {previous_id + 1}, got {message_id}"
            )
        previous_id = message_id
        handle = message.get("from")
        if not isinstance(handle, str) or not _HANDLE.fullmatch(handle):
            raise BridgeError(f"messages[{index}].from is not a valid handle")
        _validate_timestamp(message.get("at"), f"messages[{index}].at")
        if not isinstance(message.get("text"), str) or not message["text"].strip():
            raise BridgeError(f"messages[{index}].text must be non-empty")
    return messages


def validate_pair(messages_data: dict, doorbell: dict, blocked_terms: tuple[str, ...] = ()) -> list[Finding]:
    messages = validate_messages(messages_data)
    latest = messages[-1]
    required = {"rang_by", "at", "note", "message_id"}
    if set(doorbell) != required:
        raise BridgeError(f"doorbell.json must contain exactly: {', '.join(sorted(required))}")
    if doorbell["message_id"] != latest["id"]:
        raise BridgeError("doorbell message_id does not match the latest bridge message")
    if doorbell["rang_by"] != latest["from"]:
        raise BridgeError("doorbell rang_by does not match the latest bridge message")
    if doorbell["at"] != latest["at"]:
        raise BridgeError("doorbell at does not match the latest bridge message")
    _validate_timestamp(doorbell["at"], "doorbell.at")
    if not isinstance(doorbell["note"], str) or not doorbell["note"].strip():
        raise BridgeError("doorbell note must be non-empty")
    if len(doorbell["note"]) > 120:
        raise BridgeError("doorbell note must be generic and no longer than 120 characters")

    payload = {"messages": messages_data, "doorbell": doorbell}
    findings = scan_value(
        payload,
        source="bridge-payload-fields",
        blocked_terms=blocked_terms,
    )
    serialized = json.dumps(
        payload,
        ensure_ascii=False,
        sort_keys=True,
    )
    findings.extend(
        scan_text(
            serialized,
            source="bridge-payload-json",
            blocked_terms=blocked_terms,
        )
    )
    return sorted(
        set(findings),
        key=lambda finding: (finding.source, finding.line, finding.column, finding.code),
    )


def prepare_pair(
    messages_path: Path,
    doorbell_path: Path,
    *,
    handle: str,
    at: str,
    text: str,
    note: str,
    blocked_terms: tuple[str, ...] = (),
) -> PreparedBridge:
    if not _HANDLE.fullmatch(handle):
        raise BridgeError("from handle must contain lowercase letters, digits, or hyphens")
    _validate_timestamp(at, "message.at")
    if not text.strip():
        raise BridgeError("message text must be non-empty")

    messages_data, messages_hash = _load_json_snapshot(messages_path)
    current_doorbell, doorbell_hash = _load_json_snapshot(doorbell_path)
    current_findings = validate_pair(messages_data, current_doorbell, blocked_terms)
    if current_findings:
        raise PrivacyBlockedError(current_findings)
    messages = validate_messages(messages_data)
    latest_id = messages[-1]["id"]
    new_data = copy.deepcopy(messages_data)
    new_data["messages"].append(
        {"id": latest_id + 1, "from": handle, "at": at, "text": text.strip()}
    )
    new_doorbell = {
        "rang_by": handle,
        "at": at,
        "note": note.strip(),
        "message_id": latest_id + 1,
    }
    findings = validate_pair(new_data, new_doorbell, blocked_terms)
    if findings:
        raise PrivacyBlockedError(findings)

    return PreparedBridge(
        message_id=latest_id + 1,
        base_messages_sha256=messages_hash,
        base_doorbell_sha256=doorbell_hash,
        messages=new_data,
        doorbell=new_doorbell,
    )


def write_prepared(prepared: PreparedBridge, output_dir: Path) -> None:
    output_dir.mkdir(parents=True, exist_ok=False)
    (output_dir / "messages.json").write_text(
        json.dumps(prepared.messages, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    (output_dir / "doorbell.json").write_text(
        json.dumps(prepared.doorbell, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    (output_dir / "ready-to-post.json").write_text(
        json.dumps(prepared.manifest(), indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )


def verify_baseline(manifest_path: Path, messages_path: Path, doorbell_path: Path) -> None:
    manifest = load_json(manifest_path)
    expected_messages = manifest.get("base_messages_sha256")
    expected_doorbell = manifest.get("base_doorbell_sha256")
    if expected_messages != file_sha256(messages_path):
        raise BridgeError(
            "messages.json changed after preparation; pull with rebase and prepare again"
        )
    if expected_doorbell != file_sha256(doorbell_path):
        raise BridgeError(
            "doorbell.json changed after preparation; pull with rebase and prepare again"
        )
