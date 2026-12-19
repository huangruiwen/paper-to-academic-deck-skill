#!/usr/bin/env python3
"""REAL render check: PowerPoint-compatible editable deck -> PDF -> PNG previews,
plus font/version provenance. No software state and no PDF are ever fabricated.

Usage: python3 render_check.py --deck presentation.pptx --out /app/output/rendered \
       --report /app/output/render_report.json [--expected-slides N]
"""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile


def which(*names):
    for n in names:
        p = shutil.which(n)
        if p:
            return p
    return None


def run(cmd, timeout=240):
    try:
        p = subprocess.run(cmd, capture_output=True, timeout=timeout)
        return {"code": p.returncode, "out": (p.stdout or b"").decode("utf-8", "replace")[-1500:],
                "err": (p.stderr or b"").decode("utf-8", "replace")[-1500:]}
    except Exception as e:
        return {"code": -1, "out": "", "err": "%s: %s" % (type(e).__name__, e)}


def pdf_pages(path):
    info = which("pdfinfo")
    if info:
        r = run([info, path], 60)
        m = re.search(r"^Pages:\s*(\d+)", r["out"], re.M)
        if m:
            return int(m.group(1))
    try:
        raw = open(path, "rb").read()
        return max(1, len(re.findall(rb"/Type\s*/Page\b", raw)))
    except Exception:
        return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--deck", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--report", required=True)
    ap.add_argument("--expected-slides", default=None)
    args = ap.parse_args()
    os.makedirs(args.out, exist_ok=True)
    warnings = []
    tools = {k: which(*v) for k, v in {
        "office": ("soffice", "libreoffice"), "pdftoppm": ("pdftoppm",),
        "pdffonts": ("pdffonts",), "pdfinfo": ("pdfinfo",), "fc_list": ("fc-list",),
        "pdftotext": ("pdftotext",)}.items()}
    rep = {"schema": "paper2deck/render-report-v2", "deck": args.deck,
           "tools": tools, "available": False, "pdf": None, "pdf_pages": None,
           "previews": [], "fonts": [], "warnings": warnings, "checks": {}}
    if not os.path.isfile(args.deck):
        warnings.append("deck not found: %s" % args.deck)
    elif not tools["office"]:
        warnings.append("no soffice/libreoffice: PDF export unavailable (reported honestly, not faked)")
    else:
        tmp = tempfile.mkdtemp(prefix="p2deck-render-")
        env = dict(os.environ)
        profile = os.path.join(tmp, "lo-profile")
        cmd = [tools["office"], "--headless", "--norestore", "--invisible",
               "-env:UserInstallation=file://" + profile.replace("\\", "/"),
               "--convert-to", "pdf", "--outdir", tmp, args.deck]
        r = run(cmd)
        cand = os.path.join(tmp, os.path.splitext(os.path.basename(args.deck))[0] + ".pdf")
        if r["code"] != 0 or not os.path.isfile(cand):
            warnings.append("office conversion failed (code %s): %s" % (r["code"], (r["err"] or r["out"])[-300:]))
        else:
            pdf = os.path.join(args.out, "presentation.pdf")
            shutil.copyfile(cand, pdf)
            rep.update({"available": True, "pdf": pdf, "pdf_pages": pdf_pages(pdf)})
            rep["office_stdout"] = r["out"]
            if tools["pdftoppm"]:
                pr = run([tools["pdftoppm"], "-png", "-r", "96", pdf,
                          os.path.join(args.out, "slide")], 240)
                if pr["code"] != 0:
                    warnings.append("pdftoppm failed: %s" % pr["err"][-200:])
                rep["previews"] = [os.path.join(args.out, f) for f in sorted(os.listdir(args.out)) if f.endswith(".png")]
            else:
                warnings.append("pdftoppm unavailable: no PNG previews")
            if tools["pdffonts"]:
                fr = run([tools["pdffonts"], pdf], 60)
                rep["fonts"] = [l.strip() for l in fr["out"].splitlines() if l.strip()][:40]
                embedded = [l for l in rep["fonts"][1:] if " yes " in (" " + l + " ") or re.search(r"\byes\b", l)]
                rep["checks"]["fonts_embedded"] = bool(embedded) if rep["fonts"] else None
            if tools["pdftotext"]:
                tr = run([tools["pdftotext"], pdf, "-"], 60)
                rep["pdf_text_chars"] = len(tr["out"])
                rep["checks"]["text_survives_export"] = len(tr["out"].strip()) > 40
            expected = int(args.expected_slides) if args.expected_slides and str(args.expected_slides).isdigit() else None
            rep["checks"]["pdf_page_count_matches_slides"] = (rep["pdf_pages"] == expected) if expected else None
            if expected and rep["pdf_pages"] != expected:
                warnings.append("PDF has %s pages but deck has %s slides" % (rep["pdf_pages"], expected))
        try:
            shutil.rmtree(tmp)
        except Exception:
            pass
    if tools["fc_list"]:
        fr = run([tools["fc_list"], ":lang=en", "family"], 60)
        rep["system_font_families"] = sorted(set(l.strip() for l in fr["out"].splitlines() if l.strip()))[:30]
    rep["status"] = "ok" if rep["available"] and not warnings else ("partial" if rep["available"] else "unavailable")
    os.makedirs(os.path.dirname(os.path.abspath(args.report)), exist_ok=True)
    with open(args.report, "w", encoding="utf-8") as f:
        json.dump(rep, f, ensure_ascii=False, indent=2)
    print(json.dumps({"status": rep["status"], "pdf": rep["pdf"], "pdf_pages": rep["pdf_pages"],
                      "previews": len(rep["previews"]), "warnings": warnings, "out": args.report},
                     ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
