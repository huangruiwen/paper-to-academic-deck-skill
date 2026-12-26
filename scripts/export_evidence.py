#!/usr/bin/env python3
"""Export page-level evidence map and speaker notes from the deck model."""
import argparse
import json
import os
import sys


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("model")
    ap.add_argument("--outdir", required=True)
    args = ap.parse_args()
    with open(args.model, "r", encoding="utf-8-sig") as f:
        model = json.load(f)
    os.makedirs(args.outdir, exist_ok=True)
    slides = model.get("slides") or []
    entries = []
    md = ["# 页级证据映射 / Evidence Map", "",
          "| 页 | 角色 | 主张 | 证据定位 | 强度 | 原文引用 |",
          "|---|---|---|---|---|---|"]
    notes = ["# 讲稿与备注 / Speaker Notes", "",
             "> 备注与页面文字分离：说明讲法、条件、过渡与预判问答。", ""]
    for i, s in enumerate(slides, start=1):
        ev = s.get("claim_evidence") or {}
        entry = {
            "page": i, "id": s.get("id"), "role": s.get("role"),
            "title": s.get("title"), "claim": s.get("claim"),
            "evidence_strength": s.get("evidence_strength"),
            "locator": ev.get("locator"), "source": ev.get("source"),
            "quote": ev.get("quote"), "kind": ev.get("kind"),
            "claims": [{"text": c.get("text"), "display": c.get("display"),
                        "evidence": c.get("evidence")} for c in (s.get("claims") or [])],
            "qa": s.get("qa") or [],
        }
        entries.append(entry)
        clean = lambda x: str(x or "").replace("|", "\\|").replace("\n", " ")[:160]
        md.append("| %d | %s | %s | %s | %s | %s |" %
                  (i, clean(s.get("role")), clean(s.get("claim")),
                   clean(ev.get("locator")), clean(s.get("evidence_strength")), clean(ev.get("quote"))))
        notes.append("## Slide %d — %s" % (i, s.get("title", "")))
        notes.append("")
        notes.append(s.get("notes", "").strip())
        notes.append("")
        notes.append("- Evidence: %s | %s" % (ev.get("locator", ""), ev.get("quote", "")))
        for q in (s.get("qa") or []):
            if isinstance(q, dict):
                notes.append("- Q: %s  A: %s (%s)" % (q.get("question", ""), q.get("answer", ""), q.get("locator", "")))
        notes.append("")

    with open(os.path.join(args.outdir, "evidence-map.json"), "w", encoding="utf-8") as f:
        json.dump({"schema": "evidence-map/v1", "title": model.get("title"), "pages": entries},
                  f, ensure_ascii=False, indent=2)
    with open(os.path.join(args.outdir, "evidence-map.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(md) + "\n")
    with open(os.path.join(args.outdir, "speaker-notes.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(notes) + "\n")
    print(json.dumps({"status": "ok", "n_pages": len(entries), "outdir": args.outdir}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
