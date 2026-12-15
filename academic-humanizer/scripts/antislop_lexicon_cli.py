#!/usr/bin/env python3
"""
antislop_lexicon_cli.py
Manage, validate, query, and safely auto-grow the central Anti-Slop SSOT lexicon
(`~/.gemini/config/skills/academic-humanizer/assets/antislop_lexicon.json`).

Commands:
  validate              Validate JSON schema, regex compilation, and duplicate IDs/patterns.
  list [--register R]   List active rules (optionally filtered by register or group).
  add ...               Atomically append a new rule and re-validate (Auto-Grow Loop).
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import tempfile
from pathlib import Path
from typing import Any, Dict, List

DEFAULT_LEXICON = Path(__file__).resolve().parent.parent / "assets" / "antislop_lexicon.json"
VALID_SEVERITIES = {"must_fix", "style_polish"}
VALID_MATCH_TYPES = {"literal", "regex"}


def load_lexicon(path: Path) -> Dict[str, Any]:
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def validate_lexicon(data: Dict[str, Any]) -> List[str]:
    errors: List[str] = []
    if "rules" not in data or not isinstance(data["rules"], dict):
        return ["Missing top-level 'rules' object."]

    valid_registers = set(data.get("registers", []))
    seen_ids = set()

    for group, items in data["rules"].items():
        if not isinstance(items, list):
            errors.append(f"Rule group '{group}' must be a list.")
            continue
        for idx, item in enumerate(items):
            loc = f"rules.{group}[{idx}]"
            rid = item.get("id")
            if not rid:
                errors.append(f"{loc}: missing 'id'")
            elif rid in seen_ids:
                errors.append(f"{loc}: duplicate id '{rid}'")
            else:
                seen_ids.add(rid)

            pat = item.get("pattern")
            if not pat:
                errors.append(f"{loc} ({rid}): missing 'pattern'")
            mtype = item.get("match_type", "literal")
            if mtype not in VALID_MATCH_TYPES:
                errors.append(f"{loc} ({rid}): invalid match_type '{mtype}'")
            elif mtype == "regex" and pat:
                try:
                    re.compile(pat)
                except re.error as exc:
                    errors.append(f"{loc} ({rid}): invalid regex '{pat}': {exc}")

            sev = item.get("severity")
            if sev not in VALID_SEVERITIES:
                errors.append(f"{loc} ({rid}): invalid severity '{sev}' (expected {VALID_SEVERITIES})")

            regs = item.get("registers", [])
            if not regs or not isinstance(regs, list):
                errors.append(f"{loc} ({rid}): missing non-empty 'registers' list")
            elif valid_registers:
                unknown = set(regs) - valid_registers
                if unknown:
                    errors.append(f"{loc} ({rid}): unknown registers {sorted(unknown)}")

            if not item.get("hint"):
                errors.append(f"{loc} ({rid}): missing 'hint'")

    for prof, items in data.get("slide_profiles", {}).items():
        for idx, item in enumerate(items):
            pat = item.get("pattern", "")
            try:
                re.compile(pat)
            except re.error as exc:
                errors.append(f"slide_profiles.{prof}[{idx}]: invalid regex '{pat}': {exc}")

    for idx, pair in enumerate(data.get("cross_lingual_pairs", [])):
        en_pat = pair.get("en_pattern", "")
        try:
            re.compile(en_pat)
        except re.error as exc:
            errors.append(f"cross_lingual_pairs[{idx}]: invalid en_pattern '{en_pat}': {exc}")
        if not pair.get("banned_th_calques"):
            errors.append(f"cross_lingual_pairs[{idx}]: missing 'banned_th_calques'")

    return errors


def atomic_write_json(path: Path, data: Dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_path = tempfile.mkstemp(prefix=".lexicon_", suffix=".json", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
            f.write("\n")
        os.replace(tmp_path, path)
    except Exception:
        if os.path.exists(tmp_path):
            os.unlink(tmp_path)
        raise


def cmd_validate(args: argparse.Namespace) -> int:
    path = Path(args.lexicon)
    data = load_lexicon(path)
    errors = validate_lexicon(data)
    if errors:
        print(f"INVALID ({len(errors)} error(s)) in {path}:", file=sys.stderr)
        for e in errors:
            print(f"  - {e}", file=sys.stderr)
        return 1

    rule_count = sum(len(v) for v in data["rules"].values())
    slide_count = sum(len(v) for v in data.get("slide_profiles", {}).values())
    xl_count = len(data.get("cross_lingual_pairs", []))
    print(f"OK: {path} — {rule_count} rules, {slide_count} slide patterns, {xl_count} cross-lingual pairs valid.")
    return 0


def cmd_list(args: argparse.Namespace) -> int:
    data = load_lexicon(Path(args.lexicon))
    reg_filter = args.register
    group_filter = args.group

    total = 0
    for group, items in data["rules"].items():
        if group_filter and group != group_filter:
            continue
        matched = [
            it for it in items
            if not reg_filter or reg_filter in it.get("registers", [])
        ]
        if not matched:
            continue
        print(f"\n[{group}] ({len(matched)})")
        for it in matched:
            sev_badge = "🔴" if it["severity"] == "must_fix" else "🟡"
            regs = ",".join(it.get("registers", []))
            print(f"  {sev_badge} {it['id']} ({it['match_type']} | {regs}): {it['pattern']} -> {it['hint']}")
            total += 1
    print(f"\nTotal displayed: {total}")
    return 0


def cmd_add(args: argparse.Namespace) -> int:
    path = Path(args.lexicon)
    data = load_lexicon(path)

    if args.group not in data["rules"]:
        print(f"Error: unknown group '{args.group}'. Valid groups: {list(data['rules'].keys())}", file=sys.stderr)
        return 1

    registers = [r.strip() for r in args.registers.split(",") if r.strip()]
    new_entry: Dict[str, Any] = {
        "id": args.id,
        "pattern": args.pattern,
        "match_type": args.match_type,
        "severity": args.severity,
        "registers": registers,
        "hint": args.hint,
    }
    if args.requires_thai_explanation:
        new_entry["requires_thai_explanation_nearby"] = True

    # Prevent duplicate pattern in same group
    for existing in data["rules"][args.group]:
        if existing.get("pattern") == args.pattern:
            print(f"Already exists in {args.group}: {existing['id']} ({existing['pattern']})")
            return 0

    data["rules"][args.group].append(new_entry)
    errors = validate_lexicon(data)
    if errors:
        print("Validation failed; changes NOT written:", file=sys.stderr)
        for e in errors:
            print(f"  - {e}", file=sys.stderr)
        return 1

    atomic_write_json(path, data)
    print(f"Added rule '{args.id}' to {args.group} in {path}.")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Atlas Anti-Slop SSOT Lexicon CLI")
    parser.add_argument("--lexicon", default=str(DEFAULT_LEXICON), help="Path to antislop_lexicon.json")
    sub = parser.add_subparsers(dest="cmd", required=True)

    sub.add_parser("validate", help="Validate lexicon schema and regexes")

    p_list = sub.add_parser("list", help="List rules")
    p_list.add_argument("--register", help="Filter by register")
    p_list.add_argument("--group", help="Filter by rule group")

    p_add = sub.add_parser("add", help="Add a new Anti-Slop rule atomically")
    p_add.add_argument("--group", required=True, help="Target group in rules (e.g. thai_medical_calques)")
    p_add.add_argument("--id", required=True, help="Unique rule ID (e.g. th_calque_new_term)")
    p_add.add_argument("--pattern", required=True, help="Literal string or regex pattern")
    p_add.add_argument("--match-type", default="literal", choices=["literal", "regex"])
    p_add.add_argument("--severity", default="must_fix", choices=["must_fix", "style_polish"])
    p_add.add_argument("--registers", default="clinical_academic", help="Comma-separated registers")
    p_add.add_argument("--hint", required=True, help="Actionable replacement hint")
    p_add.add_argument("--requires-thai-explanation", action="store_true", help="Flag for patient_facing jargon check")

    args = parser.parse_args()
    if args.cmd == "validate":
        return cmd_validate(args)
    if args.cmd == "list":
        return cmd_list(args)
    if args.cmd == "add":
        return cmd_add(args)
    return 1


if __name__ == "__main__":
    sys.exit(main())
