#!/usr/bin/env python3
"""Read-only inspection of a .pptx/.potx template or starting deck."""
import argparse
import json
import os
import re
import sys
import zipfile

KINDS = {1: "title", 2: "body", 3: "ctrTitle", 4: "subTitle", 5: "vertTitle",
         6: "vertBody", 7: "obj", 8: "chart", 9: "bitmap", 10: "media",
         11: "orgChart", 12: "tbl", 13: "sldNum", 14: "hdr", 15: "ftr",
         16: "dt", 17: "vertObj", 18: "pic"}


def inspect_with_pptx(path):
    from pptx import Presentation
    from pptx.util import Emu
    prs = Presentation(path)
    layouts = []
    for li, layout in enumerate(prs.slide_layouts):
        phs = []
        for ph in layout.placeholders:
            phs.append({
                "idx": ph.placeholder_format.idx,
                "kind": KINDS.get(int(ph.placeholder_format.type), "other"),
                "name": ph.name,
                "box_in": [round(Emu(ph.left).inches, 2) if ph.left is not None else None,
                           round(Emu(ph.top).inches, 2) if ph.top is not None else None,
                           round(Emu(ph.width).inches, 2) if ph.width is not None else None,
                           round(Emu(ph.height).inches, 2) if ph.height is not None else None],
            })
        layouts.append({"index": li, "name": layout.name, "placeholders": phs})
    slides = []
    for si, slide in enumerate(prs.slides, start=1):
        texts = []
        for sh in slide.shapes:
            if sh.has_text_frame and sh.text_frame.text.strip():
                texts.append(sh.text_frame.text.strip()[:120])
        slides.append({"index": si, "layout": slide.slide_layout.name,
                       "n_shapes": len(slide.shapes), "texts": texts[:6]})
    fonts = []
    try:
        with zipfile.ZipFile(path) as z:
            for name in z.namelist():
                if name.startswith("ppt/theme/") and name.endswith(".xml"):
                    xml = z.read(name).decode("utf-8", "ignore")
                    fonts = sorted(set(re.findall(r'typeface="([^"]+)"', xml)))
                    break
    except Exception:
        pass
    return {
        "engine": "python-pptx",
        "slide_size_in": [round(Emu(prs.slide_width).inches, 2), round(Emu(prs.slide_height).inches, 2)],
        "n_layouts": len(layouts), "layouts": layouts,
        "n_slides": len(slides), "slides": slides, "theme_fonts": fonts,
    }


def inspect_zip(path):
    with zipfile.ZipFile(path) as z:
        names = [n for n in z.namelist() if re.match(r"ppt/slideLayouts/slideLayout\d+\.xml$", n)]
        pres = [n for n in z.namelist() if n == "ppt/presentation.xml"]
        size = None
        if pres:
            xml = z.read(pres[0]).decode("utf-8", "ignore")
            m = re.search(r'sldSz[^>]*cx="(\d+)"[^>]*cy="(\d+)"', xml)
            if m:
                size = [round(int(m.group(1)) / 914400, 2), round(int(m.group(2)) / 914400, 2)]
        layouts = []
        for n in sorted(names):
            xml = z.read(n).decode("utf-8", "ignore")
            nm = re.search(r'name="([^"]+)"', xml)
            layouts.append({"name": nm.group(1) if nm else n,
                            "n_placeholders": len(re.findall(r"<p:ph\b", xml))})
        return {"engine": "zipfile", "slide_size_in": size, "n_layouts": len(layouts),
                "layouts": layouts, "n_slides": None, "theme_fonts": []}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("template")
    ap.add_argument("-o", "--out", required=True)
    args = ap.parse_args()
    if not os.path.isfile(args.template):
        print(json.dumps({"status": "error", "error": "template not found"}, ensure_ascii=False))
        return 2
    try:
        import pptx  # noqa: F401
        rep = inspect_with_pptx(args.template)
    except Exception as e:
        rep = inspect_zip(args.template)
        rep["warning"] = "python-pptx unavailable or failed (%s); limited geometry" % str(e)[:160]
    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(rep, f, ensure_ascii=False, indent=2)
    print(json.dumps({"status": "ok", "engine": rep.get("engine"),
                      "n_layouts": rep.get("n_layouts"), "n_slides": rep.get("n_slides"),
                      "theme_fonts": rep.get("theme_fonts", [])[:6], "out": args.out}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
