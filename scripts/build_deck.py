#!/usr/bin/env python3
"""CLI front-end for decklib.build / decklib.edit.

Usage:
  python3 build_deck.py --model deck-model.json --template template.pptx \
      --out /app/output/presentation.pptx --manifest /app/output/slide_manifest.json \
      [--case /input/case.json] [--paper /app/work/paper.json]
  python3 build_deck.py --start starting.pptx --edits edits.json --out ...
"""
import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import decklib  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--model")
    ap.add_argument("--template")
    ap.add_argument("--start")
    ap.add_argument("--edits")
    ap.add_argument("--out", required=True)
    ap.add_argument("--manifest", required=True)
    ap.add_argument("--case")
    ap.add_argument("--paper")
    ap.add_argument("--change-log")
    args = ap.parse_args()
    try:
        if args.start:
            edits = json.load(open(args.edits, "r", encoding="utf-8-sig")) if args.edits and os.path.isfile(args.edits) else {"ops": []}
            rep = decklib.edit(args.start, edits, args.out, args.manifest, args.change_log)
            print(json.dumps({"status": "ok", "engine": rep["engine"], "deck": args.out,
                              "n_changes": len(rep["changes"]), "limitations": rep["limitations"]}, ensure_ascii=False))
        else:
            if not args.model:
                print(json.dumps({"error": "--model is required when not using --start"}))
                return 2
            model = json.load(open(args.model, "r", encoding="utf-8-sig"))
            info = decklib.inspect_template(args.template) if args.template and os.path.isfile(args.template) else None
            m = decklib.build(model, args.template, args.out, args.manifest, args.case, args.paper)
            print(json.dumps({"status": "ok", "engine": m["engine"], "deck": args.out,
                              "n_slides": m["n_slides"],
                              "template_layouts": (info or {}).get("n_layouts"),
                              "limitations": m["limitations"]}, ensure_ascii=False))
        return 0
    except Exception as e:
        import traceback
        print(json.dumps({"status": "failed", "error": "%s: %s" % (type(e).__name__, e),
                          "trace": traceback.format_exc()[-1500:]}, ensure_ascii=False))
        return 1


if __name__ == "__main__":
    sys.exit(main())
