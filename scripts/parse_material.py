#!/usr/bin/env python3
"""Parse the ACTUAL paper/material into paper.json, the single source of truth
for every quote, figure number, table number and numeric string on the slides.

Pure standard library. External tools (pdftotext, pdftoppm, tesseract) are used
opportunistically when present; a stdlib PDF stream decoder is the last resort.

Usage: python3 parse_material.py <material> -o paper.json [--images-dir DIR]
"""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import zlib

FIG_RE = re.compile(r"(?:^|[\s(])((?:Figure|Fig\.?|Table|Tab\.?|Supplementary\s+(?:Figure|Table)|Fig\.?\s*S)\s*"
                    r"([A-Za-z]?\d+[A-Za-z]?))(?:\s*[\.\):\-–—]\s*|\s+)", re.I)
NUM_RE = re.compile(r"(?<![A-Za-z0-9])[-+−]?\d+(?:[.,]\d+)*\s*(?:%|‰|[μµ°][A-Za-z]*|[A-Za-z]+/[A-Za-z]+)?"
                    r"(?:\s*[±+]\s*\d+(?:[.,]\d+)?)?")
HEAD_RE = re.compile(r"^\s*(?:(\d+(?:\.\d+)*)\s+)?([A-Z][A-Za-z\- ]{2,70})\s*$", re.M)
SCHEMATIC = ("schematic", "illustration", "workflow", "flowchart", "diagram", "overview",
             "conceptual", "architecture", "pipeline", "schematic diagram", "示意图", "流程图")


def warn(warnings, msg):
    warnings.append(msg)


def from_pdftotext(path, warnings):
    exe = shutil.which("pdftotext")
    if not exe:
        return None
    try:
        p = subprocess.run([exe, "-layout", path, "-"], capture_output=True, timeout=180)
        txt = (p.stdout or b"").decode("utf-8", "replace")
        if len(txt.strip()) < 40:
            warn(warnings, "pdftotext produced almost no text; PDF may be scanned")
            return None
        return [t for t in txt.split("\f") if t.strip()]
    except Exception as e:
        warn(warnings, "pdftotext failed: %s" % e)
        return None


def pdf_escape_decode(s):
    out = bytearray()
    i = 0
    while i < len(s):
        c = s[i]
        if c == "\\" and i + 1 < len(s):
            n = s[i + 1]
            mapping = {"n": b"\n", "r": b"\r", "t": b"\t", "b": b"\b", "f": b"\f",
                       "(": b"(", ")": b")", "\\": b"\\"}
            if n in mapping:
                out += mapping[n]; i += 2; continue
            m = re.match(r"\\([0-7]{1,3})", s[i:])
            if m:
                out.append(int(m.group(1), 8) & 0xFF); i += 1 + len(m.group(1)); continue
            out += n.encode("utf-8", "replace"); i += 2; continue
        out += c.encode("utf-8", "replace"); i += 1
    return out.decode("utf-8", "replace")


def from_pdf_streams(path, warnings):
    """Very small stdlib-only text extraction: FlateDecode streams, BT..ET,
    (..) Tj and [..] TJ operators. Honest about approximate page boundaries."""
    try:
        data = open(path, "rb").read()
    except Exception as e:
        warn(warnings, "cannot read PDF: %s" % e)
        return []
    streams = []
    for m in re.finditer(rb"stream\r?\n([\s\S]*?)\r?\nendstream", data):
        raw = m.group(1)
        try:
            body = zlib.decompress(raw)
        except Exception:
            body = raw
        if b"BT" not in body or (b"Tj" not in body and b"TJ" not in body):
            continue
        try:
            s = body.decode("latin-1")
        except Exception:
            continue
        chunks = []
        for bt in re.findall(r"BT([\s\S]*?)ET", s):
            for lit in re.findall(r"\(((?:\\.|[^\\)])*)\)\s*Tj|\[((?:[^\]]|\](?!\s*TJ))*)\]\s*TJ", bt):
                if lit[0]:
                    chunks.append(pdf_escape_decode(lit[0]))
                else:
                    chunks.extend(pdf_escape_decode(x) for x in re.findall(r"\(((?:\\.|[^\\)])*)\)", lit[1]))
            chunks.append("\n")
        if chunks:
            streams.append("".join(chunks))
    if streams:
        warn(warnings, "used stdlib PDF stream decoder; page boundaries are approximate, prefer pdftotext/pdftoppm+OCR")
    else:
        warn(warnings, "no text layer extracted from PDF; use the provided pdf-render/ocr tools")
    return streams


def from_text(path, warnings):
    raw = open(path, "r", encoding="utf-8-sig", errors="replace").read()
    return [p for p in raw.split("\f") if p.strip()] or [raw]


def collect(path, warnings):
    ext = os.path.splitext(path)[1].lower()
    if ext == ".pdf":
        pages = from_pdftotext(path, warnings)
        if not pages:
            pages = from_pdf_streams(path, warnings)
        kind = "pdf"
    else:
        try:
            pages = from_text(path, warnings)
            kind = ext.lstrip(".") or "text"
        except Exception as e:
            warn(warnings, "material unreadable: %s" % e)
            pages, kind = [], "unknown"
    return pages, kind


def analyse(pages):
    full = "\n".join(pages)
    figures, tables = [], []
    for pi, text in enumerate(pages, start=1):
        for m in FIG_RE.finditer(text):
            label, num = m.group(1), m.group(2)
            tail = text[m.end():m.end() + 700]
            cap = re.split(r"\n\s*\n|(?=^\s*(?:Figure|Fig\.?|Table)\s+\d)", tail, maxsplit=1, flags=re.M | re.I)[0]
            cap = re.sub(r"\s+", " ", cap).strip()[:600]
            rec = {"label": label.strip(), "number": num, "page": pi, "caption": cap,
                   "is_table": bool(re.match(r"(?i)^\s*(table|tab\.)", label)),
                   "kind_hint": "schematic" if any(k in cap.lower() for k in SCHEMATIC) else "unknown"}
            (tables if rec["is_table"] else figures).append(rec)
    sections = []
    for m in HEAD_RE.finditer(full):
        name = m.group(2).strip()
        if name.lower() in ("abstract", "introduction", "methods", "methodology", "materials and methods",
                            "results", "discussion", "conclusion", "conclusions", "references", "limitations"):
            sections.append({"number": m.group(1), "name": name,
                             "char_offset": m.start()})
    numbers = []
    seen = set()
    for m in NUM_RE.finditer(full):
        v = m.group(0).strip()
        if v and v not in seen and len(v) > 0:
            seen.add(v); numbers.append(v)
        if len(numbers) >= 4000:
            break
    return {"figures": figures, "tables": tables, "sections": sections,
            "numbers": numbers, "raw_text": full}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("material")
    ap.add_argument("-o", "--out", required=True)
    ap.add_argument("--images-dir", default=None)
    args = ap.parse_args()
    warnings = []
    if not os.path.isfile(args.material):
        print(json.dumps({"error": "material not found: %s" % args.material}))
        return 2
    pages, kind = collect(args.material, warnings)
    a = analyse(pages)
    doc = {"schema": "paper2deck/paper-v2", "source": os.path.abspath(args.material), "kind": kind,
           "n_pages": len(pages), "pages": [{"page": i + 1, "text": t} for i, t in enumerate(pages)],
           "title": (re.search(r"^\s*(.{10,160})\s*$", pages[0], re.M).group(1).strip()
                     if pages and re.search(r"^\s*(.{10,160})\s*$", pages[0], re.M) else None),
           "warnings": warnings, "extracted_images": []}
    doc.update(a)
    if args.images_dir:
        os.makedirs(args.images_dir, exist_ok=True)
        # Opportunistic embedded-image dump; never fabricate captions for them.
        try:
            raw = open(args.material, "rb").read() if kind == "pdf" else b""
            n = 0
            for m in re.finditer(rb"/Subtype\s*/Image[\s\S]{0,400}?stream\r?\n([\s\S]*?)\r?\nendstream", raw):
                blob = m.group(1)
                try:
                    blob = zlib.decompress(blob)
                except Exception:
                    pass
                if blob[:8] == b"\x89PNG\r\n\x1a\n" or blob[:2] == b"\xff\xd8":
                    ext = "png" if blob[:8] == b"\x89PNG\r\n\x1a\n" else "jpg"
                    n += 1
                    fn = os.path.join(args.images_dir, "embedded_%02d.%s" % (n, ext))
                    open(fn, "wb").write(blob)
                    doc["extracted_images"].append({"file": fn, "note": "unlabelled embedded image; locator must be confirmed in the paper"})
            if n == 0:
                warnings.append("no self-contained embedded raster images extracted")
        except Exception as e:
            warnings.append("embedded image extraction failed: %s" % e)
    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(doc, f, ensure_ascii=False, indent=2)
    print(json.dumps({"source": doc["source"], "kind": kind, "n_pages": doc["n_pages"],
                      "figures": len(doc["figures"]), "tables": len(doc["tables"]),
                      "sections": len(doc["sections"]), "numbers": len(doc["numbers"]),
                      "warnings": warnings, "out": args.out}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
