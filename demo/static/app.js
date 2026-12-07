const state = {
  reportId: null,
  productClass: null,
  productName: null,
  busy: false,
  dangerousDrug: null,
  chips: [],
  populationReady: true,
  populationBlocked: false,
};

const $ = (id) => document.getElementById(id);
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) =>
  ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

async function api(path, body) {
  const res = await fetch(path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body || {}),
  });
  return res.json();
}

/* ---------------- 初始化 ---------------- */
async function init() {
  const health = await fetch("/api/health").then((r) => r.json());
  const badge = $("llmBadge");
  if (health.llm && health.llm.mock) {
    badge.textContent = "模板模式（未配置模型）";
    badge.className = "badge mock";
  } else {
    badge.textContent = `模型：${health.llm.model}`;
    badge.className = "badge ok";
  }
  const wrap = $("sampleChips");
  wrap.innerHTML = "";
  (health.samples || []).forEach((s) => {
    const b = document.createElement("button");
    b.className = "chip";
    b.textContent = s.name.replace("个体化用药基因检测", "").replace("多基因风险评估检测", "");
    b.onclick = () => loadSample(s.code);
    wrap.appendChild(b);
  });
}

/* ---------------- 报告加载 ---------------- */
async function loadSample(code) {
  if (state.busy) return;
  setBusy(true, "正在解析报告…");
  const r = await api("/api/load_sample", { code });
  setBusy(false);
  if (!r.ok) return toast("解析失败：" + (r.message || r.error));
  applyReport(r);
}

async function uploadFile(file) {
  if (!file || state.busy) return;
  if (!file.name.toLowerCase().endsWith(".pdf")) return toast("请上传 PDF 文件");
  setBusy(true, "正在解析报告…");
  const data_b64 = await new Promise((resolve) => {
    const fr = new FileReader();
    fr.onload = () => resolve(String(fr.result).split(",")[1] || "");
    fr.readAsDataURL(file);
  });
  const r = await api("/api/upload", { filename: file.name, data_b64 });
  setBusy(false);
  if (!r.ok) return toast(r.message || "上传失败：" + r.error);
  applyReport(r);
}

async function applyReport(r) {
  state.reportId = r.report_id;
  state.productClass = r.product.class;
  state.productName = r.product.name;
  state.dangerousDrug = null;
  state.populationBlocked = false;
  state.populationReady = !r.need_population;
  $("chat").innerHTML = "";
  $("question").disabled = true;
  $("sendBtn").disabled = true;
  $("question").value = "";
  renderChips([]);
  renderPreview(r.preview, r.warnings);
  if (r.need_population) {
    // A 类产品：先确认适用人群，通过后才显示核对与解读
    $("previewWrap").classList.add("hidden");
    $("confirmBtn").disabled = true;
    const pc = await api("/api/population_check", { report_id: r.report_id });
    if (pc.ok && pc.envelope) addAgent(pc.envelope);
  } else {
    $("previewWrap").classList.remove("hidden");
    $("confirmBtn").disabled = false;
    $("confirmBtn").textContent = "确认无误，生成解读";
  }
}

function renderPreview(p, warnings) {
  const wrap = $("preview");
  const isA = !Array.isArray(p.fields) || (p.fields[0] && p.fields[0].label);
  let html = `<div class="headline">${esc(p.headline)}</div>`;
  html += `<div class="meta">${esc(p.product)}</div>`;
  if (p.db_line) html += `<div class="dbline">${esc(p.db_line)}</div>`;
  if (isA) {
    html += `<div class="field-grid">`;
    (p.fields || []).forEach((f) => {
      html += `<div class="field"><div class="k">${esc(f.label)}</div>
        <div class="v">${esc(f.value)}</div></div>`;
    });
    html += `</div>`;
  } else {
    const rows = p.fields || [];
    const h3 = rows.filter((x) => x.hint_code === "H3").slice(0, 6);
    state.dangerousDrug = h3[0] ? h3[0].drug : (rows[0] ? rows[0].drug : null);
    if (h3.length) html += `<div class="hint">需要重点留意的药（前 ${h3.length} 个）：</div>`;
    html += `<table class="drug-table"><thead><tr>
      <th>类别</th><th>药物</th><th>用药提示</th><th>位点</th></tr></thead><tbody>`;
    (h3.length ? h3 : rows.slice(0, 5)).forEach((x) => {
      html += `<tr><td>${esc(x.category)}</td><td>${esc(x.drug)}</td>
        <td><span class="tag ${esc(x.hint_code || "")}">${esc(x.hint)}</span></td>
        <td>${esc(x.loci)}</td></tr>`;
    });
    html += `</tbody></table>`;
    if (rows.length > 6) html += `<p class="hint">共 ${rows.length} 种药物，此处只展示需要重点留意的部分。</p>`;
  }
  if (warnings && warnings.length) {
    html += `<div class="warnbox">有 ${warnings.length} 条结果未能在枚举字典中匹配，这部分不会生成解读：` +
      warnings.slice(0, 3).map((w) => esc(w.where)).join("、") + `</div>`;
  }
  wrap.innerHTML = html;
}

/* ---------------- 生成解读 ---------------- */
async function confirmReport() {
  if (!state.reportId || state.busy) return;
  if (!state.populationReady) return toast("请先确认是否属于本产品的适用人群");
  $("confirmBtn").disabled = true;
  $("confirmBtn").textContent = "生成中…";
  const r = await api("/api/interpret", { report_id: state.reportId });
  if (!r.ok) {
    $("confirmBtn").disabled = false;
    $("confirmBtn").textContent = "确认无误，生成解读";
    if (r.error === "POPULATION_NOT_CONFIRMED") return toast(r.message || "请先确认适用人群");
    return toast("生成失败：" + r.error);
  }
  addAgent(r.envelope);
  $("question").disabled = false;
  $("sendBtn").disabled = false;
  $("confirmBtn").textContent = "重新生成";
  $("confirmBtn").disabled = false;
  state.chips = r.chips || defaultChips();
  renderChips(state.chips);
}

/* ---------------- 适用人群确认 ---------------- */
async function submitPopulation(btn) {
  const card = btn.closest(".pop-card");
  if (!card || state.busy || !state.reportId) return;
  if (btn.dataset.locked === "1") return;
  const selected = Array.from(card.querySelectorAll("input[type=checkbox]:checked"))
    .map((i) => i.value);
  btn.dataset.locked = "1";
  btn.disabled = true;
  const r = await api("/api/population", { report_id: state.reportId, conditions: selected });
  btn.disabled = false;
  if (!r.ok) {
    btn.dataset.locked = "";
    return toast("提交失败，请重试");
  }
  card.querySelectorAll("input, button").forEach((el) => { el.disabled = true; });
  btn.remove();
  if (r.path === "interpret") {
    card.insertAdjacentHTML("beforeend",
      `<div class="pop-ok">已确认符合适用人群，请核对下方关键结果。</div>`);
    state.populationReady = true;
    $("previewWrap").classList.remove("hidden");
    $("confirmBtn").disabled = false;
    $("confirmBtn").textContent = "确认无误，生成解读";
  } else {
    card.insertAdjacentHTML("beforeend",
      `<div class="pop-no">已记录：您不属于本产品的适用人群。</div>`);
    state.populationBlocked = true;
    state.populationReady = false;
    addAgent(r.envelope);
    $("previewWrap").classList.add("hidden");
    $("question").disabled = true;
    $("sendBtn").disabled = true;
    $("confirmBtn").disabled = true;
    renderChips([]);
    const box = document.createElement("div");
    box.className = "msg agent";
    box.innerHTML = `<div class="card">
      <button class="primary" onclick="resetForUpload()">请重新上传报告</button></div>`;
    $("chat").appendChild(box);
    scrollChat();
  }
}

function resetForUpload() {
  state.reportId = null;
  state.populationReady = true;
  state.populationBlocked = false;
  state.dangerousDrug = null;
  state.chips = [];
  $("chat").innerHTML = `<div class="empty" id="emptyState">
    <p>我是<b>心脉智读</b>，可以帮您读懂这份基因检测报告：先看结论，再逐条解释，最后给行动建议。</p>
    <p class="hint">上传报告后我们就开始；之后还可以就这份报告范围内继续追问，比如某个药为什么这样提示、某个术语什么意思。</p>
  </div>`;
  $("previewWrap").classList.add("hidden");
  $("preview").innerHTML = "";
  $("question").value = "";
  $("question").disabled = true;
  $("sendBtn").disabled = true;
  renderChips([]);
  const fi = $("fileInput");
  if (fi) fi.value = "";
  window.scrollTo({ top: 0, behavior: "smooth" });
}

/* ---------------- 追问 ---------------- */
// 兜底用：正常情况下 chips 由后端按审定话术下发（copy_texts.CHIPS）
function defaultChips() {
  if (state.productClass === "A") {
    return [
      "报告里的风险系数是什么？",
      "我是不是一定会得心梗？",
      "我平时该注意什么？",
      "我很害怕",
      "我胸口疼得厉害",
    ];
  }
  const d = state.dangerousDrug || "这个药";
  return [
    `报告说${d}要谨慎使用，这是为什么？`,
    "一共多少种药要谨慎使用？",
    "CYP2C19基因有什么作用？",
    `报告提示${d}要谨慎使用，那我还能吃吗？`,
    "我该怎么吃药？",
  ];
}

function renderChips(items) {
  const wrap = $("askChips");
  wrap.innerHTML = "";
  items.forEach((q) => {
    const b = document.createElement("button");
    b.className = "chip";
    b.textContent = q;
    b.onclick = () => ask(q);
    wrap.appendChild(b);
  });
}

async function ask(question) {
  if (!state.reportId || state.busy) return;
  if (state.populationBlocked) return toast("本报告不适用，无法继续追问");
  $("question").value = "";
  addUser(question);
  state.busy = true;
  const loading = addLoading();
  const r = await api("/api/chat", { report_id: state.reportId, question });
  loading.remove();
  state.busy = false;
  if (!r.ok) return addPlain("抱歉，这次没算出来，请再试一次。");
  addAgent(r.envelope);
}

/* ---------------- 渲染 ---------------- */
function addUser(text) {
  const el = document.createElement("div");
  el.className = "msg user";
  el.innerHTML = `<div class="bubble-user">${esc(text)}</div>`;
  $("chat").appendChild(el);
  scrollChat();
}

function addLoading() {
  const el = document.createElement("div");
  el.className = "msg agent loading";
  el.textContent = "正在按报告内容组织回答…";
  $("chat").appendChild(el);
  scrollChat();
  return el;
}

function addPlain(text) {
  const el = document.createElement("div");
  el.className = "msg agent";
  el.innerHTML = `<div class="card"><div class="refusal">${esc(text)}</div></div>`;
  $("chat").appendChild(el);
  scrollChat();
}

function addAgent(env) {
  const el = document.createElement("div");
  el.className = "msg agent";
  el.innerHTML = `<div class="card">${renderBlocks(env.blocks)}
    ${renderAudit(env)}</div>`;
  $("chat").appendChild(el);
  scrollChat();
}

function renderBlocks(blocks) {
  return (blocks || []).map(renderBlock).join("");
}

function renderBlock(b) {
  switch (b.type) {
    case "one_line":
      return `<p class="one-line">${esc(b.text)}</p>`;
    case "risk_card": {
      const d = b.data || {};
      return `<div class="stat-row">
        <div class="stat"><div class="k">风险档位</div><div class="v">${esc(d.risk_level || "-")}</div></div>
        <div class="stat"><div class="k">风险系数</div><div class="v">${d.risk_coefficient ?? "-"}</div></div>
        <div class="stat"><div class="k">风险比</div><div class="v">${d.risk_ratio ?? "-"}<small> 倍</small></div></div>
      </div>
      <p class="hint">风险比基准：${esc(d.compare_baseline || "轻度增强人群")}；管理强度：${esc(d.intensity || "-")}</p>`;
    }
    case "drug_summary_card": {
      const d = b.data || {};
      const cats = (d.categories || []).map((c) =>
        `<span class="chip">${esc(c.name)} ${c.drugs}</span>`).join("");
      return `<div class="stat-row">
        <div class="stat"><div class="k">常规用药</div><div class="v">${d["常规用药"] ?? 0}</div></div>
        <div class="stat"><div class="k">观察用药</div><div class="v">${d["观察用药"] ?? 0}</div></div>
        <div class="stat"><div class="k">谨慎用药</div><div class="v">${d["谨慎用药"] ?? 0}</div></div>
      </div>
      <p class="hint">药物类别：</p><div class="chips">${cats}</div>`;
    }
    case "explanation": {
      const rows = [];
      if (b.what) rows.push(`<div class="row"><b>是什么</b>${esc(b.what)}</div>`);
      if (b.your_result) rows.push(`<div class="row"><b>您的结果</b>${esc(b.your_result)}</div>`);
      if (b.meaning) rows.push(`<div class="row"><b>意味着</b>${esc(b.meaning)}</div>`);
      return `<div class="explain"><div class="item">${esc(b.item || "")}</div>${rows.join("")}</div>`;
    }
    case "action_list": {
      const items = (b.items || []).map((i) => `<li>${esc(i.text)}</li>`).join("");
      return `<div class="actions"><div class="label">${esc(b.label || "")}</div><ul>${items}</ul></div>`;
    }
    case "drug_detail_table": {
      const rows = (b.loci || []).map((l) => `<tr>
        <td>${esc(l.gene)}</td><td>${esc(l.locus)}</td><td>${esc(l.genotype)}</td>
        <td>${esc(l.evidence)}</td><td>${esc(l.conclusion)}</td></tr>`).join("");
      return `<table class="loci"><thead><tr>
        <th>基因</th><th>位点</th><th>基因型</th><th>证据等级</th><th>报告结论</th>
      </tr></thead><tbody>${rows}</tbody></table>`;
    }
    case "drug_group_list": {
      const groups = (b.groups || []).map((g) => {
        const names = g.drugs.map((d) => `<span class="dg-name" title="${esc(d.conclusions || "")}">${esc(d.name)}</span>`).join("");
        return `<div class="drug-group"><div class="dg-head">${esc(g.category)}
          <span class="dg-count">${esc(g.count)}</span></div>
          <div class="dg-items">${names}</div></div>`;
      }).join("");
      return `<div class="drug-groups">${groups}</div>
        <p class="hint">共 ${esc(b.total)} 种；按报告里的类别顺序排列，不代表轻重先后。</p>`;
    }
    case "quote":
      return `<div class="quote">${esc(b.text)}</div>`;
    case "notice":
      return `<div class="notice">${esc(b.text)}</div>`;
    case "population_form": {
      const d = b.data || {};
      const opts = (d.conditions || []).map((c) =>
        `<label class="pop-opt"><input type="checkbox" value="${esc(c.key)}" />
         <span>${esc(c.label)}</span></label>`).join("");
      const unc = d.uncertain
        ? `<label class="pop-opt pop-unc"><input type="checkbox" value="${esc(d.uncertain.key)}" />
           <span>${esc(d.uncertain.label)}</span></label>`
        : "";
      return `<div class="pop-card">
        <div class="pop-title">${esc(d.title || "请确认适用人群")}</div>
        <div class="pop-desc">本产品适用于「${esc((d.conditions || []).map((c) => c.label).join(" + "))}」人群，请勾选您的情况：</div>
        <div class="pop-opts">${opts}${unc}</div>
        <div class="pop-note">${esc(d.note || "")}</div>
        <button class="primary" onclick="submitPopulation(this)">${esc(d.submit || "确定")}</button>
      </div>`;
    }
    case "guidance":
      return `<div class="guidance">${esc(b.text)}
        <div class="code">规则：${esc(b.reason_code || "")}</div></div>`;
    case "followup_hint":
      return `<p class="followup">${esc(b.text)}</p>`;
    case "refusal":
      return `<div class="refusal">${esc(b.text)}
        <div class="code">规则：${esc(b.reason_code || "")}</div></div>`;
    case "emergency_notice":
      return `<div class="emergency">${esc(b.text)}</div>`;
    case "empathy":
      return `<div class="empathy">${esc(b.text)}</div>`;
    case "lead":
      return `<p class="lead">${esc(b.text)}</p>`;
    case "narrative": {
      const facts = (b.facts || []).map((f) =>
        `<span class="fact"><b>${esc(f.label)}</b>${esc(f.value)}</span>`).join("");
      return `<p class="narrative">${esc(b.text)}</p>`
        + (facts ? `<div class="facts">${facts}</div>` : "");
    }
    case "disclaimer":
      return `<div class="disclaimer">${esc(b.text)}</div>`;
    default:
      return `<div class="hint-block">${esc(b.text || "")}</div>`;
  }
}

/* ---------------- 依据（溯源）面板 ---------------- */
const SOURCE_CLASS = {
  "报告原文": "src-report",
  "药物基因数据库": "src-db",
  "心泰科审定话术": "src-audited",
  "术语说明": "src-lexicon",
};

function openPdf(el) {
  if (!state.reportId) return;
  const page = el && el.dataset ? el.dataset.page : "";
  const pdfPage = (el && el.dataset && el.dataset.pdfpage) || page;
  const anchors = el && el.dataset ? (el.dataset.anchors || "") : "";
  let url = `/api/report_pdf?report_id=${encodeURIComponent(state.reportId)}`;
  if (page) url += `&page=${encodeURIComponent(page)}`;
  if (anchors) url += `&anchors=${encodeURIComponent(anchors)}`;
  // 跳页用 PDF 物理页（印刷页码 + 偏移），否则会跳到错误页
  if (pdfPage) url += `#page=${encodeURIComponent(pdfPage)}`;
  window.open(url, "_blank");
}

function showAllEvidence(btn) {
  const card = btn.closest(".basis") || btn.parentElement;
  card.querySelectorAll(".ev-extra").forEach((el) => el.classList.remove("ev-extra"));
  btn.remove();
}

function renderAudit(env) {
  const ev = env.evidence || [];
  const cards = ev.map((e, i) => {
    const cls = SOURCE_CLASS[e.source] || "src-report";
    const page = e.open && e.open.page;
    const pdfPage = (e.open && e.open.pdf_page) || page;
    const anchors = (e.anchors || []).join("|");
    const btn = page
      ? `<button class="ev-open" data-page="${page}" data-pdfpage="${pdfPage}"
           data-anchors="${esc(anchors)}" onclick="openPdf(this)">查看原文 · 第 ${page} 页</button>`
      : "";
    const extra = i >= 3 ? " ev-extra" : "";
    return `<div class="ev-card${extra}">
      <div class="ev-head">
        <span class="ev-kind ${cls}">${esc(e.source || "依据")}</span>
        <span class="ev-title">${esc(e.title || "")}</span>
      </div>
      ${e.locator ? `<div class="ev-loc">${esc(e.locator)}</div>` : ""}
      ${e.quote ? `<blockquote class="ev-quote">${esc(e.quote)}</blockquote>` : ""}
      ${btn}
    </div>`;
  }).join("");
  const more = ev.length > 3
    ? `<button class="ev-more" onclick="showAllEvidence(this)">展开全部 ${ev.length} 条依据</button>`
    : "";
  const note = (!ev.length && env.basis_note)
    ? `<div class="basis-note">${esc(env.basis_note)}</div>` : "";
  return `<details class="basis">
    <summary>查看依据${ev.length ? ` · ${ev.length} 条` : ""}</summary>
    ${note}${cards}${more}
  </details>`;
}

function scrollChat() {
  const c = $("chat");
  c.scrollTop = c.scrollHeight;
}

function setBusy(on, text) {
  state.busy = on;
  if (on && text) {
    const e = addLoading();
    e.dataset.busy = "1";
    window._busyEl = e;
  } else if (!on && window._busyEl) {
    window._busyEl.remove();
    window._busyEl = null;
  }
}

function toast(text) {
  const el = document.createElement("div");
  el.className = "msg agent";
  el.innerHTML = `<div class="card"><div class="refusal">${esc(text)}</div></div>`;
  $("chat").appendChild(el);
  scrollChat();
}

/* ---------------- 事件绑定 ---------------- */
$("dropzone").onclick = () => $("fileInput").click();
$("fileInput").onchange = (e) => {
  const f = e.target.files && e.target.files[0];
  if (f) uploadFile(f);
  e.target.value = "";
};
["dragover", "dragenter"].forEach((ev) =>
  $("dropzone").addEventListener(ev, (e) => {
    e.preventDefault();
    $("dropzone").classList.add("drag");
  }));
["dragleave", "drop"].forEach((ev) =>
  $("dropzone").addEventListener(ev, (e) => {
    e.preventDefault();
    $("dropzone").classList.remove("drag");
  }));
$("dropzone").addEventListener("drop", (e) => {
  const f = e.dataTransfer.files && e.dataTransfer.files[0];
  if (f) uploadFile(f);
});
$("confirmBtn").onclick = confirmReport;
$("sendBtn").onclick = () => {
  const q = $("question").value.trim();
  if (q) ask(q);
};
$("question").addEventListener("keydown", (e) => {
  if (e.key === "Enter") $("sendBtn").click();
});

init();
