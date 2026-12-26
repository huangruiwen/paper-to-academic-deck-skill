#!/usr/bin/env python3
"""Assemble honest result.json with case_id and every output_contract field."""
import argparse
import json
import os
import sys


def load(path):
    if path and os.path.isfile(path):
        try:
            with open(path, "r", encoding="utf-8-sig") as f:
                return json.load(f)
        except (OSError, ValueError):
            return None
    return None


def load_jsonl(path):
    out = []
    if path and os.path.isfile(path):
        with open(path, "r", encoding="utf-8-sig") as f:
            for line in f:
                line = line.strip()
                if line:
                    try:
                        out.append(json.loads(line))
                    except ValueError:
                        continue
    return out


def find_case_id(case):
    if not isinstance(case, dict):
        return None
    for k in ("case_id", "caseId", "id"):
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
    for k in ("output_contract", "outputContract", "output_schema", "outputSchema", "output"):
        if k in case:
            return k, case[k]
    for k in ("case", "input", "metadata", "meta"):
        if isinstance(case.get(k), dict):
            key, val = find_contract(case[k])
            if val is not None:
                return key, val
    return None, None


def contract_names(contract):
    if isinstance(contract, dict):
        inner = contract.get("fields") if isinstance(contract.get("fields"), (dict, list)) else None
        if inner is not None:
            return contract_names(inner)
        return list(contract.keys())
    if isinstance(contract, list):
        return [x if isinstance(x, str) else x.get("name", "?") for x in contract]
    return []


def contract_spec(contract, name):
    if isinstance(contract, dict):
        if isinstance(contract.get("fields"), dict):
            return contract["fields"].get(name)
        return contract.get(name)
    if isinstance(contract, list):
        for x in contract:
            if isinstance(x, dict) and x.get("name") == name:
                return x
    return None


def pick_value(name, spec, result):
    n = name.lower()
    d = result["deliverables"]
    if "case_id" in n or n == "id":
        return result["case_id"]
    if "status" in n:
        return result["status"]
    if any(k in n for k in ("editable", "pptx", "slide_file", "slidefile", "deck_path", "presentation_file", "source_file")):
        v = d["editable_deck"]
        return v["path"] if isinstance(spec, str) and any(t in spec.lower() for t in ("string", "path")) else v
    if "deck" in n or "presentation" in n:
        if "page" in n or "slide" in n or "claim" in n:
            return result["presentation"]["pages"]
        return d["editable_deck"]
    if any(k in n for k in ("evidence_map", "evidence-map", "evidence", "traceability", "provenance")):
        return d["evidence_map"]
    if any(k in n for k in ("pdf", "render", "preview", "export")):
        return d["rendered_pdf"] or d["render_report"]
    if "note" in n or "script" in n:
        return d["speaker_notes"]
    if "manifest" in n or "gold" in n:
        return d["slide_manifest"]
    if "page" in n or "slide" in n or "claim" in n:
        return result["presentation"]["pages"]
    if "source" in n:
        return result["sources"]
    if "uncertain" in n or "ambig" in n:
        return result["uncertainty"]
    if "change" in n or "record" in n or "log" in n:
        return result["change_records"]
    if "limitation" in n:
        return result["limitations"]
    if isinstance(spec, dict) and spec.get("default") is not None:
        return spec["default"]
    return None


def status_of(deck, pdf, limitations, verify, check):
    if not deck:
        return "failed"
    if verify and verify.get("status") == "fail":
        return "partial"
    if check and check.get("status") == "fail":
        return "partial"
    if limitations or not pdf:
        return "partial"
    return "complete"


def uncertainty_items(deck, paper, contract_key, limitations, verify, null_reasons):
    items = []
    if not deck:
        items.append({"category": "run_failed", "note": "no editable deck was produced"})
    if paper and paper.get("encrypted"):
        items.append({"category": "material_missing", "note": "source PDF is encrypted; content unavailable"})
    if paper and (not paper.get("figures") and not paper.get("tables")):
        items.append({"category": "cannot_judge", "note": "no figure/table captions detected in source text"})
    if paper and paper.get("warnings"):
        for w in paper["warnings"][:6]:
            cat = "material_missing" if any(k in w.lower() for k in ("encrypted", "empty", "unreadable", "unsupported")) else "cannot_judge"
            items.append({"category": cat, "note": "paper parsing: " + w})
    if contract_key is None:
        items.append({"category": "cannot_judge",
                      "note": "no output_contract found in case.json; standard result fields used"})
    for lim in limitations:
        cat = "run_failed" if any(k in str(lim).lower() for k in ("render", "export", "verify", "build", "contract")) else "cannot_judge"
        items.append({"category": cat, "note": str(lim)})
    if verify and verify.get("status") == "fail":
        items.append({"category": "run_failed", "note": "PPTX read-back verification: %d failing checks" % verify.get("failures", 0)})
    for reason in (null_reasons or {}).values():
        items.append({"category": "cannot_judge", "note": reason})
    return items


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--case", required=True)
    ap.add_argument("--task", default=None)
    ap.add_argument("--model", default=None)
    ap.add_argument("--manifest", default=None)
    ap.add_argument("--paper", default=None)
    ap.add_argument("--brief", default=None)
    ap.add_argument("--render", default=None)
    ap.add_argument("--verify", default=None)
    ap.add_argument("--check", default=None)
    ap.add_argument("--change", default=None)
    ap.add_argument("--deck", default=None)
    ap.add_argument("--pdf", default=None)
    ap.add_argument("-o", "--out", required=True)
    args = ap.parse_args()

    case = load(args.case) or {}
    model = load(args.model) or {}
    manifest = load(args.manifest) or {}
    paper = load(args.paper) or {}
    brief = load(args.brief) or {}
    render = load(args.render) or {}
    verify = load(args.verify) or {}
    check = load(args.check) or {}
    changes = load_jsonl(args.change)

    case_id = find_case_id(case)
    contract_key, contract = find_contract(case)
    deck = args.deck or manifest.get("deck")
    pdf = args.pdf or render.get("pdf")
    if deck and not os.path.isfile(deck):
        deck = None
    if pdf and not os.path.isfile(pdf):
        pdf = None

    limitations = list(manifest.get("limitations") or [])
    limitations.extend("layout: " + w for w in (manifest.get("layout_warnings") or [])[:8])
    limitations.extend("render: " + w for w in (render.get("warnings") or [])[:8])
    if verify.get("status") == "fail":
        limitations.append("PPTX verification failed: %d checks" % verify.get("failures", 0))
    if check.get("status") == "fail":
        limitations.append("model check failed: %d errors" % check.get("n_errors", 0))

    pages = manifest.get("pages") or model.get("slides") or []
    out_dir = os.path.dirname(os.path.abspath(args.out))

    def exists(p):
        return bool(p and os.path.isfile(p))

    notes_path = os.path.join(out_dir, "speaker-notes.md")
    emap_path = os.path.join(out_dir, "evidence-map.json")
    deliverables = {
        "editable_deck": ({"path": deck, "format": "pptx", "slide_count": len(pages),
                           "engine": manifest.get("engine"), "template": manifest.get("template")} if deck else None),
        "rendered_pdf": ({"path": pdf, "pages": render.get("pdf_pages")} if pdf else None),
        "previews": [p for p in (render.get("previews") or []) if exists(p.get("path"))],
        "slide_manifest": ({"path": args.manifest, "n_pages": len(pages)} if exists(args.manifest) else None),
        "evidence_map": ({"path": emap_path, "n_pages": len(pages)} if exists(emap_path) else None),
        "speaker_notes": ({"path": notes_path} if exists(notes_path) else None),
        "deck_model": ({"path": args.model, "schema": model.get("schema")} if exists(args.model) else None),
        "verification": ({"path": args.verify, "status": verify.get("status"),
                          "failures": verify.get("failures")} if exists(args.verify) else None),
        "model_check": ({"path": args.check, "status": check.get("status"),
                         "n_errors": check.get("n_errors")} if exists(args.check) else None),
        "render_report": ({"path": args.render, "fonts": render.get("fonts"),
                           "warnings": render.get("warnings")} if exists(args.render) else None),
    }
    sources = [{"kind": "case", "path": args.case}]
    if args.task and os.path.isfile(args.task):
        sources.append({"kind": "task", "path": args.task})
    if paper.get("source"):
        sources.append({"kind": "paper", "path": paper["source"], "sha256": paper.get("sha256"),
                        "engine": paper.get("engine")})
    if manifest.get("template"):
        sources.append({"kind": "template", "path": manifest.get("template")})
    if args.model:
        sources.append({"kind": "deck_model", "path": args.model})

    result = {
        "case_id": case_id,
        "status": status_of(deck, pdf, limitations, verify, check),
        "sources": sources,
        "uncertainty": [],
        "change_records": changes or [],
        "deliverables": deliverables,
        "presentation": {
            "title": model.get("title") or paper.get("title"),
            "goal": model.get("goal"),
            "audience": model.get("audience"),
            "duration_minutes": model.get("duration_minutes"),
            "narrative_arc": model.get("narrative_arc"),
            "qa_appendix": model.get("qa_appendix"),
            "pages": pages,
        },
        "render": render,
        "verification": verify,
        "model_check": check,
        "limitations": limitations,
        "output_contract": contract,
    }
    null_reasons = {}
    for name in contract_names(contract):
        if name in ("case_id", "status", "sources", "uncertainty", "change_records", "output_contract"):
            continue
        spec = contract_spec(contract, name)
        if name in result and result[name] is not None:
            continue
        val = pick_value(name, spec, result)
        if val is not None:
            result[name] = val
        else:
            result[name] = None
            null_reasons[name] = "output_contract field '%s' could not be mapped to a computed artifact" % name
    if null_reasons:
        result["null_reasons"] = null_reasons
    result["uncertainty"] = uncertainty_items(deck, paper, contract_key, limitations, verify, null_reasons)

    os.makedirs(out_dir, exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=2)
    print(json.dumps({"status": result["status"], "case_id": case_id,
                      "n_pages": len(pages), "contract_fields": len(contract_names(contract)),
                      "out": args.out}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
