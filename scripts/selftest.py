#!/usr/bin/env python3
"""Dependency-free self-check of the whole Skill. Uses SYNTHETIC fixtures only
(no paper data, no prepared answers, no hidden test material).

  python3 selftest.py [--work /app/work/selftest]

Checks: stdlib-only template creation, layout inheritance, build, notes,
read-back verification, evidence export, honest render report and result.json.
"""
import argparse
import json
import os
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import decklib  # noqa: E402
PY = sys.executable

MODEL = {
    "schema": "paper2deck/deck-model-v2",
    "title": "SYNTHETIC interface fixture (not a real paper, not a case result)",
    "goal": "verify the pipeline runs with the Python standard library only",
    "audience": "skill maintainer", "duration_minutes": 5, "max_slides": 8,
    "narrative_arc": ["question", "method", "evidence", "conclusion"],
    "slides": [
        {"id": "S1", "role": "title", "title": "Synthetic fixture title",
         "claim": "This page is an interface example", "evidence_strength": "weak",
         "claim_evidence": {"quote": "This page is an interface example", "locator": "Synthetic / p.1", "source": "synthetic.txt"},
         "claims": [{"text": "Audience: maintainers", "level": 0}],
         "notes": {"transition": "Explain that this is only a fixture."}},
        {"id": "S2", "role": "evidence", "title": "Synthetic result",
         "claim": "A placeholder result line", "evidence_strength": "moderate",
         "claim_evidence": {"quote": "12 % improvement", "locator": "Fig. 1 / p.1", "source": "synthetic.txt"},
         "claims": [{"text": "12 % improvement", "level": 0}, {"text": "n = 3", "level": 1}],
         "notes": {"emphasis": "Mention the fixture is not scientific evidence."}},
        {"id": "S3", "role": "conclusion", "title": "Synthetic conclusion",
         "claim": "The pipeline is runnable", "evidence_strength": "weak",
         "claim_evidence": {"quote": "The pipeline is runnable", "locator": "Conclusion / p.1", "source": "synthetic.txt"},
         "claims": [], "notes": {"transition": "Close with the self-check result."}},
    ],
}
MATERIAL = ("Synthetic fixture: this page is an interface example.\n"
            "Fig. 1 A placeholder plot showing 12 % improvement (n = 3).\n"
            "Conclusion: The pipeline is runnable.\n")


def cmd(script, args):
    p = subprocess.run([PY, os.path.join(HERE, script)] + [str(x) for x in args],
                       capture_output=True, text=True, timeout=300)
    return p.returncode == 0, (p.stdout or "") + (p.stderr or "")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", default=os.path.join(os.path.dirname(HERE), "_selftest"))
    args = ap.parse_args()
    w = args.work
    shutil.rmtree(w, ignore_errors=True)
    os.makedirs(w, exist_ok=True)
    out = os.path.join(w, "output")
    os.makedirs(out, exist_ok=True)
    checks = []
    def ck(name, ok, detail=""):
        checks.append({"check": name, "ok": bool(ok), "detail": str(detail)[:200]})

    tpl = os.path.join(w, "synthetic-template.pptx")
    decklib.make_minimal_template(tpl)
    info = decklib.inspect_template(tpl)
    ck("stdlib_template_has_master_layouts", info["n_masters"] >= 1 and info["n_layouts"] >= 2, str(info["n_layouts"]))
    mat = os.path.join(w, "synthetic.txt")
    open(mat, "w", encoding="utf-8").write(MATERIAL)
    model = os.path.join(w, "deck-model.json")
    json.dump(MODEL, open(model, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    paper = os.path.join(w, "paper.json")
    ok, log = cmd("parse_material.py", [mat, "-o", paper])
    ck("parse_material_stdlib", ok and os.path.isfile(paper), log[-200:])
    case = os.path.join(w, "case.json")
    json.dump({"case_id": "SELFTEST-SYNTHETIC", "max_slides": 8,
               "output_contract": {"case_id": "string", "presentation": "object",
                                   "evidence_map": "path", "rendered_pdf": "path",
                                   "status": "string", "uncertainty": "array"}},
              open(case, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    ck_path = os.path.join(w, "model-check.json")
    ok, log = cmd("check_model.py", [model, "--paper", paper, "--case", case, "--out", ck_path])
    ck("check_model_runs", os.path.isfile(ck_path), log[-200:])
    ck("check_model_passes", ok, log[-200:])
    ok, log = cmd("run_all.py", ["--case", case, "--model", model, "--template", tpl,
                                 "--material", mat, "--out", out, "--work", os.path.join(w, "work"),
                                 "--expected-slides", "3"])
    ck("run_all_completes", ok, log[-300:])
    ck("editable_pptx_exists", os.path.isfile(os.path.join(out, "presentation.pptx")))
    rb = decklib.read_back(os.path.join(out, "presentation.pptx")) if os.path.isfile(os.path.join(out, "presentation.pptx")) else {"slides": []}
    ck("slide_count", len(rb["slides"]) == 3, len(rb["slides"]))
    ck("no_dangling_rels", not rb["dangling_rels"], rb["dangling_rels"])
    ck("placeholders_inherit_layout", all(s["ph_with_xfrm"] == 0 for s in rb["slides"]))
    ck("notes_on_every_slide", all(s["notes"] for s in rb["slides"]))
    for f in ("result.json", "slide_manifest.json", "evidence-map.json", "evidence-map.md",
              "speaker-notes.md", "verification.json", "render_report.json", "change_records.json"):
        ck("artifact_" + f, os.path.isfile(os.path.join(out, f)))
    try:
        res = json.load(open(os.path.join(out, "result.json"), encoding="utf-8"))
        ck("result_has_case_id", res.get("case_id") == "SELFTEST-SYNTHETIC")
        ck("result_has_contract_fields", all(k in res for k in ("presentation", "evidence_map", "rendered_pdf", "uncertainty")))
        ck("result_honest_status", res.get("status") in ("complete", "partial", "failed"), res.get("status"))
        cats = {u.get("category") for u in (res.get("uncertainty") or [])}
        ck("uncertainty_categorized", all(c in ("material_missing", "cannot_judge", "run_failed") for c in cats), cats)
    except Exception as e:
        ck("result_json_valid", False, e)
    fails = [c for c in checks if not c["ok"]]
    print(json.dumps({"status": "pass" if not fails else "fail", "n_checks": len(checks),
                      "failed": fails, "work": w}, ensure_ascii=False))
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
