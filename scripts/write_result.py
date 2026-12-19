#!/usr/bin/env python3
"""Assemble result.json with case_id + EVERY output_contract field, honest
status, categorized uncertainty, sources, change records and the page-level
presentation/evidence map.

Usage: python3 write_result.py --case /input/case.json --out /app/output/result.json \
  --base /app/output [--model ...] [--manifest ...] [--render ...] [--verify ...] ...
"""
import argparse
import json
import os
import sys


def load(p):
    if p and os.path.isfile(p):
        try:
            return json.load(open(p, "r", encoding="utf-8-sig"))
        except Exception:
            return {}
    return {}


def find_case_id(case):
    if not isinstance(case, dict):
        return None
    for k in ("case_id", "caseId", "id", "case"):
        v = case.get(k)
        if isinstance(v, str) and v:
            return v
        if isinstance(v, dict):
            for k2 in ("case_id", "caseId", "id"):
                if isinstance(v.get(k2), str):
                    return v[k2]
    return None


def find_contract(case):
    if not isinstance(case, dict):
        return None, None
    scopes = [case, case.get("case") if isinstance(case.get("case"), dict) else {},
              case.get("task") if isinstance(case.get("task"), dict) else {},
              case.get("constraints") if isinstance(case.get("constraints"), dict) else {}]
    for sc in scopes:
        for k in ("output_contract", "outputContract", "output_schema", "outputSchema",
                  "output", "contract", "result_contract"):
            if isinstance(sc, dict) and k in sc:
                return k, sc[k]
    return None, None


def contract_names(contract):
    if isinstance(contract, dict):
        # {"fields": [...]} / {"required": [...]} style
        for k in ("fields", "required", "keys", "properties"):
            if isinstance(contract.get(k), (list, dict)) and len(contract) <= 3:
                c = contract[k]
                return list(c.keys()) if isinstance(c, dict) else [x for x in c if isinstance(x, str)]
        return [k for k in contract.keys() if isinstance(k, str)]
    if isinstance(contract, list):
        names = []
        for x in contract:
            if isinstance(x, str):
                names.append(x)
            elif isinstance(x, dict) and isinstance(x.get("name"), str):
                names.append(x["name"])
        return names
    return []


def infer(name, r):
    n = name.lower().replace("-", "_")
    d, p = r["deliverables"], r["presentation"]
    if "case" in n and "id" in n:
        return r["case_id"]
    if n in ("status", "state", "run_status"):
        return r["status"]
    if "source" in n:
        return r["sources"]
    if "uncertain" in n or n in ("unknowns", "unknown"):
        return r["uncertainty"]
    if "change" in n or "record" in n or "version" in n or "edit_log" in n:
        return r["change_records"]
    if "limit" in n:
        return r["limitations"]
    if "notes" in n or "speaker" in n:
        return d["speaker_notes"]
    if "evidence" in n or "map" in n or "manifest" in n:
        return d["evidence_map"]
    if "pdf" in n or "preview" in n or "png" in n or ("render" in n and "report" not in n):
        return d["rendered_pdf"] or d["previews"]
    if "render_report" in n or "render" in n:
        return r["render"]
    if "verif" in n or "check" in n or n == "validation":
        return r["verification"]
    if "deck" in n or "pptx" in n or "presentation_file" in n or "editable" in n or "slide_file" in n:
        return d["editable_deck"]
    if "page" in n or "slide" in n or n in ("pages", "slides", "outline"):
        return p["pages"]
    if n in ("title", "topic"):
        return p["title"]
    if n == "goal":
        return p["goal"]
    if n == "audience":
        return p["audience"]
    if "duration" in n or "minutes" in n or "time" in n:
        return p["duration_minutes"]
    if "narrative" in n or "arc" in n or "mainline" in n:
        return p["narrative_arc"]
    if "deliverable" in n or "artifact" in n or "output" in n:
        return d
    if "presentation" in n:
        return p
    if "contract" in n:
        return r["output_contract"]
    return None


def sources_from(args, paper, manifest):
    out = [{"kind": "case", "path": args.case, "role": "task/audience/contract constraints"},
           {"kind": "task_brief", "path": "/input/task.md", "role": "task statement (if present)"}]
    if paper.get("source"):
        out.append({"kind": "paper_or_material", "path": paper["source"], "role": "sole source of claims, quotes, numbers and figure/table locators"})
    t = manifest.get("template") or manifest.get("start")
    if t:
        out.append({"kind": "template_or_starting_deck", "path": t, "role": "master/layout/theme/typography source, preserved verbatim"})
    if args.model:
        out.append({"kind": "deck_model", "path": args.model, "role": "page-level narrative and evidence plan"})
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--case", required=True)
    ap.add_argument("--base", required=True, help="output directory containing the produced artifacts")
    ap.add_argument("--out", required=True)
    ap.add_argument("--model")
    ap.add_argument("--manifest")
    ap.add_argument("--render")
    ap.add_argument("--verify")
    ap.add_argument("--check")
    ap.add_argument("--paper")
    ap.add_argument("--edit-report")
    ap.add_argument("--deck")
    ap.add_argument("--pdf")
    args = ap.parse_args()
    b = args.base
    case = load(args.case) or {}
    model = load(args.model) or {}
    manifest = load(args.manifest) or {}
    paper = load(args.paper) or {}
    render = load(args.render) or {}
    verify = load(args.verify) or {}
    check = load(args.check) or {}
    edit = load(args.edit_report) or {}
    changes = load(os.path.join(b, "change_records.json")) or []
    if isinstance(changes, dict):
        changes = changes.get("records") or []

    def path(name):
        p = os.path.join(b, name)
        return p if os.path.isfile(p) else None
    deck = args.deck or (path("presentation.pptx") if path("presentation.pptx") else manifest.get("deck"))
    deck = deck if deck and os.path.isfile(deck) else None
    pdf = args.pdf or (render.get("pdf") if render.get("pdf") and os.path.isfile(render["pdf"]) else path("rendered/presentation.pdf"))
    man_path = args.manifest or path("slide_manifest.json")
    ev_path = path("evidence-map.json") or man_path
    notes_path = path("speaker-notes.md")
    previews = [os.path.join(b, "rendered", f) for f in sorted(os.listdir(os.path.join(b, "rendered")))
                if f.endswith(".png")] if os.path.isdir(os.path.join(b, "rendered")) else []
    pages = manifest.get("pages") or model.get("slides") or []
    limitations = list(manifest.get("limitations") or [])
    limitations += ["render: " + w for w in (render.get("warnings") or [])]
    if verify.get("status") == "fail":
        limitations.append("verification failed: %s failing checks" % verify.get("failures"))
    if check.get("status") == "fail":
        limitations.append("model check errors: %s" % "; ".join((check.get("errors") or [])[:4]))
    if render.get("status") == "unavailable":
        limitations.append("no office renderer available; PDF/PNG previews not produced")

    contract_key, contract = find_contract(case)
    r = {
        "case_id": find_case_id(case),
        "status": "failed" if not deck else ("complete" if pdf and verify.get("status") != "fail"
                                             and not limitations else "partial"),
        "sources": sources_from(args, paper, manifest),
        "uncertainty": [],
        "change_records": changes or [{"kind": "edit", **c} for c in (edit.get("changes") or [])],
        "deliverables": {
            "editable_deck": ({"path": deck, "format": "pptx", "slide_count": len(pages),
                               "engine": manifest.get("engine")} if deck else None),
            "rendered_pdf": ({"path": pdf, "pages": render.get("pdf_pages")} if pdf else None),
            "previews": [{"path": p} for p in previews],
            "evidence_map": ({"path": ev_path, "pages": len(pages)} if ev_path else None),
            "slide_manifest": ({"path": man_path, "pages": len(pages)} if man_path else None),
            "speaker_notes": ({"path": notes_path} if notes_path else None),
            "deck_model": ({"path": args.model, "schema": model.get("schema")} if args.model else None),
            "verification": ({"path": args.verify, "status": verify.get("status"),
                              "failures": verify.get("failures")} if args.verify else None),
            "model_check": ({"path": args.check, "status": check.get("status"),
                             "n_errors": check.get("n_errors")} if args.check else None),
            "render_report": ({"path": args.render} if args.render else None),
            "paper_parse": ({"path": args.paper, "n_pages": paper.get("n_pages"),
                             "figures": len(paper.get("figures") or []),
                             "tables": len(paper.get("tables") or [])} if args.paper else None),
        },
        "presentation": {"title": model.get("title") or paper.get("title"),
                         "goal": model.get("goal"), "audience": model.get("audience"),
                         "duration_minutes": model.get("duration_minutes"),
                         "narrative_arc": model.get("narrative_arc"),
                         "qa_appendix": model.get("qa_appendix"), "pages": pages},
        "template": {"path": manifest.get("template") or manifest.get("start"),
                     "engine": manifest.get("engine"),
                     "info": manifest.get("template_info"),
                     "fonts": render.get("fonts"), "system_fonts": render.get("system_font_families")},
        "render": render, "verification": verify, "model_check": check,
        "limitations": limitations,
        "output_contract": {"key": contract_key, "spec": contract},
    }
    nulls = []
    for name in contract_names(contract):
        if name in ("case_id", "caseId") or name in r:
            continue
        v = infer(name, r)
        r[name] = v
        if v is None:
            nulls.append(name)
    unc = []
    if not deck:
        unc.append({"category": "run_failed", "note": "no editable deck was produced"})
    if not pdf:
        unc.append({"category": "run_failed", "note": "PDF export unavailable; rendered previews not produced"})
    if paper and not (paper.get("figures") or paper.get("tables")):
        unc.append({"category": "material_missing", "note": "no figure/table captions detected in the source text"})
    if paper.get("warnings"):
        for w in paper["warnings"]:
            unc.append({"category": "material_missing", "note": w})
    if contract_key is None:
        unc.append({"category": "cannot_judge", "note": "no output_contract field found in case.json; standard result schema used"})
    for n in nulls:
        unc.append({"category": "cannot_judge", "note": "output_contract field '%s' could not be mapped to a computed artifact" % n})
    for lim in limitations:
        cat = "run_failed" if any(k in str(lim).lower() for k in ("render", "failed", "unavailable", "export")) else "cannot_judge"
        unc.append({"category": cat, "note": lim})
    r["uncertainty"] = unc
    r["null_reasons"] = nulls
    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(r, f, ensure_ascii=False, indent=2)
    print(json.dumps({"status": r["status"], "case_id": r["case_id"], "n_pages": len(pages),
                      "n_contract_fields": len(contract_names(contract)), "n_uncertainty": len(unc),
                      "out": args.out}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
