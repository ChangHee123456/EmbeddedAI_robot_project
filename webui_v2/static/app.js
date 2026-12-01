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
  robot: "로봇", safety: "안전", control: "수동", voice: "음성", ui: "화면", settings: "설정" };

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
const TITLES = { drive: "운전", log: "로그", metrics: "측정·평가", scene: "장면·보정", settings: "설정" };

// 운전 화면 오른쪽: AI 명령 ↔ 수동 제어
function setPane(p) {
  $$("#seg button").forEach((b) => b.classList.toggle("active", b.dataset.pane === p));
  $("#pane-ai").classList.toggle("hidden", p !== "ai");
  $("#pane-manual").classList.toggle("hidden", p !== "manual");
  try { localStorage.setItem("pane", p); } catch {}
}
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
    $("#mockBadge").classList.toggle("hidden", !s.mock);
    setEstop(s.estop);
    $("#streamInfo").textContent = s.jetson_url.replace(/^https?:\/\//, "");
    if (s.camera && !streamAlive) connectStream();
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
async function loadScene() {
  try {
    const s = await api("/api/scene");
    scene = s.objects;
    $("#sceneMock").classList.toggle("hidden", !s.mock);
    $("#sceneBody").innerHTML = scene.map((o) =>
      `<tr><td>#${o.id}</td><td>${esc(o.ko)} <span class="muted small">${esc(o.name)}</span></td><td>${o.x}</td><td>${o.y}</td><td>${o.conf.toFixed(2)}</td></tr>`).join("");
    $("#objChips").innerHTML = '<span class="muted small" style="align-self:center">검출 ' + scene.length + "개</span>" +
      scene.map((o) => `<span class="obj ${o.name === "defective" ? "defect" : ""}"><b>#${o.id}</b>${esc(o.ko)}</span>`).join("");
  } catch {}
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
$$("[data-act]").forEach((b) => b.addEventListener("click", async () => {
  try { await api(`/api/control/${b.dataset.act}`, { method: "POST" }); } catch (e) { alert(e.message); }
  pollLog();
}));
$("#servos").innerHTML = [1, 2, 3, 4, 5, 6].map((i) =>
  `<div class="servo"><span class="muted">서보 ${i}</span><div class="bar"><div style="width:0%"></div></div><span class="muted">–</span></div>`).join("");

// ---------- 설정 ----------
async function loadSettings() {
  const s = await api("/api/settings");
  $("#jetsonUrl").value = s.jetson_url;
  $("#dryRun").checked = s.dry_run;
  $("#llmBackend").textContent = s.llm_backend;
  $("#sttBackend").textContent = s.stt_backend;
}
$("#settingsForm").addEventListener("submit", async (e) => {
  e.preventDefault();
  const r = await api("/api/settings", { method: "POST", body: JSON.stringify({ jetson_url: $("#jetsonUrl").value }) });
  $("#jetsonUrl").value = r.jetson_url;
  connectStream(); pollStatus(); pollLog();
});
$("#dryRun").addEventListener("change", (e) =>
  api("/api/dry_run", { method: "POST", body: JSON.stringify({ on: e.target.checked }) }).then(pollStatus));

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
function planCard(plan) {
  const node = $("#planTpl").content.firstElementChild.cloneNode(true);
  $(".plan-title", node).textContent = `계획 ${plan.steps.length}단계 · 실행 전 확인`;
  for (const s of plan.steps) {
    const o = scene.find((x) => x.id === s.object_id);
    const li = document.createElement("li");
    li.textContent = `#${s.object_id} ${o ? o.ko : "?"} → ${BOX_KO[s.box] || s.box} 박스`;
    $(".plan-steps", node).append(li);
  }
  $(".run", node).addEventListener("click", async () => {
    $$("button", node).forEach((b) => (b.disabled = true));
    try {
      const res = await api("/api/execute", { method: "POST", body: JSON.stringify({ plan }) });
      node.classList.add("done");
      addMsg("ai", res.summary || "실행을 마쳤습니다.");
    } catch (e) {
      addMsg("ai", "실행 안 됨: " + e.message);
      $$("button", node).forEach((b) => (b.disabled = false));
    }
    stopTimer(); pollLog();
  });
  $(".cancel", node).addEventListener("click", () => { node.classList.add("done"); addMsg("ai", "계획을 취소했습니다."); stopTimer(); });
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
    if (p.status === "ok") b.append(planCard(p)); else stopTimer();
  } catch (e) { b.textContent = "오류: " + e.message; stopTimer(); }
  pollLog();
}
$("#composer").addEventListener("submit", (e) => { e.preventDefault(); sendCommand($("#input").value, lastVia); lastVia = "text"; });

// ---------- 음성 ----------
// 1순위 브라우저 음성 인식(Chrome·안드로이드) → 입력창을 채우고 사람이 전송
// 2순위 녹음 → /api/audio 업로드 (글자 변환은 Gemini 연결 후)
const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
let rec = null, recording = false, mediaRec = null, chunks = [], srBroken = false;
function voiceMsg(t) { $("#voiceState").classList.toggle("hidden", !t); $("#voiceState").textContent = t || ""; }
function micOn(on) { recording = on; $("#mic").classList.toggle("rec", on); }
$("#mic").addEventListener("click", async () => {
  if (!window.isSecureContext) return voiceMsg("마이크는 HTTPS 주소에서만 쓸 수 있습니다.");
  if (recording) { rec ? rec.stop() : mediaRec && mediaRec.stop(); return; }
  if (SR && !srBroken) {
    let heard = false, err = false;
    rec = new SR();
    rec.lang = "ko-KR";
    rec.interimResults = true;
    rec.onaudiostart = () => { heard = true; };
    rec.onstart = () => { micOn(true); voiceMsg("듣는 중… 말을 마치면 자동으로 멈춥니다"); };
    rec.onresult = (e) => { $("#input").value = [...e.results].map((r) => r[0].transcript).join(""); lastVia = "voice"; };
    rec.onerror = (e) => {
      err = true;
      voiceMsg("음성 인식 오류: " + ({
        "not-allowed": "마이크 권한이 거부됨 (주소창 자물쇠 → 마이크 허용)",
        "service-not-allowed": "이 브라우저는 음성 인식 서비스를 막아 둠 (Chrome 권장)",
        network: "음성 인식 서버에 연결 실패 — 인터넷 확인",
        "no-speech": "말소리가 감지되지 않음",
        "audio-capture": "마이크 장치를 찾지 못함",
      }[e.error] || e.error));
    };
    rec.onend = () => {
      micOn(false); rec = null;
      if (!heard && !err) { srBroken = true; return voiceMsg("이 브라우저는 음성 인식이 동작하지 않습니다. Chrome 또는 휴대폰에서 열어 주세요. (🎤를 다시 누르면 녹음 방식)"); }
      if ($("#input").value) voiceMsg("인식된 문장을 확인하고 전송을 누르세요");
      else if (!err) voiceMsg("인식된 말이 없습니다. 다시 눌러 말해 보세요.");
    };
    rec.start();
    return;
  }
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
        if (r.text) { $("#input").value = r.text; lastVia = "voice"; voiceMsg("인식된 문장을 확인하고 전송을 누르세요"); }
        else voiceMsg(r.message);
      } catch (e) { voiceMsg("전송 실패: " + e.message); }
      pollLog();
    };
    mediaRec.start();
    micOn(true);
    voiceMsg("녹음 중… 🎤를 다시 누르면 끝납니다");
  } catch (e) { voiceMsg("마이크를 쓸 수 없습니다: " + e.message); }
});

// ---------- 시작 ----------
paintIcons();
setTheme(document.documentElement.dataset.theme || "dark");
route();
connectStream();
loadScene();
pollStatus(); pollLog();
setInterval(pollStatus, 3000);
setInterval(pollLog, 1000);
