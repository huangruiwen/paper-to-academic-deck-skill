#!/usr/bin/env python3
"""Export page-level evidence map, speaker notes and the model gold standard.

Usage: python3 export_evidence.py --model deck-model.json --manifest slide_manifest.json \
       --outdir /app/output [--paper paper.json]
"""
import argparse
import json
import os
import shutil
import sys


def load(p):
    if p and os.path.isfile(p):
        try:
            return json.load(open(p, "r", encoding="utf-8-sig"))
        except Exception:
            return {}
    return {}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", required=True)
    ap.add_argument("--manifest", required=True)
    ap.add_argument("--paper")
    ap.add_argument("--outdir", required=True)
    ap.add_argument("--edit-report")
    args = ap.parse_args()
    os.makedirs(args.outdir, exist_ok=True)
    model, man, paper = load(args.model), load(args.manifest), load(args.paper)
    edit = load(args.edit_report)
    pages = man.get("pages") or model.get("slides") or []
    rows = []
    for i, p in enumerate(pages, start=1):
        ce = p.get("claim_evidence") or {}
        rows.append({
            "index": i, "id": p.get("id") or "S%d" % i, "role": p.get("role"),
            "title": p.get("title"), "claim": p.get("claim"),
            "evidence_strength": p.get("evidence_strength"),
            "quote": ce.get("quote"), "locator": ce.get("locator"), "source": ce.get("source"),
            "bullets": p.get("bullets") or p.get("claims") or [],
            "table": p.get("table"), "assets": p.get("assets") or [],
            "layout": (p.get("layout") or {}).get("part") if isinstance(p.get("layout"), dict) else p.get("layout"),
            "slide_part": p.get("slide_part"), "notes": p.get("notes") or "",
        })
    ev = {"schema": "paper2deck/evidence-map-v2", "case": man.get("case"),
          "paper_source": paper.get("source"), "deck": man.get("deck"),
          "template": man.get("template"), "n_pages": len(rows), "pages": rows,
          "limitations": man.get("limitations") or []}
    with open(os.path.join(args.outdir, "evidence-map.json"), "w", encoding="utf-8") as f:
        json.dump(ev, f, ensure_ascii=False, indent=2)
    md = ["# Page-level evidence map (页级证据映射)", "",
          "Each row ties ONE slide claim to a verbatim quote and a locator in the source material.",
          "Numbers, units and captions are copied verbatim; schematics are never presented as measured data.", "",
          "| # | Claim | Locator | Verbatim quote | Strength | Layout |", "|-|-|-|-|-|-|"]
    for r in rows:
        def cell(x):
            return str(x or "").replace("|", "\\|").replace("\n", " ")[:220]
        md.append("| %s | %s | %s | %s | %s | %s |" % (r["index"], cell(r["claim"]), cell(r["locator"]),
                                                       cell(r["quote"]), cell(r["evidence_strength"]),
                                                       cell(r["layout"])))
    md += ["", "## Per-page detail", ""]
    for r in rows:
        md += ["### %s. %s (%s)" % (r["index"], r["title"], r["role"]),
               "- Claim: %s" % (r["claim"] or ""),
               "- Evidence: %s — %s" % (r["locator"] or "", r["quote"] or ""),
               "- Strength: %s" % (r["evidence_strength"] or ""),
               "- Bullets: %s" % "; ".join(str((b.get("text") if isinstance(b, dict) else b)) for b in r["bullets"]),
               "- Assets: %s" % "; ".join(str(a.get("caption") or a.get("file") or "") for a in r["assets"]),
               "- Notes: %s" % str(r["notes"]).replace("\n", " / ")[:400], ""]
    with open(os.path.join(args.outdir, "evidence-map.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(md))
    notes = ["# Speaker notes (讲解备注)", "",
             "Notes explain transitions, emphasis, supplementary evidence and Q&A; they do not repeat page text.", ""]
    for r in rows:
        notes += ["## Slide %s — %s" % (r["index"], r["title"]), "", r["notes"] or "(none)", ""]
        qa = r.get("qa") or []
        if qa:
            notes += ["Planned Q&A:"] + ["- %s" % q for q in qa] + [""]
    with open(os.path.join(args.outdir, "speaker-notes.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(notes))
    # gold standard for third-party re-running
    if os.path.isfile(args.model):
        shutil.copyfile(args.model, os.path.join(args.outdir, "deck-model.json"))
    recs = []
    for c in edit.get("changes") or []:
        recs.append({"kind": "edit", "op": c.get("op"), "slide": c.get("slide"),
                     "before": c.get("before"), "after": c.get("after"), "reason": c.get("reason")})
    for lim in man.get("limitations") or []:
        recs.append({"kind": "limitation", "reason": lim})
    with open(os.path.join(args.outdir, "change_records.json"), "w", encoding="utf-8") as f:
        json.dump(recs, f, ensure_ascii=False, indent=2)
    print(json.dumps({"status": "ok", "n_pages": len(rows),
                      "files": ["evidence-map.json", "evidence-map.md", "speaker-notes.md",
                                "deck-model.json", "change_records.json"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
