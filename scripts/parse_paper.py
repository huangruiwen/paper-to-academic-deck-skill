#!/usr/bin/env python3
"""Parse a paper PDF or text file into a locatable evidence index (paper.json).

Never fabricates content: every caption, number, quote and page is taken verbatim
from the real source. Falls back across PDF libraries and OCR, and records limits.
"""
import argparse
import bisect
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys

FIG_RE = re.compile(r"^\s*(?:Fig(?:ure)?\.?\s*|图\s*)(\d+)\s*[.:：\-–—]?\s*([^\n]{3,400})", re.I | re.M)
TBL_RE = re.compile(r"^\s*(?:Table\s*|表\s*)(\d+)\s*[.:：\-–—]?\s*([^\n]{3,400})", re.I | re.M)
FIG_REF_RE = re.compile(r"\b(?:Fig(?:ure)?\.?|图)\s*(\d+)\b", re.I)
TBL_REF_RE = re.compile(r"\b(?:Table|表)\s*(\d+)\b", re.I)
SEC_RE = re.compile(r"^\s*((?:\d+(?:\.\d+)*\.?\s+)?(?:Abstract|Introduction|Related Work|Background|Method(?:s|ology)?|Approach|Experiment(?:s|al)?|Results?|Discussion|Limitations?|Conclusion(?:s)?|References|Acknowledg\w*|Appendix|摘要|引言|方法|实验|结果|讨论|结论|局限))[^\n]{0,120}", re.I | re.M)
NUM_RE = re.compile(
    r"(?<![A-Za-z0-9])(?:[+-]?\d+(?:[.,]\d+)?(?:\s*[×x]\s*10\^?[-+]?\d+)?|±\s*\d+(?:[.,]\d+)?)"
    r"(?:\s*(?:%|％|pp|bps|dB|Hz|kHz|MHz|GHz|ms|s|min|h|hr|hrs|hours?|days?|cm|mm|m|km|um|µm|kg|g|mg|mL|L|K|°C|fold|x|×|个|页|次|倍|个百分点|±\s*\d+(?:[.,]\d+)?))?",
    re.I,
)
EQU_RE = re.compile(r"^\s*(?:\$\$?[^\n]{4,200}\$\$?|[^\n]{0,80}[=≈≤≥]\s*[^\n]{4,160})", re.M)


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for c in iter(lambda: f.read(1 << 16), b""):
            h.update(c)
    return h.hexdigest()


def run(cmd, timeout=120):
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.SubprocessError) as e:
        return subprocess.CompletedProcess(cmd, 1, "", str(e))


def pdf_pages_via_fitz(path, warnings):
    import fitz  # PyMuPDF
    doc = fitz.open(path)
    if doc.needs_pass:
        if not doc.authenticate(""):
            warnings.append("PDF is encrypted and cannot be opened with empty password")
            return None, True, "fitz"
    pages = []
    for i, p in enumerate(doc, start=1):
        pages.append({"page": i, "text": p.get_text("text") or ""})
    return pages, False, "fitz"


def pdf_pages_via_pypdf(path, warnings):
    from pypdf import PdfReader
    reader = PdfReader(path)
    if reader.is_encrypted:
        try:
            reader.decrypt("")
        except Exception:
            warnings.append("PDF is encrypted and cannot be decrypted with empty password")
            return None, True, "pypdf"
    pages = []
    for i, p in enumerate(reader.pages, start=1):
        try:
            pages.append({"page": i, "text": p.extract_text() or ""})
        except Exception as e:
            warnings.append("page %d text extraction error: %s" % (i, str(e)[:120]))
            pages.append({"page": i, "text": ""})
    return pages, False, "pypdf"


def pdf_pages_via_pdfplumber(path, warnings):
    import pdfplumber
    pages = []
    with pdfplumber.open(path) as pdf:
        for i, p in enumerate(pdf.pages, start=1):
            pages.append({"page": i, "text": p.extract_text() or ""})
    return pages, False, "pdfplumber"


def pdf_pages_via_pdftotext(path, warnings):
    exe = shutil.which("pdftotext")
    if not exe:
        return None, False, None
    p = run([exe, "-layout", path, "-"])
    if p.returncode != 0:
        warnings.append("pdftotext failed: %s" % p.stderr[:200])
        return None, False, "pdftotext"
    chunks = p.stdout.split("\f")
    if chunks and not chunks[-1].strip():
        chunks.pop()
    return [{"page": i, "text": t} for i, t in enumerate(chunks, start=1)], False, "pdftotext"


def ocr_pdf(path, warnings):
    pdftoppm = shutil.which("pdftoppm")
    tesseract = shutil.which("tesseract")
    if not (pdftoppm and tesseract):
        warnings.append("empty text layer and OCR tools unavailable (need pdftoppm + tesseract)")
        return []
    tmp = path + ".ocr_tmp"
    os.makedirs(tmp, exist_ok=True)
    p = run([pdftoppm, "-png", "-r", "180", path, os.path.join(tmp, "p")], timeout=300)
    pages = []
    for img in sorted(f for f in os.listdir(tmp) if f.endswith(".png")):
        n = re.search(r"(\d+)", img)
        r = run([tesseract, os.path.join(tmp, img), "stdout"], timeout=120)
        pages.append({"page": int(n.group(1)) if n else len(pages) + 1, "text": r.stdout or ""})
    shutil.rmtree(tmp, ignore_errors=True)
    if p.returncode != 0 and not pages:
        warnings.append("OCR rendering failed: %s" % p.stderr[:200])
    return pages


def extract_embedded_images(pdf_path, images_dir):
    if not images_dir:
        return []
    try:
        import fitz
    except ImportError:
        return []
    os.makedirs(images_dir, exist_ok=True)
    doc = fitz.open(pdf_path)
    out = []
    for pi, page in enumerate(doc, start=1):
        for j, info in enumerate(page.get_images(full=True)):
            xref = info[0]
            try:
                data = doc.extract_image(xref)
                ext = data.get("ext", "png")
                name = "p%02d_img%02d.%s" % (pi, j + 1, ext)
                fp = os.path.join(images_dir, name)
                with open(fp, "wb") as f:
                    f.write(data["image"])
                out.append({"page": pi, "path": fp, "width": data.get("width"),
                            "height": data.get("height"), "ext": ext})
            except Exception:
                continue
    return out


def analyze(pages, source, engine, warnings, encrypted=False, ocr=False, images=None):
    offsets = []
    pos = 0
    parts = []
    for p in pages:
        offsets.append(pos)
        parts.append(p["text"])
        pos += len(p["text"]) + 1
    full_text = "\n".join(parts)

    def page_of(idx):
        return bisect.bisect_right(offsets, idx)

    lines = [ln.strip() for ln in full_text.splitlines() if ln.strip()]

    sections = []
    for ln in lines:
        m = SEC_RE.search(ln)
        if m and len(ln) < 160:
            sections.append({"heading": m.group(1).strip(), "line": ln[:200], "page": None})

    figures = []
    for m in FIG_RE.finditer(full_text):
        num = int(m.group(1))
        caption = re.sub(r"\s+", " ", m.group(2)).strip()
        page = page_of(m.start())
        kind = "schematic" if re.search(r"schematic|illustration|conceptual|diagram|流程图|示意图", caption, re.I) else "figure"
        figures.append({"number": num, "id": "Fig. %d" % num, "caption": caption,
                        "page": page, "kind": kind})
    tables = []
    for m in TBL_RE.finditer(full_text):
        num = int(m.group(1))
        caption = re.sub(r"\s+", " ", m.group(2)).strip()
        page = page_of(m.start())
        tables.append({"number": num, "id": "Table %d" % num, "caption": caption, "page": page})

    numbers = []
    seen = set()
    for p in pages:
        for m in NUM_RE.finditer(p["text"]):
            disp = re.sub(r"\s+", " ", m.group(0)).strip()
            if disp in seen:
                continue
            seen.add(disp)
            lo = max(0, m.start() - 70)
            hi = min(len(p["text"]), m.end() + 70)
            numbers.append({"display": disp, "page": p["page"],
                            "context": re.sub(r"\s+", " ", p["text"][lo:hi]).strip()})
    equations = []
    for p in pages:
        for m in EQU_RE.finditer(p["text"]):
            eq = re.sub(r"\s+", " ", m.group(0)).strip()
            if len(eq) > 8:
                equations.append({"text": eq[:220], "page": p["page"]})

    return {
        "source": source,
        "sha256": sha256(source) if os.path.isfile(source) else None,
        "engine": engine,
        "encrypted": encrypted,
        "ocr": ocr,
        "n_pages": len(pages),
        "title": lines[0][:220] if lines else None,
        "pages": pages,
        "full_text": full_text,
        "sections": sections,
        "figures": figures,
        "tables": tables,
        "figure_refs": sorted(set(int(x) for x in FIG_REF_RE.findall(full_text))),
        "table_refs": sorted(set(int(x) for x in TBL_REF_RE.findall(full_text))),
        "numbers": numbers,
        "equations": equations[:100],
        "embedded_images": images or [],
        "warnings": warnings,
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("source")
    ap.add_argument("-o", "--out", required=True)
    ap.add_argument("--images-dir", default=None)
    args = ap.parse_args()
    warnings = []
    src = args.source
    if not os.path.isfile(src):
        print(json.dumps({"status": "error", "error": "source not found: %s" % src}, ensure_ascii=False))
        return 2
    ext = os.path.splitext(src)[1].lower()
    pages, encrypted, engine, ocr, images = [], False, None, False, []

    if ext == ".pdf":
        for fn in (pdf_pages_via_fitz, pdf_pages_via_pdfplumber, pdf_pages_via_pypdf, pdf_pages_via_pdftotext):
            try:
                pages, encrypted, engine = fn(src, warnings)
                if encrypted or pages:
                    break
            except ImportError:
                continue
            except Exception as e:
                warnings.append("%s failed: %s" % (fn.__name__, str(e)[:160]))
        if not encrypted and (not pages or sum(len(p["text"].strip()) for p in pages) < 40):
            ocr_pages = ocr_pdf(src, warnings)
            if ocr_pages:
                pages, engine, ocr = ocr_pages, (engine or "") + "+ocr", True
        if not encrypted:
            images = extract_embedded_images(src, args.images_dir)
    elif ext in (".md", ".txt", ".tex", ".csv", ".json"):
        with open(src, "r", encoding="utf-8-sig", errors="replace") as f:
            text = f.read()
        pages = [{"page": 1, "text": text}]
        engine = "text"
    else:
        warnings.append("unsupported material extension %s; try pdftotext or convert to text" % ext)
        with open(src, "rb") as f:
            head = f.read(4096)
        try:
            pages = [{"page": 1, "text": head.decode("utf-8")}]
            engine = "raw-bytes-decoded"
        except UnicodeDecodeError:
            pages = [{"page": 1, "text": ""}]
        warnings.append("only first 4096 bytes inspected; full material unreadable")

    if not pages or sum(len(p["text"].strip()) for p in pages) < 30:
        warnings.append("no usable text layer in source; writing empty index rather than fabricating content")

    paper = analyze(pages, src, engine, warnings, encrypted, ocr, images)
    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(paper, f, ensure_ascii=False, indent=2)
    print(json.dumps({
        "status": "ok", "engine": paper["engine"], "pages": paper["n_pages"],
        "figures": len(paper["figures"]), "tables": len(paper["tables"]),
        "numbers": len(paper["numbers"]), "encrypted": encrypted, "ocr": ocr,
        "warnings": warnings, "out": args.out,
    }, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
