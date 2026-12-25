"""Prototype the transposed-weekly-menu prompt against the user's real image.

Usage:  python scripts/prototype_transposed.py
Prints the model's JSON so we can eyeball it vs. the known-correct 12/28 column.
"""
import base64
import json
import os
import re
import sys

import requests

LMSTUDIO_URL = "http://localhost:1234/v1"
MODEL = "allenai/olmocr-2-7b"

IMG = sys.argv[1] if len(sys.argv) > 1 else os.path.join(
    os.path.dirname(__file__), "..", "data", "uploads", "20261224_170249-image_20.png"
)

PROMPT = """너는 '주간 메뉴표' 표를 전문으로 읽는 OCR 기기로, 이미지에서 메뉴를 추출해 JSON만 반환한다.

표 구조: **날짜가 열(가로)**이고 **식사·카테고리가 행(세로)**인 형태다.
- 상단 1행: 7개 날짜 열 (월~일, 예: 12/28(월) .. 1/3(일)).
- 가장 왼쪽 '구분' 열: 식사 블록 '아침' / '점심' / '저녁' 이 세로로 있고,
  각 블록 안에 '국/찌개', '주식', '찬', '기본찬', '후식' 같은 카테고리 행.
- '특이사항' 행(상단) 과 '간편식' 행(아침 블록 아래) 이 추가될 수 있다.
- 셀 = [식사 블록][카테고리] 행 × [날짜 열] 교차점에 적힌 메뉴.

작업: 왼쪽 날짜 열 7개를 순서대로, 각 열별로 아래 필드를 채워 1개씩 출력.
- printed: 그 열에 찍힌 날짜 (예 "12/28")
- weekday: 월/화/수/목/금/토/일
- breakfast: 그 열의 '아침' 블록 카테고리 행의 셀을 위(국/찌개)→아래(후식) 순서로 ' / '로 이어붙임. 그 열에 '간편식' 행이 있으면 breakfast 끝에 추가.
- lunch: '점심' 블록 동일하게
- dinner: '저녁' 블록 동일하게
- notes: 그 열의 '특이사항' 문자 (없으면 "")

반드시 아래 JSON 하나만 출력 (설명/코드블록 없이):
{"week":"12/28~1/3","dates":[{"printed":"12/28","weekday":"월","breakfast":"","lunch":"","dinner":"","notes":""}, ... 총 7개 ...]}

규칙:
1. 날짜 열 7개를 왼쪽에서 오른쪽 순서로 전부 출력할 것.
2. 열(날짜) 단위로 독립적으로 읽을 것. 다른 날짜 열의 행/문구를 섞지 말 것.
3. 한 열 내 한 식사 블록은 '국/찌개 → 주식 → 찬 → 기본찬 → 후식' 셀을 ' / '로 이어붙일 것. 빈 셀은 빼고.
4. '간편식' 행(아침 블록 아래)은 그 열에 값이 있으면 breakfast 마지막에 ' / '로 추가할 것.
5. 제목/빈칸/기호는 제외할 것."""


def main() -> None:
    b64 = base64.b64encode(open(IMG, "rb").read()).decode()
    payload = {
        "model": MODEL,
        "messages": [
            {"role": "system", "content": PROMPT},
            {
                "role": "user",
                "content": [
                    {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{b64}"}},
                    {"type": "text", "text": "이 주간 메뉴표에서 날짜 열 7개와 각 열의 아침/점심/저녁 메뉴를 JSON으로 추출해 줘."},
                ],
            },
        ],
        "temperature": 0,
        "max_tokens": 2400,
    }
    r = requests.post(f"{LMSTUDIO_URL}/chat/completions", json=payload, timeout=300)
    r.raise_for_status()
    text = r.json()["choices"][0]["message"]["content"]
    start, end = text.find("{"), text.rfind("}")
    data = json.loads(text[start : end + 1])
    print(json.dumps(data, ensure_ascii=False, indent=2))
    # highlight the 12/28 column for easy comparison
    for d in data.get("dates", []):
        if "12/28" in str(d.get("printed")) or d.get("weekday") == "월":
            print("\n== 12/28 (월) for comparison ==")
            print("breakfast:", d.get("breakfast"))
            print("lunch    :", d.get("lunch"))
            print("dinner   :", d.get("dinner"))
            break


if __name__ == "__main__":
    main()
