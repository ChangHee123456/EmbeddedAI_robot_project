// VLA 관제 UI (빌드 없음, 순수 JS)
const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => [...el.querySelectorAll(s)];
const api = async (path, opt = {}) => {
  const r = await fetch(path, {
    headers: opt.body && !(opt.body instanceof FormData) ? { "Content-Type": "application/json" } : {},
    ...opt,
  });
  const j = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(j.error || r.statusText);
  return j;
};
const esc = (s) => String(s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const BOX_KO = { left: "왼쪽", center: "가운데", right: "오른쪽" };
const STATUS_KO = { ok: "실행 계획", clarify: "되묻기", refuse: "거부" };
const SRC_KO = { system: "시스템", user: "사용자", planner: "계획기", validator: "검증기", executor: "실행기",
  robot: "로봇", safety: "안전", control: "수동", voice: "음성", ui: "화면", settings: "설정",
  jetson: "Jetson", collect: "수집" };

// ---------- 아이콘 (Lucide 모양을 직접 넣음: 인터넷 없이 동작) ----------
const ICONS = {
  drive: '<circle cx="12" cy="12" r="10"/><polygon points="10 8 16 12 10 16 10 8"/>',
  log: '<path d="M8 6h13M8 12h13M8 18h13M3 6h.01M3 12h.01M3 18h.01"/>',
  chart: '<path d="M3 3v18h18"/><path d="M18 17V9M13 17V5M8 17v-3"/>',
  sliders: '<path d="M4 21v-7M4 10V3M12 21v-9M12 8V3M20 21v-5M20 12V3M1 14h6M9 8h6M17 16h6"/>',
  scan: '<path d="M3 7V5a2 2 0 0 1 2-2h2M17 3h2a2 2 0 0 1 2 2v2M21 17v2a2 2 0 0 1-2 2h-2M7 21H5a2 2 0 0 1-2-2v-2"/><rect x="7" y="7" width="10" height="10" rx="1"/>',
  gear: '<circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 1 1-2.83 2.83l-.06-.06a1.65 1.65 0 0 0-1.82-.33 1.65 1.65 0 0 0-1 1.51V21a2 2 0 1 1-4 0v-.09A1.65 1.65 0 0 0 9 19.4a1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 1 1-2.83-2.83l.06-.06A1.65 1.65 0 0 0 4.68 15a1.65 1.65 0 0 0-1.51-1H3a2 2 0 1 1 0-4h.09A1.65 1.65 0 0 0 4.6 9a1.65 1.65 0 0 0-.33-1.82l-.06-.06a2 2 0 1 1 2.83-2.83l.06.06A1.65 1.65 0 0 0 9 4.68a1.65 1.65 0 0 0 1-1.51V3a2 2 0 1 1 4 0v.09a1.65 1.65 0 0 0 1 1.51 1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 1 1 2.83 2.83l-.06.06A1.65 1.65 0 0 0 19.4 9a1.65 1.65 0 0 0 1.51 1H21a2 2 0 1 1 0 4h-.09a1.65 1.65 0 0 0-1.51 1z"/>',
  mic: '<rect x="9" y="2" width="6" height="12" rx="3"/><path d="M19 10v1a7 7 0 0 1-14 0v-1M12 18v4"/>',
  send: '<path d="M22 2 11 13M22 2l-7 20-4-9-9-4 20-7z"/>',
  stop: '<polygon points="7.86 2 16.14 2 22 7.86 22 16.14 16.14 22 7.86 22 2 16.14 2 7.86 7.86 2"/><rect x="9" y="9" width="6" height="6"/>',
  sun: '<circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.93 4.93l1.41 1.41M17.66 17.66l1.41 1.41M2 12h2M20 12h2M6.34 17.66l-1.41 1.41M19.07 4.93l-1.41 1.41"/>',
  moon: '<path d="M12 3a6 6 0 0 0 9 9 9 9 0 1 1-9-9z"/>',
  download: '<path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4M7 10l5 5 5-5M12 15V3"/>',
  refresh: '<path d="M21 12a9 9 0 1 1-3-6.7L21 8M21 3v5h-5"/>',
  camera: '<path d="M14.5 4h-5L7 7H4a2 2 0 0 0-2 2v9a2 2 0 0 0 2 2h16a2 2 0 0 0 2-2V9a2 2 0 0 0-2-2h-3z"/><circle cx="12" cy="13" r="3"/>',
};
function paintIcons(root = document) {
  $$("i[data-icon]", root).forEach((i) => {
    i.innerHTML = `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">${ICONS[i.dataset.icon] || ""}</svg>`;
  });
}

// ---------- 테마 ----------
function setTheme(t) {
  document.documentElement.dataset.theme = t;
  try { localStorage.setItem("theme", t); } catch {}
  const i = $("#themeBtn i");
  i.dataset.icon = t === "dark" ? "sun" : "moon";
  paintIcons($("#themeBtn"));
}
$("#themeBtn").addEventListener("click", () =>
  setTheme(document.documentElement.dataset.theme === "dark" ? "light" : "dark"));

// ---------- 페이지 이동 (#/drive 등) ----------
const TITLES = { drive: "운전", log: "로그", metrics: "측정·평가", scene: "장면·보정", collect: "데이터 수집", settings: "설정" };

// 운전 화면 오른쪽: AI 명령 ↔ 수동 제어
function setPane(p) {
  $$("#seg button").forEach((b) => b.classList.toggle("active", b.dataset.pane === p));
  $("#pane-ai").classList.toggle("hidden", p !== "ai");
  $("#pane-manual").classList.toggle("hidden", p !== "manual");
  try { localStorage.setItem("pane", p); } catch {}
  curPane = p; syncServoPolling();
}
// 수동 제어 화면이 보일 때만 서보 각도를 읽음 (var: 시작 시 setPane 이 먼저 불려도 안전)
var curPage = null, curPane = null, servoTimer = null;
function syncServoPolling() { if (typeof pollServos === "function") servoPolling(curPage === "drive" && curPane === "manual"); }
$$("#seg button").forEach((b) => b.addEventListener("click", () => setPane(b.dataset.pane)));
try { setPane(localStorage.getItem("pane") || "ai"); } catch { setPane("ai"); }
function route() {
  const page = (location.hash.match(/^#\/(\w+)/) || [])[1] || "drive";
  const p = TITLES[page] ? page : "drive";
  $$(".page").forEach((el) => el.classList.toggle("hidden", el.id !== "page-" + p));
  $$(".nav a").forEach((a) => a.classList.toggle("active", a.dataset.page === p));
  $("#pageTitle").textContent = TITLES[p];
  if (p === "metrics") loadMetrics();
  if (p === "scene") loadScene();
  if (p === "settings") loadSettings();
  if (p === "log") renderLog(true);
  collectPage(p === "collect");
  curPage = p; syncServoPolling();
}
window.addEventListener("hashchange", route);

// ---------- 상태 ----------
async function pollStatus() {
  try {
    const s = await api("/api/status");
    $$(".dot").forEach((d) => d.classList.toggle("on", !!s[d.dataset.key]));
    $("#dryChip").textContent = s.dry_run ? "모의 실행" : "실제 실행";
    $("#dryChip").className = "chip " + (s.dry_run ? "on" : "warn");
    $("#dryRun").checked = s.dry_run;
    if (typeof s.auto_run === "boolean") { autoRun = s.auto_run; $("#autoRun").checked = autoRun; }
    robotBusy = s.busy || null;
    if (robotBusy && rec) { try { rec.abort(); } catch (_e) { /* 이미 끝남 */ } }   // 다른 기기가 작업 시작 -> 듣기 멈춤
    $("#mockBadge").classList.toggle("hidden", !s.mock);
    setEstop(s.estop);
    $("#streamInfo").textContent = s.jetson_url.replace(/^https?:\/\//, "");
    if (s.camera && !streamAlive) connectStream();
    if (s.scene_ver !== undefined && s.scene_ver !== sceneVer) loadScene();   // (12/5) 안전망: 알림(SSE)이 끊겼어도 3초 안에 따라가기
  } catch {
    $$(".dot").forEach((d) => d.classList.remove("on"));
  }
}

// ---------- 긴급 정지 ----------
let estop = false;
function setEstop(on) {
  estop = on;
  $("#estop").classList.toggle("active", on);
  $("#estop span").textContent = on ? "정지됨 · 해제" : "긴급 정지";
}
$("#estop").addEventListener("click", async () => {
  try {
    const r = await api(`/api/control/${estop ? "estop_release" : "estop"}`, { method: "POST" });
    setEstop(r.estop);
    if (r.estop) stopTimer();
  } catch (e) { alert(e.message); }
  pollLog();
});

// ---------- 타이머 (명령당 3분) ----------
let tStart = null, tHandle = null;
function startTimer() { tStart = Date.now(); clearInterval(tHandle); tHandle = setInterval(drawTimer, 250); drawTimer(); }
function stopTimer() { clearInterval(tHandle); tHandle = null; $("#timer").classList.remove("run"); }
function drawTimer() {
  const s = Math.floor((Date.now() - tStart) / 1000), el = $("#timer");
  el.textContent = `${String(Math.floor(s / 60)).padStart(2, "0")}:${String(s % 60).padStart(2, "0")}`;
  el.classList.toggle("run", s < 120);
  el.classList.toggle("warn", s >= 120 && s < 180);
  el.classList.toggle("over", s >= 180);
}

// ---------- 카메라 ----------
let streamAlive = false;
function connectStream() {
  streamAlive = true;
  $("#streamEmpty").classList.add("hidden");
  $("#stream").classList.remove("hidden");
  $("#stream").src = "/stream?t=" + Date.now();
}
$("#stream").addEventListener("error", () => {
  streamAlive = false;
  $("#stream").classList.add("hidden");
  $("#streamEmpty").classList.remove("hidden");
});
$("#streamRetry").addEventListener("click", connectStream);

// ---------- 로그 ----------
let lastLog = 0;
const LOG = [];
async function pollLog() {
  try {
    const items = await api("/api/log?since=" + lastLog);
    if (!items.length) return;
    if (items[0].id <= lastLog) LOG.length = 0;  // 서버 재시작 → 처음부터 다시 받음
    LOG.push(...items);
    lastLog = items[items.length - 1].id;
    renderMiniLog();
    if (!$("#page-log").classList.contains("hidden")) renderLog();
    const srcs = [...new Set(LOG.map((x) => x.src))];
    const sel = $("#logSrc"), cur = sel.value;
    sel.innerHTML = '<option value="">전체 출처</option>' + srcs.map((s) => `<option value="${s}">${SRC_KO[s] || s}</option>`).join("");
    sel.value = cur;
  } catch {}
}
function renderMiniLog() {
  $("#miniLog").innerHTML = LOG.slice(-4).map((x) =>
    `<div class="lv-${x.level}"><span class="t">${x.t}</span>${esc(SRC_KO[x.src] || x.src)} · ${esc(x.msg)}</div>`).join("");
}
function filteredLog() {
  const q = $("#logSearch").value.trim(), src = $("#logSrc").value, lv = $("#logLevel").value;
  return LOG.filter((x) => (!src || x.src === src) && (!lv || x.level === lv) && (!q || x.msg.includes(q)));
}
function renderLog(force) {
  const rows = filteredLog();
  $("#logBody").innerHTML = rows.map((x) =>
    `<tr><td>${x.t}</td><td><span class="src">${esc(SRC_KO[x.src] || x.src)}</span></td><td class="lv-${x.level}">${esc(x.msg)}</td></tr>`).join("");
  if ($("#logFollow").checked || force) $("#logWrap").scrollTop = $("#logWrap").scrollHeight;
}
["#logSearch", "#logSrc", "#logLevel"].forEach((s) => $(s).addEventListener("input", () => renderLog()));
function downloadCsv(name, header, rows) {
  const q = (v) => `"${String(v).replace(/"/g, '""')}"`;
  const csv = "﻿" + [header, ...rows].map((r) => r.map(q).join(",")).join("\n");
  const a = document.createElement("a");
  a.href = URL.createObjectURL(new Blob([csv], { type: "text/csv" }));
  a.download = name;
  a.click();
}
$("#logCsv").addEventListener("click", () =>
  downloadCsv(`log_${Date.now()}.csv`, ["시각", "출처", "수준", "내용"], filteredLog().map((x) => [x.t, x.src, x.level, x.msg])));

// ---------- 장면 ----------
let scene = [];
let sceneVer = null;        // (12/5) 마지막으로 그린 공유 목록 번호 "부팅값:번호" (모든 기기 같은 목록)
async function loadScene() {
  try { renderScene(await api("/api/scene")); } catch {}
}
// (12/5) 목록이 바뀌면 서버가 바로 보내 준다 (SSE). 화면에 보이는 탭만 연결 -> 같은 브라우저에 탭이 여러 개여도
// 연결 수 한도(사이트당 6개)를 채우지 않는다. 숨은 탭은 3초 상태 확인으로만 따라감.
let sceneES = null;
function sceneEventsSync() {
  const want = document.visibilityState === "visible" && typeof EventSource !== "undefined";
  if (want && !sceneES) {
    sceneES = new EventSource("/api/scene_events");
    sceneES.onmessage = (e) => { try { renderScene(JSON.parse(e.data)); } catch {} };
  } else if (!want && sceneES) {
    sceneES.close(); sceneES = null;
  }
}
document.addEventListener("visibilitychange", sceneEventsSync);
// 장면 표·검출 칩 그리기 (/api/scene, [관측 + 검출] 결과 공용)
function renderScene(s) {
  {
    if (s.key !== undefined) sceneVer = s.key;
    scene = s.objects;
    // (12/5) 공유 목록 정보: 몇 번째 판 · 마지막 갱신 시각 · 무슨 동작으로 바뀌었는지
    const info = (s.board ? `${s.board}번째 판${s.t ? " · " + s.t + " " + (s.by || "") : ""}` : "") +
      (s.agent_ok === false && !s.mock ? " · Jetson 연결 안 됨 (마지막 목록)" : "");
    $("#sceneMock").classList.toggle("hidden", !s.mock);
    $("#sceneBody").innerHTML = scene.map((o) =>
      `<tr><td>#${o.id}</td><td>${esc(o.ko)} <span class="muted small">${esc(o.name)}</span></td><td>${o.x}</td><td>${o.y}</td><td>${o.conf.toFixed(2)}</td></tr>`).join("");
    // (12/5) 새 판으로 초기화 직후: 예전 목록을 비우고 안내를 띄운다
    $("#objChips").innerHTML = s.reset
      ? '<span class="muted small" style="align-self:center">' + esc(info) + ' · 새 판 시작 · [관측 + 검출]을 눌러 주세요</span>'
      : '<span class="muted small" style="align-self:center">검출 ' + scene.length + "개" + (info ? " · " + esc(info) : "") + "</span>" +
      scene.map((o) => `<span class="obj ${o.name === "defective" ? "defect" : ""}"><b>#${o.id}</b>${esc(o.ko)}</span>`).join("");
  }
}

// ---------- 측정 ----------
let METRICS = [];
async function loadMetrics() {
  METRICS = await api("/api/metrics");
  const m = METRICS, n = m.length;
  const avg = n ? (m.reduce((a, x) => a + x.latency_s, 0) / n).toFixed(2) : "–";
  const cnt = (k) => m.filter((x) => x.status === k).length;
  const okRun = m.filter((x) => x.result.startsWith("성공")).length;
  $("#kpis").innerHTML = [["명령 수", n], ["평균 지연 (s)", avg], ["실행 성공", okRun], ["되묻기", cnt("clarify")], ["거부", cnt("refuse")]]
    .map(([k, v]) => `<div class="kpi"><span>${k}</span><b>${v}</b></div>`).join("");
  $("#metricsBody").innerHTML = m.slice().reverse().map((x) =>
    `<tr><td>${x.t}</td><td>${esc(x.command)}</td><td><span class="tag ${x.status}">${STATUS_KO[x.status] || x.status}</span></td><td>${x.latency_s}s</td><td>${esc(x.result)}</td></tr>`).join("");
}
$("#metricsCsv").addEventListener("click", () =>
  downloadCsv(`metrics_${Date.now()}.csv`, ["시각", "명령", "판단", "지연(s)", "결과", "계획기"],
    METRICS.map((x) => [x.t, x.command, x.status, x.latency_s, x.result, x.backend])));

// ---------- 수동 제어 ----------
const JOINT_KO = ["1 베이스 회전", "2 어깨", "3 팔꿈치", "4 손목 굽힘", "5 손목 회전", "6 그리퍼"];
let manualBusy = false;          // 버튼·막대 명령 처리 중
const dragging = new Set();      // 사용자가 잡고 있는 막대 (실제 각도로 덮어쓰지 않음)
$("#servos").innerHTML = JOINT_KO.map((name, i) => `
  <div class="servo" data-sid="${i + 1}">
    <span class="sname">${name}</span>
    <input type="range" min="0" max="${i === 4 ? 270 : 180}" step="1" value="90" disabled>
    <span class="sval"><b>–</b><small>실제 –</small></span>
  </div>`).join("");
// 관절 막대는 기본 읽기 모드 (12/5). [편집]을 눌러야 움직일 수 있고,
// 편집 모드로 바꿀 때 확인 창. 탭·메뉴 이동, AI 실행 시작 때 자동으로 읽기 모드로 돌아간다.
// (12/5 사용자 결정: 1분 무조작 자동 해제는 없앰)
var robotOk = false, editMode = false;   // var: 시작 시 setPane 이 먼저 불려도 안전
function setManualEnabled(on) {
  robotOk = on;
  $$("#pane-manual [data-act]").forEach((el) => (el.disabled = !on || manualBusy));
  $$("#servos input").forEach((el) => (el.disabled = !on || manualBusy || !editMode));
}
async function setServoMode(m) {
  const edit = m === "edit";
  if (edit && !editMode) {
    if (!confirm("편집 모드로 바꿀까요?\n막대를 움직였다 놓으면 로봇 관절이 바로 그 각도로 움직입니다.")) return;
    await pollServos();                 // 막대를 실제 각도에 맞춘 뒤에 푼다 (옛 값으로 튀지 않게)
    if (!robotOk) { alert("로봇에 연결되지 않았거나 동작 중이라 편집 모드를 켤 수 없습니다."); return; }
  }
  editMode = edit;
  $$("#servoMode button").forEach((b) => b.classList.toggle("active", b.dataset.mode === (edit ? "edit" : "read")));
  $("#servos").classList.toggle("editing", edit);
  $("#servoHint").textContent = edit
    ? "편집 모드: 막대를 놓으면 그 각도로 이동합니다."
    : "읽기 모드: 각도만 표시합니다. 움직이려면 [편집]을 누르세요.";
  setManualEnabled(robotOk);
}
$$("#servoMode button").forEach((b) => b.addEventListener("click", () => setServoMode(b.dataset.mode)));

async function manualCall(fn) {
  if (manualBusy) return;
  manualBusy = true; setManualEnabled(false);
  $("#manualChip").textContent = "이동 중…"; $("#manualChip").className = "chip on";
  try { await fn(); } catch (e) { alert(e.message); }
  manualBusy = false;

  pollLog(); pollServos();
}
const ACT_CONFIRM = {
  reset: "새 판으로 초기화할까요?\n물체 ID 목록, 박스에 놓은 개수, 되묻기 중이던 명령이 초기화됩니다.\n(팔은 움직이지 않습니다)",
};
$$("#pane-manual [data-act]").forEach((b) => b.addEventListener("click", () => {
  const act = b.dataset.act;
  if (ACT_CONFIRM[act] && !confirm(ACT_CONFIRM[act])) return;
  manualCall(async () => {
    const r = await api(`/api/control/${act}`, { method: "POST" });
    if (r && r.scene) renderScene(r.scene);      // [관측 + 검출]: 검출 칩·장면 표 갱신
  });
}));
// (12/5) 새 판으로 초기화: 수동 제어 탭에서 영상 밑 검출 칩 줄 오른쪽 [초기화]로 옮김
$("#boardReset").addEventListener("click", () => {
  if (manualBusy) return;
  if (!confirm(ACT_CONFIRM.reset)) return;
  manualCall(async () => {
    const r = await api("/api/control/reset", { method: "POST" });
    if (r && r.scene) renderScene(r.scene);
  });
});
$$("#servos .servo").forEach((row) => {
  const sid = +row.dataset.sid, inp = $("input", row), out = $(".sval b", row);
  inp.addEventListener("input", () => { dragging.add(sid); out.textContent = inp.value + "°"; });
  inp.addEventListener("change", () => {
    dragging.delete(sid);
    if (!editMode) return;
    manualCall(() => api("/api/servo", { method: "POST", body: JSON.stringify({ id: sid, angle: +inp.value }) }));
  });
});
async function pollServos() {
  try {
    const s = await api("/api/servos");
    if (s.look) $("#lookVal").textContent = `[${s.look.join(", ")}]`;   // 에이전트가 쓰는 실제 관측 자세 각도
    if (s.grip_open != null) { $("#gripOpenVal").textContent = s.grip_open + "°"; $("#gripCloseVal").textContent = s.grip_close + "°"; }
    $$("#servos .servo").forEach((row, i) => {
      const inp = $("input", row), real = s.angles ? s.angles[i] : null, cmd = s.commanded ? s.commanded[i] : null;
      if (s.min) { inp.min = s.min[i]; inp.max = s.max[i]; }
      $(".sval small", row).textContent = "실제 " + (real == null ? (s.busy ? "(동작 중)" : "읽기 실패") : real + "°");
      if (!dragging.has(i + 1) && !manualBusy) {
        // 실제 각도를 못 읽었고 전체 자세도 아직 안 보냈으면 명령값(가정값)을 믿을 수 없음 -> "?"
        const v = real != null ? real : (s.pose_known ? cmd : null);
        if (v != null) { inp.value = v; $(".sval b", row).textContent = Math.round(v) + "°"; }
        else $(".sval b", row).textContent = "?";
      }
    });
    if (!manualBusy) { $("#manualChip").textContent = s.busy ? "로봇 동작 중" : "연결됨"; $("#manualChip").className = "chip " + (s.busy ? "warn" : "on"); }
    setManualEnabled(!s.busy && !estop);
  } catch (e) {
    if (!manualBusy) { $("#manualChip").textContent = "로봇 미연결"; $("#manualChip").className = "chip warn"; }
    setManualEnabled(false);
  }
}
// 서보 각도는 주기적으로 읽지 않는다 (12/4). 서보 읽기(I2C)가 다른 프로그램의 이동 명령 사이에 끼면
// 보드가 명령을 버리므로, 수동 제어 탭을 열 때·버튼/막대 동작이 끝났을 때·[다시 읽기]를 누를 때만 읽는다.
function servoPolling(on) {
  clearInterval(servoTimer); servoTimer = null;
  if (on) pollServos();
  else if (typeof editMode !== "undefined" && editMode) setServoMode("read");   // 탭·메뉴를 떠나면 편집 모드 해제
}
$("#servoRefresh").addEventListener("click", () => { if (!manualBusy) pollServos(); });

// ---------- 설정 ----------
async function loadSettings() {
  const s = await api("/api/settings");
  $("#jetsonUrl").value = s.jetson_url;
  if (s.default_jetson_url) { DEFAULT_JETSON = s.default_jetson_url; $("#jetsonDefault").title = "기본 주소로 되돌리고 저장: " + DEFAULT_JETSON; }
  $("#dryRun").checked = s.dry_run;
  if (typeof s.auto_run === "boolean") { autoRun = s.auto_run; $("#autoRun").checked = autoRun; }
  $("#llmBackend").textContent = s.llm_backend;
  showKey(s.api_keys && s.api_keys.gemini);
  $("#sttBackend").textContent = s.stt_backend;
}
var DEFAULT_JETSON = "http://192.168.0.27:5000";   // 서버가 알려 주는 값으로 덮어씀 (server.py DEFAULT_JETSON_URL)
// [기본 주소]: 입력칸을 기본 주소로 바꾸고 바로 저장
$("#jetsonDefault").addEventListener("click", () => {
  $("#jetsonUrl").value = DEFAULT_JETSON;
  $("#settingsForm").requestSubmit();
});
$("#settingsForm").addEventListener("submit", async (e) => {
  e.preventDefault();
  const r = await api("/api/settings", { method: "POST", body: JSON.stringify({ jetson_url: $("#jetsonUrl").value }) });
  $("#jetsonUrl").value = r.jetson_url;
  connectStream(); pollStatus(); pollLog();
});
// API 키 (12/5): 서버 PC 의 vlm_control_v3/.env 에 저장. 화면에는 끝 4자리만
function showKey(masked) {
  $("#keyChip").textContent = masked ? `Gemini 설정됨 ${masked}` : "키 없음";
  $("#keyChip").className = "chip " + (masked ? "on" : "warn");
}
$("#keyForm").addEventListener("submit", async (e) => {
  e.preventDefault();
  const key = $("#geminiKey").value.trim();
  if (!key) return alert("키를 붙여 넣으세요.");
  try {
    const r = await api("/api/settings/api_key", { method: "POST", body: JSON.stringify({ provider: "gemini", key }) });
    $("#geminiKey").value = "";
    showKey(r.masked);
    pollLog();
  } catch (err) { alert(err.message); }
});
$("#keyTest").addEventListener("click", async () => {
  try {
    const r = await api("/api/settings/api_key/test", { method: "POST", body: JSON.stringify({ provider: "gemini" }) });
    alert(r.message);
  } catch (err) { alert(err.message); }
  pollLog();
});
$("#keyClear").addEventListener("click", async () => {
  if (!confirm("저장된 Gemini API 키를 지울까요?\n지우면 Ollama → 규칙 계획기로 계획합니다.")) return;
  try {
    await api("/api/settings/api_key", { method: "POST", body: JSON.stringify({ provider: "gemini", key: "" }) });
    showKey(null);
    pollLog();
  } catch (err) { alert(err.message); }
});

// AI 명령 자동 실행 (12/5 사용자 결정: 기본 자동). 서버 settings.json 에 저장 -> 모든 기기 공통
$("#autoRun").addEventListener("change", async (e) => {
  const on = e.target.checked;
  try {
    const r = await api("/api/settings", { method: "POST", body: JSON.stringify({ auto_run: on }) });
    autoRun = r.auto_run;
  } catch (err) { e.target.checked = autoRun; alert(err.message); }
  pollLog();
});

// 기본은 실제 실행. 모의 실행을 켤 때만 확인 창 (사용자 결정 12/4)
$("#dryRun").addEventListener("change", (e) => {
  if (e.target.checked && !confirm("모의 실행을 켤까요?\n켜면 [실행]을 눌러도 로봇이 움직이지 않고 계획·경로만 확인합니다.")) {
    e.target.checked = false;
    return;
  }
  api("/api/dry_run", { method: "POST", body: JSON.stringify({ on: e.target.checked }) }).then(pollStatus);
});

// ---------- Jetson 연결 (상단 상태 표시 클릭) ----------
let connecting = false;
$("#status").addEventListener("click", async () => {
  if (connecting) return;
  connecting = true;
  $("#status").classList.add("busy");
  $("#connectState").textContent = "Jetson 연결 중… (주소가 바뀌었으면 자동으로 찾음)";
  try {
    const r = await api("/api/jetson/connect", { method: "POST" });
    $("#connectState").textContent = (r.moved_to ? `새 주소 ${r.moved_to} 에서 찾음 · ` : "") +
      (r.ok ? (r.already ? "이미 연결됨" : "연결 완료")
        : `일부만 연결 (카메라 ${r.camera ? "OK" : "X"}, 제어 ${r.agent ? "OK" : "X"})`);
    if (r.moved_to && curPage === "settings") loadSettings();
    connectStream();
  } catch (err) {
    $("#connectState").textContent = "연결 실패";
    alert(err.message);
  } finally {
    connecting = false;
    $("#status").classList.remove("busy");
    pollStatus(); pollLog();
    setTimeout(() => { if (!connecting) $("#connectState").textContent = ""; }, 6000);
  }
});

// ---------- 채팅 ----------
function addMsg(who, content) {
  const wrap = document.createElement("div");
  wrap.className = "msg " + who;
  const b = document.createElement("div");
  b.className = "bubble";
  if (typeof content === "string") b.textContent = content; else b.append(content);
  wrap.append(b);
  $("#chat").append(wrap);
  $("#chat").scrollTop = $("#chat").scrollHeight;
  return b;
}
var autoRun = true;   // 서버 /api/status 의 auto_run 으로 갱신 (기본 자동)
function planCard(plan, auto) {
  const node = $("#planTpl").content.firstElementChild.cloneNode(true);
  $(".plan-title", node).textContent = `계획 ${plan.steps.length}단계 · ` + (auto ? "자동 실행" : "실행 전 확인");
  for (const s of plan.steps) {
    const o = scene.find((x) => x.id === s.object_id);
    const li = document.createElement("li");
    li.textContent = `#${s.object_id} ${o ? o.ko : "?"} → ${BOX_KO[s.box] || s.box} 박스`;
    $(".plan-steps", node).append(li);
  }
  $(".run", node).addEventListener("click", async () => {
    $$("button", node).forEach((b) => (b.disabled = true));
    if (editMode) setServoMode("read");          // AI 실행이 시작되면 관절 편집 모드 해제
    localRun = true;                             // 이 동안 음성 듣기 멈춤
    if (rec) { try { rec.abort(); } catch (_e) { /* 이미 끝남 */ } }
    try {
      const res = await api("/api/execute", { method: "POST", body: JSON.stringify({ plan }) });
      node.classList.add("done");
      addMsg("ai", res.summary || "실행을 마쳤습니다.");
    } catch (e) {
      addMsg("ai", "실행 안 됨: " + e.message);
      $$("button", node).forEach((b) => (b.disabled = false));
    } finally {
      localRun = false; robotBusy = null;
    }
    stopTimer(); pollLog();
  });
  $(".cancel", node).addEventListener("click", () => { node.classList.add("done"); addMsg("ai", "계획을 취소했습니다."); stopTimer(); });
  if (auto) setTimeout(() => $(".run", node).click(), 0);   // 자동 실행: [실행]을 누른 것과 같은 흐름
  return node;
}
let lastVia = "text";
async function sendCommand(text, via) {
  text = text.trim();
  if (!text) return;
  addMsg("user", text);
  $("#input").value = "";
  voiceMsg("");
  startTimer();
  const b = addMsg("ai", "계획 중…");
  try {
    const r = await api("/api/chat", { method: "POST", body: JSON.stringify({ text, via }) });
    scene = r.scene || scene;
    const p = r.plan;
    b.textContent = "";
    const tag = document.createElement("span");
    tag.className = "tag " + p.status;
    tag.textContent = STATUS_KO[p.status] || p.status;
    const meta = document.createElement("div");
    meta.className = "meta";
    meta.textContent = `${r.latency_s}s · ${r.backend}`;
    b.append(tag, document.createTextNode(p.message), meta);
    if (p.status === "ok") b.append(planCard(p, autoRun)); else stopTimer();
  } catch (e) { b.textContent = "오류: " + e.message; stopTimer(); }
  pollLog();
}
$("#composer").addEventListener("submit", (e) => { e.preventDefault(); sendCommand($("#input").value, lastVia); lastVia = "text"; });

// ---------- 음성 ----------
// 1순위 브라우저 음성 인식(Chrome·안드로이드) → 말을 마치면 자동 전송 (12/5, 전에는 사람이 전송)
// 2순위 녹음 → /api/audio 업로드 (글자 변환은 Gemini 연결 후)
const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
let rec = null, recording = false, mediaRec = null, chunks = [], srBroken = false;
function voiceMsg(t) { $("#voiceState").classList.toggle("hidden", !t); $("#voiceState").textContent = t || ""; }
function micOn(on) { recording = on; $("#mic").classList.toggle("rec", on); }
// (12/5) 🎤 = 켜기/끄기. 켜 두면 말 → 자동 전송 → 계획이 나오면 다시 듣기를 반복, 다시 누르면 꺼짐
let voiceOn = false;
// (12/5) 로봇이 작업 중(이 기기의 실행 또는 서버 busy: 다른 기기 실행·관측)이면 듣지 않고 기다렸다가 끝나면 다시 듣는다
var robotBusy = null, localRun = false, listenWait = null;
const VOICE_FATAL = { "not-allowed": 1, "service-not-allowed": 1, "audio-capture": 1, network: 1 };
function voiceOff(msg) {
  voiceOn = false;
  clearTimeout(listenWait); listenWait = null;
  if (rec) { try { rec.abort(); } catch (_e) { /* 이미 끝남 */ } }
  micOn(false);
  voiceMsg(msg || "");
}
function startListen() {
  clearTimeout(listenWait); listenWait = null;
  if (rec || !voiceOn) return;
  if (localRun || robotBusy) {
    micOn(true);
    voiceMsg(`로봇 ${robotBusy === "관측" ? "관측" : "작업"} 중 · 끝나면 다시 들어요 (🎤 누르면 꺼짐)`);
    listenWait = setTimeout(startListen, 1000);
    return;
  }
  let heard = false, err = null;
  rec = new SR();
  rec.lang = "ko-KR";
  rec.interimResults = true;
  rec.onaudiostart = () => { heard = true; };
  rec.onstart = () => { micOn(true); voiceMsg("듣는 중… 말을 마치면 바로 전송 (🎤 다시 누르면 꺼짐)"); };
  rec.onresult = (e) => { $("#input").value = [...e.results].map((r) => r[0].transcript).join(""); lastVia = "voice"; };
  rec.onerror = (e) => {
    err = e.error;
    if (e.error === "no-speech" || e.error === "aborted") return;   // 조용했음/끈 것 -> 켜져 있으면 다시 듣기
    const msg = "음성 인식 오류: " + ({
      "not-allowed": "마이크 권한이 거부됨 (주소창 자물쇠 → 마이크 허용)",
      "service-not-allowed": "이 브라우저는 음성 인식 서비스를 막아 둠 (Chrome 권장)",
      network: "음성 인식 서버에 연결 실패 — 인터넷 확인",
      "audio-capture": "마이크 장치를 찾지 못함",
    }[e.error] || e.error);
    if (VOICE_FATAL[e.error]) voiceOff(msg + " · 음성 인식 꺼짐"); else voiceMsg(msg);
  };
  rec.onend = async () => {
    rec = null;
    if (!heard && !err) { srBroken = true; return voiceOff("이 브라우저는 음성 인식이 동작하지 않습니다. Chrome 또는 휴대폰에서 열어 주세요. (🎤를 다시 누르면 녹음 방식)"); }
    if (!voiceOn) { micOn(false); return; }
    const text = $("#input").value.trim();
    if (text && !err) {
      lastVia = "text";
      voiceMsg("명령 보내는 중…");
      await sendCommand(text, "voice");       // 계획이 나올 때까지 기다린 뒤 다시 듣기 (자동 실행은 그 뒤 따로 진행)
    } else if (text && err !== "no-speech" && err !== "aborted") {
      return voiceOff("인식이 중간에 끊겼습니다. 문장을 확인하고 전송을 누르세요 (음성 인식 꺼짐)");
    }
    if (voiceOn) setTimeout(startListen, 300); else micOn(false);
  };
  try { rec.start(); } catch (e) { rec = null; voiceOff("음성 인식을 시작하지 못했습니다: " + e.message); }
}
$("#mic").addEventListener("click", async () => {
  if (!window.isSecureContext) return voiceMsg("마이크는 HTTPS 주소에서만 쓸 수 있습니다.");
  if (SR && !srBroken) {
    if (voiceOn) voiceOff("음성 인식 꺼짐");
    else { voiceOn = true; micOn(true); startListen(); }
    return;
  }
  if (recording) { mediaRec && mediaRec.stop(); return; }
  try {
    const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
    mediaRec = new MediaRecorder(stream);
    chunks = [];
    mediaRec.ondataavailable = (e) => chunks.push(e.data);
    mediaRec.onstop = async () => {
      stream.getTracks().forEach((t) => t.stop());
      micOn(false);
      const ext = (mediaRec.mimeType.split("/")[1] || "webm").split(";")[0];
      const fd = new FormData();
      fd.append("file", new Blob(chunks, { type: mediaRec.mimeType }), "rec." + ext);
      voiceMsg("음성 전송 중…");
      try {
        const r = await api("/api/audio", { method: "POST", body: fd });
        if (r.text) { lastVia = "text"; sendCommand(r.text, "voice"); }   // (12/5) 글자로 바뀌면 바로 전송
        else voiceMsg(r.message);
      } catch (e) { voiceMsg("전송 실패: " + e.message); }
      pollLog();
    };
    mediaRec.start();
    micOn(true);
    voiceMsg("녹음 중… 🎤를 다시 누르면 끝납니다");
  } catch (e) { voiceMsg("마이크를 쓸 수 없습니다: " + e.message); }
});

// ---------- 데이터 수집 (Jetson ~/datasets/raw 에 원본 사진 저장) ----------
let colTimer = null;
function collectPage(on) {
  clearInterval(colTimer); colTimer = null;
  if (!on) { $("#colStream").removeAttribute("src"); return; }   // 다른 페이지에선 영상 끊기
  colConnect(); colPoll(); colSessions();
  colTimer = setInterval(colPoll, 1000);
}
function colConnect() {
  $("#colEmpty").classList.add("hidden");
  $("#colStream").classList.remove("hidden");
  $("#colStream").src = "/stream?t=" + Date.now();
}
$("#colStream").addEventListener("error", () => {
  if (!$("#colStream").getAttribute("src")) return;
  $("#colStream").classList.add("hidden");
  $("#colEmpty").classList.remove("hidden");
});
$("#colRetry").addEventListener("click", colConnect);
let colWasActive = false;
async function colPoll() {
  try {
    const s = await api("/api/collect");
    $("#colChip").textContent = s.active ? "촬영 중" : (s.error ? "오류" : "대기");
    $("#colChip").className = "chip " + (s.active ? "on" : (s.error ? "warn" : ""));
    $("#colCount").textContent = s.folder ? `${s.count} / ${s.limit}장` : "–";
    $("#colFolder").textContent = s.folder || "–";
    $("#colCam").textContent = s.camera_ready ? "정상" : "없음 (카메라 확인)";
    $("#colBar").style.width = s.limit ? Math.min(100, (100 * s.count) / s.limit) + "%" : "0%";
    $("#colStart").disabled = s.active;
    $("#colStop").disabled = !s.active;
    $("#colInterval").disabled = $("#colLimit").disabled = s.active;
    $("#colError").classList.toggle("hidden", !s.error);
    $("#colError").textContent = s.error ? "오류: " + s.error : "";
    if (colWasActive && !s.active) colSessions();   // 끝나면 폴더 목록 갱신
    colWasActive = s.active;
  } catch (err) {
    $("#colChip").textContent = "연결 안 됨"; $("#colChip").className = "chip warn";
    $("#colCam").textContent = err.message;
    $("#colStart").disabled = true; $("#colStop").disabled = true;
  }
}
async function colSessions() {
  const tb = $("#colSessions");
  try {
    const r = await api("/api/collect/sessions");
    tb.innerHTML = r.sessions.length ? r.sessions.map((s) =>
      `<tr><td class="mono">${esc(s.name)}</td><td>${s.count}</td></tr>`).join("")
      : '<tr><td colspan="2" class="muted">수집 폴더 없음</td></tr>';
  } catch (err) {
    tb.innerHTML = `<tr><td colspan="2" class="muted">${esc(err.message)}</td></tr>`;
  }
  try {
    const s = await api("/api/settings");
    const host = s.jetson_url.replace(/^https?:\/\//, "").split(":")[0];
    $("#colScp").textContent = `scp -o HostName=${host} -r nano:~/datasets/raw/폴더명 data/collect/`;
  } catch {}
}
$("#colSessRefresh").addEventListener("click", colSessions);
$("#colForm").addEventListener("submit", async (e) => {
  e.preventDefault();
  try {
    await api("/api/collect/start", { method: "POST", body: JSON.stringify({
      interval: parseFloat($("#colInterval").value), limit: parseInt($("#colLimit").value, 10) }) });
  } catch (err) { alert(err.message); }
  colPoll(); pollLog();
});
$("#colStop").addEventListener("click", async () => {
  try { await api("/api/collect/stop", { method: "POST" }); } catch (err) { alert(err.message); }
  colPoll(); pollLog();
});

// ---------- 시작 ----------
paintIcons();
setTheme(document.documentElement.dataset.theme || "dark");
route();
connectStream();
sceneEventsSync();
loadScene();
pollStatus(); pollLog();
setInterval(pollStatus, 3000);
setInterval(pollLog, 1000);
