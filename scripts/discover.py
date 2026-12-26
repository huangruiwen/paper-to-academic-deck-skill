#!/usr/bin/env python3
"""Discover real inputs, constraints and output_contract from case.json / task.md."""
import argparse
import hashlib
import json
import os
import re
import sys

CONTRACT_KEYS = ("output_contract", "outputContract", "output_schema", "outputSchema", "output")
CASE_ID_KEYS = ("case_id", "caseId", "id")
DECK_EXTS = (".pptx", ".potx", ".ppsx")


def sha256(path):
    h = hashlib.sha256()
    try:
        with open(path, "rb") as f:
            for chunk in iter(lambda: f.read(1 << 16), b""):
                h.update(chunk)
    except OSError:
        return None
    return h.hexdigest()


def load_json(path):
    if path and os.path.isfile(path):
        try:
            with open(path, "r", encoding="utf-8-sig") as f:
                return json.load(f)
        except (OSError, ValueError):
            return None
    return None


def find_case_id(case):
    if not isinstance(case, dict):
        return None
    for k in CASE_ID_KEYS:
        if isinstance(case.get(k), str) and case[k].strip():
            return case[k]
    for k in ("case", "input", "metadata", "meta"):
        if isinstance(case.get(k), dict):
            v = find_case_id(case[k])
            if v:
                return v
    return None


def find_contract(case):
    if not isinstance(case, dict):
        return None, None
    for k in CONTRACT_KEYS:
        if k in case:
            return k, case[k]
    for k in ("case", "input", "metadata", "meta"):
        if isinstance(case.get(k), dict):
            key, val = find_contract(case[k])
            if val is not None:
                return key, val
    return None, None


def walk_strings(node, prefix=""):
    if isinstance(node, dict):
        for k, v in node.items():
            yield from walk_strings(v, prefix + "." + str(k))
    elif isinstance(node, list):
        for i, v in enumerate(node):
            yield from walk_strings(v, prefix + "[%d]" % i)
    elif isinstance(node, str):
        yield prefix, node


def extract_json_constraints(case):
    out = {}
    patterns = {
        "max_slides": r"(max[_ ]?slides|slide[_ ]?limit|slide[_ ]?count|page[_ ]?limit|num[_ ]?slides)",
        "duration_minutes": r"(duration[_ ]?min|time[_ ]?limit|minutes|talk[_ ]?duration)",
        "audience": r"^audience$",
        "template": r"(template|master[_ ]?deck|layout[_ ]?file)",
        "starting_deck": r"(start(ing)?[_ ]?deck|input[_ ]?deck|source[_ ]?pptx|existing[_ ]?deck)",
        "paper": r"(paper|pdf|material|source[_ ]?document|article)",
    }
    for path, val in walk_strings(case or {}):
        leaf = path.split(".")[-1].lower()
        for field, pat in patterns.items():
            if re.search(pat, leaf) and field not in out:
                if field in ("max_slides", "duration_minutes") and isinstance(val, (int, float)):
                    out[field] = val
                elif isinstance(val, str) and val.strip():
                    out[field] = val.strip()
    return out


def extract_text_constraints(text):
    out = {}
    if not text:
        return out
    m = re.search(r"(?:max(?:imum)?\s+(?:of\s+)?|no\s+more\s+than\s+|up\s+to\s+|不超过|至多|最多)\s*(\d+)\s*(?:slides?|pages?|页)", text, re.I)
    if m:
        out["max_slides"] = int(m.group(1))
    m = re.search(r"(?:不超过|至多|最多)\s*(\d+)\s*页", text)
    if m:
        out["max_slides"] = int(m.group(1))
    m = re.search(r"(\d+)\s*(?:minutes?|min\b|分钟)", text, re.I)
    if m:
        out["duration_minutes"] = int(m.group(1))
    for m in re.finditer(r"([\w./\\-]+\.(?:pptx|potx|ppsx|pdf|md|txt))", text, re.I):
        out.setdefault("referenced_files", []).append(m.group(1))
    return out


def scan_files(roots):
    seen = {}
    for root in roots:
        if not root or not os.path.isdir(root):
            continue
        for dirpath, dirnames, filenames in os.walk(root):
            dirnames[:] = [d for d in dirnames if d not in (".git", "__pycache__", "node_modules", ".venv")]
            for name in filenames:
                full = os.path.join(dirpath, name)
                try:
                    st = os.stat(full)
                except OSError:
                    continue
                rel = os.path.relpath(full, root)
                if full not in seen:
                    seen[full] = {
                        "path": full,
                        "root": root,
                        "relative": rel,
                        "name": name,
                        "ext": os.path.splitext(name)[1].lower(),
                        "size": st.st_size,
                        "sha256": sha256(full),
                    }
    return sorted(seen.values(), key=lambda x: x["path"])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--case", default="/input/case.json")
    ap.add_argument("--task", default=None)
    ap.add_argument("--scan", action="append", default=[], help="directories to scan (repeatable)")
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    case = load_json(args.case) or {}
    scan_roots = args.scan or ["/input", "/app/work"]
    files = scan_files(scan_roots)

    task_path = args.task
    if not task_path or not os.path.isfile(task_path):
        for cand in [args.task] + [f["path"] for f in files if f["name"].lower() == "task.md"]:
            if cand and os.path.isfile(cand):
                task_path = cand
                break
    task_text = ""
    if task_path and os.path.isfile(task_path):
        try:
            with open(task_path, "r", encoding="utf-8-sig", errors="replace") as f:
                task_text = f.read()
        except OSError:
            pass

    contract_key, contract = find_contract(case)
    constraints = extract_json_constraints(case)
    text_c = extract_text_constraints(task_text)
    for k, v in text_c.items():
        constraints.setdefault(k, v)

    decks = [f["path"] for f in files if f["ext"] in DECK_EXTS]
    papers = [f["path"] for f in files
              if f["ext"] in (".pdf", ".md", ".txt", ".tex")
              and f["name"].lower() not in ("task.md", "submission.md", "readme.md", "brief.md")]
    tpl = constraints.get("template")
    start = constraints.get("starting_deck")

    def match_hint(hint, candidates):
        if isinstance(hint, str) and hint.strip():
            h = os.path.basename(hint.strip().replace("\\", "/"))
            for c in candidates:
                if h.lower() in os.path.basename(c).lower():
                    return c
        return None

    resolved = {
        "template": match_hint(tpl, decks) or (decks[0] if len(decks) == 1 else None),
        "starting_deck": match_hint(start, decks),
        "paper": match_hint(constraints.get("paper"), papers) or (papers[0] if len(papers) == 1 else None),
    }
    if resolved["starting_deck"] and resolved["template"] == resolved["starting_deck"]:
        resolved["template"] = resolved["starting_deck"]

    brief = {
        "case": args.case,
        "task": task_path,
        "case_id": find_case_id(case),
        "output_contract_key": contract_key,
        "output_contract": contract,
        "constraints": constraints,
        "resolved": resolved,
        "files": files,
        "task_excerpt": task_text[:8000],
        "warnings": [],
    }
    if contract_key is None:
        brief["warnings"].append("no output_contract found in case.json; standard result fields will be used")
    if not resolved["paper"]:
        brief["warnings"].append("no paper/material file identified; inspect brief['files'] and pass real path")
    if not decks:
        brief["warnings"].append("no .pptx/.potx template or starting deck found; fallback minimal deck will be used")

    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(brief, f, ensure_ascii=False, indent=2)
    print(json.dumps({
        "case_id": brief["case_id"],
        "contract_key": contract_key,
        "constraints": constraints,
        "resolved": resolved,
        "n_files": len(files),
        "out": args.out,
    }, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
