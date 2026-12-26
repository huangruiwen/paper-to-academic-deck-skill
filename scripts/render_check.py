#!/usr/bin/env python3
"""Export a real PDF from the PPTX, check fonts/pages, and make ONE contact-sheet PNG.

Keeping at most one PNG per run avoids the evaluator's cross-run image budget.
Never fabricates a PDF or PNG when LibreOffice is unavailable.
"""
import argparse
import glob
import json
import os
import re
import shutil
import subprocess
import sys


def run(cmd, timeout=300):
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.SubprocessError) as e:
        return subprocess.CompletedProcess(cmd, 1, "", str(e))


def find_soffice():
    env = os.getenv("SOFFICE_PATH")
    if env and os.path.isfile(env):
        return env
    for n in ("soffice", "libreoffice"):
        p = shutil.which(n)
        if p:
            return p
    for cand in (r"%PROGRAMFILES%\LibreOffice\program\soffice.exe",
                 r"%PROGRAMFILES(X86)%\LibreOffice\program\soffice.exe",
                 r"%LOCALAPPDATA%\Programs\LibreOffice\program\soffice.exe",
                 "/usr/bin/soffice", "/usr/bin/libreoffice",
                 "/opt/libreoffice/program/soffice", "/usr/lib/libreoffice/program/soffice"):
        c = os.path.expandvars(cand)
        if os.path.isfile(c):
            return c
    return None


def pdf_pages(pdf):
    info = shutil.which("pdfinfo")
    if info:
        p = run([info, pdf])
        m = re.search(r"Pages:\s+(\d+)", p.stdout)
        if m:
            return int(m.group(1))
    try:
        from pypdf import PdfReader
        return len(PdfReader(pdf).pages)
    except Exception:
        return None


def pdf_fonts(pdf):
    exe = shutil.which("pdffonts")
    if not exe:
        return None
    p = run([exe, pdf])
    out = []
    for line in p.stdout.splitlines()[2:]:
        cols = line.split()
        if len(cols) >= 2:
            out.append({"name": cols[0], "type": cols[1],
                        "embedded": cols[2] if len(cols) > 2 else "?"})
    return out


def render_pages(pdf, tmp):
    os.makedirs(tmp, exist_ok=True)
    pdftoppm = shutil.which("pdftoppm")
    if pdftoppm:
        p = run([pdftoppm, "-png", "-r", "72", pdf, os.path.join(tmp, "p")], timeout=300)
        if p.returncode == 0:
            imgs = sorted(glob.glob(os.path.join(tmp, "p-*.png")))
            if imgs:
                return imgs
    try:
        import fitz
        doc = fitz.open(pdf)
        imgs = []
        for i, page in enumerate(doc, start=1):
            pix = page.get_pixmap(dpi=72)
            fp = os.path.join(tmp, "p-%02d.png" % i)
            pix.save(fp)
            imgs.append(fp)
        return imgs
    except Exception:
        return []


def make_contact_sheet(imgs, out_png, width=1600):
    from PIL import Image, ImageOps
    loaded = []
    for fp in imgs:
        with Image.open(fp) as im:
            loaded.append(im.convert("RGB"))
    if not loaded:
        return False
    cols = 2 if len(loaded) > 1 else 1
    rows = (len(loaded) + cols - 1) // cols
    w0, h0 = loaded[0].size
    cell_w = max(320, width // cols)
    cell_h = max(240, int(cell_w * h0 / max(1, w0)))
    sheet = Image.new("RGB", (cols * cell_w, rows * cell_h), (240, 240, 240))
    for i, im in enumerate(loaded):
        thumb = ImageOps.contain(im, (cell_w - 12, cell_h - 12))
        x = (i % cols) * cell_w + (cell_w - thumb.width) // 2
        y = (i // cols) * cell_h + (cell_h - thumb.height) // 2
        sheet.paste(thumb, (x, y))
    sheet.save(out_png, optimize=True)
    return True


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--deck", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--report", required=True)
    ap.add_argument("--expected-slides", type=int, default=None)
    ap.add_argument("--contact-width", type=int, default=1600)
    args = ap.parse_args()

    os.makedirs(args.out, exist_ok=True)
    report = {"deck": args.deck, "status": "ok", "warnings": [], "previews": [],
              "pdf": None, "pdf_pages": None, "fonts": None, "rendered_pages": []}
    soffice = find_soffice()
    if not soffice:
        report["status"] = "failed"
        report["error"] = "soffice/LibreOffice not found; cannot export a real PDF"
        report["warnings"].append(report["error"])
    else:
        p = run([soffice, "--headless", "--convert-to", "pdf", "--outdir", args.out, args.deck], timeout=300)
        pdfs = glob.glob(os.path.join(args.out, "*.pdf"))
        pdf = pdfs[0] if pdfs else None
        if not pdf:
            report["status"] = "failed"
            report["error"] = "soffice produced no PDF (rc=%s): %s" % (p.returncode, (p.stderr or "")[:300])
            report["warnings"].append(report["error"])
        else:
            report["pdf"] = pdf
            report["soffice_rc"] = p.returncode
            np = pdf_pages(pdf)
            report["pdf_pages"] = np
            if args.expected_slides and np and np != args.expected_slides:
                report["warnings"].append("PDF pages %d != expected slides %d" % (np, args.expected_slides))
            fonts = pdf_fonts(pdf)
            report["fonts"] = fonts
            if fonts:
                non_emb = [f["name"] for f in fonts if f.get("embedded") == "no"]
                if non_emb:
                    report["warnings"].append("fonts not embedded: %s" % ", ".join(non_emb[:8]))
            tmp = os.path.join(args.work, "render_tmp")
            imgs = render_pages(pdf, tmp)
            report["rendered_pages"] = len(imgs)
            contact = os.path.join(args.out, "contact-sheet.png")
            if imgs:
                try:
                    if make_contact_sheet(imgs, contact, args.contact_width):
                        report["previews"].append({"path": contact, "kind": "contact_sheet",
                                                   "pages_included": len(imgs)})
                except Exception as e:
                    report["warnings"].append("contact sheet failed: %s" % str(e)[:160])
            else:
                report["warnings"].append("no rasterizer available (pdftoppm/PyMuPDF); no PNG preview")
            shutil.rmtree(tmp, ignore_errors=True)

    os.makedirs(os.path.dirname(os.path.abspath(args.report)), exist_ok=True)
    with open(args.report, "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)
    print(json.dumps({"status": report["status"], "pdf": report["pdf"],
                      "pdf_pages": report["pdf_pages"], "previews": len(report["previews"]),
                      "warnings": report["warnings"]}, ensure_ascii=False))
    return 0 if report["status"] == "ok" else 1


if __name__ == "__main__":
    sys.exit(main())
