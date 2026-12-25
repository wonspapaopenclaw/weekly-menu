// 하이트진로 이천공장 주간 식단 — "오늘" 식단만 표시
// data/menu.json 을 불러와서, 사용자 현재 날짜(Asia/Seoul)에 맞는 요일 메뉴만 보여줍니다.
// JSON에는 이번 주가 통째로 들어있지만, 페이지는 항상 "오늘"만 필터링해서 표시합니다.

const MEALS = [
  { key: "breakfast", label: "아침" },
  { key: "lunch", label: "점심" },
  { key: "dinner", label: "저녁" },
];

// 사용자의 오늘 날짜 (Asia/Seoul, YYYY-MM-DD)
function todayISO() {
  return new Intl.DateTimeFormat("en-CA", {
    timeZone: "Asia/Seoul",
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
  }).format(new Date());
}

// "2027-01-01" -> "2027년 1월 1일 (금)"
function prettyDate(iso) {
  const [y, m, d] = iso.split("-").map(Number);
  const wd = new Date(Date.UTC(y, m - 1, d)).getUTCDay(); // 0=일
  const names = ["일", "월", "화", "수", "목", "금", "토"];
  return `${y}년 ${m}월 ${d}일 (${names[wd]})`;
}

function renderToday(el, day) {
  const rows = MEALS.map((m) => {
    const items = (day[m.key] || "").split("/").map((s) => s.trim()).filter(Boolean);
    const body = items.length
      ? items.map((it) => `<li>${it}</li>`).join("")
      : '<li class="none">-</li>';
    return `
      <div class="meal">
        <span class="meal-label">${m.label}</span>
        <ul class="meal-items">${body}</ul>
      </div>`;
  }).join("");
  const notes = day.notes ? `<p class="notes"><span class="notes-tag">안내</span> ${day.notes}</p>` : "";
  el.innerHTML = `
    <div class="order-top">
      <span class="order-label">${prettyDate(day.date)}</span>
      <span class="today-badge">오늘</span>
    </div>
    <div class="detail">${rows}</div>
    ${notes}
  `;
}

async function load() {
  const today = todayISO();
  const label = document.getElementById("today-label");

  let data;
  try {
    const res = await fetch("data/menu.json", { cache: "no-store" });
    if (!res.ok) throw new Error(res.status);
    data = await res.json();
  } catch (e) {
    label.textContent = "식단을 불러오지 못했습니다. 다시 열어주세요.";
    label.classList.remove("muted");
    return;
  }

  const days = (data.days || []).slice().sort((a, b) => a.date.localeCompare(b.date));
  if (!days.length) {
    label.textContent = "등록된 식단이 없습니다.";
    document.getElementById("empty").hidden = false;
    return;
  }

  label.textContent = prettyDate(today);
  document.getElementById("range").textContent = `${prettyDate(days[0].date)} ~ ${prettyDate(days[days.length - 1].date)}`;
  document.getElementById("meta").textContent = data.updated ? `갱신: ${data.updated}` : "";

  // 원본 식단표 이미지 보기
  if (data.image) {
    document.getElementById("source-block").hidden = false;
    const img = document.getElementById("source-image");
    img.src = data.image;
    const toggle = document.getElementById("source-toggle");
    let open = false;
    toggle.addEventListener("click", () => {
      open = !open;
      img.hidden = !open;
      toggle.textContent = open ? "원본 식단표 닫기" : "원본 식단표 보기";
    });
  }

  const todayDay = days.find((d) => d.date === today);
  const todayCard = document.getElementById("today-card");
  const empty = document.getElementById("empty");

  if (todayDay) {
    todayCard.hidden = false;
    empty.hidden = true;
    renderToday(todayCard, todayDay);
  } else {
    todayCard.hidden = true;
    empty.hidden = false;
  }

  // 큰 글씨 토글
  const toggle = document.getElementById("font-toggle");
  toggle.addEventListener("click", () => {
    const on = document.body.classList.toggle("large-type");
    toggle.setAttribute("aria-pressed", on ? "true" : "false");
    try { localStorage.setItem("jitro-menu-large", on ? "1" : "0"); } catch (_) {}
  });
  if (localStorage.getItem("jitro-menu-large") === "1") {
    document.body.classList.add("large-type");
    toggle.setAttribute("aria-pressed", "true");
  }
}

document.addEventListener("DOMContentLoaded", load);
