"""Refined transposed-table OCR — full-week output to diff vs. ground truth.

Usage:  python scripts/refine_transposed.py [scale]
"""
import base64
import io
import json
import os
import sys

import requests
from PIL import Image

LM = "http://localhost:1234/v1/chat/completions"
IMG = os.path.join(os.path.dirname(__file__), "..", "data", "uploads", "20261224_170249-image_20.png")

PROMPT = """너는 식단표 전문 OCR이다. 이미지는 '주간 메뉴표'로, **날짜가 가로 열(7개)**이고 **식사·카테고리가 세로 행**인 표다.

표 구조(좌측 '구분' 열 기준):
- 가장 위: '특이사항' 행 (1줄).
- '아침' 블록: 국/찌개 → 주식 → 찬 → 기본찬 → 후식 (5개 카테고리 행, 위→아래).
- '아침' 블록 바로 아래: '간편식' 행 (보조 행, 특정 날짜에만 값).
- '점심' 블록: 국/찌개 → 주식 → 찬 → 기본찬 → 후식.
- '저녁' 블록: 국/찌개 → 주식 → 찬 → 기본찬 → 후식.

작업 — 각 날짜 열(7개, 왼쪽→오른쪽)별로:
- breakfast: '아침' 블록의 5개 카테고리 셀만 (국/찌개→주식→찬→기본찬→후식 순서, 빈 셀 제외) ' / '로 이어붙임. **'간편식' 행은 breakfast에 넣지 말 것.**
- lunch: '점심' 블록의 5개 카테고리 셀 동일하게.
- dinner: '저녁' 블록의 5개 카테고리 셀 동일하게.
- snacks: 그 열의 '간편식' 행 값 (없으면 "").
- notes: 그 열의 '특이사항' 값 (없으면 "").

반드시 JSON 하나만:
{"dates":[{"printed":"12/28","weekday":"월","breakfast":"...","lunch":"...","dinner":"...","snacks":"...","notes":"..."}, ...7개...]}

규칙:
1. 날짜 열 7개를 왼쪽→오른쪽 순서로 전부 출력.
2. 열(날짜) 단위로 독립적으로 읽고, 다른 날짜 열의 셀을 절대 섞지 말 것.
3. 블록은 왼쪽 '구분' 열의 '아침'/'점심'/'저녁' 라벨 위치로 구분할 것 (라벨이 병합 셀일 수 있음).
4. 셀에 여러 메뉴가 있으면 그대로 ' / '로. 인쇄된 글자를 그대로, 읽히지 않으면 '(?)' 붙임.
5. 빈 칸은 제외. 설명·코드블록 금지."""


def main() -> None:
    scale = float(sys.argv[1]) if len(sys.argv) > 1 else 2.0
    im = Image.open(IMG).convert("RGB")
    if scale != 1.0:
        im = im.resize((int(im.width * scale), int(im.height * scale)), Image.LANCZOS)
    buf = io.BytesIO(); im.save(buf, format="PNG")
    b64 = base64.b64encode(buf.getvalue()).decode()
    payload = {
        "model": "allenai/olmocr-2-7b",
        "messages": [{"role": "user", "content": [
            {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{b64}"}},
            {"type": "text", "text": PROMPT},
        ]}],
        "temperature": 0, "max_tokens": 2800,
    }
    r = requests.post(LM, json=payload, timeout=300)
    if r.status_code != 200:
        print("HTTP", r.status_code, r.text[:300]); return
    text = r.json()["choices"][0]["message"]["content"]
    s, e = text.find("{"), text.rfind("}")
    data = json.loads(text[s : e + 1])
    print(f"=== scale {scale}x ===")
    for d in data.get("dates", []):
        print(f"[{d.get('printed','?')} {d.get('weekday','?')}]")
        print(f"  B: {d.get('breakfast','')}")
        print(f"  L: {d.get('lunch','')}")
        print(f"  D: {d.get('dinner','')}")
        if d.get("snacks"):
            print(f"  snacks: {d['snacks']}")
        if d.get("notes"):
            print(f"  notes: {d['notes']}")


if __name__ == "__main__":
    main()
