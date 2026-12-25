// 소망교회 주간 식단 — 오늘/요일별 식단 표시
// data/menu.json 을 불러와서, 서버가 아닌 "사용자 현재 날짜(Asia/Seoul)" 기준으로 표시합니다.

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

function mealRows(day) {
  return MEALS.map((m) => {
    const items = (day[m.key] || "").split("/").map((s) => s.trim()).filter(Boolean);
    return {
      label: m.label,
      is: items.length
        ? items.map((it) => `<li>${it}</li>`).join("")
        : '<li class="none">-</li>',
    };
  });
}

function renderCard(el, day, isToday) {
  const badge = isToday
    ? '<span class="today-badge">오늘</span>'
    : "";
  const rows = mealRows(day)
    .map(
      (r) => `
      <div class="meal">
        <span class="meal-label">${r.label}</span>
        <ul class="meal-items">${r.is}</ul>
      </div>`
    )
    .join("");
  const notes = day.notes ? `<p class="notes"><span class="notes-tag">안내</span> ${day.notes}</p>` : "";
  el.innerHTML = `
    <div class="order-top">
      <span class="order-label">${prettyDate(day.date)}</span>
      ${badge}
    </div>
    <div class="detail">${rows}</div>
    ${notes}
  `;
}

async function load() {
  const today = todayISO();
  let data;
  try {
    const res = await fetch("data/menu.json", { cache: "no-store" });
    if (!res.ok) throw new Error(res.status);
    data = await res.json();
  } catch (e) {
    document.getElementById("today-label").textContent = "식단을 불러오지 못했습니다. 다시 열어주세요.";
    document.getElementById("today-label").classList.remove("muted");
    return;
  }

  const days = data.days || [];
  if (!days.length) {
    document.getElementById("empty").hidden = false;
    return;
  }
  days.sort((a, b) => a.date.localeCompare(b.date));

  // today-label: 오늘 날짜
  document.getElementById("today-label").textContent = prettyDate(today);

  // 오늘 카드
  const todayDay = days.find((d) => d.date === today);
  const todayCard = document.getElementById("today-card");
  if (todayDay) {
    todayCard.hidden = false;
    renderCard(todayCard, todayDay, true);
  } else {
    todayCard.hidden = true;
  }

  // 요일 탭
  const tabs = document.getElementById("day-tabs");
  tabs.innerHTML = "";
  days.forEach((d) => {
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "day-tab";
    btn.setAttribute("role", "tab");
    btn.dataset.date = d.date;
    const mmdd = d.date.slice(5).replace("-", "/");
    btn.textContent = `${mmdd}`;
    btn.title = d.day_label || prettyDate(d.date);
    if (d.date === today || (todayDay === undefined && d.date === days[0].date)) {
      btn.setAttribute("aria-selected", "true");
    }
    btn.addEventListener("click", () => selectDay(d.date, days));
    tabs.appendChild(btn);
  });

  // 기본 선택: 오늘 있으면 오늘, 없으면 첫날
  selectDay(todayDay ? today : days[0].date, days);

  // 범위 / 메타
  document.getElementById("range").textContent = `${prettyDate(days[0].date)} ~ ${prettyDate(days[days.length - 1].date)}`;
  document.getElementById("meta").textContent = data.updated ? `갱신: ${data.updated}` : "";

  // 큰 글씨 토글
  const toggle = document.getElementById("font-toggle");
  toggle.addEventListener("click", () => {
    const on = document.body.classList.toggle("large-type");
    toggle.setAttribute("aria-pressed", on ? "true" : "false");
    try {
      localStorage.setItem("somang-menu-large", on ? "1" : "0");
    } catch (_) {}
  });
  if (localStorage.getItem("somang-menu-large") === "1") {
    document.body.classList.add("large-type");
    toggle.setAttribute("aria-pressed", "true");
  }
}

function selectDay(date, days) {
  document.querySelectorAll(".day-tab").forEach((b) =>
    b.setAttribute("aria-selected", b.dataset.date === date ? "true" : "false")
  );
  const day = days.find((d) => d.date === date);
  if (!day) return;
  renderCard(document.getElementById("meal-card"), day, false);
  document.getElementById("meal-card").scrollIntoView({ behavior: "smooth", block: "nearest" });
}

document.addEventListener("DOMContentLoaded", load);
