#!/usr/bin/env python3
"""One-command orchestrator used by SKILL.md.

Pipeline (all steps best-effort, never fabricate):
  parse material -> check model -> build/edit deck -> EARLY honest result.json
  -> read-back verify -> evidence + notes export -> real render check
  -> final result.json -> result self-check

Everything ends in /app/output (or --out). Returns 0 whenever result.json exists.
"""
import argparse
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
PY = sys.executable


def run(script, args, timeout=300):
    try:
        p = subprocess.run([PY, os.path.join(HERE, script)] + [str(a) for a in args],
                           capture_output=True, text=True, timeout=timeout)
        return {"ok": p.returncode == 0, "code": p.returncode,
                "stdout": (p.stdout or "")[-1200:], "stderr": (p.stderr or "")[-1200:]}
    except Exception as e:
        return {"ok": False, "code": None, "stdout": "", "stderr": "%s: %s" % (type(e).__name__, e)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--case", required=True)
    ap.add_argument("--model", required=True)
    ap.add_argument("--template")
    ap.add_argument("--start")
    ap.add_argument("--edits")
    ap.add_argument("--material")
    ap.add_argument("--paper")
    ap.add_argument("--out", default="/app/output")
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--expected-slides", default=None)
    args = ap.parse_args()
    out, work = args.out, args.work
    os.makedirs(out, exist_ok=True)
    os.makedirs(work, exist_ok=True)
    steps, limitations = {}, []
    deck = os.path.join(out, "presentation.pptx")
    manifest = os.path.join(out, "slide_manifest.json")
    result = os.path.join(out, "result.json")
    paper = args.paper or os.path.join(work, "paper.json")

    # 0. material -> paper.json (only the real input file is authoritative)
    if args.material and os.path.isfile(args.material) and not (args.paper and os.path.isfile(args.paper)):
        r = run("parse_material.py", [args.material, "-o", paper,
                                      "--images-dir", os.path.join(work, "embedded_images")])
        steps["parse"] = r["ok"]
        if not r["ok"]:
            limitations.append("material parse failed: %s" % (r["stderr"] or r["stdout"])[-300:])
    else:
        steps["parse"] = bool(args.paper and os.path.isfile(args.paper))
    if not os.path.isfile(paper):
        limitations.append("no paper.json: verbatim quotes and figure numbers could not be machine-checked")

    # 1. gate the narrative model
    check_path = os.path.join(work, "model-check.json")
    ca = [args.model, "--paper", paper, "--case", args.case, "--out", check_path]
    r = run("check_model.py", ca)
    steps["check"] = r["ok"]
    if not r["ok"]:
        limitations.append("model check reported errors (see model-check.json); review before trusting the deck")

    # 2. build / edit
    ba = ["--model", args.model, "--out", deck, "--manifest", manifest,
          "--case", args.case, "--paper", paper]
    if args.start:
        ba += ["--start", args.start]
        if args.edits:
            ba += ["--edits", args.edits]
        ba += ["--change-log", os.path.join(work, "change_log.jsonl")]
    else:
        ba += ["--template", args.template or ""]
    r = run("build_deck.py", ba)
    steps["build"] = r["ok"] and os.path.isfile(deck)
    if not steps["build"]:
        limitations.append("deck build failed: %s" % (r["stderr"] or r["stdout"])[-400:])

    def write_result():
        wa = ["--case", args.case, "--base", out, "--out", result, "--model", args.model,
              "--manifest", manifest, "--render", os.path.join(out, "render_report.json"),
              "--verify", os.path.join(out, "verification.json"), "--check", check_path,
              "--paper", paper, "--deck", deck,
              "--edit-report", os.path.join(out, "edit_report.json")]
        rr = run("write_result.py", wa)
        steps["result"] = rr["ok"] and os.path.isfile(result)
        return rr

    # 3. EARLY honest partial deliverable (budget failures must not lose everything)
    write_result()

    # 4. read-back verification
    va = [args.model, deck, "--out", os.path.join(out, "verification.json"),
          "--manifest", manifest, "--case", args.case]
    if args.template:
        va += ["--template", args.template]
    r = run("verify_deck.py", va)
    steps["verify"] = r["ok"]
    if not r["ok"]:
        limitations.append("read-back verification reported failures (see verification.json)")

    # 5. evidence map, speaker notes, gold standard, change records
    r = run("export_evidence.py", ["--model", args.model, "--manifest", manifest,
                                   "--paper", paper, "--outdir", out])
    steps["evidence"] = r["ok"]
    if not r["ok"]:
        limitations.append("evidence export failed: %s" % (r["stderr"] or r["stdout"])[-250:])

    # 6. REAL render (writes an honest 'unavailable' report when soffice is missing)
    ra = ["--deck", deck, "--out", os.path.join(out, "rendered"),
          "--report", os.path.join(out, "render_report.json")]
    if args.expected_slides:
        ra += ["--expected-slides", args.expected_slides]
    r = run("render_check.py", ra, timeout=420)
    steps["render"] = r["ok"] and os.path.isfile(os.path.join(out, "render_report.json"))
    try:
        rr = json.load(open(os.path.join(out, "render_report.json"), encoding="utf-8"))
        if not rr.get("available"):
            limitations.append("render unavailable: %s" % "; ".join(rr.get("warnings") or [])[:250])
    except Exception:
        limitations.append("no render report was written")

    # 7. final result.json with all evidence
    write_result()
    try:
        final = json.load(open(result, encoding="utf-8"))
    except Exception:
        final = {}
    summary = {"status": final.get("status"), "steps": steps, "deck": deck if os.path.isfile(deck) else None,
               "result": result if os.path.isfile(result) else None,
               "n_pages": len((final.get("presentation") or {}).get("pages") or []),
               "limitations": limitations,
               "next": "inspect result.json uncertainty/limitations, fix deck-model.json, re-run this command"}
    print(json.dumps(summary, ensure_ascii=False))
    return 0 if os.path.isfile(result) else 1


if __name__ == "__main__":
    sys.exit(main())
