#!/usr/bin/env python3
"""Gate the deck model BEFORE building: one claim per page, verbatim evidence,
real figure/table numbers, honest notes, density and slide-count limits.

Usage: python3 check_model.py deck-model.json [--paper paper.json] [--case case.json] --out model-check.json
"""
import argparse
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from decklib import norm, compose_notes, bullet_lines  # noqa: E402

ROLES = {"title", "opening", "question", "gap", "method", "evidence", "result",
         "conclusion", "limitation", "transition", "closing", "qa", "summary"}
STRENGTHS = {"strong", "moderate", "weak"}
FIGREF = re.compile(r"(?i)\b(?:fig(?:ure)?\.?|table|tab\.?|suppl(?:ementary)?\.?\s*(?:fig|table))[\s\.]*([A-Za-z]?\d+[A-Za-z]?)")
NUMTOK = re.compile(r"(?<![A-Za-z0-9])[-+−]?\d+(?:[.,]\d+)*\s*(?:%|[μµ°][A-Za-z]*|[A-Za-z]+/[A-Za-z]+)?")


def load(p):
    if p and os.path.isfile(p):
        try:
            return json.load(open(p, "r", encoding="utf-8-sig"))
        except Exception:
            return {}
    return {}


def slide_limit(case, model):
    for src in (case, case.get("constraints") or {}, case.get("task") or {}, model):
        if not isinstance(src, dict):
            continue
        for k in ("max_slides", "slide_limit", "slides_max", "max_pages", "page_limit"):
            v = src.get(k)
            if isinstance(v, (int, float)) and 0 < v < 200:
                return int(v)
            if isinstance(v, str) and v.isdigit():
                return int(v)
    return None


def overlap(a, b):
    ta = set(re.findall(r"[\w\u4e00-\u9fff]+", norm(a)))
    tb = set(re.findall(r"[\w\u4e00-\u9fff]+", norm(b)))
    if not ta or not tb:
        return 0.0
    return len(ta & tb) / float(min(len(ta), len(tb)))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("model")
    ap.add_argument("--paper", default=None)
    ap.add_argument("--case", default=None)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    model, paper, case = load(args.model), load(args.paper), load(args.case)
    pages = model.get("slides") or []
    errors, warnings = [], []
    raw = norm(paper.get("raw_text") or "")
    known = set()
    for key in ("figures", "tables"):
        for f in paper.get(key) or []:
            known.add(str(f.get("number") or "").lower())
            known.add(norm(f.get("label")))
    numbers = set(norm(x) for x in (paper.get("numbers") or []))

    limit = slide_limit(case, model)
    if not pages:
        errors.append("deck model has no slides")
    if limit and len(pages) > limit:
        errors.append("slide count %d exceeds case limit %d" % (len(pages), limit))
    if len(pages) < 4:
        warnings.append("fewer than 4 slides: the paper's main narrative is unlikely to be covered")
    roles = set()
    for i, p in enumerate(pages, start=1):
        sid = p.get("id") or "S%d" % i
        where = "slide %d (%s)" % (i, sid)
        role = str(p.get("role") or "").lower()
        roles.add(role)
        if role not in ROLES:
            warnings.append("%s: unknown role '%s'" % (where, role))
        if not (p.get("title") or "").strip():
            errors.append("%s: missing title" % where)
        if not (p.get("claim") or "").strip():
            errors.append("%s: missing single-sentence claim" % where)
        st = p.get("evidence_strength")
        if st and st not in STRENGTHS:
            errors.append("%s: bad evidence_strength '%s'" % (where, st))
        ce = p.get("claim_evidence") or {}
        q, loc = ce.get("quote"), ce.get("locator")
        if not loc:
            errors.append("%s: claim_evidence.locator missing (no paper traceability)" % where)
        if not q:
            errors.append("%s: claim_evidence.quote missing" % where)
        elif raw and norm(q) not in raw:
            errors.append("%s: evidence quote is not verbatim in the source: %s" % (where, str(q)[:70]))
        if loc:
            for m in FIGREF.finditer(str(loc)):
                num = m.group(1).lower()
                if raw and num not in known and norm(m.group(0)) not in raw:
                    errors.append("%s: locator cites %s which is not in the paper's caption list" % (where, m.group(0)))
        # verbatim numbers on the page
        page_text = " ".join([str(p.get("claim") or ""), str(p.get("title") or "")] +
                            [str(c.get("text") if isinstance(c, dict) else c) for c in (p.get("claims") or [])] +
                            [str(x) for row in ((p.get("table") or {}).get("rows") or []) for x in row])
        if numbers:
            for m in NUMTOK.finditer(page_text):
                tok = norm(m.group(0))
                if len(tok) > 1 and tok not in numbers:
                    warnings.append("%s: numeric token '%s' not found verbatim in paper numbers" % (where, m.group(0)))
        bl = bullet_lines(p)
        if len(bl) > 7:
            errors.append("%s: %d bullets exceeds the density budget (max 7 incl. source line)" % (where, len(bl)))
        for t, _ in bl:
            if len(str(t)) > 110:
                warnings.append("%s: long bullet (%d chars) may overflow the layout: %s" % (where, len(str(t)), str(t)[:50]))
        notes = compose_notes(p)
        # Evidence bookkeeping lines in notes are intentional, not narration.
        narrated = "\n".join(l for l in notes.split("\n")
                             if not l.startswith(("Verbatim evidence quote:", "Primary locator:", "Q:", "A:")))
        if not narrated.strip():
            errors.append("%s: speaker notes missing (narration, not just evidence bookkeeping)" % where)
        elif overlap(narrated, (p.get("claim") or "") + " " + (p.get("title") or "")) > 0.75:
            errors.append("%s: notes merely repeat the page claim/title" % where)
        for a in p.get("assets") or []:
            if isinstance(a, dict) and a.get("kind") == "schematic" and role in ("evidence", "result") \
                    and p.get("evidence_strength") == "strong":
                warnings.append("%s: a schematic is used as strong quantitative evidence" % where)
    for needed in ("question", "method", "evidence", "conclusion"):
        if needed not in roles:
            warnings.append("narrative arc may be incomplete: no '%s' slide" % needed)

    doc = {"schema": "paper2deck/model-check-v2", "model": args.model, "paper": args.paper,
           "case": args.case, "n_slides": len(pages), "slide_limit": limit,
           "status": "fail" if errors else "pass", "errors": errors, "warnings": warnings,
           "n_errors": len(errors), "n_warnings": len(warnings)}
    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(doc, f, ensure_ascii=False, indent=2)
    print(json.dumps({"status": doc["status"], "errors": errors[:8], "n_warnings": len(warnings),
                      "out": args.out}, ensure_ascii=False))
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
