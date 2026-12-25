"""OCR via LM Studio (OpenAI-compatible /v1 endpoint).

Sends the weekly-menu image to a local vision model and asks it to return
strict JSON. Two table layouts are supported:

  * "transposed" — dates are COLUMNS (7), meal/category rows go down the
    left. This is the user's real weekly menu (12/28(월)..1/3(일)).
  * "rows"       — days are ROWS, meals are columns (a simple table).

Because the transposed week can cross the year (12/31 -> 1/1), dates are
resolved **positionally** from a week-Monday anchor when one is given, so the
year rolls over correctly. Small images are upscaled before OCR so the model
can read the fine Korean text.
"""
from __future__ import annotations

import base64
import io
import json
import os
import re
from datetime import date, datetime, timedelta, timezone

import requests

LMSTUDIO_URL = os.environ.get("LMSTUDIO_URL", "http://localhost:1234/v1").rstrip("/")
LMSTUDIO_MODEL = os.environ.get("LMSTUDIO_MODEL", "allenai/olmocr-2-7b")
LMSTUDIO_API_KEY = os.environ.get("LMSTUDIO_API_KEY", "lm-studio")  # any value works locally
OCR_TIMEOUT_S = int(os.environ.get("LMSTUDIO_TIMEOUT", "300"))
# Upscale target width. The user's menu is ~1280px wide with fine print; 2-3x
# upscaling dramatically improves the small VLM's cell reads.
UPSCALE_TARGET_W = int(os.environ.get("OCR_UPSCALE_W", "2560"))
MAX_UPSCALE = 3.0

DAY_OFFSET = {"월": 0, "화": 1, "수": 2, "목": 3, "금": 4, "토": 5, "일": 6}
DAY_FULL = {"월요일": 0, "화요일": 1, "수요일": 2, "목요일": 3, "금요일": 4, "토요일": 5, "일요일": 6}
WEEKDAY_KR = ["월", "화", "수", "목", "금", "토", "일"]

# Category label strings that must NOT appear in the output.
_CATEGORIES_TO_EXCLUDE = [
    "국/찌개", "국 김치", "찌개",
    "주식", "밥", "죽", "밥류",
    "찬", "반찬",
    "기본찬", "기본 반찬",
    "후식", "디저트",
]
# Build regex from the exact patterns (with slash) and also handle "A / B" variants
_CATEGORY_EXACT_RE = re.compile(
    "|".join(map(re.escape, [p for p in _CATEGORIES_TO_EXCLUDE if "/" in p or p in ["찌개", "후식", "디저트"]])),
    re.IGNORECASE,
)
# Also match bare Korean tokens that commonly appear as category headers
_BARE_CATEGORY_RE = re.compile(
    "|".join(map(re.escape, ["국", "찌개", "찬", "후식", "디저트"])),
    re.IGNORECASE,
)


def _strip_category_labels(text: str) -> str:
    """Remove known category label patterns from menu text.

    The VLM is asked not to include them, but we clean up any that leak
    through so the stored data is truly category-free. Splitting on the
    ' / ' item separator and dropping exact category tokens avoids wiping
    real menu names that merely contain a category word (소고기무국 etc.).
    """
    if not text:
        return text
    parts = [p.strip() for p in text.replace("\n", " ").split("/")]
    kept = [p for p in parts if p and p not in _CATEGORIES_TO_EXCLUDE]
    if not kept:
        return text
    return " / ".join(kept)


def _mime_and_b64(image_bytes: bytes) -> tuple[str, str]:
    head = image_bytes[:4]
    if head.startswith(b"\x89PNG"):
        mime = "image/png"
    elif image_bytes[:3] == b"GIF":
        mime = "image/gif"
    else:
        mime = "image/jpeg"
    return mime, base64.b64encode(image_bytes).decode()


def _preprocess(image_bytes: bytes) -> tuple[bytes, str]:
    """Optionally upscale small images so fine print is legible to the VLM."""
    try:
        from PIL import Image
    except Exception:
        return image_bytes, "no-pil"
    try:
        im = Image.open(io.BytesIO(image_bytes))
        if im.width >= UPSCALE_TARGET_W:
            return image_bytes, "ok"
        scale = min(MAX_UPSCALE, UPSCALE_TARGET_W / im.width)
        if scale <= 1.0:
            return image_bytes, "ok"
        im = im.resize((int(im.width * scale), int(im.height * scale)), Image.LANCZOS)
        buf = io.BytesIO()
        im.save(buf, format="JPEG", quality=92)
        return buf.getvalue(), f"upscaled {scale:.1f}x"
    except Exception:
        return image_bytes, "ok"


def _extract_json(text: str) -> dict:
    """Pull the first well-formed {...} object out of the model's reply."""
    text = text.strip()
    if not text:
        raise ValueError("OCR: empty response")
    text = re.sub(r"```(?:json)?\s*", "", text).strip()
    start = text.find("{")
    end = text.rfind("}")
    if start == -1 or end == -1 or end <= start:
        raise ValueError(f"OCR: no JSON object in reply: {text[:200]!r}")
    return json.loads(text[start : end + 1])


def _parse_day_offset(day: str) -> int | None:
    day = (day or "").strip()
    if not day:
        return None
    if day in DAY_OFFSET:
        return DAY_OFFSET[day]
    if day in DAY_FULL:
        return DAY_FULL[day]
    m = re.search(r"[월화수목토일]", day)
    if m:
        return DAY_OFFSET[m.group(0)]
    return None


def _parse_mdy(raw: str | None, year_hint: int) -> date | None:
    """Parse 'M/D', 'YYYY-MM-DD', 'MMDD', 'M월 D일' into a date (year from hint)."""
    if not raw:
        return None
    raw = str(raw).strip()
    m = re.match(r"^(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})$", raw)
    if m:
        y, mo, da = int(m[1]), int(m[2]), int(m[3])
    else:
        m = re.match(r"^(\d{1,2})[-/.](\d{1,2})", raw)
        if not m:
            m = re.match(r"^(\d{1,2})월\s*(\d{1,2})일", raw)
            if not m:
                m = re.match(r"^(\d{4})(\d{2})(\d{2})$", raw)
                if m:
                    return date(int(m[1]), int(m[2]), int(m[3]))
                return None
        mo, da = int(m[1]), int(m[2])
        y = year_hint
    try:
        return date(y, mo, da)
    except ValueError:
        return None


def _roll_year(d: date, prev: date | None, anchor_year: int) -> date:
    """If the sequence wrapped (e.g. 12/31 -> 1/1), bump the year forward."""
    if prev is not None and d < prev:
        while d < prev:
            d = d.replace(year=d.year + 1)
    return d


def _resolve_week_dates(rows: list[dict], hint_monday: str | None) -> list[str]:
    """Return ISO dates aligned to `rows` (one per row/column, in order).

    Strategy:
      * if hint_monday is given -> positional: row i = hint_monday + i days
        (correctly rolls across the year).
      * else -> parse each printed date with year carry-over so a
        12/31 -> 1/1 sequence lands in the right year.
    Unresolvable positions get "" (left unplaced; the review screen fixes it).
    """
    n = len(rows)
    if hint_monday:
        anchor = date.fromisoformat(hint_monday)
        return [(anchor + timedelta(days=i)).isoformat() for i in range(n)]

    anchor_year = datetime.now(timezone(timedelta(hours=9))).date().year
    out, prev = [], None
    for r in rows:
        d = _parse_mdy(r.get("printed") or r.get("date"), anchor_year)
        if d is None:
            off = _parse_day_offset(r.get("weekday") or r.get("day"))
            d = date(anchor_year, 1, 1) + timedelta(days=off) if off is not None else None
        if d is not None:
            d = _roll_year(d, prev, anchor_year)
        out.append(d.isoformat() if d else "")
        prev = d
    return out


def _ocr_prompt_transposed() -> str:
    """Prompt for transposed table: dates are columns, meal blocks are rows."""
    return """너는 식단표 전문 OCR이다. 이미지는 '주간 메뉴표'로, **날짜가 가로 열(7개)**이고 **식사·카테고리가 세로 행**인 표다.

표 구조(좌측 '구분' 열 기준):
- 가장 위: '특이사항' 행 (1줄, 특정 날짜에만 값).
- '아침' 블록: 여러 메뉴가 섞여 적혀 있음 (카테고리 라벨 국/찌개, 주식, 찬, 기본찬, 후식은 출력하지 않는다).
- '아침' 블록 바로 아래: '간편식' 행 (보조 행, 특정 날짜에만 값).
- '점심' 블록: 여러 메뉴가 섞여 적혀 있음 (카테고리 라벨 제외).
- '저녁' 블록: 여러 메뉴가 섞여 적혀 있음 (카테고리 라벨 제외).

작업 — 각 날짜 열(7개, 왼쪽→오른쪽)별로 아래 필드를 채워 1개씩 출력:
- printed: 그 열에 찍힌 날짜 (예 "12/28" 또는 "12월 28일 (월)")
- weekday: 월/화/수/목/금/토/일
- breakfast: '아침' 블록에 언급된 모든 메뉴를 ' / '로 이어붙임. **카테고리 라벨(국/찌개, 주식, 찬, 기본찬, 후식)은 절대 출력하지 말고, 그냥 메뉴 이름만 나열**한다.
- lunch: '점심' 블록 동일하게 — 카테고리 라벨 없이 메뉴만.
- dinner: '저녁' 블록 동일하게 — 카테고리 라벨 없이 메뉴만.
- snacks: 그 열의 '간편식' 행 값 (없으면 "").
- notes: 그 열의 '특이사항' 값 (없으면 "").

반드시 JSON 하나만 출력 (설명·코드블록 없이):
{"dates":[{"printed":"12/28","weekday":"월","breakfast":"","lunch":"","dinner":"","snacks":"","notes":""}, ...총 7개...]}

규칙:
1. 날짜 열 7개를 왼쪽→오른쪽 순서로 전부 출력.
2. 열(날짜) 단위로 독립적으로 읽고 다른 날짜 열의 셀을 절대 섞지 말 것.
3. 블록은 좌측 '구분' 열의 '아침'/'점심'/'저녁' 라벨 위치로 구분 (병합 셀일 수 있음).
4. 한 셀에 여러 메뉴가 있으면 그대로 ' / '로. 인쇄 글자를 그대로, 읽히지 않으면 '(?)' 붙임.
5. **가장 중요: 카테고리 라벨(국/찌개, 주식, 찬, 기본찬, 후식 등)은 출력하지 말고, 해당 카테고리에 속한 메뉴 이름만 나열할 것.**
5. 빈 칸은 제외."""
    


def _ocr_prompt_rows() -> str:
    """Prompt for simple rows layout: days are rows, meals are columns."""
    return """너는 '주간 식단표' 표를 전문으로 읽는 OCR 기기로, 이미지에서 메뉴만 추출해 JSON으로 반환한다.

표는 **행=요일(날짜), 열=아침/점심/저녁** 형태.

반드시 아래 형식의 JSON 객체 하나만 출력하고, 그 외 설명·코드블록·말줄임은 붙이지 말 것:
{"week":"이미지에 적힌 주차/연월 (없으면 null)","items":[{"day":"월","date":"YYYY-MM-DD","breakfast":"","lunch":"","dinner":""}]}

규칙:
1. 각 행은 한 요일. day는 이미지 표기 그대로(예: "월" / "12/21(월)").
2. date는 YYYY-MM-DD. 명시되면 그대로, 아니면 null.
3. breakfast/lunch/dinner: 해당 칸의 메뉴. 비어 있으면 "".
4. 한 칸에 메뉴가 여러 개면 ' / '로 구분.
5. 카테고리 라벨(국/찌개, 주식, 찬 등)은 넣지 말고 메뉴 이름만 기술할 것.
5. 제목/메모/주의사항 같은 비메뉴 문구는 items에 넣지 말 것."""


def _mime_and_b64(image_bytes: bytes) -> tuple[str, str]:
    head = image_bytes[:4]
    if head.startswith(b"\x89PNG"):
        mime = "image/png"
    elif image_bytes[:3] == b"GIF":
        mime = "image/gif"
    else:
        mime = "image/jpeg"
    return mime, base64.b64encode(image_bytes).decode()


def _preprocess(image_bytes: bytes) -> tuple[bytes, str]:
    """Optionally upscale small images so fine print is legible to the VLM."""
    try:
        from PIL import Image
    except Exception:
        return image_bytes, "no-pil"
    try:
        im = Image.open(io.BytesIO(image_bytes))
        if im.width >= UPSCALE_TARGET_W:
            return image_bytes, "ok"
        scale = min(MAX_UPSCALE, UPSCALE_TARGET_W / im.width)
        if scale <= 1.0:
            return image_bytes, "ok"
        im = im.resize((int(im.width * scale), int(im.height * scale)), Image.LANCZOS)
        buf = io.BytesIO()
        im.save(buf, format="JPEG", quality=92)
        return buf.getvalue(), f"upscaled {scale:.1f}x"
    except Exception:
        return image_bytes, "ok"


def _extract_json(text: str) -> dict:
    """Pull the first well-formed {...} object out of the model's reply."""
    text = text.strip()
    if not text:
        raise ValueError("OCR: empty response")
    text = re.sub(r"```(?:json)?\s*", "", text).strip()
    start = text.find("{")
    end = text.rfind("}")
    if start == -1 or end == -1 or end <= start:
        raise ValueError(f"OCR: no JSON object in reply: {text[:200]!r}")
    return json.loads(text[start : end + 1])


def _parse_day_offset(day: str) -> int | None:
    day = (day or "").strip()
    if not day:
        return None
    if day in DAY_OFFSET:
        return DAY_OFFSET[day]
    if day in DAY_FULL:
        return DAY_FULL[day]
    m = re.search(r"[월화수목토일]", day)
    if m:
        return DAY_OFFSET[m.group(0)]
    return None


def _parse_mdy(raw: str | None, year_hint: int) -> date | None:
    """Parse 'M/D', 'YYYY-MM-DD', 'MMDD', 'M월 D일' into a date (year from hint)."""
    if not raw:
        return None
    raw = str(raw).strip()
    m = re.match(r"^(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})$", raw)
    if m:
        y, mo, da = int(m[1]), int(m[2]), int(m[3])
    else:
        m = re.match(r"^(\d{1,2})[-/.](\d{1,2})", raw)
        if not m:
            m = re.match(r"^(\d{1,2})월\s*(\d{1,2})일", raw)
            if not m:
                m = re.match(r"^(\d{4})(\d{2})(\d{2})$", raw)
                if m:
                    return date(int(m[1]), int(m[2]), int(m[3]))
                return None
        mo, da = int(m[1]), int(m[2])
        y = year_hint
    try:
        return date(y, mo, da)
    except ValueError:
        return None


def _roll_year(d: date, prev: date | None, anchor_year: int) -> date:
    """If the sequence wrapped (e.g. 12/31 -> 1/1), bump the year forward."""
    if prev is not None and d < prev:
        while d < prev:
            d = d.replace(year=d.year + 1)
    return d


def _resolve_week_dates(rows: list[dict], hint_monday: str | None) -> list[str]:
    """Return ISO dates aligned to `rows` (one per row/column, in order).

    Strategy:
      * if hint_monday is given -> positional: row i = hint_monday + i days
        (correctly rolls across the year).
      * else -> parse each printed date with year carry-over so a
        12/31 -> 1/1 sequence lands in the right year.
    Unresolvable positions get "" (left unplaced; the review screen fixes it).
    """
    n = len(rows)
    if hint_monday:
        anchor = date.fromisoformat(hint_monday)
        return [(anchor + timedelta(days=i)).isoformat() for i in range(n)]

    anchor_year = datetime.now(timezone(timedelta(hours=9))).date().year
    out, prev = [], None
    for r in rows:
        d = _parse_mdy(r.get("printed") or r.get("date"), anchor_year)
        if d is None:
            off = _parse_day_offset(r.get("weekday") or r.get("day"))
            d = date(anchor_year, 1, 1) + timedelta(days=off) if off is not None else None
        if d is not None:
            d = _roll_year(d, prev, anchor_year)
        out.append(d.isoformat() if d else "")
        prev = d
    return out


def ocr_menu_image(
    image_bytes: bytes,
    hint_monday: str | None = None,
    model: str | None = None,
    layout: str = "transposed",
) -> dict:
    """Run OCR for the given layout and resolve each entry to a concrete date.

    Returns {"items": [ {date, day_label, breakfast, lunch, dinner, notes} ], ...}.
    """
    model = model or LMSTUDIO_MODEL
    img, note = _preprocess(image_bytes)
    prompt = _ocr_prompt_transposed() if layout == "transposed" else _ocr_prompt_rows()
    payload = {
        "model": model,
        "messages": [{"role": "user", "content": [
            {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{base64.b64encode(img).decode()}"}},
            {"type": "text", "text": prompt},
        ]}],
        "temperature": 0,
        "max_tokens": 2800,
    }
    resp = requests.post(
        f"{LMSTUDIO_URL}/chat/completions",
        json=payload,
        headers={"Authorization": f"Bearer {LMSTUDIO_API_KEY}"},
        timeout=OCR_TIMEOUT_S,
    )
    resp.raise_for_status()
    content = resp.json()["choices"][0]["message"]["content"]
    data = _extract_json(content)

    raw_rows = data.get("dates") or data.get("items") or []
    raw_rows = [r for r in raw_rows if isinstance(r, dict)]
    dates = _resolve_week_dates(raw_rows, hint_monday)

    items = []
    for i, r in enumerate(raw_rows):
        # Strip any category labels that leaked through from the VLM output
        breakfast = _strip_category_labels((r.get("breakfast") or "").strip())
        lunch = _strip_category_labels((r.get("lunch") or "").strip())
        dinner = _strip_category_labels((r.get("dinner") or "").strip())
        # merge snacks (간편식) and notes (특이사항) into a single 'notes' field
        extra = []
        snacks = (r.get("snacks") or "").strip()
        if snacks:
            extra.append(f"간편식: {snacks}")
        nt = (r.get("notes") or "").strip()
        if nt:
            extra.append(nt)
        day_label = (r.get("printed") or r.get("day") or "").strip()
        wd = r.get("weekday")
        if wd and day_label:
            day_label = f"{day_label} ({wd})"
        elif wd and not day_label:
            day_label = wd
        items.append(
            {
                "date": dates[i] if i < len(dates) else "",
                "day_label": day_label,
                "breakfast": breakfast,
                "lunch": lunch,
                "dinner": dinner,
                "notes": " · ".join(extra),
            }
        )

    return {
        "items": items,
        "raw": data,
        "raw_json": json.dumps(data, ensure_ascii=False, indent=2),
        "model": model,
        "layout": layout,
        "hint_monday": hint_monday,
        "preprocess": note,
    }


def monday_of_today() -> str:
    """This week's Monday (Seoul/UTC+9) as YYYY-MM-DD — a sensible default hint."""
    d = datetime.now(timezone(timedelta(hours=9))).date()
    return (d - timedelta(days=d.weekday())).isoformat()
