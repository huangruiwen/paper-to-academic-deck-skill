#!/usr/bin/env python3
"""One-command orchestrator: deck model -> complete honest /app/output."""
import argparse
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
PY = sys.executable


def run(args, ok_codes=(0,)):
    try:
        p = subprocess.run([PY] + args, capture_output=True, text=True, timeout=420)
    except Exception as e:
        return {"ok": False, "code": None, "stdout": "", "stderr": str(e)}
    return {"ok": p.returncode in ok_codes, "code": p.returncode,
            "stdout": (p.stdout or "")[-2500:], "stderr": (p.stderr or "")[-1500:]}


def early_skeleton(case, out):
    try:
        with open(case, "r", encoding="utf-8-sig") as f:
            c = json.load(f)
    except Exception:
        c = {}
    cid = next((c.get(k) for k in ("case_id", "caseId", "id") if isinstance(c.get(k), str)), None)
    sk = {"case_id": cid, "status": "pending", "sources": [{"kind": "case", "path": case}],
          "uncertainty": [], "change_records": [], "output_contract": c.get("output_contract") or c.get("outputContract")}
    os.makedirs(out, exist_ok=True)
    with open(os.path.join(out, "result.json"), "w", encoding="utf-8") as f:
        json.dump(sk, f, ensure_ascii=False, indent=2)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", required=True)
    ap.add_argument("--case", required=True)
    ap.add_argument("--paper", default=None)
    ap.add_argument("--brief", default=None)
    ap.add_argument("--template", default=None)
    ap.add_argument("--start", default=None, help="starting deck to edit instead of building anew")
    ap.add_argument("--plan", default=None, help="edit ops JSON for --start")
    ap.add_argument("--out", default="/app/output")
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--expected-slides", type=int, default=None)
    args = ap.parse_args()

    os.makedirs(args.out, exist_ok=True)
    os.makedirs(args.work, exist_ok=True)
    early_skeleton(args.case, args.out)
    steps, limitations = {}, []

    # 1. model check
    ca = [os.path.join(HERE, "check_model.py"), args.model,
          "--out", os.path.join(args.work, "model-check.json")]
    if args.paper and os.path.isfile(args.paper):
        ca += ["--paper", args.paper]
    if args.brief and os.path.isfile(args.brief):
        ca += ["--brief", args.brief]
    r = run(ca, ok_codes=(0, 1))
    steps["check"] = r["ok"]
    if not r["ok"]:
        limitations.append("model check process error: %s" % r["stderr"][-300:])

    # 2. build or source-preserving edit
    deck = os.path.join(args.out, "presentation.pptx")
    manifest = os.path.join(args.out, "slide_manifest.json")
    plan = args.plan or os.path.join(args.work, "edits.json")
    if args.start and os.path.isfile(plan):
        ba = [os.path.join(HERE, "edit_deck.py"), "--start", args.start, "--plan", plan,
              "-o", deck, "--manifest", manifest, "--change-log", os.path.join(args.work, "change_log.jsonl")]
        steps["edit"] = True
    else:
        ba = [os.path.join(HERE, "build_deck.py"), args.model, "-o", deck, "--manifest", manifest]
        if args.template:
            ba += ["--template", args.template]
        elif args.start:
            ba += ["--template", args.start]
            limitations.append("starting deck used as template; no edits.json plan found")
    r = run(ba)
    steps["build"] = r["ok"]
    if not r["ok"]:
        limitations.append("build failed: %s" % r["stderr"][-300:])
    if not os.path.isfile(deck):
        limitations.append("no editable deck produced")

    # 3. read-back verification
    r = run([os.path.join(HERE, "verify_deck.py"), args.model, deck,
             "--out", os.path.join(args.out, "verification.json")], ok_codes=(0, 1))
    steps["verify"] = r["ok"]
    if not r["ok"]:
        limitations.append("PPTX read-back verification reported failures")

    # 4. evidence map + speaker notes
    r = run([os.path.join(HERE, "export_evidence.py"), args.model, "--outdir", args.out])
    steps["evidence"] = r["ok"]
    if not r["ok"]:
        limitations.append("evidence export failed: %s" % r["stderr"][-200:])

    # 5. render (best effort)
    pdf = None
    ra = [os.path.join(HERE, "render_check.py"), "--deck", deck,
          "--out", os.path.join(args.out, "rendered"), "--work", args.work,
          "--report", os.path.join(args.out, "render_report.json")]
    if args.expected_slides:
        ra += ["--expected-slides", str(args.expected_slides)]
    r = run(ra, ok_codes=(0, 1))
    steps["render"] = r["ok"]
    cand = os.path.join(args.out, "rendered", "presentation.pdf")
    if os.path.isfile(cand):
        pdf = cand
    else:
        limitations.append("render unavailable (no PDF produced): %s" % r["stderr"][-200:])

    # 6. result.json
    wr = [os.path.join(HERE, "write_result.py"), "--case", args.case,
          "--model", args.model, "--manifest", manifest,
          "--render", os.path.join(args.out, "render_report.json"),
          "--verify", os.path.join(args.out, "verification.json"),
          "--check", os.path.join(args.work, "model-check.json"),
          "--change", os.path.join(args.work, "change_log.jsonl"),
          "--deck", deck if os.path.isfile(deck) else None,
          "-o", os.path.join(args.out, "result.json")]
    if args.paper and os.path.isfile(args.paper):
        wr += ["--paper", args.paper]
    if args.brief and os.path.isfile(args.brief):
        b = json.load(open(args.brief, "r", encoding="utf-8-sig"))
        if b.get("task"):
            wr += ["--task", b["task"]]
    if pdf:
        wr += ["--pdf", pdf]
    wr = [x for x in wr if x is not None]
    r = run(wr)
    steps["result"] = r["ok"]

    # 7. final contract check
    r = run([os.path.join(HERE, "check_result.py"), "--result", os.path.join(args.out, "result.json"),
             "--case", args.case, "--base", args.out], ok_codes=(0, 1))
    steps["result_check"] = r["ok"]
    if not r["ok"]:
        limitations.append("result contract check: " + r["stdout"][-400:])

    result = load_json(os.path.join(args.out, "result.json"))
    summary = {"status": result.get("status") if result else "failed",
               "steps": steps, "limitations": limitations,
               "deck": deck if os.path.isfile(deck) else None,
               "pdf": pdf, "result": os.path.join(args.out, "result.json")}
    print(json.dumps(summary, ensure_ascii=False))
    return 0


def load_json(p):
    try:
        with open(p, "r", encoding="utf-8-sig") as f:
            return json.load(f)
    except Exception:
        return None


if __name__ == "__main__":
    sys.exit(main())
