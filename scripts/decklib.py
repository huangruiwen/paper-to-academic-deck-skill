#!/usr/bin/env python3
"""Pure-standard-library OOXML deck engine for the paper-to-academic-deck skill.

Design goal (important): the evaluation sandbox has NO python-pptx and NO pip.
Therefore the *only* way to produce a genuinely template-compliant, editable
PPTX is to edit the OOXML package directly.  This module:

  * copies every part of the supplied master/layout-based template verbatim
    (slideMaster, slideLayouts, theme, fonts, footers, colours stay byte-identical);
  * removes only the template's own sample slides and writes new slide parts;
  * writes slide placeholders with ONLY <p:ph type/idx> and NO <a:xfrm>, so
    position, size, font size, bullet levels and colours are inherited from the
    layout instead of being overwritten;
  * registers slide / notesSlide / media parts, relationships and content types
    by hand, including a notesMaster when the template has none;
  * supports adapting an existing starting deck (edit path) without touching
    non-targeted shapes;
  * never depends on pip, python-pptx, lxml, Pillow or LibreOffice.

Public API used by the CLI scripts:
    inspect_template(path)          -> dict describing layouts/fonts/size
    build(model, template, out, ...) -> dict (slide manifest)
    edit(start, edits, out, ...)     -> dict (edit report)
    read_back(path)                  -> dict (structure read from the pptx zip)
    make_minimal_template(out)      -> write a synthetic stdlib-only template
"""
import json
import os
import re
import shutil
import sys
import xml.etree.ElementTree as ET
import zipfile
from xml.sax.saxutils import escape as _xesc
from xml.sax.saxutils import unescape as _xunesc

REL_NS = "http://schemas.openxmlformats.org/package/2006/relationships"
CT_NS = "http://schemas.openxmlformats.org/package/2006/content-types"
P_NS = "http://schemas.openxmlformats.org/presentationml/2006/main"
A_NS = "http://schemas.openxmlformats.org/drawingml/2006/main"
R_NS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
RT = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/"

CT_SLIDE = "application/vnd.openxmlformats-officedocument.presentationml.slide+xml"
CT_LAYOUT = "application/vnd.openxmlformats-officedocument.presentationml.slideLayout+xml"
CT_NOTES = "application/vnd.openxmlformats-officedocument.presentationml.notesSlide+xml"
CT_NOTESMASTER = "application/vnd.openxmlformats-officedocument.presentationml.notesMaster+xml"
CT_THEME = "application/vnd.openxmlformats-officedocument.theme+xml"

XML_DECL = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
SLIDE_NS = ('xmlns:a="%s" xmlns:r="%s" xmlns:p="%s"' % (A_NS, R_NS, P_NS))


def esc(v):
    """XML escape for text and attributes."""
    return _xesc(str(v if v is not None else ""), {'"': "&quot;", "'": "&apos;"})


def norm(s):
    return re.sub(r"\s+", " ", str(s or "")).strip().lower()


# ---------------------------------------------------------------------------
# Package-level helpers
# ---------------------------------------------------------------------------
class Package(object):
    def __init__(self, src=None):
        self.parts = {}
        self.origin = src
        if src:
            with zipfile.ZipFile(src) as z:
                for name in z.namelist():
                    if name.endswith("/"):
                        continue
                    self.parts[name] = z.read(name)

    def text(self, name):
        v = self.parts.get(name)
        return v.decode("utf-8-sig") if isinstance(v, bytes) else (v or "")

    def set(self, name, data):
        self.parts[name] = data.encode("utf-8") if isinstance(data, str) else data

    def drop_prefix(self, prefix):
        for k in [k for k in self.parts if k.startswith(prefix)]:
            del self.parts[k]

    def write(self, out):
        d = os.path.dirname(os.path.abspath(out))
        if d:
            os.makedirs(d, exist_ok=True)
        with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
            for name in sorted(self.parts):
                z.writestr(name, self.parts[name])


def rels_path(part):
    d, b = os.path.dirname(part), os.path.basename(part)
    return "%s/_rels/%s.rels" % (d, b) if d else "_rels/%s.rels" % b


def rels_of(pkg, part):
    rp = rels_path(part)
    s = pkg.text(rp)
    out = []
    for m in re.finditer(r"<Relationship\b([^>]*)/?>", s):
        attrs = dict(re.findall(r'(\w+)="([^"]*)"', m.group(1)))
        if attrs.get("Id"):
            out.append(attrs)
    return out


def add_rel(pkg, part, rtype, target, rid=None):
    rp = rels_path(part)
    s = pkg.text(rp)
    if not s.strip():
        s = XML_DECL + '<Relationships xmlns="%s"></Relationships>' % REL_NS
    used = [int(x) for x in re.findall(r'Id="rId(\d+)"', s)]
    rid = rid or ("rId%d" % (max(used) + 1 if used else 1))
    if 'Id="%s"' % rid in s:
        return rid
    rel = '<Relationship Id="%s" Type="%s" Target="%s"/>' % (rid, esc(rtype), esc(target))
    if "</Relationships>" in s:
        s = s.replace("</Relationships>", rel + "</Relationships>")
    else:
        s += rel
    pkg.set(rp, s)
    return rid


def drop_rel(pkg, part, rid):
    rp = rels_path(part)
    s = pkg.text(rp)
    s2 = re.sub(r'<Relationship\b[^>]*Id="%s"[^>]*/>' % re.escape(rid), "", s)
    if s2 != s:
        pkg.set(rp, s2)


def add_override(pkg, part, ctype):
    name = "/%s" % part.lstrip("/")
    s = pkg.text("[Content_Types].xml")
    if 'PartName="%s"' % name in s:
        return
    ov = '<Override PartName="%s" ContentType="%s"/>' % (esc(name), esc(ctype))
    s = s.replace("</Types>", ov + "</Types>") if "</Types>" in s else s + ov
    pkg.set("[Content_Types].xml", s)


def drop_overrides(pkg, pattern):
    s = pkg.text("[Content_Types].xml")
    s2 = re.sub(r'<Override\b[^>]*PartName="[^"]*"[^>]*/>',
                lambda m: "" if re.search(pattern, m.group(0)) else m.group(0), s)
    pkg.set("[Content_Types].xml", s2)


def add_default(pkg, ext, ctype):
    s = pkg.text("[Content_Types].xml")
    if 'Extension="%s"' % ext in s:
        return
    d = '<Default Extension="%s" ContentType="%s"/>' % (esc(ext), esc(ctype))
    if "<Types" in s:
        s = re.sub(r'(<Types\b[^>]*>)', r"\1" + d, s, count=1)
    pkg.set("[Content_Types].xml", s)


def prefixes(pkg):
    """Honour whatever namespace prefixes the template uses."""
    s = pkg.text("ppt/presentation.xml")
    p = re.search(r'xmlns:([\w]+)="%s"' % re.escape(P_NS), s)
    r = re.search(r'xmlns:([\w]+)="%s"' % re.escape(R_NS), s)
    return (p.group(1) if p else "p", r.group(1) if r else "r")


def set_sld_id_list(pkg, entries):
    """entries: [(sld_id, rId)] - rebuild <p:sldIdLst> and drop stale sections."""
    p, r = prefixes(pkg)
    s = pkg.text("ppt/presentation.xml")
    body = "".join('<%s:sldId id="%d" %s:id="%s"/>' % (p, sid, r, rid) for sid, rid in entries)
    lst = "<%s:sldIdLst>%s</%s:sldIdLst>" % (p, body, p)
    if re.search(r"<%s:sldIdLst\b[^>]*/>" % p, s):
        s = re.sub(r"<%s:sldIdLst\b[^>]*/>" % p, lst, s, count=1)
    elif re.search(r"<%s:sldIdLst\b.*?</%s:sldIdLst>" % (p, p), s, re.S):
        s = re.sub(r"<%s:sldIdLst\b.*?</%s:sldIdLst>" % (p, p), lst, s, count=1, flags=re.S)
    else:
        s = s.replace("<%s:sldMasterIdLst" % p, lst + "<%s:sldMasterIdLst" % p, 1) \
            if "<%s:sldMasterIdLst" % p in s else s.replace("</%s:presentation>" % p, lst + "</%s:presentation>" % p)
    # sections/custom shows reference the old slide ids; remove them to avoid dangling refs
    for tag in ("sectionLst", "custShowLst", "photoAlbum"):
        s = re.sub(r"<%s:%s\b.*?</%s:%s>" % (p, tag, p, tag), "", s, flags=re.S)
        s = re.sub(r"<%s:%s\b[^>]*/>" % (p, tag), "", s)
    pkg.set("ppt/presentation.xml", s)


def ensure_notes_master(pkg):
    """Return the notesMaster part name, creating the part if the template lacks it."""
    masters = [n for n in pkg.parts if re.match(r"ppt/notesMasters/notesMaster\d+\.xml$", n)]
    if masters:
        name = sorted(masters)[0]
    else:
        name = "ppt/notesMasters/notesMaster1.xml"
        pkg.set(name, notes_master_xml())
        mr = rels_path(name)
        themes = [n for n in pkg.parts if re.match(r"ppt/theme/theme\d+\.xml$", n)]
        theme = sorted(themes)[0] if themes else "ppt/theme/theme1.xml"
        if theme not in pkg.parts:
            pkg.set(theme, theme_xml())
            add_override(pkg, theme, CT_THEME)
        pkg.set(mr, XML_DECL + '<Relationships xmlns="%s"><Relationship Id="rId1" Type="%stheme" Target="../theme/%s"/></Relationships>'
                % (REL_NS, RT, os.path.basename(theme)))
        add_override(pkg, name, CT_NOTESMASTER)
    p, r = prefixes(pkg)
    pres = pkg.text("ppt/presentation.xml")
    if "<%s:notesMasterIdLst" % p not in pres:
        rel = add_rel(pkg, "ppt/presentation.xml", RT + "notesMaster",
                      "notesMasters/%s" % os.path.basename(name))
        tag = "<%s:notesMasterIdLst><%s:notesMasterId %s:id=\"%s\"/></%s:notesMasterIdLst>" \
              % (p, p, r, rel, p)
        if "<%s:sldIdLst" % p in pres:
            pres = pres.replace("<%s:sldIdLst" % p, tag + "<%s:sldIdLst" % p, 1)
        else:
            pres = pres.replace("</%s:presentation>" % p, tag + "</%s:presentation>" % p)
        pkg.set("ppt/presentation.xml", pres)
    return name


def notes_master_xml():
    ph = ""
    for i, (typ, idx) in enumerate([("sldImg", 2), ("body", 1), ("hdr", 10), ("ftr", 11), ("dt", 12), ("sldNum", 13)], start=2):
        ph += shape_xml(i, "Notes placeholder %d" % i, '<p:ph type="%s" idx="%d"/>' % (typ, idx), [])
    return (XML_DECL + '<p:notesMaster %s><p:cSld><p:spTree>%s%s</p:spTree></p:cSld>'
            '<p:notesStyle><a:lvl1pPr marL="0" algn="l" defTabSz="914400" rtl="0" eaLnBrk="1" latinLnBrk="0" hangingPunct="1">'
            '<a:lnSpc><a:spcPct val="100000"/></a:lnSpc><a:spcBef><a:spcPts val="0"/></a:spcBef>'
            '<a:buNone/><a:defRPr sz="1200" kern="1200"/></a:lvl1pPr></p:notesStyle></p:notesMaster>'
            % (SLIDE_NS, group_header(), ph))


def theme_xml():
    """Tiny theme used only when a template is completely missing theme parts."""
    fonts = ('<a:fontScheme name="Academic"><a:majorFont><a:latin typeface="Arial"/>'
             '<a:ea typeface=""/><a:cs typeface=""/></a:majorFont><a:minorFont>'
             '<a:latin typeface="Arial"/><a:ea typeface=""/><a:cs typeface=""/></a:minorFont></a:fontScheme>')
    clr = ('<a:clrScheme name="Academic"><a:dk1><a:sysClr val="windowText" lastClr="000000"/></a:dk1>'
           '<a:lt1><a:sysClr val="window" lastClr="FFFFFF"/></a:lt1><a:dk2><a:srgbClr val="1F3864"/></a:dk2>'
           '<a:lt2><a:srgbClr val="F2F2F2"/></a:lt2><a:accent1><a:srgbClr val="2F5597"/></a:accent1>'
           '<a:accent2><a:srgbClr val="C00000"/></a:accent2><a:accent3><a:srgbClr val="548235"/></a:accent3>'
           '<a:accent4><a:srgbClr val="BF8F00"/></a:accent4><a:accent5><a:srgbClr val="7030A0"/></a:accent5>'
           '<a:accent6><a:srgbClr val="0F7B8A"/></a:accent6><a:hlink><a:srgbClr val="0563C1"/></a:hlink>'
           '<a:folHlink><a:srgbClr val="954F72"/></a:folHlink></a:clrScheme>')
    fmt = '<a:fmtScheme name="Academic"><a:fillStyleLst><a:solidFill><a:schemeClr val="phClr"/></a:solidFill></a:fillStyleLst><a:lnStyleLst/><a:effectStyleLst/><a:bgFillStyleLst/></a:fmtScheme>'
    return XML_DECL + ('<a:theme xmlns:a="%s" name="Academic"><a:themeElements>%s%s%s</a:themeElements>'
                       '<a:objectDefaults/><a:extraClrSchemeLst/></a:theme>' % (A_NS, clr, fonts, fmt))


def group_header():
    return ('<p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr>'
            '<p:grpSpPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="0" cy="0"/>'
            '<a:chOff x="0" y="0"/><a:chExt cx="0" cy="0"/></a:xfrm></p:grpSpPr>')


# ---------------------------------------------------------------------------
# Shape XML
# ---------------------------------------------------------------------------
def shape_xml(sid, name, ph_xml, lines, explicit_xfrm=None):
    """One <p:sp>. ph_xml may be '' for a plain text box; when it is a
    placeholder we deliberately emit NO <a:xfrm> so layout geometry wins."""
    sppr = "<p:spPr/>"
    if explicit_xfrm:
        x, y, cx, cy = explicit_xfrm
        sppr = ('<p:spPr><a:xfrm><a:off x="%d" y="%d"/><a:ext cx="%d" cy="%d"/></a:xfrm>'
                '<a:prstGeom prst="rect"><a:avLst/></a:prstGeom></p:spPr>' % (x, y, cx, cy))
    paras = []
    for item in lines:
        text, lvl = (item if isinstance(item, (tuple, list)) else (item, 0))
        if text is None or str(text) == "":
            continue
        ppr = '<a:pPr lvl="%d"/>' % int(lvl) if int(lvl) else '<a:pPr/>'
        paras.append('%s<a:r><a:rPr lang="en-US" dirty="0"/><a:t>%s</a:t></a:r><a:endParaRPr lang="en-US" dirty="0"/>'
                     % (ppr, esc(text)))
    tx = "<p:txBody><a:bodyPr/><a:lstStyle/>%s</p:txBody>" % ("".join(paras) or "<a:p/>")
    return ('<p:sp><p:nvSpPr><p:cNvPr id="%d" name="%s"/><p:cNvSpPr txBox="%d"/>'
            '<p:nvPr>%s</p:nvPr></p:nvSpPr>%s%s</p:sp>'
            % (sid, esc(name), 0 if ph_xml else 1, ph_xml, sppr, tx))


def table_xml(sid, table, geom):
    x, y, cx, cy = geom
    header = table.get("header") or []
    rows = table.get("rows") or []
    data = ([header] if header else []) + rows
    if not data:
        return "", None
    ncols = max(len(r) for r in data)
    grid = "".join('<a:gridCol w="%d"/>' % (cx // ncols) for _ in range(ncols))
    trs = []
    for ri, row in enumerate(data):
        tcs = []
        for ci in range(ncols):
            val = row[ci] if ci < len(row) else ""
            tcs.append('<a:tc><a:txBody><a:bodyPr/><a:lstStyle/><a:p><a:r>'
                       '<a:rPr lang="en-US" sz="1400" b="%d" dirty="0"/><a:t>%s</a:t></a:r>'
                       '<a:endParaRPr lang="en-US"/></a:p></a:txBody><a:tcPr/></a:tc>'
                       % (1 if ri == 0 and header else 0, esc(val)))
        trs.append('<a:tr h="%d">%s</a:tr>' % (max(300000, cy // max(1, len(data))), "".join(tcs)))
    xml = ('<p:graphicFrame><p:nvGraphicFramePr><p:cNvPr id="%d" name="Evidence Table"/>'
           '<p:cNvGraphicFramePr><a:graphicFrameLocks noGrp="1"/></p:cNvGraphicFramePr>'
           '<p:nvPr/></p:nvGraphicFramePr>'
           '<p:xfrm><a:off x="%d" y="%d"/><a:ext cx="%d" cy="%d"/></p:xfrm>'
           '<a:graphic><a:graphicData uri="http://schemas.openxmlformats.org/drawingml/2006/table">'
           '<a:tbl><a:tblPr firstRow="1" bandRow="1"><a:tableStyleId>%s</a:tableStyleId></a:tblPr>'
           '<a:tblGrid>%s</a:tblGrid>%s</a:tbl></a:graphicData></a:graphic></p:graphicFrame>'
           % (sid, x, y, cx, cy, "{5C22544A-7EE6-4342-B048-85BDC9FD1C3A}", grid, "".join(trs)))
    return xml, {"header": header, "rows": rows}


def picture_xml(sid, rid, geom, name):
    x, y, cx, cy = geom
    return ('<p:pic><p:nvPicPr><p:cNvPr id="%d" name="%s"/><p:cNvPicPr><a:picLocks noChangeAspect="1"/>'
            '</p:cNvPicPr><p:nvPr/></p:nvPicPr><p:blipFill><a:blip r:embed="%s"/>'
            '<a:stretch><a:fillRect/></a:stretch></p:blipFill><p:spPr>'
            '<a:xfrm><a:off x="%d" y="%d"/><a:ext cx="%d" cy="%d"/></a:xfrm>'
            '<a:prstGeom prst="rect"><a:avLst/></a:prstGeom></p:spPr></p:pic>'
            % (sid, esc(name), rid, x, y, cx, cy))


def slide_xml(page, layout, shape_specs, extra_xml=""):
    """shape_specs: [(name, ph_xml, lines, explicit_xfrm)]"""
    shapes = []
    for i, (name, ph, lines, xf) in enumerate(shape_specs, start=2):
        shapes.append(shape_xml(i, name, ph, lines, xf))
    return (XML_DECL + '<p:sld %s><p:cSld><p:spTree>%s%s%s</p:spTree></p:cSld>'
            '<p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr></p:sld>'
            % (SLIDE_NS, group_header(), "".join(shapes), extra_xml))


def notes_xml(notes_text, notes_master):
    lines = [x for x in str(notes_text or "").split("\n") if x.strip()]
    body = shape_xml(3, "Notes Placeholder", '<p:ph type="body" idx="1"/>', lines)
    sldimg = shape_xml(2, "Slide Image Placeholder", '<p:ph type="sldImg" idx="2"/>', [])
    sldnum = shape_xml(4, "Slide Number Placeholder", '<p:ph type="sldNum" idx="13"/>', [])
    return (XML_DECL + '<p:notes %s><p:cSld><p:spTree>%s%s%s%s</p:spTree></p:cSld>'
            '<p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr></p:notes>'
            % (SLIDE_NS, group_header(), sldimg, body, sldnum))


# ---------------------------------------------------------------------------
# Template inspection and layout choice
# ---------------------------------------------------------------------------
def _phs_from_xml(s, partname):
    out = []
    try:
        root = ET.fromstring(s)
    except Exception:
        return out
    for sp in root.iter("{%s}sp" % P_NS):
        ph = sp.find(".//{%s}ph" % P_NS)
        if ph is None:
            continue
        typ = ph.get("type") or "obj"
        idx = ph.get("idx") or "0"
        xf = sp.find("./{%s}spPr/{%s}xfrm" % (P_NS, A_NS))
        geom = None
        if xf is not None:
            off, ext = xf.find("{%s}off" % A_NS), xf.find("{%s}ext" % A_NS)
            if off is not None and ext is not None:
                geom = [int(off.get("x")), int(off.get("y")), int(ext.get("cx")), int(ext.get("cy"))]
        ph_xml = "<p:ph%s%s/>" % (' type="%s"' % typ if ph.get("type") else "",
                                 ' idx="%s"' % idx if ph.get("idx") else "")
        out.append({"type": typ, "idx": idx, "geom": geom, "ph_xml": ph_xml})
    return out


def inspect_template(path):
    pkg = Package(path)
    pres = pkg.text("ppt/presentation.xml")
    sz = re.search(r'<p:sldSz\b[^>]*cx="(\d+)"[^>]*cy="(\d+)"', pres) or \
         re.search(r'<p:sldSz\b[^>]*cy="(\d+)"[^>]*cx="(\d+)"', pres)
    size = [int(sz.group(1)), int(sz.group(2))] if sz else [9144000, 6858000]
    layouts = []
    for name in sorted(n for n in pkg.parts if re.match(r"ppt/slideLayouts/slideLayout\d+\.xml$", n)):
        s = pkg.text(name)
        m = re.search(r"<p:sldLayout\b[^>]*\btype=\"([^\"]+)\"", s)
        layouts.append({"part": name, "type": (m.group(1) if m else "obj"),
                        "placeholders": _phs_from_xml(s, name)})
    fonts = sorted(set(re.findall(r'typeface="([^"]+)"', pkg.text("ppt/theme/theme1.xml"))))
    return {"source": path, "slide_size": size, "layouts": layouts,
            "n_masters": len([n for n in pkg.parts if re.match(r"ppt/slideMasters/slideMaster\d+\.xml$", n)]),
            "n_layouts": len(layouts),
            "has_notes_master": any(re.match(r"ppt/notesMasters/notesMaster\d+\.xml$", n) for n in pkg.parts),
            "theme_fonts": [f for f in fonts if f],
            "parts": len(pkg.parts)}


def choose_layout(page, layouts, size):
    role = str(page.get("role") or "").lower()
    want_two = bool(page.get("table")) or len(page.get("assets") or []) >= 2
    ordered = list(layouts)
    def score(l):
        types = [p["type"] for p in l["placeholders"]]
        t = l["type"]
        s = 0
        if any(x in ("title", "ctrTitle") for x in types):
            s += 10
        body = [p for p in l["placeholders"] if p["type"] in ("body", "obj", "subTitle")]
        if body:
            s += 6
        if role in ("title", "opening", "closing"):
            s += 8 if t in ("title", "secHead", "titleOnly") else 0
            s -= 3 if body else 0
        elif want_two:
            s += 7 if t in ("twoObj", "twoTxTwoObj", "titleOnly", "blank") else 0
        else:
            s += 7 if t in ("obj", "txAndObj", "twoObj") else 0
        if t == "blank" and not body:
            s -= 4
        return s
    ordered.sort(key=score, reverse=True)
    return ordered[0] if ordered else None


def body_geom(layout, size):
    for p in layout["placeholders"]:
        if p["type"] in ("body", "obj", "subTitle") and p["geom"]:
            return p["geom"]
    return [int(size[0] * 0.07), int(size[1] * 0.28), int(size[0] * 0.86), int(size[1] * 0.62)]


# ---------------------------------------------------------------------------
# Model -> text / notes
# ---------------------------------------------------------------------------
def evidence_line(page):
    ce = page.get("claim_evidence") or {}
    loc = ce.get("locator") or page.get("locator") or ""
    src = ce.get("source") or page.get("source") or ""
    parts = [x for x in (loc, src) if x]
    return "Source: " + " | ".join(str(x) for x in parts) if parts else ""


def bullet_lines(page):
    out = []
    for c in page.get("claims") or []:
        if isinstance(c, str):
            out.append((c, 0))
        else:
            out.append((c.get("text") or "", c.get("level") or 0))
    ev = evidence_line(page)
    if ev:
        out.append((ev, 1))
    return out


def compose_notes(page):
    """Speaker notes: transitions, emphasis, supplementary evidence and Q&A.
    Deliberately does NOT repeat the slide title or claim."""
    n = page.get("notes")
    if isinstance(n, str):
        body = [n]
    else:
        n = n or {}
        body = [n.get(k) for k in ("transition", "prose", "emphasis", "supplement") if n.get(k)]
    for qa in page.get("qa") or []:
        if isinstance(qa, dict):
            body.append("Q: %s" % (qa.get("q") or ""))
            body.append("A: %s%s" % (qa.get("a") or "",
                                     (" [evidence: %s]" % qa.get("evidence")) if qa.get("evidence") else ""))
        else:
            body.append("Q&A: %s" % qa)
    ce = page.get("claim_evidence") or {}
    if ce.get("quote"):
        body.append("Verbatim evidence quote: %s" % ce["quote"])
    if ce.get("locator"):
        body.append("Primary locator: %s" % ce["locator"])
    return "\n".join(x for x in body if str(x).strip())


# ---------------------------------------------------------------------------
# Build path
# ---------------------------------------------------------------------------
def _media_ext(path):
    e = os.path.splitext(str(path))[1].lower().lstrip(".")
    return {"jpg": "jpeg", "png": "png", "jpeg": "jpeg", "gif": "gif",
            "emf": "x-emf", "wmf": "x-wmf", "svg": "svg+xml"}.get(e, e or "png")


def _add_pictures(pkg, slide_part, page, layout, size, sid_start, limitations):
    extra, placed = "", []
    assets = page.get("assets") or []
    if not assets:
        return extra, placed
    geom0 = body_geom(layout, size)
    n = len(assets)
    for i, a in enumerate(assets):
        f = a.get("file") if isinstance(a, dict) else str(a)
        if not f or not os.path.isfile(f):
            limitations.append("asset omitted (file not found): %s" % f)
            continue
        ext = _media_ext(f)
        if ext not in ("png", "jpeg", "gif", "svg+xml", "x-emf", "x-wmf"):
            limitations.append("asset omitted (unsupported raster type): %s" % f)
            continue
        try:
            data = open(f, "rb").read()
        except Exception as e:
            limitations.append("asset omitted (unreadable): %s (%s)" % (f, e))
            continue
        mname = "ppt/media/deckimg_%d.%s" % (len([k for k in pkg.parts if k.startswith("ppt/media/deckimg_")]) + 1, ext)
        pkg.set(mname, data)
        add_default(pkg, ext, "image/%s" % ("svg+xml" if ext == "svg+xml" else ext if ext in ("png", "gif", "jpeg") else ext))
        rid = add_rel(pkg, slide_part, RT + "image", "../media/%s" % os.path.basename(mname))
        x, y, cx, cy = geom0
        cw = cx // n
        geom = [x + i * cw, y, cw, cy]
        extra += picture_xml(sid_start + i, rid, geom, (a.get("caption") if isinstance(a, dict) else "") or "Evidence figure")
        placed.append({"file": f, "part": mname, "caption": a.get("caption") if isinstance(a, dict) else None,
                       "locator": a.get("locator") if isinstance(a, dict) else None,
                       "kind": a.get("kind") if isinstance(a, dict) else None})
    return extra, placed


def build(model, template, out, manifest_path=None, case=None, paper=None):
    """Build a new editable deck from a real template. Returns the manifest dict."""
    pages = model.get("slides") or []
    limitations = []
    pkg = Package(template) if template and os.path.isfile(template) else None
    if pkg is None:
        limitations.append("template not found or unreadable; generated a minimal stdlib template")
        tmp = os.path.join(os.path.dirname(os.path.abspath(out)), "_generated_template.pptx")
        make_minimal_template(tmp)
        pkg = Package(tmp)
        template = tmp
    info = inspect_template(template)
    size = info["slide_size"]
    layouts = info["layouts"]
    if not layouts:
        raise RuntimeError("template has no slideLayouts; cannot honour master/layout inheritance")

    # Remove the template's sample slides (and their notes) but keep all master,
    # layout, theme, font, footer and colour parts byte-for-byte.
    pkg.drop_prefix("ppt/slides/")
    pkg.drop_prefix("ppt/notesSlides/")
    drop_overrides(pkg, r'/ppt/(slides|notesSlides)/')
    for rel in rels_of(pkg, "ppt/presentation.xml"):
        if rel.get("Type") == RT + "slide":
            drop_rel(pkg, "ppt/presentation.xml", rel["Id"])
    notes_master = ensure_notes_master(pkg)

    entries, manifest_pages, image_rels_by_slide = [], [], {}
    for i, page in enumerate(pages, start=1):
        layout = choose_layout(page, layouts, size)
        slide_part = "ppt/slides/slide%d.xml" % i
        notes_part = "ppt/notesSlides/notesSlide%d.xml" % i
        # placeholder shapes: copy the layout's own <p:ph type/idx> verbatim
        title_ph = next((p for p in layout["placeholders"] if p["type"] in ("title", "ctrTitle")), None)
        body_ph = next((p for p in layout["placeholders"] if p["type"] in ("body", "obj", "subTitle")), None)
        specs = []
        if title_ph:
            specs.append(("Title", title_ph["ph_xml"], [(page.get("title") or page.get("claim") or "", 0)], None))
        else:
            specs.append(("Title (free text box)", "", [(page.get("title") or "", 0)],
                          [int(size[0] * .06), int(size[1] * .05), int(size[0] * .88), int(size[1] * .16)]))
            limitations.append("slide %d: layout %s has no title placeholder; added a free text box" % (i, layout["type"]))
        lines = bullet_lines(page)
        if body_ph and lines:
            specs.append(("Content", body_ph["ph_xml"], lines, None))
        elif lines:
            specs.append(("Content (free text box)", "", lines, body_geom(layout, size)))
            limitations.append("slide %d: layout %s has no body placeholder; added a free text box" % (i, layout["type"]))

        extra = ""
        table_record = None
        if page.get("table"):
            tx, table_record = table_xml(50, page["table"], body_geom(layout, size))
            extra += tx
        pics, placed = _add_pictures(pkg, slide_part, page, layout, size, 70, limitations)
        extra += pics
        image_rels_by_slide[i] = [r for r in rels_of(pkg, slide_part) if r.get("Type") == RT + "image"]

        pkg.set(slide_part, slide_xml(page, layout, specs, extra))
        add_override(pkg, slide_part, CT_SLIDE)
        rid = add_rel(pkg, "ppt/presentation.xml", RT + "slide", "slides/slide%d.xml" % i)
        entries.append((255 + i, rid))
        pkg.set(notes_part, notes_xml(compose_notes(page), notes_master))
        add_override(pkg, notes_part, CT_NOTES)
        pkg.set(rels_path(notes_part),
                XML_DECL + '<Relationships xmlns="%s"><Relationship Id="rId1" Type="%snotesMaster" '
                'Target="../notesMasters/%s"/><Relationship Id="rId2" Type="%sslide" '
                'Target="../slides/slide%d.xml"/></Relationships>'
                % (REL_NS, RT, os.path.basename(notes_master), RT, i))
        manifest_pages.append({
            "index": i, "id": page.get("id") or "S%d" % i, "role": page.get("role"),
            "title": page.get("title"), "claim": page.get("claim"),
            "evidence_strength": page.get("evidence_strength"),
            "claim_evidence": page.get("claim_evidence") or {},
            "bullets": [{"text": t, "level": l} for t, l in lines],
            "table": table_record, "assets": placed,
            "notes": compose_notes(page),
            "layout": {"part": layout["part"], "type": layout["type"],
                       "placeholders": [p["ph_xml"] for p in layout["placeholders"]]},
            "slide_part": slide_part, "notes_part": notes_part,
        })

    # Build the final rels file per slide: rId1=layout, rId2=notes, rId3+=images.
    for i, page in enumerate(pages, start=1):
        sp = "ppt/slides/slide%d.xml" % i
        rp = rels_path(sp)
        image_rels = image_rels_by_slide.get(i, [])
        s = (XML_DECL + '<Relationships xmlns="%s">' % REL_NS)
        layout_part = manifest_pages[i - 1]["layout"]["part"]
        s += '<Relationship Id="rId1" Type="%sslideLayout" Target="../slideLayouts/%s"/>' % (RT, os.path.basename(layout_part))
        s += '<Relationship Id="rId2" Type="%snotesSlide" Target="../notesSlides/notesSlide%d.xml"/>' % (RT, i)
        used = {1, 2}
        for r in image_rels:
            rid = r["Id"]
            m = re.search(r"rId(\d+)", rid)
            if m and int(m.group(1)) in used:
                rid = "rId%d" % (max(used) + 1)
                used.add(max(used) + 1)
            s += '<Relationship Id="%s" Type="%s" Target="%s"/>' % (rid, r["Type"], esc(r.get("Target", "")))
        s += "</Relationships>"
        pkg.set(rp, s)
        # rewrite r:embed ids in document order to match the rels we just wrote
        xml = pkg.text(sp)
        embeds = re.findall(r'r:embed="(rId\d+)"', xml)
        if embeds:
            ids = re.findall(r'<Relationship Id="(rId\d+)" Type="%simage"' % re.escape(RT), s)
            it = iter(ids)
            xml = re.sub(r'r:embed="rId\d+"', lambda m: 'r:embed="%s"' % next(it, m.group(0)), xml)
            pkg.set(sp, xml)

    set_sld_id_list(pkg, entries)
    pkg.write(out)

    manifest = {
        "engine": "stdlib-ooxml-template-inheritance/2.0",
        "deck": out, "template": template, "case": case, "paper": paper,
        "slide_size": size,
        "template_info": {"n_masters": info["n_masters"], "n_layouts": info["n_layouts"],
                          "theme_fonts": info["theme_fonts"],
                          "has_notes_master": info["has_notes_master"],
                          "preserved_parts": [k for k in sorted(pkg.parts)
                                              if k.startswith(("ppt/slideMasters/", "ppt/slideLayouts/", "ppt/theme/", "ppt/fonts/"))]},
        "n_slides": len(pages), "pages": manifest_pages,
        "limitations": limitations,
    }
    if manifest_path:
        os.makedirs(os.path.dirname(os.path.abspath(manifest_path)), exist_ok=True)
        with open(manifest_path, "w", encoding="utf-8") as f:
            json.dump(manifest, f, ensure_ascii=False, indent=2)
    return manifest


# ---------------------------------------------------------------------------
# Edit/adapt path (starting deck)
# ---------------------------------------------------------------------------
def _replace_text_in_slide(xml, old, new, first_only=True):
    """Replace the exact text of an <a:t> run, preserving all other XML."""
    def repl(m):
        body = m.group(2)
        if norm(re.sub(r"<[^>]+>", "", body)) == norm(old) or norm(old) in norm(re.sub(r"<[^>]+>", "", body)):
            return m.group(1) + esc(new) + m.group(3)
        return m.group(0)
    return re.sub(r"(<a:t>)([\s\S]*?)(</a:t>)", repl, xml, count=1 if first_only else 0)


def edit(start, edits, out, manifest_path=None, change_log=None):
    pkg = Package(start)
    limitations, changes, preserved = [], [], []
    ops = edits.get("ops") or []
    slide_parts = sorted([n for n in pkg.parts if re.match(r"ppt/slides/slide\d+\.xml$", n)],
                         key=lambda x: int(re.search(r"slide(\d+)", x).group(1)))
    notes_master = ensure_notes_master(pkg)
    for i, op in enumerate(ops):
        kind = op.get("op") or op.get("type")
        idx = int(op.get("slide") or op.get("index") or 0)
        if idx < 1 or idx > len(slide_parts):
            limitations.append("edit %d skipped: slide index %s out of range" % (i, idx))
            continue
        sp = slide_parts[idx - 1]
        np = "ppt/notesSlides/notesSlide%d.xml" % idx
        before, after, target = "", "", ""
        if kind in ("retitle", "set_title", "set_text"):
            old, new = op.get("old") or op.get("from"), op.get("new") or op.get("to") or op.get("text")
            if not old or new is None:
                limitations.append("edit %d skipped: missing old/new" % i)
                continue
            xml = pkg.text(sp)
            xml2 = _replace_text_in_slide(xml, old, new)
            if xml2 == xml:
                limitations.append("edit %d: text '%s' not found on slide %d" % (i, str(old)[:40], idx))
                continue
            pkg.set(sp, xml2)
            before, after, target = str(old), str(new), sp
        elif kind == "set_notes":
            text = op.get("text") or ""
            if np not in pkg.parts:
                pkg.set(np, notes_xml(text, notes_master))
                add_override(pkg, np, CT_NOTES)
                nrid = "rId2"
                rp = rels_path(sp)
                if 'Type="%snotesSlide"' % RT not in pkg.text(rp):
                    add_rel(pkg, sp, RT + "notesSlide", "../notesSlides/notesSlide%d.xml" % idx)
                pkg.set(rels_path(np),
                        XML_DECL + '<Relationships xmlns="%s"><Relationship Id="rId1" Type="%snotesMaster" '
                        'Target="../notesMasters/%s"/><Relationship Id="rId2" Type="%sslide" '
                        'Target="../slides/%s"/></Relationships>'
                        % (REL_NS, RT, os.path.basename(notes_master), RT, os.path.basename(sp)))
            else:
                xml = pkg.text(np)
                m = re.search(r'(<p:sp>\s*<p:nvSpPr>[\s\S]*?type="body"[\s\S]*?<p:txBody>)([\s\S]*?)(</p:txBody>)', xml)
                if m:
                    paras = "".join('<a:p><a:r><a:rPr lang="en-US" dirty="0"/><a:t>%s</a:t></a:r></a:p>' % esc(l)
                                    for l in str(text).split("\n") if l.strip())
                    pkg.set(np, xml[:m.start(2)] + "<a:bodyPr/><a:lstStyle/>" + paras + xml[m.end(2):])
                else:
                    limitations.append("edit %d: notes body placeholder not found" % i)
            before, after, target = "(previous notes)", str(text), np
        elif kind in ("add_evidence_footer", "add_source_line"):
            text = op.get("text") or evidence_line(op)
            if text:
                xml = pkg.text(sp)
                geom = body_geom({"placeholders": []}, [9144000, 6858000])
                box = shape_xml(200 + i, "Evidence Source", "", [(text, 0)],
                                [geom[0], int(geom[1] + geom[3] * .88), geom[2], int(geom[3] * .12)])
                pkg.set(sp, xml.replace("</p:spTree>", box + "</p:spTree>"))
                before, after, target = "(none)", text, sp
        else:
            limitations.append("edit %d: unsupported op '%s'" % (i, kind))
            continue
        changes.append({"op": kind, "slide": idx, "target": target, "before": before,
                        "after": after, "reason": op.get("reason") or op.get("evidence") or ""})
    preserved = [n for n in sorted(pkg.parts) if n not in {c["target"] for c in changes}]
    pkg.write(out)
    report = {"engine": "stdlib-ooxml-edit/2.0", "deck": out, "start": start,
              "n_slides": len(slide_parts), "changes": changes,
              "preserved_parts": preserved, "limitations": limitations}
    if manifest_path:
        os.makedirs(os.path.dirname(os.path.abspath(manifest_path)), exist_ok=True)
        with open(manifest_path, "w", encoding="utf-8") as f:
            json.dump(report, f, ensure_ascii=False, indent=2)
    if change_log:
        with open(change_log, "w", encoding="utf-8") as f:
            for c in changes:
                f.write(json.dumps(c, ensure_ascii=False) + "\n")
    return report


# ---------------------------------------------------------------------------
# Read-back verification
# ---------------------------------------------------------------------------
def read_back(path):
    pkg = Package(path)
    slides = []
    for name in sorted([n for n in pkg.parts if re.match(r"ppt/slides/slide\d+\.xml$", n)],
                       key=lambda x: int(re.search(r"slide(\d+)", x).group(1))):
        xml = pkg.text(name)
        texts = [_xunesc(re.sub(r"<[^>]+>", "", t)) for t in re.findall(r"<a:t>([\s\S]*?)</a:t>", xml)]
        notes_name = "ppt/notesSlides/notesSlide%d.xml" % int(re.search(r"slide(\d+)", name).group(1))
        notes = [_xunesc(t) for t in re.findall(r"<a:t>([\s\S]*?)</a:t>", pkg.text(notes_name))] if notes_name in pkg.parts else []
        slides.append({"part": name, "texts": texts, "notes": notes,
                       "placeholders": re.findall(r"<p:ph\b[^>]*/>", xml),
                       "ph_with_xfrm": len(re.findall(r"<p:sp>[\s\S]{0,600}?<p:ph[\s\S]{0,300}?<a:xfrm", xml)),
                       "rels": rels_of(pkg, name)})
    dangling = []
    for s in slides:
        for r in s["rels"]:
            tgt = r.get("Target", "")
            resolved = os.path.normpath(os.path.join(os.path.dirname(s["part"]), tgt)).replace("\\", "/")
            if not tgt.startswith("http") and resolved not in pkg.parts:
                dangling.append({"slide": s["part"], "rid": r.get("Id"), "target": tgt})
    return {"deck": path, "presentation": pkg.text("ppt/presentation.xml"),
            "sld_ids": re.findall(r'<p:sldId\b[^>]*id="(\d+)"[^>]*r:id="(rId\d+)"', pkg.text("ppt/presentation.xml")),
            "slides": slides, "dangling_rels": dangling,
            "content_types": pkg.text("[Content_Types].xml"),
            "n_parts": len(pkg.parts)}


# ---------------------------------------------------------------------------
# Synthetic template generator (self-test / no-template fallback)
# ---------------------------------------------------------------------------
def make_minimal_template(out):
    """Create a real master/layout/theme based editable template with stdlib only."""
    pkg = Package()
    pkg.set("[Content_Types].xml", XML_DECL + '<Types xmlns="%s">'
            '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            '<Default Extension="xml" ContentType="application/xml"/>'
            '<Override PartName="/ppt/presentation.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.presentation+xml"/>'
            '</Types>' % CT_NS)
    pkg.set("_rels/.rels", XML_DECL + '<Relationships xmlns="%s"><Relationship Id="rId1" '
            'Type="%sofficeDocument" Target="ppt/presentation.xml"/></Relationships>' % (REL_NS, RT))
    for p, ct in [("ppt/slideMasters/slideMaster1.xml", "application/vnd.openxmlformats-officedocument.presentationml.slideMaster+xml"),
                  ("ppt/slideLayouts/slideLayout1.xml", CT_LAYOUT),
                  ("ppt/slideLayouts/slideLayout2.xml", CT_LAYOUT),
                  ("ppt/theme/theme1.xml", CT_THEME)]:
        add_override(pkg, p, ct)
    pkg.set("ppt/theme/theme1.xml", theme_xml())
    master_ph = "".join(shape_xml(2 + i, "Master %s" % t, '<p:ph type="%s" idx="%d"/>' % (t, idx), [])
                        for i, (t, idx) in enumerate([("title", 0), ("body", 1), ("dt", 2), ("ftr", 3), ("sldNum", 4)]))
    pkg.set("ppt/slideMasters/slideMaster1.xml",
            XML_DECL + '<p:sldMaster %s><p:cSld><p:spTree>%s%s</p:spTree></p:cSld><p:clrMap '
            'bg1="lt1" tx1="dk1" bg2="lt2" tx2="dk2" accent1="accent1" accent2="accent2" '
            'accent3="accent3" accent4="accent4" accent5="accent5" accent6="accent6" '
            'hlink="hlink" folHlink="folHlink"/><p:sldLayoutIdLst>'
            '<p:sldLayoutId id="2147483649" r:id="rId1"/><p:sldLayoutId id="2147483650" r:id="rId2"/>'
            '</p:sldLayoutIdLst><p:txStyles><p:titleStyle/><p:bodyStyle/><p:otherStyle/></p:txStyles></p:sldMaster>'
            % (SLIDE_NS, group_header(), master_ph))
    pkg.set(rels_path("ppt/slideMasters/slideMaster1.xml"),
            XML_DECL + '<Relationships xmlns="%s"><Relationship Id="rId1" Type="%sslideLayout" '
            'Target="../slideLayouts/slideLayout1.xml"/><Relationship Id="rId2" Type="%sslideLayout" '
            'Target="../slideLayouts/slideLayout2.xml"/><Relationship Id="rId3" Type="%stheme" '
            'Target="../theme/theme1.xml"/></Relationships>' % (REL_NS, RT, RT, RT))
    W, H = 9144000, 6858000
    def layout(typ, phs, fname):
        shapes = "".join(shape_xml(2 + i, "%s placeholder" % t,
                                   '<p:ph%s%s/>' % (' type="%s"' % t if t in ("title", "ctrTitle") else "",
                                                    ' idx="%d"' % idx if idx else ""),
                                   [], g)
                         for i, (t, idx, g) in enumerate(phs))
        pkg.set(fname, XML_DECL + '<p:sldLayout %s type="%s" preserve="1"><p:cSld name="%s">'
                '<p:spTree>%s%s</p:spTree></p:cSld><p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr></p:sldLayout>'
                % (SLIDE_NS, typ, typ, group_header(), shapes))
        pkg.set(rels_path(fname), XML_DECL + '<Relationships xmlns="%s"><Relationship Id="rId1" '
                'Type="%sslideMaster" Target="../slideMasters/slideMaster1.xml"/></Relationships>' % (REL_NS, RT))
    layout("title", [("title", 0, [int(W * .07), int(H * .20), int(W * .86), int(H * .22)]),
                     ("obj", 1, [int(W * .10), int(H * .52), int(W * .80), int(H * .25)])],
           "ppt/slideLayouts/slideLayout1.xml")
    layout("obj", [("title", 0, [int(W * .07), int(H * .05), int(W * .86), int(H * .15)]),
                   ("obj", 1, [int(W * .07), int(H * .24), int(W * .86), int(H * .66)])],
           "ppt/slideLayouts/slideLayout2.xml")
    pkg.set("ppt/presentation.xml",
            XML_DECL + '<p:presentation %s saveSubsetFonts="1"><p:sldMasterIdLst>'
            '<p:sldMasterId id="2147483648" r:id="rId1"/></p:sldMasterIdLst>'
            '<p:sldIdLst/><p:sldSz cx="%d" cy="%d" type="screen4x3"/>'
            '<p:notesSz cx="%d" cy="%d"/><p:defaultTextStyle/></p:presentation>'
            % (SLIDE_NS, W, H, H, W))
    pkg.set(rels_path("ppt/presentation.xml"),
            XML_DECL + '<Relationships xmlns="%s"><Relationship Id="rId1" Type="%sslideMaster" '
            'Target="slideMasters/slideMaster1.xml"/><Relationship Id="rId2" Type="%stheme" '
            'Target="theme/theme1.xml"/></Relationships>' % (REL_NS, RT, RT))
    pkg.write(out)
    return out
