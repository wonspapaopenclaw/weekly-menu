"""Compare OCR models on the user's transposed weekly-menu table.

Usage:  python scripts/compare_models.py
"""
import base64
import io
import json
import os
import re

import requests
from PIL import Image

LM = "http://localhost:1234/v1/chat/completions"
IMG = os.path.join(os.path.dirname(__file__), "..", "data", "uploads", "20261224_170249-image_20.png")

TABLE_PROMPT = """너는 식단표 전문 OCR이다. 아래 이미지는 '주간 메뉴표'다.
구조: 날짜가 가로 열(7개, 12/28(월)~1/3(일)), 식사 블록(아침/점심/저녁)과 카테고리(국/찌개,주식,찬,기본찬,후식)가 세로 행.
각 날짜 열별로 그 열의 [아침 블록 전체][점심 블록 전체][저녁 블록 전체]에 적힌 메뉴를, 카테고리 순서(국/찌개→주식→찬→기본찬→후식)대로 ' / '로 이어 붙여줘.

반드시 JSON 하나만:
{"dates":[{"printed":"12/28","weekday":"월","breakfast":"...","lunch":"...","dinner":"..."}, ...7개...]}
빈 셀은 빼고, 다른 열의 문구는 섞지 말 것."""


def b64(data: bytes) -> str:
    return base64.b64encode(data).decode()


def call(model: str, image_bytes: bytes, prompt: str, max_tokens: int = 2600, timeout: int = 300) -> str:
    payload = {
        "model": model,
        "messages": [
            {"role": "user", "content": [
                {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{b64(image_bytes)}"}},
                {"type": "text", "text": prompt},
            ]},
        ],
        "temperature": 0,
        "max_tokens": max_tokens,
    }
    r = requests.post(LM, json=payload, timeout=timeout)
    if r.status_code != 200:
        return f"HTTP {r.status_code}: {r.text[:200]}"
    return r.json()["choices"][0]["message"]["content"]


def first_day(text: str) -> None:
    try:
        s, e = text.find("{"), text.rfind("}")
        d = json.loads(text[s : e + 1])
        for row in d.get("dates", []):
            if str(row.get("printed", "")).find("28") != -1 and row.get("weekday") == "월":
                print("   12/28 breakfast:", row.get("breakfast"))
                print("   12/28 lunch    :", row.get("lunch"))
                print("   12/28 dinner   :", row.get("dinner"))
                return
    except Exception:
        pass
    print("   (no parseable JSON) raw head:", text[:200])


def main() -> None:
    raw = open(IMG, "rb").read()
    # upscaled copy
    im = Image.open(IMG).convert("RGB")
    up = im.resize((im.width * 2, im.height * 2), Image.LANCZOS)
    buf = io.BytesIO(); up.save(buf, format="PNG"); up_bytes = buf.getvalue()

    tests = [
        ("paddleocr-vl-1.6  (orig)", "paddleocr-vl-1.6", raw),
        ("paddleocr-vl-1.6  (2x)",   "paddleocr-vl-1.6", up_bytes),
        ("olmocr-2-7b       (2x)",   "allenai/olmocr-2-7b", up_bytes),
    ]
    for label, model, img in tests:
        print("=" * 70)
        print(label)
        try:
            out = call(model, img, TABLE_PROMPT)
        except Exception as e:
            print("   EXC", type(e).__name__, str(e)[:200]); continue
        first_day(out)


if __name__ == "__main__":
    main()
