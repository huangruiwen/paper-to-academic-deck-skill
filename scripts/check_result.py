#!/usr/bin/env python3
"""Validate result.json before finishing: baseline, contract coverage, artifacts, image budget."""
import argparse
import json
import os
import sys

BASELINE = ["case_id", "status", "sources", "uncertainty", "change_records"]


def load(p):
    with open(p, "r", encoding="utf-8-sig") as f:
        return json.load(f)


def contract_fields(case):
    if not isinstance(case, dict):
        return []
    for k in ("output_contract", "outputContract", "output_schema", "outputSchema", "output"):
        if k in case:
            oc = case[k]
            if isinstance(oc, dict):
                inner = oc.get("fields") if isinstance(oc.get("fields"), (dict, list)) else None
                if inner is not None:
                    return contract_fields({"output_contract": inner})
                return list(oc.keys())
            if isinstance(oc, list):
                return [x if isinstance(x, str) else x.get("name", "?") for x in oc]
    return []


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--result", required=True)
    ap.add_argument("--case", default=None)
    ap.add_argument("--base", default=None)
    args = ap.parse_args()
    if not os.path.isfile(args.result):
        print(json.dumps({"status": "fail", "errors": ["result.json missing"]}))
        return 2
    result = load(args.result)
    case = load(args.case) if args.case and os.path.isfile(args.case) else None
    errors = []
    for f in BASELINE:
        if f not in result:
            errors.append("missing baseline field: %s" % f)
    if result.get("status") and result["status"] not in ("complete", "partial", "failed", "pending"):
        errors.append("invalid status: %s" % result["status"])
    fields = contract_fields(case)
    null_reasons = result.get("null_reasons") or {}
    filled = nulled = 0
    for f in fields:
        if f not in result:
            errors.append("contract field absent: %s" % f)
        elif result[f] is None:
            if f in null_reasons:
                nulled += 1
            else:
                errors.append("contract field %s is null without null_reasons entry" % f)
        else:
            filled += 1
    bases = [os.path.dirname(os.path.abspath(args.result))]
    if args.base:
        bases.append(os.path.abspath(args.base))
    bases.append(os.getcwd())
    png_count = 0

    def walk(node, path):
        nonlocal png_count
        if isinstance(node, dict):
            for k, v in node.items():
                if k in ("path", "pptx", "pdf", "deck", "file", "png") and isinstance(v, str):
                    if v.lower().endswith(".png"):
                        png_count += 1
                    if v and ("\\" in v or "/" in v or "." in v) and not any(
                            os.path.exists(v if os.path.isabs(v) else os.path.join(b, v)) for b in bases):
                        errors.append("artifact path does not exist: %s (%s)" % (v, path))
                else:
                    walk(v, path + "." + str(k))
        elif isinstance(node, list):
            for i, v in enumerate(node):
                walk(v, "%s[%d]" % (path, i))

    walk(result, "$")
    if png_count > 2:
        errors.append("too many PNG previews referenced (%d > 2); judge image budget risk" % png_count)
    report = {"status": "pass" if not errors else "fail", "contract_fields": len(fields),
              "filled": filled, "nulled_with_reason": nulled,
              "coverage": round((filled + nulled) / len(fields), 3) if fields else 1.0,
              "png_refs": png_count, "errors": errors[:30]}
    print(json.dumps(report, ensure_ascii=False))
    return 0 if not errors else 1


if __name__ == "__main__":
    sys.exit(main())
