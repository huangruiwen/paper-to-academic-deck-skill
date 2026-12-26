#!/usr/bin/env python3
"""Source-preserving local edits on a starting deck, with change records."""
import argparse
import json
import os
import sys


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--start", required=True)
    ap.add_argument("--plan", required=True)
    ap.add_argument("-o", "--out", required=True)
    ap.add_argument("--manifest", default=None)
    ap.add_argument("--change-log", default=None)
    args = ap.parse_args()
    from pptx import Presentation
    from pptx.util import Pt

    prs = Presentation(args.start)
    with open(args.plan, "r", encoding="utf-8-sig") as f:
        plan = json.load(f)
    ops = plan.get("ops", plan if isinstance(plan, list) else [])
    changes = []
    for op in ops:
        if not isinstance(op, dict):
            continue
        page = int(op.get("page", 0))
        if page < 1 or page > len(prs.slides):
            changes.append({"page": page, "action": op.get("action"), "status": "skipped",
                            "reason": "page out of range"})
            continue
        slide = prs.slides[page - 1]
        action = op.get("action")
        before = after = None
        reason = op.get("reason", "unspecified")
        if action == "retitle":
            for ph in slide.placeholders:
                if int(ph.placeholder_format.type) in (1, 3, 5):
                    before = ph.text_frame.text
                    after = str(op.get("text", ""))
                    ph.text_frame.text = after
                    break
        elif action == "set_text":
            target = str(op.get("placeholder", "")).lower()
            for ph in slide.placeholders:
                if target and target not in ph.name.lower():
                    continue
                before = ph.text_frame.text
                after = str(op.get("text", ""))
                ph.text_frame.text = after
                break
        elif action == "set_notes":
            before = slide.notes_slide.notes_text_frame.text
            after = str(op.get("text", ""))
            slide.notes_slide.notes_text_frame.text = after
        elif action == "add_evidence_footer":
            text = str(op.get("text", "Source: %s" % op.get("locator", "")))
            box = slide.shapes.add_textbox(prs.slide_width * 0.05, prs.slide_height * 0.92,
                                           prs.slide_width * 0.9, prs.slide_height * 0.06)
            box.text_frame.text = text
            for p in box.text_frame.paragraphs:
                for r in p.runs:
                    r.font.size = Pt(10)
            before, after = None, text
        elif action == "replace_image":
            src = op.get("image_path")
            if src and os.path.isfile(src):
                for sh in slide.shapes:
                    if sh.shape_type == 13:  # PICTURE
                        before = sh.name
                        left, top, width, height = sh.left, sh.top, sh.width, sh.height
                        sp = sh._element
                        sp.getparent().remove(sp)
                        slide.shapes.add_picture(src, left, top, width, height)
                        after = src
                        break
        else:
            changes.append({"page": page, "action": action, "status": "unknown_action", "reason": reason})
            continue
        changes.append({"page": page, "action": action, "status": "applied" if before != after or action == "add_evidence_footer" else "no_change",
                        "before": before, "after": after, "reason": reason})

    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    prs.save(args.out)
    preserved = []
    for i, slide in enumerate(prs.slides, start=1):
        untouched = [sh.name for sh in slide.shapes if sh.has_text_frame and sh.text_frame.text.strip()]
        preserved.append({"page": i, "text_shapes": untouched[:10]})
    manifest = {"schema": "edit-manifest/v1", "start": args.start, "out": args.out,
                "n_slides": len(prs.slides), "changes": changes, "preserved": preserved}
    if args.manifest:
        with open(args.manifest, "w", encoding="utf-8") as f:
            json.dump(manifest, f, ensure_ascii=False, indent=2)
    if args.change_log:
        with open(args.change_log, "a", encoding="utf-8") as f:
            for c in changes:
                f.write(json.dumps(c, ensure_ascii=False) + "\n")
    print(json.dumps({"status": "ok", "n_slides": len(prs.slides),
                      "n_changes": len(changes), "out": args.out}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
