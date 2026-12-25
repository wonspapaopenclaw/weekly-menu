"""Hermes-side OCR ingestion: image -> OCR -> SQLite.

This is what Hermes runs when the user hands over a weekly-menu image. It is
intentionally a thin CLI around the same building blocks the Flask app uses
(ocr.ocr_menu_image + db.upsert_menu), so the web display page and the
Hermes-driven path share one source of truth (data/menu.db).

Usage:
    python ingest.py <image_path> [--monday YYYY-MM-DD] [--layout transposed|rows]
                     [--model NAME] [--print-only]

Options:
    --monday   Week-Monday anchor (YYYY-MM-DD). Default: this week's Monday
               (Seoul). Needed when the week crosses the year (12/31 -> 1/1).
    --layout   'transposed' (dates are columns) or 'rows' (days are rows).
    --model    LM Studio vision model (default: allenai/olmocr-2-7b).
    --print-only  Run OCR and print the parsed items but do NOT write the DB.

Exit code 0 on success (even with unplaced days); non-zero on a hard OCR error.
"""
from __future__ import annotations

import argparse
import os
import sys

import db
import ocr


def _load_image(path: str) -> bytes:
    with open(path, "rb") as f:
        data = f.read()
    if not data:
        raise SystemExit(f"empty image file: {path}")
    return data


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="OCR a weekly-menu image into data/menu.db")
    ap.add_argument("image", help="path to the menu image (png/jpeg)")
    ap.add_argument("--monday", default=None,
                    help="week-Monday anchor YYYY-MM-DD (default: this week's Monday)")
    ap.add_argument("--layout", default="transposed", choices=["transposed", "rows"])
    ap.add_argument("--model", default=None, help="LM Studio vision model id")
    ap.add_argument("--print-only", action="store_true",
                    help="OCR + print, do not write the database")
    args = ap.parse_args(argv)

    hint_monday = args.monday or ocr.monday_of_today()
    image_bytes = _load_image(args.image)
    source_name = os.path.basename(args.image)

    print(f"[ocr] image={source_name} layout={args.layout} monday={hint_monday}", file=sys.stderr)
    result = ocr.ocr_menu_image(image_bytes, hint_monday=hint_monday,
                                model=args.model, layout=args.layout)
    items = result["items"]

    print(f"[ocr] model={result.get('model')} preprocess={result.get('preprocess')}")
    for it in items:
        d = it.get("date") or "(unplaced)"
        print(f"  {it.get('day_label') or '':<14} {d:<10} "
              f"아침[{it.get('breakfast','')}] 점심[{it.get('lunch','')}] "
              f"저녁[{it.get('dinner','')}]")

    if args.print_only:
        print("[done] print-only: DB not written.", file=sys.stderr)
        return 0

    out = db.upsert_menu(items, source=source_name, raw_json=result.get("raw_json", ""))
    print(f"[db] placed={out['placed']} unplaced={len(out['unplaced'])} "
          f"(db={os.path.basename(db.DB_PATH)})", file=sys.stderr)
    if out["unplaced"]:
        labels = ", ".join((u.get("day_label") or "?") for u in out["unplaced"])
        print(f"[warn] unplaced days: {labels} — rerun with --monday if dates drifted.",
              file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
