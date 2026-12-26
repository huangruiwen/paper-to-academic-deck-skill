#!/usr/bin/env python3
"""Validate a deck model against paper.json and the case brief before building."""
import argparse
import json
import os
import re
import sys

ROLES = {"title", "question", "gap", "method", "evidence", "synthesis", "limitations", "closing"}
STRENGTHS = {"strong", "moderate", "weak"}
KINDS = {"figure", "table", "section", "number", "equation", "schematic"}
FIG_RE = re.compile(r"\b(?:Fig(?:ure)?\.?|图)\s*(\d+)\b", re.I)
TBL_RE = re.compile(r"\b(?:Table|表)\s*(\d+)\b", re.I)


def load(path):
    if path and os.path.isfile(path):
        try:
            with open(path, "r", encoding="utf-8-sig") as f:
                return json.load(f)
        except (OSError, ValueError):
            return None
    return None


def norm(s):
    return re.sub(r"\s+", " ", (s or "")).strip().lower()


def ngrams(s, n=8):
    s = norm(s)
    return set(s[i:i + n] for i in range(max(0, len(s) - n + 1)))


def check_evidence(ev, paper, errors, warnings, ctx):
    if not isinstance(ev, dict):
        errors.append("%s: evidence is not an object" % ctx)
        return
    for k in ("locator", "source", "quote", "kind"):
        if not isinstance(ev.get(k), str) or not ev[k].strip():
            errors.append("%s: missing evidence.%s" % (ctx, k))
    if ev.get("kind") not in KINDS:
        errors.append("%s: unknown evidence.kind %r" % (ctx, ev.get("kind")))
    quote = norm(ev.get("quote", ""))
    full = norm(paper.get("full_text", "")) if paper else ""
    if paper and len(full) > 100 and len(quote) >= 10 and quote not in full:
        errors.append("%s: quote not found verbatim in paper: %s" % (ctx, ev["quote"][:90]))
    locator = ev.get("locator", "") or ""
    if paper:
        for n in FIG_RE.findall(locator):
            if paper.get("figures") and int(n) not in {f["number"] for f in paper["figures"]}:
                errors.append("%s: Fig. %s in locator not in paper figure captions" % (ctx, n))
        for n in TBL_RE.findall(locator):
            if paper.get("tables") and int(n) not in {t["number"] for t in paper["tables"]}:
                errors.append("%s: Table %s in locator not in paper table captions" % (ctx, n))
        if re.search(r"\bp\.\s*\d+", locator, re.I):
            pnum = int(re.search(r"\bp\.\s*(\d+)", locator, re.I).group(1))
            if paper.get("n_pages") and pnum > paper["n_pages"]:
                errors.append("%s: locator page %d exceeds paper pages %s" % (ctx, pnum, paper["n_pages"]))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("model")
    ap.add_argument("--paper", default=None)
    ap.add_argument("--brief", default=None)
    ap.add_argument("--policy", default=None)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    model = load(args.model)
    paper = load(args.paper)
    brief = load(args.brief)
    policy = load(args.policy) or {}
    errors, warnings = [], []
    if not isinstance(model, dict):
        errors.append("model is not a JSON object")
    else:
        for k in ("title", "goal", "audience", "narrative_arc", "slides"):
            if not model.get(k):
                warnings.append("missing top-level field: %s" % k)
        if isinstance(model.get("narrative_arc"), list) and len(model["narrative_arc"]) < 3:
            warnings.append("narrative_arc has fewer than 3 beats")
        slides = model.get("slides") or []
        if not isinstance(slides, list) or len(slides) < 2:
            errors.append("slides must be a list with at least 2 slides")
            slides = []
        max_slides = None
        if isinstance(brief, dict):
            max_slides = (brief.get("constraints") or {}).get("max_slides")
        if max_slides and len(slides) > int(max_slides):
            errors.append("slide count %d exceeds limit %s" % (len(slides), max_slides))
        paper_numbers = {norm(n["display"]) for n in (paper or {}).get("numbers", [])}
        fig_nums = {f["number"] for f in (paper or {}).get("figures", [])}
        tbl_nums = {t["number"] for t in (paper or {}).get("tables", [])}
        fig_kinds = {f["number"]: f["kind"] for f in (paper or {}).get("figures", [])}
        threshold = policy.get("notes_max_ngram_overlap", 0.35)
        max_bullets = policy.get("max_bullets_per_slide", 4)

        for i, s in enumerate(slides, start=1):
            ctx = "slide %d" % i
            if not isinstance(s, dict):
                errors.append("%s: not an object" % ctx)
                continue
            if s.get("role") not in ROLES:
                errors.append("%s: invalid role %r" % (ctx, s.get("role")))
            for k in ("title", "claim", "notes"):
                if not isinstance(s.get(k), str) or not s[k].strip():
                    errors.append("%s: missing %s" % (ctx, k))
            if s.get("evidence_strength") not in STRENGTHS:
                errors.append("%s: evidence_strength must be strong/moderate/weak" % ctx)
            check_evidence(s.get("claim_evidence"), paper, errors, warnings, ctx + " claim_evidence")
            claims = s.get("claims") or []
            if not isinstance(claims, list):
                errors.append("%s: claims is not a list" % ctx)
                claims = []
            if len(claims) > max_bullets:
                warnings.append("%s: %d claims exceeds recommended %d" % (ctx, len(claims), max_bullets))
            page_texts = [s.get("title", ""), s.get("claim", "")]
            for j, c in enumerate(claims, start=1):
                if not isinstance(c, dict) or not c.get("text"):
                    errors.append("%s claims[%d]: missing text" % (ctx, j))
                    continue
                page_texts.append(c["text"])
                if c.get("display") and paper_numbers and norm(c["display"]) not in paper_numbers:
                    warnings.append("%s claims[%d]: display %r not in extracted paper numbers" % (ctx, j, c["display"]))
                check_evidence(c.get("evidence"), paper, errors, warnings, "%s claims[%d]" % (ctx, j))
            # Figure/table references anywhere in slide text must exist in paper captions
            blob = " ".join(str(x) for x in page_texts) + " " + str(s.get("claim_evidence", {}).get("locator", ""))
            for n in FIG_RE.findall(blob):
                if fig_nums and int(n) not in fig_nums:
                    errors.append("%s: referenced Fig. %s not in paper captions" % (ctx, n))
                if fig_kinds.get(int(n)) == "schematic" and s.get("evidence_strength") == "strong":
                    errors.append("%s: schematic Fig. %s cannot support strong evidence" % (ctx, n))
            for n in TBL_RE.findall(blob):
                if tbl_nums and int(n) not in tbl_nums:
                    errors.append("%s: referenced Table %s not in paper captions" % (ctx, n))
            # Notes non-repetition check
            page_ngrams = ngrams(" ".join(page_texts))
            note_ngrams = ngrams(s.get("notes", ""))
            if page_ngrams and note_ngrams:
                overlap = len(page_ngrams & note_ngrams) / max(1, len(page_ngrams))
                if overlap > threshold:
                    warnings.append("%s: notes repeat %.0f%% of page text; rewrite as delivery/condition/Q&A" % (ctx, overlap * 100))
        roles = {s.get("role") for s in slides if isinstance(s, dict)}
        for must in ("question", "method", "evidence", "synthesis", "limitations"):
            if must not in roles and len(slides) >= 5:
                warnings.append("missing main-narrative role: %s" % must)

    report = {"status": "fail" if errors else ("warn" if warnings else "pass"),
              "n_errors": len(errors), "n_warnings": len(warnings),
              "errors": errors[:80], "warnings": warnings[:80],
              "n_slides": len(model.get("slides") or []) if isinstance(model, dict) else 0}
    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)
    print(json.dumps(report, ensure_ascii=False))
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
