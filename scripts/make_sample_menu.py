"""Generate a synthetic Korean weekly-menu (식단표) image for OCR testing.

Draws a clean table for the week of 2026-12-21 (Mon)..12/27 (Sun) with
explicit dates, so the "today" (2026-12-24 Thu) lookup has data.

Usage:  python scripts/make_sample_menu.py [out.png]
"""
from __future__ import annotations

import os
import sys

from PIL import Image, ImageDraw, ImageFont

HERE = os.path.dirname(__file__)
OUT = sys.argv[1] if len(sys.argv) > 1 else os.path.join(HERE, "sample_menu.png")

# week of 2026-12-21 (Mon) .. 2026-12-27 (Sun)
WEEK = [
    ("12/21 (월)", "귀리죽 · 바나나", "김치찌개 · 멸치볶음 · 된장국", "제육볶음 · 채소샐러드"),
    ("12/22 (화)", "쌀밥 · 된장국", "갈비탕 · 두부볶음", "떡볶이 · 어묵"),
    ("12/23 (수)", "죽 · 나물", "소고기미역국 · 새우살라미", "비빔밥 · 김치"),
    ("12/24 (목)", "팥죽 · 식빵", "해장국 · 갈비구이 · 배추겉절이", "치킨 · 감자샐러드"),
    ("12/25 (금)", "쌀밥 · 칼국수", "김치찌개 · 고등어구이", "스프 · 스파게티"),
    ("12/26 (토)", "죽 · 주스", "순두부찌개 · 소시지볶음", "제과 · 과일"),
    ("12/27 (일)", "쌀밥 · 국", "갈비탕 · 김치", "비빔면 · 샐러드"),
]

HEADERS = ["날짜", "아침", "점심", "저녁"]


def load_font(size: int):
    for name in ("malgungothic.ttf", "Malgun Gothic", "notosanskr.ttf", "NotoSansKR-Regular.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            try:
                return ImageFont.truetype(os.path.join("C:", "Windows", "Fonts", name), size)
            except OSError:
                continue
    return ImageFont.load_default()


def wrap(draw: ImageDraw.ImageDraw, text: str, font, max_w: int) -> list[str]:
    lines, cur = [], ""
    for word in text.split():
        if draw.textlength(f"{cur} {word}".strip(), font=font) <= max_w:
            cur = f"{cur} {word}".strip()
        else:
            if cur:
                lines.append(cur)
            cur = word
    if cur:
        lines.append(cur)
    return lines


def main() -> None:
    W = 1000
    H = 150 + 52 + len(WEEK) * 78 + 30  # title + header + rows + margin
    img = Image.new("RGB", (W, H), "white")
    d = ImageDraw.Draw(img)

    f_title = load_font(40)
    f_sub = load_font(22)
    f_head = load_font(24)
    f_cell = load_font(19)

    d.text((40, 30), "2026년 12월  3주차  주간 식단표", font=f_title, fill="#1b2230")
    d.text((40, 92), "아침 · 점심 · 저녁 (세탁 포함)  /  ※ 전 메뉴는 당일 현장 확인", font=f_sub, fill="#7a8494")

    col_x = [40, 220, 470, 720]
    col_w = [180, 250, 250, 240]
    top = 150
    row_h = 78

    # header
    d.rectangle([col_x[0], top, col_x[3] + col_w[3], top + 52], fill="#2f6df6")
    for i, h in enumerate(HEADERS):
        d.text((col_x[i] + 12, top + 12), h, font=f_head, fill="white")

    for r, (date, b, l, dt) in enumerate(WEEK):
        y = top + 52 + r * row_h
        bg = "#fafbfc" if r % 2 else "#ffffff"
        d.rectangle([col_x[0], y, col_x[3] + col_w[3], y + row_h], fill=bg)
        cells = [date, b, l, dt]
        for i, val in enumerate(cells):
            x = col_x[i] + 12
            if i == 0:
                d.text((x, y + 24), val, font=f_cell, fill="#1b2230")
            else:
                wrapped = wrap(d, val, f_cell, col_w[i] - 24)[:3]
                ty = y + 12
                for ln in wrapped:
                    d.text((x, ty), ln, font=f_cell, fill="#2a3346")
                    ty += 24
        # vertical grid
        for gx in col_x[1:]:
            d.line([(gx, top), (gx, y + row_h)], fill="#e7e9ee")

    # outer + horizontal grid
    d.rectangle([col_x[0], top, col_x[3] + col_w[3], top + 52 + 7 * row_h], outline="#c9cdd6", width=2)
    for r in range(7):
        yy = top + 52 + r * row_h
        d.line([(col_x[0], yy), (col_x[3] + col_w[3], yy)], fill="#e7e9ee")

    img.save(OUT)
    print("WROTE", OUT, img.size)


if __name__ == "__main__":
    main()
