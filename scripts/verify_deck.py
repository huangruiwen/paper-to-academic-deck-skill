#!/usr/bin/env python3
"""Independent read-back verification of the generated editable PPTX."""
import argparse
import json
import os
import re
import sys
import zipfile


def norm(s):
    return re.sub(r"\s+", " ", (s or "")).strip().lower()


def ngrams(s, n=8):
    s = norm(s)
    return set(s[i:i + n] for i in range(max(0, len(s) - n + 1)))


def read_pptx(path):
    from pptx import Presentation
    prs = Presentation(path)
    out = []
    for slide in prs.slides:
        texts = []
        for sh in slide.shapes:
            if sh.has_text_frame:
                texts.append(sh.text_frame.text or "")
            if sh.has_table:
                for row in sh.table.rows:
                    texts.extend(c.text or "" for c in row.cells)
        notes = ""
        try:
            notes = slide.notes_slide.notes_text_frame.text or ""
        except Exception:
            pass
        out.append({"text": "\n".join(texts), "notes": notes,
                    "layout": slide.slide_layout.name,
                    "n_shapes": len(slide.shapes)})
    return out, [l.name for l in prs.slide_layouts]


def read_zip(path):
    with zipfile.ZipFile(path) as z:
        names = sorted((n for n in z.namelist() if re.match(r"ppt/slides/slide\d+\.xml$", n)),
                       key=lambda s: int(re.search(r"(\d+)", s).group(1)))
        out = []
        for n in names:
            xml = z.read(n).decode("utf-8", "ignore")
            texts = [re.sub(r"<[^>]+>", "", m) for m in re.findall(r"<a:t>(.*?)</a:t>", xml, re.S)]
            num = re.search(r"(\d+)", n).group(1)
            nn = "ppt/notesSlides/notesSlide%s.xml" % num
            notes = ""
            if nn in z.namelist():
                nxml = z.read(nn).decode("utf-8", "ignore")
                notes = " ".join(re.sub(r"<[^>]+>", "", m) for m in re.findall(r"<a:t>(.*?)</a:t>", nxml, re.S))
            out.append({"text": "\n".join(texts), "notes": notes, "layout": None, "n_shapes": None})
        return out, []


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("model")
    ap.add_argument("deck")
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    with open(args.model, "r", encoding="utf-8-sig") as f:
        model = json.load(f)
    slides = model.get("slides") or []
    try:
        actual, layouts = read_pptx(args.deck)
        engine = "python-pptx"
    except Exception as e:
        try:
            actual, layouts = read_zip(args.deck)
            engine = "zipfile"
        except Exception as e2:
            report = {"status": "fail", "engine": None, "checks": [],
                      "failures": 1, "errors": ["unreadable pptx: %s / %s" % (e, e2)]}
            with open(args.out, "w", encoding="utf-8") as f:
                json.dump(report, f, ensure_ascii=False, indent=2)
            print(json.dumps(report, ensure_ascii=False))
            return 1

    checks, failures = [], 0

    def chk(name, ok, detail=""):
        nonlocal failures
        if not ok:
            failures += 1
        checks.append({"check": name, "pass": bool(ok), "detail": detail})

    chk("native_pptx_zip", zipfile.is_zipfile(args.deck), "engine=%s" % engine)
    chk("slide_count", len(actual) == len(slides),
        "actual=%d expected=%d" % (len(actual), len(slides)))
    for i, (s, a) in enumerate(zip(slides, actual), start=1):
        body = norm(a["text"])
        notes = norm(a["notes"])
        ctx = "slide %d" % i
        chk(ctx + ".title", norm(s.get("title", ""))[:60] in body, s.get("title", "")[:80])
        chk(ctx + ".claim", norm(s.get("claim", ""))[:60] in body, s.get("claim", "")[:80])
        ev = s.get("claim_evidence") or {}
        loc = norm(ev.get("locator", ""))
        chk(ctx + ".notes_source", bool(loc) and loc in notes, ev.get("locator", ""))
        quote = norm(ev.get("quote", ""))
        chk(ctx + ".notes_quote", (not quote) or quote[:60] in notes, quote[:80])
        page_text = " ".join([s.get("title", ""), s.get("claim", "")] +
                             [c.get("text", "") for c in (s.get("claims") or [])])
        # Evidence block / Q&A are required provenance, not prose repetition.
        prose_notes = "\n".join(ln for ln in a["notes"].splitlines()
                                if not ln.startswith("Evidence:") and not ln.startswith("Q:") and not ln.startswith("A:"))
        pg = ngrams(page_text)
        nt = ngrams(prose_notes)
        overlap = len(pg & nt) / max(1, len(pg)) if pg else 0
        chk(ctx + ".notes_not_repetitive", overlap <= 0.45, "overlap=%.2f" % overlap)
        for q in (s.get("qa") or []):
            if isinstance(q, dict) and q.get("question"):
                chk(ctx + ".qa_present", norm(q["question"])[:40] in notes, q["question"][:70])

    report = {"status": "pass" if failures == 0 else "fail",
              "engine": engine, "n_checks": len(checks), "failures": failures,
              "layouts": layouts, "checks": checks}
    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)
    print(json.dumps({"status": report["status"], "n_checks": len(checks),
                      "failures": failures, "out": args.out}, ensure_ascii=False))
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
