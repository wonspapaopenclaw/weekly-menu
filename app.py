"""Weekly menu OCR web app.

Run locally:   python app.py            (Flask dev server, :5000)
Run in Docker: gunicorn -b 0.0.0.0:5000 app:app
"""
from __future__ import annotations

import os
import time
from datetime import date

from flask import Flask, flash, jsonify, redirect, render_template, request, send_from_directory, url_for
from werkzeug.utils import secure_filename

import db
import ocr

app = Flask(__name__)
app.config["SECRET_KEY"] = os.environ.get("FLASK_SECRET_KEY", "weekly-menu-dev")
app.config["MAX_CONTENT_LENGTH"] = 20 * 1024 * 1024  # 20 MB upload cap

UPLOAD_DIR = os.path.join(os.path.dirname(db.DB_PATH), "uploads")

# 이미지 입력을 실제로 지원하는 모델만 (LM Studio에서 로드가 되는 모델로 교체하세요.
# PaddleOCR-VL은 LM Studio chat 엔드포인트가 이미지 입력을 지원하지 않음).
MODEL_CHOICES = [
    ("allenai/olmocr-2-7b", "olmocr-2-7b (기본, 문서 OCR)"),
]

LAYOUT_CHOICES = [
    ("transposed", "날짜가 가로 열 (주간표 세로형 — 날짜×카테고리)"),
    ("rows", "요일이 세로 행 (보통 식단표 — 요일×아침/점심/저녁)"),
]

db.init_db()


@app.route("/")
def index():
    """The "today" page: shows today's breakfast/lunch/dinner (Seoul date)."""
    today = db.today_seoul()
    row = db.get_for_date(today)
    week = db.get_week(ocr.monday_of_today())
    for r in week:
        if r:
            dparts = r["date"].split("-")
            r["date_short"] = f"{dparts[1]}/{dparts[2]}"
            r["preview"] = next((v for v in (r["lunch"], r["breakfast"], r["dinner"]) if v), "")
    stats = db.stats()

    from ocr import WEEKDAY_KR
    from datetime import date

    d = date.fromisoformat(today)
    weekday_kr = WEEKDAY_KR[d.weekday()]
    dp = today.split("-")
    today_kr_date = f"{dp[1]}월 {dp[2]}일"

    return render_template(
        "index.html",
        today=today,
        row=row,
        week=week,
        stats=stats,
        weekday_kr=weekday_kr,
        today_kr_date=today_kr_date,
    )


@app.route("/upload", methods=["GET", "POST"])
def upload():
    if request.method == "GET":
        return render_template(
            "upload.html",
            default_monday=ocr.monday_of_today(),
            model_choices=MODEL_CHOICES,
            layout_choices=LAYOUT_CHOICES,
        )

    file = request.files.get("file")
    if not file or not file.filename:
        flash("이미지를 선택해 주세요.", "error")
        return redirect(url_for("upload"))

    hint = (request.form.get("hint_monday") or "").strip() or None
    model = (request.form.get("model") or "").strip() or None
    layout = (request.form.get("layout") or "transposed").strip()
    image_bytes = file.read()
    if not image_bytes:
        flash("빈 파일입니다.", "error")
        return redirect(url_for("upload"))

    stamp = time.strftime("%Y%m%d_%H%M%S")
    safe_name = secure_filename(os.path.basename(file.filename)) or "menu.png"
    stored_name = f"{stamp}-{safe_name}"
    os.makedirs(UPLOAD_DIR, exist_ok=True)
    with open(os.path.join(UPLOAD_DIR, stored_name), "wb") as f:
        f.write(image_bytes)

    try:
        result = ocr.ocr_menu_image(image_bytes, hint_monday=hint, model=model, layout=layout)
    except Exception as exc:  # noqa: BLE001 - surface a friendly message
        flash(f"OCR 실패: {exc}", "error")
        return redirect(url_for("upload"))

    token = db.save_tmp_ocr(
        {
            "items": result["items"],
            "raw_json": result["raw_json"],
            "source": stored_name,
            "model": result["model"],
            "layout": result["layout"],
            "hint_monday": hint,
        }
    )
    return render_template(
        "confirm.html",
        token=token,
        items=result["items"],
        unplaced=[it for it in result["items"] if not it["date"]],
        raw_json=result["raw_json"],
        source=stored_name,
        model=result["model"],
    )


@app.route("/upload/confirm/<token>")
def upload_confirm_view(token: str):
    """Show the parsed OCR result for review before saving."""
    payload = db.get_tmp_ocr(token)
    if not payload:
        flash("확인 대기 결과가 없습니다. 다시 업로드하세요.", "error")
        return redirect(url_for("upload"))
    items = payload.get("items", [])
    return render_template(
        "confirm.html",
        token=token,
        items=items,
        unplaced=[it for it in items if not it["date"]],
        raw_json=payload.get("raw_json", ""),
        source=payload.get("source", ""),
        model=payload.get("model", ""),
    )


@app.route("/upload/save/<token>", methods=["POST"])
def upload_save(token: str):
    """Save the (possibly edited) OCR result into the DB, then go to today's page.

    The review page posts edited breakfast/lunch/dinner cells (b_i / l_i / d_i)
    and fixed dates (date_i) back; user edits win over the model's values.
    """
    payload = db.get_tmp_ocr(token)
    if not payload:
        flash("확인 대기 결과가 없습니다. 다시 업로드하세요.", "error")
        return redirect(url_for("upload"))

    items = [dict(it) for it in payload.get("items", [])]
    form = request.form
    for i, it in enumerate(items):
        for key, field in (
            ("breakfast", f"b_{i}"),
            ("lunch", f"l_{i}"),
            ("dinner", f"d_{i}"),
            ("notes", f"n_{i}"),
        ):
            if field in form:
                it[key] = form[field]
        if f"date_{i}" in form:
            d = form[f"date_{i}"].strip()
            if d:
                try:
                    date.fromisoformat(d)
                    it["date"] = d
                except ValueError:
                    pass

    out = db.upsert_menu(items, source=payload.get("source", ""), raw_json=payload.get("raw_json", ""))
    db.delete_tmp_ocr(token)
    flash(
        f"저장 완료 — {out['placed']}일 저장, 미정렬 {len(out['unplaced'])}일. 오늘 식단으로 이동합니다.",
        "ok" if out["placed"] else "warn",
    )
    if out["unplaced"]:
        labels = ", ".join((u.get("day_label") or "?") for u in out["unplaced"][:5])
        flash(f"날짜를 못 읽은 행: {labels} (확인 화면에서 날짜를 지정하면 저장됩니다).", "warn")
    return redirect(url_for("index"))


@app.route("/upload/discard/<token>", methods=["POST"])
def upload_discard(token: str):
    db.delete_tmp_ocr(token)
    flash("저장하지 않았습니다.", "warn")
    return redirect(url_for("upload"))


@app.route("/admin")
def admin():
    items = db.all_items()
    placed = [it for it in items if it.get("date")]
    for it in placed:
        it["has_image"] = bool(it.get("source")) and os.path.exists(os.path.join(UPLOAD_DIR, it["source"]))
    stats = db.stats()
    return render_template("admin.html", placed=placed, stats=stats)


@app.route("/admin/delete/<day>", methods=["POST"])
def admin_delete(day: str):
    db.delete_date(day)
    flash(f"{day} 삭제했습니다.", "ok")
    return redirect(url_for("admin"))


@app.route("/admin/delete-range", methods=["POST"])
def admin_delete_range():
    start = (request.form.get("start") or "").strip()
    end = (request.form.get("end") or "").strip()
    if start and end and start <= end:
        n = db.delete_range(start, end)
        flash(f"{start} ~ {end} 중 {n}일 삭제했습니다.", "ok")
    return redirect(url_for("admin"))


@app.route("/admin/clear", methods=["POST"])
def admin_clear():
    n = db.clear_all()
    flash(f"전체 {n}일을 삭제했습니다.", "ok")
    return redirect(url_for("admin"))


@app.route("/api/menu/<day>")
def api_menu(day: str):
    row = db.get_for_date(day)
    if not row:
        return jsonify({"date": day, "found": False}), 404
    row.pop("raw_json", None)
    return jsonify({"date": day, "found": True, **row})


@app.route("/api/menu/<day>/raw")
def api_menu_raw(day: str):
    """Raw OCR JSON captured for a day (audit)."""
    row = db.get_for_date(day)
    if not row:
        return jsonify({"date": day, "found": False}), 404
    return jsonify({"date": day, "found": True, "source": row.get("source", ""), "raw_json": row.get("raw_json", "")})


@app.route("/api/health")
def api_health():
    return jsonify({"ok": True, "db": db.stats()})


@app.route("/uploads/<path:fname>")
def uploaded_image(fname: str):
    """Serve a preserved upload so the review/admin pages can show it."""
    return send_from_directory(UPLOAD_DIR, fname)


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", "5000")), debug=False)
