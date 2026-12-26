#!/usr/bin/env python3
"""Zero-dependency Amazon KDP spine, cover-wrap, margin, and preflight CLI.

Matches Amazon KDP paperback and hardcover (case laminate) specifications:
- https://kdp.amazon.com/en_US/help/topic/G201953020
- https://kdp.amazon.com/en_US/help/topic/G201834180

Usage:
  kdp-preflight pdf manuscript.pdf --paper white
  kdp-preflight cover --trim 5.5x8.5 --pages 174 --paper white
  kdp-preflight cover --trim 6x9 --pages 300 --paper cream --binding hardcover
  kdp-preflight check --trim 6x9 --pages 320 --paper white --inside 0.5 --outside 0.5
"""

from __future__ import annotations

import math
import argparse
import json
import re
import sys
import zlib
from pathlib import Path
from typing import Any

MM_TO_IN = 1.0 / 25.4
PAPER = {"white": 0.002252, "cream": 0.0025}
BLEED = 0.125
SPINE_TEXT_MIN_PAPERBACK = 79
CASE = {
    "wrap": 15 * MM_TO_IN,
    "side": 5 * MM_TO_IN,
    "top": 3 * MM_TO_IN,
    "hinge": 10 * MM_TO_IN,
    "spine": 0.189,
    "clear": 0.125,
    "min_pages": 75,
    "max_pages": 550,
}
CASE_TRIMS = [(5.5, 8.5), (6.0, 9.0), (6.14, 9.21), (7.0, 10.0), (8.25, 11.0)]
MIN_DPI = 300


def parse_pair(val: str) -> tuple[float, float]:
    cleaned = val.lower().replace("×", "x").replace(" ", "")
    parts = cleaned.split("x")
    if len(parts) != 2:
        raise ValueError(f"Expected WxH (e.g. 6x9), got: {val}")
    w, h = float(parts[0]), float(parts[1])
    if not (0 < w < math.inf and 0 < h < math.inf):
        raise ValueError(f"Dimensions must be positive, got: {val}")
    return w, h


def kdp_inside_min(pages: int) -> float:
    if pages <= 150:
        return 0.375
    if pages <= 300:
        return 0.5
    if pages <= 500:
        return 0.625
    if pages <= 700:
        return 0.75
    return 0.875


# Amazon.com KDP GVBQ3CMEQW3W2VL6, black ink (white, cream).
TRIM_MAX = {
    (8.25, 6): (800, 750), (8.25, 8.25): (800, 750),
    (8.5, 8.5): (590, 550), (8.5, 11): (590, 550), (8.27, 11.69): (780, 730),
}
STANDARD_TRIMS = {(5, 8), (5.06, 7.81), (5.25, 8), (5.5, 8.5), (6, 9),
                  (6.14, 9.21), (6.69, 9.61), (7, 10), (7.44, 9.69), (7.5, 9.25), (8, 10), *TRIM_MAX}


def kdp_page_range(paper: str, binding: str, trim: tuple[float, float] = (6, 9)) -> tuple[int, int]:
    if binding == "hardcover":
        return CASE["min_pages"], CASE["max_pages"]
    return 24, TRIM_MAX.get(trim, (828, 776))[int(paper == "cream")]


def compute_cover(trim_w: float, trim_h: float, pages: int, paper: str = "white", binding: str = "paperback") -> dict[str, Any]:
    if paper not in PAPER:
        raise ValueError(f"paper must be 'white' or 'cream', got {paper}")
    if binding not in {"paperback", "hardcover"}:
        raise ValueError(f"binding must be 'paperback' or 'hardcover', got {binding}")

    even_pages = pages + (pages % 2)
    hard = binding == "hardcover"
    spine = even_pages * PAPER[paper] + (CASE["spine"] if hard else 0.0)
    edge = CASE["wrap"] if hard else BLEED
    pw = trim_w + CASE["side"] if hard else trim_w
    ph = trim_h + 2 * CASE["top"] if hard else trim_h
    wrap_w = 2 * (pw + edge) + spine
    wrap_h = ph + 2 * edge
    spine_text_allowed = True if hard else even_pages >= SPINE_TEXT_MIN_PAPERBACK

    return {
        "binding": binding,
        "paper": paper,
        "trim_in": [round(trim_w, 3), round(trim_h, 3)],
        "pages_input": pages,
        "pages_even": even_pages,
        "spine_in": round(spine, 3),
        "wrap_width_in": round(wrap_w, 3),
        "wrap_height_in": round(wrap_h, 3),
        "spine_text_allowed": spine_text_allowed,
        "min_inside_margin_in": kdp_inside_min(even_pages),
        "page_range": list(kdp_page_range(paper, binding, (trim_w, trim_h))),
    }


def run_preflight(
    trim_w: float,
    trim_h: float,
    pages: int,
    paper: str = "white",
    binding: str = "paperback",
    inside: float | None = None,
    outside: float | None = None,
    bleed: bool = False,
    image_px: tuple[float, float] | None = None,
    image_in: tuple[float, float] | None = None,
) -> list[dict[str, Any]]:
    checks: list[dict[str, Any]] = []
    min_p, max_p = kdp_page_range(paper, binding, (trim_w, trim_h))
    checks.append(
        {
            "id": "page-count",
            "ok": min_p <= pages <= max_p,
            "message": f"{pages} pages is within KDP {binding} ({paper}) range {min_p}-{max_p}."
            if min_p <= pages <= max_p
            else f"{pages} pages is outside KDP {binding} ({paper}) range {min_p}-{max_p}.",
        }
    )

    if binding == "hardcover":
        trim_ok = any(abs(trim_w - w) < 1e-3 and abs(trim_h - h) < 1e-3 for w, h in CASE_TRIMS)
        checks.append(
            {
                "id": "hardcover-trim",
                "ok": trim_ok,
                "message": f"{trim_w}x{trim_h} in is a supported KDP hardcover trim."
                if trim_ok
                else f"KDP hardcover only supports: {', '.join(f'{w}x{h}' for w, h in CASE_TRIMS)} in.",
            }
        )
    else:
        trim_ok = 4.0 <= trim_w <= 8.5 and 6.0 <= trim_h <= 11.69
        checks.append(
            {
                "id": "paperback-trim",
                "ok": trim_ok,
                "message": f"{trim_w}x{trim_h} in is within KDP paperback bounds (4-8.5 x 6-11.69 in)."
                if trim_ok
                else f"{trim_w}x{trim_h} in is outside KDP paperback bounds (4-8.5 x 6-11.69 in).",
            }
        )

        if trim_ok and (trim_w, trim_h) not in STANDARD_TRIMS:
            checks.append({"id": "custom-trim", "ok": False,
                           "message": "Custom trim. Confirm the page limit with KDP before printing."})

    req_in = kdp_inside_min(pages)
    if inside is not None:
        checks.append(
            {
                "id": "inside-margin",
                "ok": inside >= req_in,
                "message": f"Inside margin {inside} in meets KDP minimum {req_in} in for {pages} pages."
                if inside >= req_in
                else f"Inside margin {inside} in is below KDP minimum {req_in} in for {pages} pages.",
            }
        )

    req_out = 0.375 if bleed else 0.25
    if outside is not None:
        checks.append(
            {
                "id": "outside-margin",
                "ok": outside >= req_out,
                "message": f"Outside margin {outside} in meets KDP minimum {req_out} in ({'bleed' if bleed else 'no bleed'})."
                if outside >= req_out
                else f"Outside margin {outside} in is below KDP minimum {req_out} in ({'bleed' if bleed else 'no bleed'}).",
            }
        )

    if image_px and image_in:
        dpi = round(min(image_px[0] / image_in[0], image_px[1] / image_in[1]))
        checks.append(
            {
                "id": "image-dpi",
                "ok": dpi >= MIN_DPI,
                "message": f"Image prints at {dpi} dpi (minimum {MIN_DPI} dpi)."
                if dpi >= MIN_DPI
                else f"Image prints at {dpi} dpi; KDP requires at least {MIN_DPI} dpi.",
            }
        )

    return checks


MAX_PDF_BYTES = 700 * 1024 * 1024
MAX_OBJSTM_STREAM_BYTES = 16 * 1024 * 1024
MAX_OBJSTM_TOTAL_BYTES = 64 * 1024 * 1024
_MAX_OBJSTM_DICT_SCAN = 65536

_PDF_BOX_RE = re.compile(rb"/(TrimBox|MediaBox)\s*\[\s*([+-]?\d+(?:\.\d+)?)\s+([+-]?\d+(?:\.\d+)?)\s+([+-]?\d+(?:\.\d+)?)\s+([+-]?\d+(?:\.\d+)?)\s*\]")
_PDF_PAGES_COUNT_RE = re.compile(rb"/Type\s*/Pages\b[^>]*?/Count\s+(\d+)|/Count\s+(\d+)[^>]*?/Type\s*/Pages\b", re.S)
_PDF_PAGE_LEAF_RE = re.compile(rb"/Type\s*/Page(?![A-Za-z])")
_PDF_OBJSTM_TYPE_RE = re.compile(rb"/Type\s*/ObjStm(?![A-Za-z0-9_])")
_PDF_DICT_TOKEN_RE = re.compile(rb"<<|>>")
_PDF_STREAM_HEAD_RE = re.compile(rb"\s*stream(?:\r\n|\n)")


def _iter_pdf_objstms(raw: bytes) -> list[tuple[bytes, bytes]]:
    streams: list[tuple[bytes, bytes]] = []
    last_end = 0
    for m in _PDF_OBJSTM_TYPE_RE.finditer(raw):
        start, end = m.span()
        if start < last_end:
            continue
        window_start = max(last_end, start - _MAX_OBJSTM_DICT_SCAN)
        depth = 0
        dict_start = -1
        for tok in reversed(list(_PDF_DICT_TOKEN_RE.finditer(raw, window_start, start))):
            if tok.group(0) == b">>":
                depth += 1
            elif depth == 0:
                dict_start = tok.start()
                break
            else:
                depth -= 1
        if dict_start < 0:
            continue

        depth = 1
        dict_end = -1
        scan_end = min(len(raw), dict_start + _MAX_OBJSTM_DICT_SCAN)
        for tok in _PDF_DICT_TOKEN_RE.finditer(raw, dict_start + 2, scan_end):
            if tok.group(0) == b"<<":
                depth += 1
            else:
                depth -= 1
                if depth == 0:
                    dict_end = tok.end()
                    break
        if dict_end < end:
            continue

        head = _PDF_STREAM_HEAD_RE.match(raw, dict_end)
        if not head:
            continue
        stream_start = head.end()
        stream_end = raw.find(b"endstream", stream_start)
        if stream_end < 0:
            continue
        last_end = stream_end + len(b"endstream")
        streams.append((raw[dict_start + 2 : dict_end - 2], raw[stream_start:stream_end]))
    return streams


def _extract_pdf_text_blobs(
    raw: bytes,
    max_stream_bytes: int | None = None,
    max_total_bytes: int | None = None,
) -> list[bytes]:
    stream_cap = MAX_OBJSTM_STREAM_BYTES if max_stream_bytes is None else max_stream_bytes
    total_cap = MAX_OBJSTM_TOTAL_BYTES if max_total_bytes is None else max_total_bytes
    if stream_cap <= 0 or total_cap <= 0:
        raise ValueError("ObjStm decompression limits must be positive.")

    blobs = [raw]
    total_decompressed = 0
    for dict_bytes, stream_bytes in _iter_pdf_objstms(raw):
        if b"/FlateDecode" in dict_bytes:
            remaining = total_cap - total_decompressed
            limit = min(stream_cap, remaining)
            decompressor = zlib.decompressobj()
            try:
                out = decompressor.decompress(stream_bytes, limit + 1)
            except zlib.error:
                continue
            if len(out) > limit or decompressor.unconsumed_tail:
                if limit == stream_cap:
                    raise ValueError(
                        f"PDF /ObjStm stream exceeds {stream_cap} byte decompression limit."
                    )
                raise ValueError(
                    f"PDF /ObjStm streams exceed {total_cap} byte cumulative decompression limit."
                )
            if not decompressor.eof:
                continue
            total_decompressed += len(out)
            blobs.append(out)
        else:
            blobs.append(stream_bytes)
    return blobs


def inspect_pdf(path: Path, max_pdf_bytes: int | None = None) -> dict[str, Any]:
    """Read page count and page trim dimensions (inches) from a PDF with zero third-party deps."""
    pdf_cap = MAX_PDF_BYTES if max_pdf_bytes is None else max_pdf_bytes
    if pdf_cap <= 0:
        raise ValueError(f"max_pdf_bytes must be positive, got {pdf_cap}")
    size = path.stat().st_size
    if size > pdf_cap:
        raise ValueError(f"PDF file exceeds {pdf_cap} byte limit ({size} bytes): {path}")

    chunks: list[bytes] = []
    read_total = 0
    with path.open("rb") as f:
        while True:
            want = min(64 * 1024, pdf_cap + 1 - read_total)
            chunk = f.read(want)
            if not chunk:
                break
            read_total += len(chunk)
            if read_total > pdf_cap:
                raise ValueError(f"PDF file exceeds {pdf_cap} byte limit: {path}")
            chunks.append(chunk)
    raw = chunks[0] if len(chunks) == 1 else b"".join(chunks)
    if not raw.startswith(b"%PDF-"):
        raise ValueError(f"Not a valid PDF file: {path}")

    blobs = _extract_pdf_text_blobs(raw)
    combined = b"\n".join(blobs)

    counts = [int(m.group(1) or m.group(2)) for m in _PDF_PAGES_COUNT_RE.finditer(combined)]
    leaf_pages = len(_PDF_PAGE_LEAF_RE.findall(combined))
    pages = max(counts) if counts else leaf_pages
    if pages <= 0:
        raise ValueError(f"Could not determine page count in {path} (encrypted or unsupported PDF).")

    trim_boxes: list[tuple[float, float]] = []
    media_boxes: list[tuple[float, float]] = []
    for m in _PDF_BOX_RE.finditer(combined):
        kind = m.group(1)
        x0, y0, x1, y1 = (float(m.group(i)) for i in (2, 3, 4, 5))
        w_in = round(abs(x1 - x0) / 72.0, 3)
        h_in = round(abs(y1 - y0) / 72.0, 3)
        if w_in > 0 and h_in > 0:
            (trim_boxes if kind == b"TrimBox" else media_boxes).append((w_in, h_in))

    boxes = trim_boxes or media_boxes
    if not boxes:
        raise ValueError(f"Could not determine MediaBox/TrimBox dimensions in {path}.")

    unique_sizes = sorted(set(boxes))
    primary_w, primary_h = boxes[0]
    return {
        "file": str(path),
        "pages": pages,
        "box_source": "TrimBox" if trim_boxes else "MediaBox",
        "size_in": [primary_w, primary_h],
        "mixed_page_sizes": len(unique_sizes) > 1 or len(set(media_boxes)) > 1,
        "media_sizes_in": sorted(set(media_boxes)),
        "unique_sizes_in": [[w, h] for w, h in unique_sizes],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Amazon KDP spine, cover wrap, PDF inspector, and preflight CLI.")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_pdf = sub.add_parser("pdf", help="Inspect a real PDF file for page count, trim size, KDP cover wrap, and preflight checks.")
    p_pdf.add_argument("file", type=Path, help="Path to interior PDF manuscript.")
    p_pdf.add_argument("--paper", choices=["white", "cream"], default="white")
    p_pdf.add_argument("--binding", choices=["paperback", "hardcover"], default="paperback")
    p_pdf.add_argument("--bleed", action="store_true", help="PDF includes KDP bleed (+0.125 in width, +0.25 in height); subtracts bleed from the MediaBox when no TrimBox is present.")
    p_pdf.add_argument("--json", action="store_true")

    p_cov = sub.add_parser("cover", help="Calculate KDP spine width, wrap dimensions, and minimum inside margin.")
    p_cov.add_argument("--trim", type=parse_pair, required=True, help="Trim size in inches, e.g. 5.5x8.5 or 6x9.")
    p_cov.add_argument("--pages", type=int, required=True, help="Interior page count.")
    p_cov.add_argument("--paper", choices=["white", "cream"], default="white")
    p_cov.add_argument("--binding", choices=["paperback", "hardcover"], default="paperback")
    p_cov.add_argument("--json", action="store_true")

    p_chk = sub.add_parser("check", help="Validate KDP page count, trim, margins, and image DPI.")
    p_chk.add_argument("--trim", type=parse_pair, required=True, help="Trim size in inches, e.g. 6x9.")
    p_chk.add_argument("--pages", type=int, required=True, help="Interior page count.")
    p_chk.add_argument("--paper", choices=["white", "cream"], default="white")
    p_chk.add_argument("--binding", choices=["paperback", "hardcover"], default="paperback")
    p_chk.add_argument("--inside", type=float, help="Inside (gutter) margin in inches.")
    p_chk.add_argument("--outside", type=float, help="Outside margin in inches.")
    p_chk.add_argument("--bleed", action="store_true", help="Interior uses bleed (raises outside margin min to 0.375 in).")
    p_chk.add_argument("--image-px", type=parse_pair, help="Image pixel dimensions WxH, e.g. 1800x2700.")
    p_chk.add_argument("--image-in", type=parse_pair, help="Printed image size in inches WxH, e.g. 6x9.")
    p_chk.add_argument("--json", action="store_true")

    args = parser.parse_args(argv)

    if args.cmd == "pdf":
        try:
            info = inspect_pdf(args.file)
        except (OSError, ValueError) as e:
            parser.error(str(e))
        raw_w, raw_h = info["size_in"]
        # A TrimBox is already the trim size; only a bleed MediaBox needs bleed removed.
        strip = args.bleed and info["box_source"] == "MediaBox"
        tw = round(raw_w - (BLEED if strip else 0.0), 3)
        th = round(raw_h - (2 * BLEED if strip else 0.0), 3)
        cover = compute_cover(tw, th, info["pages"], args.paper, args.binding)
        checks = run_preflight(tw, th, info["pages"], args.paper, args.binding, bleed=args.bleed)
        if info["mixed_page_sizes"]:
            checks.append({
                "id": "uniform-page-size",
                "ok": False,
                "message": f"Mixed page sizes found in PDF: trim or media boxes {info['unique_sizes_in']} / {info['media_sizes_in']} in (KDP requires uniform trim).",
            })
        else:
            checks.append({
                "id": "uniform-page-size",
                "ok": True,
                "message": f"All pages share uniform {info['box_source']} size {raw_w} x {raw_h} in.",
            })
        if args.json:
            print(json.dumps({"pdf": info, "cover": cover, "checks": checks}, indent=2))
        else:
            print(f"PDF:            {info['file']}")
            print(f"Detected:       {info['pages']} pages · {raw_w} x {raw_h} in ({info['box_source']})")
            print(f"Trim inferred:  {tw} x {th} in ({'bleed subtracted' if strip else 'no bleed'})")
            print(f"Spine width:    {cover['spine_in']:.3f} in ({args.binding}, {args.paper})")
            print(f"Full cover:     {cover['wrap_width_in']:.3f} x {cover['wrap_height_in']:.3f} in")
            print(f"Min inside mgn: {cover['min_inside_margin_in']} in")
            for c in checks:
                print(f"[{'PASS' if c['ok'] else 'FAIL'}] {c['id']}: {c['message']}")
        return 0 if all(c["ok"] for c in checks) else 1

    tw, th = args.trim

    if args.cmd == "cover":
        res = compute_cover(tw, th, args.pages, args.paper, args.binding)
        checks = run_preflight(tw, th, args.pages, args.paper, args.binding)
        res["checks"] = checks
        if args.json:
            print(json.dumps(res, indent=2))
        else:
            print(f"Binding:        {res['binding']} ({res['paper']} paper)")
            print(f"Trim:           {res['trim_in'][0]} x {res['trim_in'][1]} in")
            print(f"Pages (even):   {res['pages_even']} (allowed {res['page_range'][0]}-{res['page_range'][1]})")
            print(f"Spine width:    {res['spine_in']:.3f} in")
            print(f"Full cover:     {res['wrap_width_in']:.3f} x {res['wrap_height_in']:.3f} in")
            print(f"Spine text:     {'allowed' if res['spine_text_allowed'] else 'not allowed (<79 pages)'}")
            print(f"Min inside mgn: {res['min_inside_margin_in']} in")
            for check in checks:
                if not check["ok"]:
                    print(f"[FAIL] {check['message']}")
        return 0 if all(c["ok"] for c in checks) else 1

    checks = run_preflight(tw, th, args.pages, args.paper, args.binding, args.inside, args.outside, args.bleed, args.image_px, args.image_in)
    if args.json:
        print(json.dumps(checks, indent=2))
    else:
        for c in checks:
            tag = "PASS" if c["ok"] else "FAIL"
            print(f"[{tag}] {c['id']}: {c['message']}")
    return 0 if all(c["ok"] for c in checks) else 1


if __name__ == "__main__":
    raise SystemExit(main())
