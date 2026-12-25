"""Hermes-side publish: menu image -> OCR -> data/menu.json -> git push.

Run on the PC that has LM Studio (localhost:1234). This is what Hermes does
when the user hands over a weekly-menu image. After a successful push, GitHub
Pages re-deploys and the public page (wonspapaopenclaw.github.io/weekly-menu/)
shows the new week automatically.

Usage:
    python tools/publish.py <image> --monday YYYY-MM-DD [--model ID] [--layout transposed|rows] [--push]

    --monday   Actual Monday of the menu week (NOT today). The image prints
               dates; pick the Monday it starts on. Year-rollover handled.
    --push     commit + push to git (default: write data/menu.json only).

The script also copies the SOURCE menu image into data/ (served by GitHub Pages)
so the public page can link to "원본 식단표 보기". It overwrites data/menu.json
with the latest OCR result each run.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ocr_menu as ocr  # noqa: E402

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MENU_JSON = os.path.join(REPO_ROOT, "data", "menu.json")


def build_menu(items, week_monday: str) -> dict:
    days = []
    for it in items:
        days.append(
            {
                "date": it.get("date") or "",
                "day_label": it.get("day_label") or "",
                "breakfast": (it.get("breakfast") or "").strip(),
                "lunch": (it.get("lunch") or "").strip(),
                "dinner": (it.get("dinner") or "").strip(),
                "notes": (it.get("notes") or "").strip(),
            }
        )
    days.sort(key=lambda d: d["date"])
    return {
        "week_monday": week_monday,
        "updated": dt.datetime.now().strftime("%Y-%m-%d %H:%M"),
        "days": days,
    }


def git_push(message: str) -> None:
    env = {**os.environ, "GIT_TERMINAL_PROMPT": "0", "GIT_PAGER": "cat"}

    def run(*args):
        r = subprocess.run(["git", *args], cwd=REPO_ROOT, env=env,
                           capture_output=True, text=True)
        if r.returncode != 0:
            raise SystemExit(f"git {args} failed:\n{r.stdout}\n{r.stderr}")
        return r

    run("add", "-A")
    run("commit", "-m", message, "--allow-empty")
    run("push", "origin", "main")
    print("[git] committed + pushed to origin/main", file=sys.stderr)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="OCR a menu image and publish data/menu.json")
    ap.add_argument("image", help="path to the menu image")
    ap.add_argument("--monday", default=None, help="week Monday YYYY-MM-DD (the actual week start)")
    ap.add_argument("--model", default=None, help="LM Studio vision model id")
    ap.add_argument("--layout", default="transposed", choices=["transposed", "rows"])
    ap.add_argument("--push", action="store_true", help="git commit + push after writing menu.json")
    args = ap.parse_args(argv)

    hint_monday = args.monday or ocr.monday_of_today()
    with open(args.image, "rb") as f:
        image_bytes = f.read()

    print(f"[ocr] image={os.path.basename(args.image)} layout={args.layout} monday={hint_monday}", file=sys.stderr)
    result = ocr.ocr_menu_image(image_bytes, hint_monday=hint_monday, model=args.model, layout=args.layout)
    menu = build_menu(result["items"], hint_monday)

    # Copy the source image into data/ so GitHub Pages can serve it for
    # "원본 식단표 보기". Name it by the week's Monday (keeps one file/week).
    ext = os.path.splitext(args.image)[1].lower() or ".png"
    image_rel = f"data/week_{hint_monday}{ext}"
    os.makedirs(os.path.dirname(MENU_JSON), exist_ok=True)
    with open(os.path.join(REPO_ROOT, image_rel), "wb") as f:
        f.write(image_bytes)
    menu["image"] = image_rel
    print(f"[image] source saved to {image_rel} ({len(image_bytes)} bytes)", file=sys.stderr)

    print(f"[ocr] model={result.get('model')} days={len(menu['days'])}")
    for d in menu["days"]:
        print(f"  {d['day_label'] or d['date']:<14} "
              f"아침[{d['breakfast'][:30]}] 점심[{d['lunch'][:20]}] 저녁[{d['dinner'][:20]}]", file=sys.stderr)

    with open(MENU_JSON, "w", encoding="utf-8") as f:
        json.dump(menu, f, ensure_ascii=False, indent=2)
    print(f"[menu.json] wrote {os.path.basename(MENU_JSON)} ({len(menu['days'])} days, image={menu['image']})", file=sys.stderr)

    if args.push:
        git_push(f"menu: {hint_monday} week ({len(menu['days'])} days) @ {menu['updated']}")
    else:
        print("[menu.json] --push not set; run again with --push to deploy.", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
