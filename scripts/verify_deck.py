#!/usr/bin/env python3
"""Read the produced PPTX back (stdlib zipfile only) and check the things the
rubric cares about: slide count, exact placed text, placeholder inheritance,
speaker notes, relationship resolution and content-type registration.

Usage: python3 verify_deck.py deck-model.json presentation.pptx --out verification.json
       [--manifest slide_manifest.json] [--template template.pptx] [--case case.json]
"""
import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from decklib import read_back, norm, inspect_template, Package  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("model", nargs="?")
    ap.add_argument("deck")
    ap.add_argument("--out", required=True)
    ap.add_argument("--manifest")
    ap.add_argument("--template")
    ap.add_argument("--case")
    args = ap.parse_args()
    checks = []

    def ck(name, ok, detail=""):
        checks.append({"check": name, "ok": bool(ok), "detail": str(detail)[:300]})

    try:
        rb = read_back(args.deck)
    except Exception as e:
        rb = None
        ck("pptx_readable", False, str(e))
    model = {}
    if args.model and os.path.isfile(args.model):
        try:
            model = json.load(open(args.model, "r", encoding="utf-8-sig"))
        except Exception:
            pass
    pages = model.get("slides") or []
    if rb:
        ck("pptx_readable", True, "%d parts" % rb["n_parts"])
        ck("slide_count", len(rb["slides"]) == len(pages) if pages else len(rb["slides"]) > 0,
           "pptx=%d model=%d" % (len(rb["slides"]), len(pages)))
        ck("sldIdLst_registered", len(rb["sld_ids"]) == len(rb["slides"]),
           str(rb["sld_ids"]))
        ck("no_dangling_relationships", not rb["dangling_rels"], str(rb["dangling_rels"])[:200])
        ct = rb["content_types"]
        ck("content_types_complete", all(('/%s' % s["part"]) in ct for s in rb["slides"]), "")
        ck("placeholders_inherit_layout", all(s["ph_with_xfrm"] == 0 for s in rb["slides"]),
           "shapes with explicit xfrm on placeholders: %d" % sum(s["ph_with_xfrm"] for s in rb["slides"]))
        ck("all_slides_have_notes", all(s["notes"] for s in rb["slides"]),
           "%d/%d" % (sum(1 for s in rb["slides"] if s["notes"]), len(rb["slides"])))
        if pages:
            missing = []
            for i, p in enumerate(pages):
                if i >= len(rb["slides"]):
                    break
                texts = [norm(t) for t in rb["slides"][i]["texts"]]
                title = norm(p.get("title") or "")
                if title and not any(title in t or t in title for t in texts):
                    missing.append("slide %d title" % (i + 1))
                for c in p.get("claims") or []:
                    v = norm(c.get("text") if isinstance(c, dict) else c)
                    if v and not any(v in t or t in v for t in texts):
                        missing.append("slide %d bullet: %s" % (i + 1, v[:40]))
            ck("placed_text_matches_model", not missing, "; ".join(missing[:6]))
        # template fidelity: master/layout/theme bytes unchanged
        if args.template and os.path.isfile(args.template):
            src, dst = Package(args.template), Package(args.deck)
            common = [k for k in src.parts if k.startswith(("ppt/slideMasters/", "ppt/slideLayouts/", "ppt/theme/", "ppt/fonts/"))]
            changed = [k for k in common if dst.parts.get(k) != src.parts[k]]
            ck("template_parts_byte_identical", not changed, "changed=%s" % changed[:5])
            info = inspect_template(args.template)
            ck("real_master_layout_template", info["n_masters"] > 0 and info["n_layouts"] > 0,
               "masters=%d layouts=%d" % (info["n_masters"], info["n_layouts"]))
    failures = [c for c in checks if not c["ok"]]
    doc = {"schema": "paper2deck/verification-v2", "deck": args.deck, "model": args.model,
           "template": args.template, "status": "pass" if not failures else "fail",
           "failures": len(failures), "checks": checks}
    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(doc, f, ensure_ascii=False, indent=2)
    print(json.dumps({"status": doc["status"], "failures": len(failures),
                      "failed_checks": [c["check"] for c in failures], "out": args.out}, ensure_ascii=False))
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
