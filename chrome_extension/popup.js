// TNC 쇼츠 메이커 - 팝업
const SERVER = "http://127.0.0.1:8765";
const $ = (id) => document.getElementById(id);
const show = (id, on = true) => $(id).classList.toggle("hidden", !on);

let tab = null;

async function api(path, opts = {}) {
  const r = await fetch(SERVER + path, opts);
  if (!r.ok) {
    let msg = r.status;
    try { msg = (await r.json()).error || msg; } catch (e) {}
    throw new Error(msg);
  }
  return r.json();
}

function isListPage(url) {
  return /^https:\/\/[a-z0-9-]+\.tncrental\.co\.kr\/shop\/goods\.php/i.test(url || "");
}

let listItems = [];

async function initBatch() {
  const [res] = await chrome.scripting.executeScript({
    target: { tabId: tab.id },
    func: () => {
      const seen = new Set();
      const out = [];
      for (const a of document.querySelectorAll('a[href*="goods_view.php"]')) {
        const m = /goods=([A-Z]\d+)/.exec(a.getAttribute("href") || "");
        if (!m || seen.has(m[1])) continue;
        seen.add(m[1]);
        const h = a.querySelector("h1");
        out.push({ code: m[1], url: a.href, name: (h ? h.textContent : m[1]).trim() });
      }
      return out;
    },
  });
  listItems = res.result || [];
  $("batchInfo").textContent = `이 목록의 상품 ${listItems.length}개`;
  updateEta();
  show("batch");
}

function updateEta() {
  const vs = [...document.querySelectorAll("#batchVersions input:checked")].length || 1;
  const mode = document.querySelector('input[name="mode"]:checked').value;
  const clips = listItems.length * (mode === "all" ? vs : 1);
  const per = $("bVoice") && $("bVoice").checked ? 30 : 18;
  const min = Math.ceil((clips * per) / 60);
  $("eta").textContent = `영상 약 ${clips}개 · 예상 시간 약 ${min}분 (PC 사양에 따라 다름)`;
  $("batchMake").textContent = `${clips}개 일괄 만들기`;
}

async function makeBatch() {
  const versions = [...document.querySelectorAll("#batchVersions input:checked")].map((i) => i.value);
  if (!versions.length || !listItems.length) return;
  const mode = document.querySelector('input[name="mode"]:checked').value;
  $("batchMake").disabled = true;
  try {
    const { id } = await api("/batch", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ items: listItems, versions, mode,
        voice: $("bVoice").checked ? "auto" : "off", sound: $("bBgm").checked }),
    });
    await chrome.storage.local.set({ lastJob: id });
    show("batch", false);
    show("progress");
    show("stop");
    $("stop").onclick = () => api("/stop", { method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ id }) }).then(() => ($("msg").textContent = "현재 영상까지 만들고 멈춥니다..."));
    poll(id);
  } catch (e) {
    alertBox("일괄 만들기 시작 실패: " + e.message);
    $("batchMake").disabled = false;
  }
}

function isProductPage(url) {
  return /^https:\/\/[a-z0-9-]+\.tncrental\.co\.kr\/.*goods_view\.php\?.*goods=/i.test(url || "");
}

async function init() {
  [tab] = await chrome.tabs.query({ active: true, currentWindow: true });

  // 1) 연결 프로그램 확인
  try {
    await api("/ping");
    $("server").textContent = "● PC 연결 프로그램 연결됨";
    $("server").className = "ok";
  } catch (e) {
    $("server").textContent = "● PC 연결 프로그램 꺼짐";
    $("server").className = "bad";
    show("noServer");
    return;
  }

  // 2) 진행 중이던 작업이 있으면 이어서 보여주기
  const { lastJob } = await chrome.storage.local.get("lastJob");
  if (lastJob) {
    try {
      const st = await api(`/status?id=${lastJob}`);
      if (st.state === "running" || st.state === "queued") {
        show("progress");
        poll(lastJob);
      } else if (st.state === "done") {
        renderResults(st);
      }
    } catch (e) { /* 서버가 재시작되면 예전 작업은 사라짐 */ }
  }

  // 3) 목록 페이지면 일괄 만들기
  if (isListPage(tab && tab.url)) {
    await initBatch();
    return;
  }
  // 4) 상품 페이지 여부
  if (!isProductPage(tab && tab.url)) {
    show("notProduct");
    return;
  }
  const name = (tab.title || "").replace(/\s*-\s*티앤씨렌탈\s*$/, "").replace(/^티앤씨렌탈$/, "");
  $("product").textContent = name || "현재 상품";
  const opt = await chrome.storage.local.get(["optVoice", "optBgm"]);
  if (opt.optVoice === false) $("optVoice").checked = false;
  if (opt.optBgm === false) $("optBgm").checked = false;
  show("maker");
}

async function readPage() {
  // 현재 열려 있는 상세페이지의 화면 내용을 그대로 가져온다 (사이트에 다시 접속하지 않음)
  const [res] = await chrome.scripting.executeScript({
    target: { tabId: tab.id },
    func: () => ({
      html: document.documentElement.outerHTML,
      title: (document.querySelector(".cmp-name") || {}).textContent || document.title,
    }),
  });
  return res.result;
}

async function make() {
  const versions = [...document.querySelectorAll(".versions input[value]:checked")].map((i) => i.value);
  const voice = $("optVoice").checked ? "auto" : "off";
  const sound = $("optBgm").checked;
  await chrome.storage.local.set({ optVoice: $("optVoice").checked, optBgm: sound });
  if (!versions.length) {
    alertBox("만들 버전을 하나 이상 골라 주세요.");
    return;
  }
  $("make").disabled = true;
  try {
    const page = await readPage();
    const { id } = await api("/make", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ url: tab.url, html: page.html, title: page.title.trim(), versions, voice, sound }),
    });
    await chrome.storage.local.set({ lastJob: id });
    show("maker", false);
    show("results", false);
    show("progress");
    poll(id);
  } catch (e) {
    alertBox("만들기 시작 실패: " + e.message);
    $("make").disabled = false;
  }
}

function alertBox(text) {
  $("msg").textContent = text;
  show("progress");
}

async function poll(id) {
  let pct = 5;
  const timer = setInterval(async () => {
    try {
      const st = await api(`/status?id=${id}`);
      $("msg").textContent = st.message || "";
      const m = /[\(\[](\d+)\/(\d+)[\)\]]/.exec(st.message || "");
      pct = m ? Math.max(pct, 15 + (80 * (m[1] - 1)) / m[2]) : Math.min(pct + 2, 15);
      $("barIn").style.width = pct + "%";
      if (st.state === "done") {
        clearInterval(timer);
        $("barIn").style.width = "100%";
        show("progress", false);
        renderResults(st);
      } else if (st.state === "error") {
        clearInterval(timer);
        $("msg").textContent = st.message;
        $("msg").className = "bad";
        $("make").disabled = false;
        show("maker");
      }
    } catch (e) {
      clearInterval(timer);
      $("msg").textContent = "연결이 끊겼습니다. 서버실행.bat 창이 켜져 있는지 확인해 주세요.";
    }
  }, 1500);
}

function copyBtn(label, text) {
  const b = document.createElement("button");
  b.textContent = label;
  b.onclick = async () => {
    await navigator.clipboard.writeText(text);
    const old = b.textContent;
    b.textContent = "복사됨 ✓";
    setTimeout(() => (b.textContent = old), 1200);
  };
  return b;
}

function renderResults(st) {
  const box = $("results");
  box.innerHTML = "";
  show("stop", false);
  if (st.errors && st.errors.length) {
    const e = document.createElement("p");
    e.className = "errs";
    e.textContent = `실패 ${st.errors.length}개:\n` + st.errors.map((x) => `· ${x["상품"]}: ${x["오류"]}`).join("\n");
    box.appendChild(e);
  }
  const h = document.createElement("p");
  h.className = "label";
  h.textContent = `완성 ${st.results.length}개 · 제목/설명문을 복사해서 업로드하세요` +
    (st.results.length > 4 ? " (전체 목록은 결과 폴더의 일괄업로드목록 엑셀 파일)" : "");
  box.appendChild(h);
  for (const r of st.results) {
    const c = document.createElement("div");
    c.className = "card";
    const h3 = document.createElement("h3");
    h3.textContent = `${r["상품"] ? r["상품"] + " · " : ""}${r["형식"]}편 · ${r["제목"]}`;
    const t = document.createElement("div");
    t.className = "t";
    const desc = r["설명문"] + (r["해시태그"] ? "\n\n" + r["해시태그"] : "");
    t.textContent = desc;
    const row = document.createElement("div");
    row.className = "row";
    row.appendChild(copyBtn("제목 복사", r["제목"]));
    row.appendChild(copyBtn("설명문 복사", desc));
    const open = document.createElement("button");
    open.textContent = "영상 폴더 열기";
    open.onclick = () => api(`/open?path=${encodeURIComponent(r["폴더"])}`).catch(() => {});
    row.appendChild(open);
    c.append(h3, t, row);
    box.appendChild(c);
  }
  const up = document.createElement("button");
  up.className = "primary";
  up.textContent = "네이버 클립 업로드 페이지 열기";
  up.onclick = () => chrome.tabs.create({ url: "https://clipcreators.naver.com/web/upload" });
  box.appendChild(up);
  const note = document.createElement("p");
  note.className = "note";
  note.textContent = "업로드 후 블로그 정보 스티커에 blog.naver.com/tnc2022 의 해당 제품 글을 연결하세요.";
  box.appendChild(note);
  show("results");
  $("make").disabled = false;
}

$("make").addEventListener("click", make);
$("batchMake").addEventListener("click", makeBatch);
document.querySelectorAll('#batchVersions input, input[name="mode"], #bVoice').forEach((el) =>
  el.addEventListener("change", updateEta));
$("check").addEventListener("click", async () => {
  $("checkOut").textContent = "확인 중... (상품 수에 따라 시간이 걸려요)";
  show("checkOut");
  try {
    const { text } = await api("/check");
    $("checkOut").textContent = text || "기록된 클립이 없습니다.";
  } catch (e) {
    $("checkOut").textContent = "PC 연결 프로그램이 꺼져 있습니다.";
  }
});
$("openRoot").addEventListener("click", async () => {
  try {
    const { folder } = await api("/ping");
    await api(`/open?path=${encodeURIComponent(folder + "/output_url")}`);
  } catch (e) {}
});

init();
