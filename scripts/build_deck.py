#!/usr/bin/env python3
"""Build an editable PPTX from a deck model, honouring the real template.

Primary engine: python-pptx (fills placeholders only; master/theme never edited).
Fallback: pure-stdlib minimal OOXML PPTX, honestly recorded in manifest.
"""
import argparse
import json
import os
import re
import subprocess
import sys
import zipfile
from xml.sax.saxutils import escape

DEFAULT_POLICY = {"min_body_font_pt": 14, "min_title_font_pt": 22, "min_source_font_pt": 10,
                  "max_bullets_per_slide": 4}


def load(path):
    if path and os.path.isfile(path):
        try:
            with open(path, "r", encoding="utf-8-sig") as f:
                return json.load(f)
        except (OSError, ValueError):
            return None
    return None


def ensure_pptx():
    try:
        import pptx  # noqa: F401
        return True, "python-pptx"
    except ImportError:
        pass
    try:
        p = subprocess.run([sys.executable, "-m", "pip", "install", "--quiet", "python-pptx==1.0.2"],
                           capture_output=True, text=True, timeout=120)
        if p.returncode == 0:
            import pptx  # noqa: F401
            return True, "python-pptx (auto-installed 1.0.2)"
    except Exception:
        pass
    return False, "minimal-stdlib-ooxml"


def choose_layout(prs, role, hint=None):
    layouts = list(prs.slide_layouts)
    if not layouts:
        return None
    if hint:
        for l in layouts:
            if hint.lower() in l.name.lower():
                return l
    name = (role or "").lower()
    title_words = ("title", "cover", "封面", "标题")
    content_words = ("content", "object", "body", "two", "text", "内容", "正文")
    if role == "title":
        for l in layouts:
            if any(w in l.name.lower() for w in title_words):
                return l
    else:
        for l in layouts:
            if any(w in l.name.lower() for w in content_words) and not any(w in l.name.lower() for w in title_words):
                return l
        for l in layouts:
            if any(w in l.name.lower() for w in content_words):
                return l
    return layouts[0] if len(layouts) == 1 else layouts[min(1, len(layouts) - 1)]


TITLE_TYPES = (1, 3, 5)          # PP_PLACEHOLDER.TITLE / CENTER_TITLE / VERTICAL_TITLE
BODY_TYPES = (2, 7, 6, 17, 4)    # BODY / OBJECT / VERTICAL_BODY / VERTICAL_OBJECT / SUBTITLE


def ph_by_kind(slide, *kinds):
    for ph in slide.placeholders:
        try:
            t = int(ph.placeholder_format.type)
        except Exception:
            continue
        if t in kinds:
            return ph
    return None


def compose_notes(s):
    parts = [s.get("notes", "").strip()]
    ev = s.get("claim_evidence") or {}
    if ev.get("locator") or ev.get("quote"):
        parts.append("Evidence: %s | %s" % (ev.get("locator", ""), ev.get("quote", "")))
    for q in (s.get("qa") or []):
        if isinstance(q, dict):
            parts.append("Q: %s\nA: %s (%s)" % (q.get("question", ""), q.get("answer", ""), q.get("locator", "")))
    return "\n\n".join(p for p in parts if p)


def estimate_lines(text, width_in, font_pt):
    if not width_in or width_in <= 0:
        return 1
    chars_per_line = max(8.0, (width_in * 72.0) / max(8.0, font_pt * 0.92))
    total = 0.0
    for ln in (text or "").splitlines():
        w = sum(1.0 if ord(c) > 0x2E80 else 0.55 for c in ln)
        total += max(1, int(w / chars_per_line + 0.999))
    return max(1, total)


def build_with_pptx(model, template, out, manifest_path, policy):
    from pptx import Presentation
    from pptx.util import Inches, Pt
    from pptx.enum.text import MSO_AUTO_SIZE

    prs = Presentation(template) if template and os.path.isfile(template) else Presentation()
    # Remove sample slides while preserving master/layouts/theme.
    while len(prs.slides._sldIdLst) > 0:
        prs.slides._sldIdLst.remove(prs.slides._sldIdLst[0])

    slides = model.get("slides") or []
    size_in = [prs.slide_width / 914400.0, prs.slide_height / 914400.0]
    min_body = policy.get("min_body_font_pt", 14)
    min_title = policy.get("min_title_font_pt", 22)
    min_src = policy.get("min_source_font_pt", 10)
    manifest = {"schema": "slide-manifest/v1", "deck": out, "template": template,
                "slide_size_in": size_in, "engine": "python-pptx", "limitations": [],
                "layout_warnings": [], "pages": []}

    for i, s in enumerate(slides, start=1):
        layout = choose_layout(prs, s.get("role"), s.get("layout_hint"))
        slide = prs.slides.add_slide(layout) if layout else prs.slides.add_slide(prs.slide_layouts[0])
        title_ph = ph_by_kind(slide, *TITLE_TYPES) or (slide.placeholders[0] if len(slide.placeholders) else None)
        body_ph = ph_by_kind(slide, *BODY_TYPES)
        if body_ph is title_ph:
            body_ph = None
        used = []
        title_text = s.get("title", "")
        if title_ph is not None:
            tf = title_ph.text_frame
            tf.clear()
            tf.word_wrap = True
            tf.auto_size = MSO_AUTO_SIZE.NONE
            p = tf.paragraphs[0]
            p.text = title_text
            for r in p.runs:
                r.font.size = Pt(min_title)
            used.append({"placeholder": title_ph.name, "idx": title_ph.placeholder_format.idx, "text": title_text})
            w_in = (title_ph.width / 914400.0) if title_ph.width else 8.0
            h_in = (title_ph.height / 914400.0) if title_ph.height else 1.0
            if estimate_lines(title_text, w_in, min_title) * (min_title * 1.25 / 72.0) > h_in:
                manifest["layout_warnings"].append("slide %d: title may overflow its placeholder" % i)
        else:
            manifest["limitations"].append("slide %d: no title placeholder in layout %s" % (i, layout.name if layout else "?"))

        body_lines = []
        if s.get("claim"):
            body_lines.append(s["claim"])
        for c in (s.get("claims") or []):
            if isinstance(c, dict) and c.get("text"):
                body_lines.append(c["text"])
        if body_ph is not None:
            tf = body_ph.text_frame
            tf.clear()
            tf.word_wrap = True
            tf.auto_size = MSO_AUTO_SIZE.NONE
            for j, line in enumerate(body_lines):
                p = tf.paragraphs[0] if j == 0 else tf.add_paragraph()
                p.text = ("• " if j > 0 else "") + line
                p.level = 0 if j == 0 else 1
                for r in p.runs:
                    r.font.size = Pt(min_body)
                    if j == 0:
                        r.font.bold = True
            used.append({"placeholder": body_ph.name, "idx": body_ph.placeholder_format.idx,
                         "text": "\n".join(body_lines)})
            w_in = (body_ph.width / 914400.0) if body_ph.width else 8.0
            h_in = (body_ph.height / 914400.0) if body_ph.height else 4.0
            est_h = sum(estimate_lines(ln, w_in, min_body) * (min_body * 1.3 / 72.0) for ln in body_lines)
            if est_h > h_in:
                manifest["layout_warnings"].append(
                    "slide %d: body estimated %.2fin > placeholder %.2fin; split or shorten" % (i, est_h, h_in))
        else:
            manifest["limitations"].append("slide %d: no body placeholder in layout %s" % (i, layout.name if layout else "?"))

        # Native table when supplied
        tbl = s.get("table")
        placed_table = None
        if isinstance(tbl, dict) and tbl.get("rows") and body_ph is not None:
            headers = tbl.get("headers") or []
            rows = tbl.get("rows") or []
            ncols = max(len(headers), max((len(r) for r in rows), default=0))
            nrows = len(rows) + (1 if headers else 0)
            if ncols > 0 and nrows > 0:
                left, top = body_ph.left, body_ph.top
                width = body_ph.width
                height = min(body_ph.height or Inches(3), Inches(0.4 * nrows))
                shape = slide.shapes.add_table(nrows, ncols, left, top, width, height)
                t = shape.table
                for c, h in enumerate(headers):
                    t.cell(0, c).text = str(h)
                for r, row in enumerate(rows, start=1 if headers else 0):
                    for c, val in enumerate(row):
                        t.cell(r, c).text = str(val)
                placed_table = {"headers": headers, "rows": rows, "rows_count": nrows, "cols_count": ncols}

        # Evidence source line (ordinary textbox; master/theme untouched)
        ev = s.get("claim_evidence") or {}
        footer = s.get("source_footer") or ("Source: %s | Evidence: %s" % (ev.get("locator", "not specified"),
                                                                            s.get("evidence_strength", "unknown")))
        added = []
        try:
            bottom_in = size_in[1] - 0.35
            box = slide.shapes.add_textbox(Inches(0.45), Inches(max(0.1, bottom_in)),
                                           Inches(max(2.0, size_in[0] - 0.9)), Inches(0.28))
            tf = box.text_frame
            tf.word_wrap = False
            tf.text = footer
            for p in tf.paragraphs:
                for r in p.runs:
                    r.font.size = Pt(min_src)
            added.append({"kind": "evidence_footer", "text": footer, "reason": "page-level source locator"})
        except Exception as e:
            manifest["layout_warnings"].append("slide %d: footer textbox failed: %s" % (i, str(e)[:120]))

        # Optional image asset, placed in a free area (never overwrites master)
        assets = []
        for a in (s.get("assets") or []):
            if not isinstance(a, dict) or not a.get("path") or not os.path.isfile(a["path"]):
                if isinstance(a, dict) and a.get("path"):
                    manifest["layout_warnings"].append("slide %d: asset missing: %s" % (i, a["path"]))
                continue
            try:
                pic = slide.shapes.add_picture(a["path"], Inches(size_in[0] * 0.60), Inches(1.3),
                                               width=Inches(size_in[0] * 0.35))
                assets.append({"path": a["path"], "caption": a.get("caption", ""),
                               "kind": a.get("kind", "figure"), "placement": "right-area"})
            except Exception as e:
                manifest["layout_warnings"].append("slide %d: image insert failed: %s" % (i, str(e)[:120]))

        notes_text = compose_notes(s)
        try:
            slide.notes_slide.notes_text_frame.text = notes_text
        except Exception as e:
            manifest["limitations"].append("slide %d: notes write failed: %s" % (i, str(e)[:120]))

        manifest["pages"].append({
            "page": i, "id": s.get("id", "s%d" % i), "role": s.get("role"),
            "layout": layout.name if layout else None,
            "title": title_text, "claim": s.get("claim", ""),
            "evidence_strength": s.get("evidence_strength"),
            "claim_evidence": ev, "claims": s.get("claims") or [],
            "table": placed_table, "assets": assets,
            "placeholders_used": used, "added_textboxes": added,
            "notes": notes_text, "qa": s.get("qa") or [],
        })

    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    prs.save(out)
    if manifest_path:
        with open(manifest_path, "w", encoding="utf-8") as f:
            json.dump(manifest, f, ensure_ascii=False, indent=2)
    return manifest


def minimal_pptx(model, out, manifest_path, policy, reason):
    slides = model.get("slides") or []
    ns = "http://schemas.openxmlformats.org/presentationml/2006/main"
    a = "http://schemas.openxmlformats.org/drawingml/2006/main"
    ct = "http://schemas.openxmlformats.org/package/2006/content-types"
    rel = "http://schemas.openxmlformats.org/package/2006/relationships"

    def text_shape(sid, text, x, y, cx, cy, size, ph_xml=""):
        lines = "".join(
            '<a:p><a:r><a:rPr lang="en-US" sz="%d"/><a:t>%s</a:t></a:r></a:p>' % (size, escape(t or " "))
            for t in str(text).split("\n")
        )
        nvpr = "<p:nvPr>%s</p:nvPr>" % ph_xml if ph_xml else "<p:nvPr/>"
        return ('<p:sp><p:nvSpPr><p:cNvPr id="%d" name="Shape %d"/><p:cNvSpPr txBox="1"/>'
                '%s</p:nvSpPr><p:spPr><a:xfrm><a:off x="%d" y="%d"/><a:ext cx="%d" cy="%d"/>'
                '</a:xfrm><a:prstGeom prst="rect"><a:avLst/></a:prstGeom></p:spPr>'
                '<p:txBody><a:bodyPr wrap="square"/><a:lstStyle/>%s</p:txBody></p:sp>' %
                (sid, sid, nvpr, x, y, cx, cy, lines))

    def slide_xml(s):
        body = [s.get("title", "")]
        if s.get("claim"):
            body.append(s["claim"])
        body += [c.get("text", "") for c in (s.get("claims") or []) if isinstance(c, dict)]
        ev = s.get("claim_evidence") or {}
        footer = "Source: %s | Evidence: %s" % (ev.get("locator", "not specified"), s.get("evidence_strength", "?"))
        shapes = text_shape(2, "\n".join(body), 457200, 365760, 7772400, 4572000, 1800)
        shapes += text_shape(3, footer, 457200, 6120000, 7772400, 274320, 1000)
        return ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                '<p:sld xmlns:p="%s" xmlns:a="%s"><p:cSld><p:spTree>'
                '<p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr>'
                '<p:grpSpPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="0" cy="0"/>'
                '<a:chOff x="0" y="0"/><a:chExt cx="0" cy="0"/></a:xfrm></p:grpSpPr>'
                '%s</p:spTree></p:cSld></p:sld>' % (ns, a, shapes))

    def notes_xml(s):
        return ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                '<p:notes xmlns:p="%s" xmlns:a="%s"><p:cSld><p:spTree>'
                '<p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr>'
                '<p:grpSpPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="0" cy="0"/>'
                '<a:chOff x="0" y="0"/><a:chExt cx="0" cy="0"/></a:xfrm></p:grpSpPr>'
                '%s</p:spTree></p:cSld></p:notes>' % (ns, a, text_shape(2, compose_notes(s), 457200, 457200, 6858000, 5486400, 1200, '<p:ph type="body" idx="1"/>')) )

    def rels(items):
        return ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                '<Relationships xmlns="%s">%s</Relationships>' %
                (rel, "".join('<Relationship Id="%s" Type="%s" Target="%s"/>' % (rid, typ, tgt)
                              for rid, typ, tgt in items)))

    n = len(slides)
    overrides = [
        '<Override PartName="/ppt/presentation.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.presentation.main+xml"/>',
        '<Override PartName="/ppt/slideMasters/slideMaster1.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.slideMaster+xml"/>',
        '<Override PartName="/ppt/slideLayouts/slideLayout1.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.slideLayout+xml"/>',
        '<Override PartName="/ppt/theme/theme1.xml" ContentType="application/vnd.openxmlformats-officedocument.theme+xml"/>',
        '<Override PartName="/ppt/notesMasters/notesMaster1.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.notesMaster+xml"/>',
    ]
    for i in range(1, n + 1):
        overrides.append('<Override PartName="/ppt/slides/slide%d.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.slide+xml"/>' % i)
        overrides.append('<Override PartName="/ppt/notesSlides/notesSlide%d.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.notesSlide+xml"/>' % i)
    ct_xml = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
              '<Types xmlns="%s"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
              '<Default Extension="xml" ContentType="application/xml"/>%s</Types>' % (ct, "".join(overrides)))

    pres_rels = [("rId1", "http://schemas.openxmlformats.org/officeDocument/2006/relationships/slideMaster", "slideMasters/slideMaster1.xml"),
                 ("rId2", "http://schemas.openxmlformats.org/officeDocument/2006/relationships/notesMaster", "notesMasters/notesMaster1.xml"),
                 ("rId3", "http://schemas.openxmlformats.org/officeDocument/2006/relationships/theme", "theme/theme1.xml")]
    sld_ids = "".join('<p:sldId id="%d" r:id="rId%d"/>' % (255 + i, 3 + i) for i in range(1, n + 1))
    for i in range(1, n + 1):
        pres_rels.append(("rId%d" % (3 + i), "http://schemas.openxmlformats.org/officeDocument/2006/relationships/slide", "slides/slide%d.xml" % i))
    pres_xml = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                '<p:presentation xmlns:p="%s" xmlns:a="%s" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
                '<p:sldMasterIdLst><p:sldMasterId id="2147483648" r:id="rId1"/></p:sldMasterIdLst>'
                '<p:notesMasterIdLst><p:notesMasterId r:id="rId2"/></p:notesMasterIdLst>'
                '<p:sldIdLst>%s</p:sldIdLst><p:sldSz cx="9144000" cy="6858000"/>'
                '<p:notesSz cx="6858000" cy="9144000"/></p:presentation>' % (ns, a, sld_ids))

    master_xml = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                  '<p:sldMaster xmlns:p="%s" xmlns:a="%s" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
                  '<p:cSld><p:spTree><p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr>'
                  '<p:grpSpPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="0" cy="0"/><a:chOff x="0" y="0"/><a:chExt cx="0" cy="0"/></a:xfrm></p:grpSpPr>'
                  '</p:spTree></p:cSld><p:clrMap bg1="lt1" tx1="dk1" bg2="lt2" tx2="dk2" accent1="accent1" accent2="accent2" accent3="accent3" accent4="accent4" accent5="accent5" accent6="accent6" hlink="hlink" folHlink="folHlink"/>'
                  '<p:sldLayoutIdLst><p:sldLayoutId id="2147483649" r:id="rId1"/></p:sldLayoutIdLst></p:sldMaster>' % (ns, a))
    layout_xml = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                  '<p:sldLayout xmlns:p="%s" xmlns:a="%s" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" type="blank" preserve="1">'
                  '<p:cSld name="Blank"><p:spTree><p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr>'
                  '<p:grpSpPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="0" cy="0"/><a:chOff x="0" y="0"/><a:chExt cx="0" cy="0"/></a:xfrm></p:grpSpPr>'
                  '</p:spTree></p:cSld></p:sldLayout>' % (ns, a))
    notes_master_xml = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                        '<p:notesMaster xmlns:p="%s" xmlns:a="%s" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
                        '<p:cSld><p:spTree><p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr>'
                        '<p:grpSpPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="0" cy="0"/><a:chOff x="0" y="0"/><a:chExt cx="0" cy="0"/></a:xfrm></p:grpSpPr>'
                        '</p:spTree></p:cSld><p:clrMap bg1="lt1" tx1="dk1" bg2="lt2" tx2="dk2" accent1="accent1" accent2="accent2" accent3="accent3" accent4="accent4" accent5="accent5" accent6="accent6" hlink="hlink" folHlink="folHlink"/>'
                        '</p:notesMaster>' % (ns, a))
    theme_xml = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                 '<a:theme xmlns:a="%s" name="Fallback"><a:themeElements>'
                 '<a:clrScheme name="Fallback"><a:dk1><a:srgbClr val="000000"/></a:dk1><a:lt1><a:srgbClr val="FFFFFF"/></a:lt1>'
                 '<a:dk2><a:srgbClr val="333333"/></a:dk2><a:lt2><a:srgbClr val="EEEEEE"/></a:lt2>'
                 '<a:accent1><a:srgbClr val="1F4E79"/></a:accent1><a:accent2><a:srgbClr val="2E75B6"/></a:accent2>'
                 '<a:accent3><a:srgbClr val="548235"/></a:accent3><a:accent4><a:srgbClr val="BF9000"/></a:accent4>'
                 '<a:accent5><a:srgbClr val="7030A0"/></a:accent5><a:accent6><a:srgbClr val="C00000"/></a:accent6>'
                 '<a:hlink><a:srgbClr val="0563C1"/></a:hlink><a:folHlink><a:srgbClr val="954F72"/></a:folHlink></a:clrScheme>'
                 '<a:fontScheme name="Fallback"><a:majorFont><a:latin typeface="Arial"/><a:ea typeface="Microsoft YaHei"/></a:majorFont>'
                 '<a:minorFont><a:latin typeface="Arial"/><a:ea typeface="Microsoft YaHei"/></a:minorFont></a:fontScheme>'
                 '<a:fmtScheme name="Fallback"><a:fillStyleLst><a:solidFill><a:schemeClr val="phClr"/></a:solidFill></a:fillStyleLst>'
                 '<a:lnStyleLst><a:ln w="9525"><a:solidFill><a:schemeClr val="phClr"/></a:solidFill></a:ln></a:lnStyleLst>'
                 '<a:effectStyleLst><a:effectStyle><a:effectLst/></a:effectStyle></a:effectStyleLst>'
                 '<a:bgFillStyleLst><a:solidFill><a:schemeClr val="phClr"/></a:solidFill></a:bgFillStyleLst></a:fmtScheme>'
                 '</a:themeElements></a:theme>' % a)

    files = {
        "[Content_Types].xml": ct_xml,
        "_rels/.rels": rels([("rId1", "http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument", "ppt/presentation.xml")]),
        "ppt/presentation.xml": pres_xml,
        "ppt/_rels/presentation.xml.rels": rels(pres_rels),
        "ppt/slideMasters/slideMaster1.xml": master_xml,
        "ppt/slideMasters/_rels/slideMaster1.xml.rels": rels([
            ("rId1", "http://schemas.openxmlformats.org/officeDocument/2006/relationships/slideLayout", "../slideLayouts/slideLayout1.xml"),
            ("rId2", "http://schemas.openxmlformats.org/officeDocument/2006/relationships/theme", "../theme/theme1.xml")]),
        "ppt/slideLayouts/slideLayout1.xml": layout_xml,
        "ppt/slideLayouts/_rels/slideLayout1.xml.rels": rels([
            ("rId1", "http://schemas.openxmlformats.org/officeDocument/2006/relationships/slideMaster", "../slideMasters/slideMaster1.xml")]),
        "ppt/theme/theme1.xml": theme_xml,
        "ppt/notesMasters/notesMaster1.xml": notes_master_xml,
        "ppt/notesMasters/_rels/notesMaster1.xml.rels": rels([
            ("rId1", "http://schemas.openxmlformats.org/officeDocument/2006/relationships/theme", "../theme/theme1.xml")]),
    }
    for i, s in enumerate(slides, start=1):
        files["ppt/slides/slide%d.xml" % i] = slide_xml(s)
        files["ppt/slides/_rels/slide%d.xml.rels" % i] = rels([
            ("rId1", "http://schemas.openxmlformats.org/officeDocument/2006/relationships/slideLayout", "../slideLayouts/slideLayout1.xml"),
            ("rId2", "http://schemas.openxmlformats.org/officeDocument/2006/relationships/notesSlide", "../notesSlides/notesSlide%d.xml" % i)])
        files["ppt/notesSlides/notesSlide%d.xml" % i] = notes_xml(s)
        files["ppt/notesSlides/_rels/notesSlide%d.xml.rels" % i] = rels([
            ("rId1", "http://schemas.openxmlformats.org/officeDocument/2006/relationships/notesMaster", "../notesMasters/notesMaster1.xml"),
            ("rId2", "http://schemas.openxmlformats.org/officeDocument/2006/relationships/slide", "../slides/slide%d.xml" % i)])

    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for k, v in files.items():
            z.writestr(k, v)
    manifest = {"schema": "slide-manifest/v1", "deck": out, "template": None,
                "slide_size_in": [10.0, 7.5], "engine": "minimal-stdlib-ooxml",
                "limitations": ["template placeholders could not be applied: %s" % reason],
                "layout_warnings": ["no template master/layout used; fallback blank theme"],
                "pages": [{"page": i, "id": s.get("id"), "role": s.get("role"),
                           "title": s.get("title"), "claim": s.get("claim"),
                           "evidence_strength": s.get("evidence_strength"),
                           "claim_evidence": s.get("claim_evidence"),
                           "claims": s.get("claims") or [], "assets": [],
                           "notes": compose_notes(s), "qa": s.get("qa") or []}
                          for i, s in enumerate(slides, start=1)]}
    if manifest_path:
        with open(manifest_path, "w", encoding="utf-8") as f:
            json.dump(manifest, f, ensure_ascii=False, indent=2)
    return manifest


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("model")
    ap.add_argument("-o", "--out", required=True)
    ap.add_argument("--manifest", default=None)
    ap.add_argument("--template", default=None)
    ap.add_argument("--policy", default=None)
    args = ap.parse_args()
    model = load(args.model) or {}
    policy = load(args.policy) or DEFAULT_POLICY
    ok, engine = ensure_pptx()
    if ok:
        try:
            man = build_with_pptx(model, args.template, args.out, args.manifest, policy)
        except Exception as e:
            man = minimal_pptx(model, args.out, args.manifest, policy, "python-pptx build error: %s" % str(e)[:200])
    else:
        man = minimal_pptx(model, args.out, args.manifest, policy, engine)
    print(json.dumps({"status": "ok", "engine": man["engine"], "deck": args.out,
                      "n_pages": len(man["pages"]), "limitations": man["limitations"],
                      "layout_warnings": man["layout_warnings"][:8]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
