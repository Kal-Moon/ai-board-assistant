"use strict";
// 화면 5개 공통 스크립트. 서버·LLM 값은 모두 textContent로만 렌더링해 XSS를 원천 차단한다.

const $ = (sel) => document.querySelector(sel);
const STOP_LABEL = { final_answer: "최종 답변", max_steps: "단계 상한 도달", llm_error: "LLM 오류", missing_input: "입력 부족" };
const TYPE_LABEL = {
  board_qa: "게시판 질문 답변",
  duplicate_check: "중복 글 확인",
  writing_assist: "글쓰기 보조",
  thread_summary: "댓글 요약",
  moderation: "운영자 보조",
  weekly_report: "주간 리포트",
};
const LEVEL_LABEL = { high: "높음 (중복 가능성 큼)", medium: "중간 (유사 글 존재)", low: "낮음 (새 글 적합)" };
const LEVEL_CLASS = { high: "pill pill-danger", medium: "pill pill-warn", low: "pill pill-ok" };
const STATUS_CLASS = {
  success: "pill pill-ok",
  validation_error: "pill pill-warn",
  not_found: "pill pill-warn",
  blocked_repeat: "pill pill-muted",
  execution_error: "pill pill-danger",
};

const ASSISTANT_PRESETS = [
  { label: "[RAG] 프로세스 vs 스레드", mode: "rag", query: "프로세스와 스레드 차이를 설명한 글을 찾아줘" },
  { label: "[RAG] 근거 부족 테스트", mode: "rag", query: "양자 컴퓨터 큐비트 에러 정정 알고리즘에 대한 게시글을 찾아줘" },
  { label: "[Agent·질문] 다익스트라 음수 간선", mode: "agent", query: "다익스트라에서 음수 간선이 왜 안 되는지 설명한 글 찾아줘" },
  { label: "[Agent·중복] 문맥 교환 중복 확인", mode: "agent", query: "프로세스와 스레드 차이를 공부했는데 문맥 교환 비용이 아직 헷갈립니다. 이 질문을 새 글로 올려도 될까요?" },
  { label: "[Agent·글쓰기] RAG 청킹 초안/태그", mode: "agent", query: "RAG chunk size와 overlap 기준을 질문하는 글의 제목과 태그를 추천해줘" },
  { label: "[Agent·요약] 3번 게시글 댓글 요약", mode: "agent", query: "3번 게시글의 본문과 댓글 흐름을 정리해줘" },
  { label: "[Agent·운영자] 논쟁 댓글 점검", mode: "agent", query: "최근 게시판에 논쟁이 심하거나 감정적으로 과열된 댓글이 있는지 봐줘" },
  { label: "[Agent·주간] 이번 주 인기 주제", mode: "agent", query: "이번 주 게시판에 가장 많이 나온 주제와 핵심 질문을 정리해줘" },
  { label: "[Agent·오류] 없는 글(9999번) 처리", mode: "agent", query: "9999번 게시글을 요약해줘" },
];

const MCP_SAMPLES = {
  search_posts: { ok: { days: 7, limit: 5 }, err: { days: 999 } },
  get_post: { ok: { post_id: 3 }, err: { post_id: 0 } },
  summarize_thread: { ok: { post_id: 3 }, err: { post_id: 9999 } },
  suggest_tags: { ok: { title: "문맥 교환 질문", body: "프로세스와 스레드의 문맥 교환 비용 차이가 궁금합니다." }, err: { body: "짧음" } },
  detect_duplicate: { ok: { body: "프로세스와 스레드 차이를 공부했는데 문맥 교환 비용이 아직 헷갈립니다.", top_k: 3 }, err: { body: "짧", top_k: 10 } },
  create_post_draft: { ok: { topic: "RAG chunk size와 overlap 기준", details: "500자와 100자 overlap이 적당한지 궁금함", style: "question" }, err: { topic: "a" } },
  analyze_moderation: { ok: { days: 30, min_comments: 2 }, err: { post_id: 9999 } },
};

async function api(path, options = {}) {
  const { timeout, body, ...rest } = options;
  const init = { ...rest, headers: { "Content-Type": "application/json" } };
  if (body !== undefined) init.body = JSON.stringify(body);
  const ctrl = new AbortController();
  init.signal = ctrl.signal;
  const timer = timeout ? setTimeout(() => ctrl.abort(), timeout) : null;
  let res;
  try {
    res = await fetch(path, init);
  } catch (e) {
    return e.name === "AbortError"
      ? { ok: false, error_code: "TIMEOUT", message: "시간 초과, 다시 시도해 주세요" }
      : { ok: false, error_code: "NETWORK_ERROR", message: "서버에 연결하지 못했습니다" };
  } finally {
    if (timer) clearTimeout(timer);
  }
  let data;
  try {
    data = await res.json();
  } catch (e) {
    return { ok: false, error_code: "NETWORK_ERROR", message: `서버 응답을 읽지 못했습니다 (HTTP ${res.status})` };
  }
  if (!res.ok) {
    return { ok: false, error_code: data.error_code || `HTTP_${res.status}`, message: data.message || "", field: data.field };
  }
  return data;
}

function failed(r) { return r && r.ok === false; }
function errorText(r) { return `오류 (${r.error_code}${r.field ? ", " + r.field : ""}): ${r.message}`; }

function el(tag, text, attrs = {}) {
  const node = document.createElement(tag);
  if (text !== undefined && text !== null) node.textContent = text;
  for (const [k, v] of Object.entries(attrs)) node.setAttribute(k, v);
  return node;
}

async function withBusy(button, fn) {
  button.disabled = true;
  button.setAttribute("aria-busy", "true");
  try { return await fn(); } finally {
    button.disabled = false;
    button.removeAttribute("aria-busy");
  }
}

function shortTime(iso) { return (iso || "").slice(0, 16).replace("T", " "); }

function postLink(post, newTab = false, hash = "") {
  const pid = Number(post.post_id ?? post.id);
  const safeId = Number.isInteger(pid) && pid > 0 ? pid : 0;
  const a = el("a", `#${safeId} ${post.title}`, { href: `/posts/${safeId}${hash}` });
  if (newTab) { a.target = "_blank"; a.rel = "noopener"; }
  return a;
}

function tagBadges(tags, clickable = false) {
  const span = el("span", null, { class: "tags" });
  for (const t of tags || []) {
    if (clickable) {
      span.append(el("a", t, { class: "tag", href: `/?tag=${encodeURIComponent(t)}` }));
    } else {
      span.append(el("span", t, { class: "tag" }));
    }
  }
  return span;
}

function renderReferences(list, refs, newTab = false, rich = false) {
  list.replaceChildren();
  if (!refs || refs.length === 0) {
    list.append(el("li", "참고할 글 없음", { class: "muted" }));
    return;
  }
  for (const r of refs) {
    const li = el("li", null, rich ? { class: "ref-card" } : {});
    if (rich) {
      const head = el("div", null, { class: "ref-card-head" });
      head.append(postLink(r, newTab));
      const badges = el("span", null, { class: "tags" });
      if (typeof r.score === "number") badges.append(el("span", `벡터 ${r.score.toFixed(3)}`, { class: "pill" }));
      if (typeof r.lexical_score === "number" && r.lexical_score > 0) {
        badges.append(el("span", `키워드 +${r.lexical_score.toFixed(2)}`, { class: "pill pill-ok" }));
      }
      head.append(badges);
      li.append(head);
      if (r.snippet) li.append(el("p", r.snippet, { class: "ref-snippet" }));
    } else {
      li.append(postLink(r, newTab));
      if (typeof r.score === "number") li.append(el("span", ` 유사도 ${r.score.toFixed(3)}`, { class: "score-badge" }));
    }
    list.append(li);
  }
}

function renderTrace(ol, steps) {
  ol.replaceChildren();
  for (const s of steps || []) {
    const li = el("li", null, { class: "trace-item" });
    li.append(el("span", `Step ${s.step}`, { class: "trace-step" }));
    if (s.kind === "classify") {
      li.append(el("span", "분류", { class: "pill pill-muted" }));
      li.append(el("span", `${TYPE_LABEL[s.type] || s.type} (${s.by}${s.post_id ? `, #${s.post_id}` : ""})`));
    } else {
      const cls = STATUS_CLASS[s.status] || "pill pill-muted";
      li.append(el("span", s.tool || s.kind, { class: "pill" }));
      li.append(el("span", s.status || s.kind, { class: cls }));
      if (typeof s.duration_ms === "number") li.append(el("span", `${s.duration_ms}ms`, { class: "muted small" }));
      if (s.kind && s.kind !== "model") li.append(el("span", `[${s.kind}]`, { class: "muted small" }));
      if (s.reason) li.append(el("span", `(${s.reason})`, { class: "muted small" }));
      if (s.args) li.append(el("span", JSON.stringify(s.args).slice(0, 120), { class: "trace-args" }));
    }
    ol.append(li);
  }
}

function renderAnswer(box, res) {
  box.replaceChildren();
  if (res.stop_reason && res.stop_reason !== "final_answer") {
    box.append(el("p", `멈춘 이유: ${STOP_LABEL[res.stop_reason] || res.stop_reason}`, { class: "notice" }));
  }
  box.append(el("div", res.answer, { class: "answer" }));
  for (const w of res.warnings || []) box.append(el("p", `경고: ${w}`, { class: "notice" }));
}

// ---------- 1. 목록 (/) ----------
async function initList() {
  const form = $("#search");
  const status = $("#status");
  const select = form.elements.tag;
  const chips = $("#tag-chips");
  const urlParams = new URLSearchParams(location.search);
  const initialTag = urlParams.get("tag") || "";

  function renderTagBars(tags) {
    const barsEl = $("#tag-bars");
    const stackEl = $("#tag-stack");
    const noteEl = $("#hero-bar-note");
    if (!barsEl || !stackEl) return;
    const top = (tags || []).slice(0, 6);
    barsEl.replaceChildren();
    stackEl.replaceChildren();
    if (!top.length) {
      barsEl.append(el("p", "집계된 태그가 없습니다.", { class: "note" }));
      return;
    }
    const maxCount = Math.max(...top.map((t) => t.count), 1);
    const barClasses = ["hot", "s2", "s1", "s1", "s2", "s1"];
    top.forEach((t, idx) => {
      const seg = el("span", null, {
        class: `seg c${(idx % 6) + 1}`,
        title: `${t.name}: ${t.count}개`,
      });
      seg.style.flex = String(t.count);
      stackEl.append(seg);

      const row = el("div", null, {
        class: "row clickable",
        title: `${t.name} 태그로 필터 (${t.count}개)`,
      });
      const track = el("span", null, { class: "track" });
      const bar = el("span", null, { class: `bar ${barClasses[idx] || "s1"}` });
      bar.style.width = `${Math.max(4, Math.round((t.count / maxCount) * 100))}%`;
      track.append(bar);
      row.append(
        el("span", t.name, { class: "lab" }),
        track,
        el("span", `${t.count}개`, { class: "val" })
      );
      row.addEventListener("click", () => {
        select.value = select.value === t.name ? "" : t.name;
        updateChipActive(select.value);
        load();
      });
      barsEl.append(row);
    });
    if (noteEl) {
      noteEl.textContent = `상위 ${top.length}개 주제 · 전체 ${(tags || []).length}개 태그 (막대를 누르면 해당 주제로 필터됩니다)`;
    }
  }

  async function loadStats() {
    const stats = await api("/api/stats");
    if (failed(stats)) return null;
    $("#stat-posts").textContent = `${stats.total_posts}개`;
    $("#stat-recent").textContent = `${stats.recent_posts}개`;
    $("#stat-index").textContent = `${stats.indexed_posts}/${stats.total_posts} (${stats.total_chunks}청크)`;
    $("#stat-mcp").textContent = `${(stats.mcp_tools || []).length}개`;
    renderTagBars(stats.tags || []);
    return stats;
  }

  const stats = await loadStats();
  if (stats) {
    for (const t of stats.tags || []) {
      select.append(el("option", `${t.name} (${t.count})`, { value: t.name }));
    }
    if (initialTag) select.value = initialTag;

    const allChip = el("button", "전체", { type: "button", class: `chip${!initialTag ? " active" : ""}` });
    allChip.addEventListener("click", () => { select.value = ""; updateChipActive(""); load(); });
    chips.append(allChip);
    for (const t of (stats.tags || []).slice(0, 10)) {
      const btn = el("button", `#${t.name} ${t.count}`, {
        type: "button",
        class: `chip${initialTag === t.name ? " active" : ""}`,
        "data-tag": t.name,
      });
      btn.addEventListener("click", () => {
        select.value = select.value === t.name ? "" : t.name;
        updateChipActive(select.value);
        load();
      });
      chips.append(btn);
    }
  }

  function updateChipActive(activeTag) {
    for (const btn of chips.querySelectorAll(".chip")) {
      const tag = btn.getAttribute("data-tag") || "";
      btn.classList.toggle("active", tag === activeTag);
    }
  }

  function renderList(tbody, posts) {
    tbody.replaceChildren();
    for (const p of posts) {
      const tr = el("tr");
      const title = el("td");
      title.append(el("a", p.title, { href: `/posts/${p.id}` }));
      if (typeof p.score === "number") {
        title.append(el("span", `유사도 ${p.score.toFixed(3)}`, { class: "score-badge" }));
      }
      const tags = el("td");
      tags.append(tagBadges(p.tags));
      tr.append(title, el("td", p.author), tags, el("td", shortTime(p.created_at)), el("td", String(p.comment_count), { class: "num" }));
      tbody.append(tr);
    }
  }

  async function load() {
    const params = new URLSearchParams();
    const q = form.elements.q.value.trim();
    if (q) params.set("q", q);
    if (select.value) params.set("tag", select.value);
    if (form.elements.recent.checked) params.set("days", "7");
    if (form.elements.semantic.checked && q) params.set("semantic", "1");
    status.textContent = form.elements.semantic.checked && q ? "RAG 하이브리드 의미 검색 중..." : "불러오는 중...";
    const r = await api(`/api/posts?${params}`, { timeout: 20000 });
    if (failed(r)) {
      $("#rows").replaceChildren();
      status.textContent = errorText(r);
      return;
    }
    renderList($("#rows"), r.posts);
    const modeNote = r.mode === "semantic" ? " (RAG 의미 검색 결과)" : "";
    status.textContent = r.posts.length ? `총 ${r.posts.length}개${modeNote}` : "조건에 맞는 글이 없습니다";
  }

  select.addEventListener("change", () => { updateChipActive(select.value); load(); });
  form.elements.recent.addEventListener("change", load);
  form.addEventListener("submit", (e) => { e.preventDefault(); load(); });

  // ---------- 인라인 AI 요약 & 빠른 도우미 드로어 ----------
  const quickPanel = $("#quick-ai-panel");
  const quickBtn = $("#btn-quick-ai");
  const quickAskForm = $("#quick-ask-form");
  const quickStatus = $("#quick-ai-status");
  const quickResult = $("#quick-ai-result");
  const quickSummaryWrap = $("#quick-summary-wrap");

  const MATCH_MODE_LABEL = {
    exact_0api: "⚡ 0-API 완전일치",
    token_0api: "⚡ 0-API 토큰 역인덱스 적중",
    hybrid_neural: "⚡ 하이브리드 신경망 캐시 적중",
  };

  async function refreshQuickCacheChips() {
    const res = await api("/api/rag/cache?limit=6");
    if (failed(res)) return;
    const st = res.stats || { entries: 0, hits: 0, indexed_tokens: 0 };
    $("#quick-cache-badge").textContent = `캐시 ${st.entries}건 · 토큰 ${st.indexed_tokens ?? 0}개 · 즉시응답 ${st.hits}회`;
    const items = (res.items || []).filter((x) => !x.question.startsWith("[게시판목록요약]"));
    const wrap = $("#quick-cache-wrap");
    const box = $("#quick-cache-chips");
    box.replaceChildren();
    if (!items.length) {
      wrap.hidden = true;
      return;
    }
    for (const item of items) {
      const label = item.question.length > 26 ? `${item.question.slice(0, 26)}…` : item.question;
      const group = el("span", null, { class: "chip-group" });
      const chip = el("button", `⚡ ${label}`, { type: "button", class: "chip-main", title: item.question });
      chip.addEventListener("click", () => {
        quickAskForm.elements.mode.value = "quick_rag";
        quickAskForm.elements.question.value = item.question;
        runQuickQuestion(item.question, "quick_rag");
      });
      const del = el("button", "×", { type: "button", class: "chip-del", title: "이 빠른 답변 제거", "aria-label": "빠른 답변 제거" });
      del.addEventListener("click", (e) => {
        e.stopPropagation();
        withBusy(del, async () => {
          const r = await api(`/api/rag/cache/${item.id}`, { method: "DELETE" });
          if (failed(r)) {
            quickStatus.textContent = errorText(r);
            return;
          }
          quickStatus.textContent = "저장된 빠른 답변을 제거했습니다.";
          refreshQuickCacheChips();
        });
      });
      group.append(chip, del);
      box.append(group);
    }
    wrap.hidden = false;
  }

  async function runBoardSummary() {
    const btn = $("#btn-resummarize");
    const q = form.elements.q.value.trim() || null;
    const tag = select.value || null;
    const days = form.elements.recent.checked ? 7 : null;
    await withBusy(btn, async () => {
      quickSummaryWrap.hidden = false;
      $("#quick-summary-title").textContent = `현재 목록 AI 요약 (${tag || "전체 태그"}${days ? " · 최근 7일" : ""}${q ? ` · '${q}'` : ""})`;
      $("#quick-summary-meta").textContent = "요약 중...";
      $("#quick-summary-body").textContent = "게시글 목록을 정리하고 있습니다...";
      const t0 = performance.now();
      const r = await api("/api/board/summarize", { method: "POST", body: { q, tag, days }, timeout: 30000 });
      if (failed(r)) {
        $("#quick-summary-meta").textContent = "오류";
        $("#quick-summary-body").textContent = errorText(r);
        return;
      }
      const ms = Math.round(performance.now() - t0);
      $("#quick-summary-meta").textContent = r.cache_hit
        ? `⚡ 신경망 캐시 즉시 응답 (${ms}ms · LLM 0회)`
        : `${r.post_count}개 글 요약 (${ms}ms · 캐시 저장됨)`;
      $("#quick-summary-body").textContent = r.summary;
      refreshQuickCacheChips();
    });
  }

  async function runQuickQuestion(question, mode) {
    const trimmed = (question || "").trim();
    if (trimmed.length < 2) {
      quickStatus.textContent = "질문을 2자 이상 입력해 주세요.";
      return;
    }
    const submitBtn = quickAskForm.querySelector("button[type='submit']");
    await withBusy(submitBtn, async () => {
      quickStatus.textContent = mode === "quick_rag"
        ? "신경망 의미 캐시 확인 및 RAG 빠른 답변 생성 중..."
        : "Agent가 MCP 도구를 실행 중입니다...";
      quickResult.hidden = true;
      const t0 = performance.now();
      const r = mode === "quick_rag"
        ? await api("/api/rag/quick", { method: "POST", body: { question: trimmed }, timeout: 30000 })
        : await api("/api/agent/run", { method: "POST", body: { query: trimmed }, timeout: 30000 });
      if (failed(r)) {
        quickStatus.textContent = errorText(r);
        return;
      }
      const ms = Math.round(performance.now() - t0);
      quickStatus.textContent = "";

      const meta = $("#quick-res-meta");
      meta.replaceChildren();
      const sumBox = $("#quick-res-summary");
      const ansBox = $("#quick-res-answer");
      const refsWrap = $("#quick-res-refs-wrap");

      if (mode === "quick_rag") {
        if (r.cache_hit) {
          const modeLabel = MATCH_MODE_LABEL[r.match_mode] || "⚡ 신경망 캐시 즉시 응답";
          const apiNote = r.match_mode && r.match_mode.endsWith("0api") ? "외부 API 0회" : "채팅 LLM 0회";
          meta.append(
            el("span", `${modeLabel} (유사도 ${r.cache_similarity.toFixed(3)})`, { class: "pill pill-ok" }),
            el("span", `${ms}ms · ${apiNote}`, { class: "pill pill-muted" })
          );
        } else if (r.sufficient_evidence) {
          meta.append(
            el("span", "하이브리드 RAG 답변", { class: "pill" }),
            el("span", `${ms}ms · 토큰화·백그라운드 요약 저장됨`, { class: "pill pill-muted" })
          );
        } else {
          meta.append(el("span", "근거 부족 (LLM 호출 생략)", { class: "pill pill-warn" }));
        }
        if (r.quick_summary && r.sufficient_evidence && r.quick_summary !== r.answer) {
          sumBox.textContent = `[핵심 빠른 요약]\n${r.quick_summary}`;
          sumBox.hidden = false;
        } else {
          sumBox.hidden = true;
        }
        ansBox.textContent = r.answer;
      } else {
        meta.append(
          el("span", TYPE_LABEL[r.request_type] || r.request_type, { class: "pill" }),
          el("span", STOP_LABEL[r.stop_reason] || r.stop_reason, { class: r.stop_reason === "final_answer" ? "pill pill-ok" : "pill pill-warn" }),
          el("span", `${r.duration_ms ?? ms}ms · 도구: ${(r.used_tools || []).join(", ") || "없음"}`, { class: "pill pill-muted" })
        );
        sumBox.hidden = true;
        ansBox.textContent = r.answer;
      }

      if (r.references && r.references.length) {
        renderReferences($("#quick-res-refs"), r.references, false, false);
        refsWrap.hidden = false;
      } else {
        refsWrap.hidden = true;
      }
      quickResult.hidden = false;
      refreshQuickCacheChips();
    });
  }

  quickBtn.addEventListener("click", () => {
    const opening = quickPanel.hidden;
    quickPanel.hidden = !opening;
    if (opening) {
      refreshQuickCacheChips();
      const q = form.elements.q.value.trim();
      if (q.length >= 2) {
        quickAskForm.elements.question.value = q;
        runQuickQuestion(q, "quick_rag");
      } else {
        runBoardSummary();
      }
    }
  });
  $("#btn-close-quick-ai").addEventListener("click", () => { quickPanel.hidden = true; });
  $("#btn-resummarize").addEventListener("click", runBoardSummary);
  quickAskForm.addEventListener("submit", (e) => {
    e.preventDefault();
    runQuickQuestion(quickAskForm.elements.question.value, quickAskForm.elements.mode.value);
  });

  // 전용 창에서도 실시간 반영: 뒤로가기 복귀·창 포커스 복귀·15초 주기 자동 갱신(입력 중이 아닐 때)
  let lastSync = Date.now();
  async function syncListSilently() {
    lastSync = Date.now();
    if (document.hidden) return;
    if (form.elements.semantic.checked && form.elements.q.value.trim()) return;
    await Promise.all([loadStats(), load()]);
  }
  window.addEventListener("pageshow", (e) => { if (e.persisted) syncListSilently(); });
  window.addEventListener("focus", () => { if (Date.now() - lastSync > 4000) syncListSilently(); });
  setInterval(() => {
    const tag = (document.activeElement?.tagName || "").toLowerCase();
    if (tag !== "input" && tag !== "textarea") syncListSilently();
  }, 15000);

  load();
}

// ---------- 2. 상세 (/posts/<id>) ----------
function commentItem(c, onDelete) {
  const li = el("li");
  const head = el("div", null, { class: "comment-head" });
  head.append(el("p", `${c.author} · ${shortTime(c.created_at)}`, { class: "meta" }));
  if (c.can_delete && c.id && onDelete) {
    const delBtn = el("button", "삭제", { type: "button", class: "btn-danger-ghost" });
    delBtn.addEventListener("click", () => onDelete(c.id, li, delBtn));
    head.append(delBtn);
  }
  li.append(head, el("p", c.body, { class: "body" }));
  return li;
}

async function initDetail() {
  const id = Number(document.body.dataset.postId);
  const status = $("#status");
  status.textContent = "불러오는 중...";
  const post = await api(`/api/posts/${id}`);
  if (failed(post)) {
    status.textContent = errorText(post);
    return;
  }
  status.textContent = "";
  document.title = `#${post.id} ${post.title}`;
  $("#post-id-badge").textContent = `#${post.id}`;
  $("#title").textContent = post.title;
  $("#author").textContent = post.author;
  $("#created").textContent = shortTime(post.created_at);
  $("#tags").replaceChildren(tagBadges(post.tags, true));
  $("#body").textContent = post.body;

  const delPostBtn = $("#delete-post");
  if (post.can_delete) {
    delPostBtn.hidden = false;
    delPostBtn.addEventListener("click", () => {
      if (!confirm("이 게시글을 삭제할까요? 댓글과 RAG 검색 인덱스에서도 함께 제거됩니다.")) return;
      withBusy(delPostBtn, async () => {
        const r = await api(`/api/posts/${id}`, { method: "DELETE" });
        if (failed(r)) {
          status.textContent = errorText(r);
          return;
        }
        location.href = "/";
      });
    });
  }

  function handleDeleteComment(commentId, li, btn) {
    if (!confirm("이 댓글을 삭제할까요?")) return;
    withBusy(btn, async () => {
      const note = $("#comment-status");
      const r = await api(`/api/posts/${id}/comments/${commentId}`, { method: "DELETE" });
      if (failed(r)) {
        note.textContent = errorText(r);
        return;
      }
      li.remove();
      $("#comment-count").textContent = `${$("#comments").children.length}개`;
      note.textContent = r.index_status === "ok"
        ? "댓글을 삭제하고 RAG 인덱스에 반영했습니다."
        : "댓글을 삭제했습니다 (RAG 검색 반영 실패)";
    });
  }

  $("#comments").replaceChildren(...post.comments.map((c) => commentItem(c, handleDeleteComment)));
  $("#comment-count").textContent = `${post.comments.length}개`;
  $("#post").hidden = false;

  // 유사 게시글 자동 로드 (LLM 호출 0회)
  const rel = await api(`/api/posts/${id}/related`);
  if (!failed(rel) && rel.related && rel.related.length) {
    const ul = $("#related-list");
    ul.replaceChildren();
    for (const item of rel.related) {
      const li = el("li", null, { class: "related-item" });
      li.append(postLink(item), el("span", `${item.score.toFixed(3)}`, { class: "score-badge" }));
      ul.append(li);
    }
    $("#related-section").hidden = false;
  }

  const summaryBox = $("#summary");
  $("#summarize").addEventListener("click", (e) =>
    withBusy(e.currentTarget, async () => {
      summaryBox.replaceChildren(el("p", "Agent가 댓글 흐름을 분석 중입니다...", { class: "muted" }));
      const r = await api("/api/agent/run", { method: "POST", body: { mode: "thread_summary", post_id: id }, timeout: 30000 });
      if (failed(r)) {
        summaryBox.replaceChildren(el("p", errorText(r), { class: "error" }));
        return;
      }
      summaryBox.replaceChildren();
      const sr = r.structured_result;
      if (sr && sr.core_question) {
        const grid = el("div", null, { class: "summary-grid" });
        const qCard = el("div", null, { class: "summary-card" });
        qCard.append(el("h3", "핵심 질문"), el("p", sr.core_question));
        const fCard = el("div", null, { class: "summary-card" });
        fCard.append(el("h3", "논의 흐름"));
        const ol = el("ol", null, { class: "summary-flow" });
        for (const step of sr.flow || []) ol.append(el("li", step));
        fCard.append(ol);
        const cCard = el("div", null, { class: "summary-card" });
        cCard.append(el("h3", "결론"), el("p", sr.conclusion));
        grid.append(qCard, fCard, cCard);
        summaryBox.append(grid);
      } else {
        renderAnswer(summaryBox, r);
      }
      if (r.steps && r.steps.length) {
        const det = el("details");
        det.append(el("summary", `실행 트레이스 (${r.duration_ms ?? 0}ms · 도구: ${(r.used_tools || []).join(", ")})`));
        const ol = el("ol", null, { class: "trace-list" });
        renderTrace(ol, r.steps);
        det.append(ol);
        summaryBox.append(det);
      }
    })
  );

  const form = $("#comment-form");
  form.addEventListener("submit", (e) => {
    e.preventDefault();
    const button = form.querySelector("button");
    withBusy(button, async () => {
      const note = $("#comment-status");
      const r = await api(`/api/posts/${id}/comments`, {
        method: "POST",
        body: { author: form.elements.author.value, body: form.elements.body.value },
      });
      if (failed(r)) {
        note.textContent = errorText(r);
        return;
      }
      $("#comments").append(commentItem(r.comment, handleDeleteComment));
      $("#comment-count").textContent = `${$("#comments").children.length}개`;
      form.elements.body.value = "";
      note.textContent = r.index_status === "ok" ? "저장하고 RAG 인덱스에 반영했습니다." : "저장했습니다 (RAG 검색 반영 실패)";
    });
  });
}

// ---------- 3. 글쓰기 & 통합 시나리오 (/posts/new) ----------
function splitTags(text) {
  return text.split(",").map((t) => t.trim().replace(/^#+/, "").trim()).filter(Boolean);
}

function failureOf(res, tool) {
  const f = (res.failures || []).find((x) => x.tool === tool);
  return f ? ` (${f.error_code}: ${f.message})` : "";
}

function initNew() {
  const form = $("#post-form");
  const review = $("#review");
  const status = $("#review-status");
  const bodyReady = () => form.elements.body.value.trim().length >= 5;
  const syncReviewBtn = () => {
    if (review.getAttribute("aria-busy") !== "true") review.disabled = !bodyReady();
  };
  form.elements.body.addEventListener("input", syncReviewBtn);

  // 시연 예시 원클릭 채우기 (과제 통합 시나리오 공식 예시)
  $("#fill-demo-draft").addEventListener("click", () => {
    form.elements.title.value = "";
    form.elements.author.value = form.elements.author.value || "student01";
    form.elements.body.value = "프로세스와 스레드 차이를 공부했는데 문맥 교환 비용이 아직 헷갈립니다.\n이 질문을 게시판에 올려도 될까요?";
    syncReviewBtn();
  });

  // AI 초안 생성 (MCP: create_post_draft)
  $("#gen-draft").addEventListener("click", (e) =>
    withBusy(e.currentTarget, async () => {
      const topic = $("#draft-topic").value.trim();
      const style = $("#draft-style").value;
      const gStatus = $("#draft-gen-status");
      const checklist = $("#draft-checklist");
      checklist.hidden = true;
      if (topic.length < 2) {
        gStatus.textContent = "주제를 2자 이상 입력해 주세요.";
        return;
      }
      gStatus.textContent = "MCP create_post_draft로 초안을 생성 중입니다...";
      const r = await api("/api/mcp/call", {
        method: "POST",
        body: { tool: "create_post_draft", arguments: { topic, style } },
        timeout: 30000,
      });
      if (failed(r)) {
        gStatus.textContent = errorText(r);
        return;
      }
      const d = r.data;
      form.elements.title.value = d.title || "";
      form.elements.body.value = d.body || "";
      form.elements.tags.value = (d.tags || []).slice(0, 5).join(", ");
      syncReviewBtn();
      gStatus.textContent = "초안을 채웠습니다. 내용을 다듬은 뒤 'AI로 점검'을 눌러 중복 여부도 확인해 보세요!";
      if (d.checklist && d.checklist.length) {
        checklist.replaceChildren(...d.checklist.map((item) => el("li", `체크: ${item}`)));
        checklist.hidden = false;
      }
    })
  );

  function renderReview(res) {
    const sr = res.structured_result || {};
    const levelCell = $("#cell-level");
    levelCell.replaceChildren();
    if (sr.duplicate_level) {
      levelCell.append(el("span", LEVEL_LABEL[sr.duplicate_level] || sr.duplicate_level, { class: LEVEL_CLASS[sr.duplicate_level] || "pill" }));
    } else {
      levelCell.textContent = "판정 실패" + failureOf(res, "detect_duplicate");
    }

    const cta = $("#review-cta");
    cta.replaceChildren();
    if (sr.duplicate_level === "high" && sr.related_posts && sr.related_posts.length) {
      const top = sr.related_posts[0];
      cta.append(
        el("p", `유사한 기존 글(#${top.post_id})이 이미 있습니다. 새 글 대신 기존 글에 댓글로 질문해 보세요!`),
        el("a", `기존 글 #${top.post_id}에 댓글 달기 →`, {
          href: `/posts/${top.post_id}#comment-form`,
          class: "btn-primary",
          target: "_blank",
          rel: "noopener",
        })
      );
      cta.hidden = false;
    } else {
      cta.hidden = true;
    }

    const related = el("ul", null, { class: "refs" });
    if (sr.related_posts && sr.related_posts.length) renderReferences(related, sr.related_posts, true);
    else related.append(el("li", "비슷한 글 없음", { class: "muted" }));
    $("#cell-related").replaceChildren(related);

    $("#cell-rec").textContent = sr.recommendation || "판정 없이 새 글로 올릴 수 있음";
    $("#cell-title").textContent = sr.improved_title || "추천 실패" + failureOf(res, "suggest_tags");

    const tagCell = $("#cell-tags");
    if (sr.tags && sr.tags.length) tagCell.replaceChildren(tagBadges(sr.tags));
    else tagCell.textContent = "추천 실패" + failureOf(res, "suggest_tags");

    const toolCell = $("#cell-tools");
    toolCell.replaceChildren(tagBadges(res.used_tools || []));

    $("#cells").hidden = false;

    const traceBox = $("#review-trace");
    if (res.steps && res.steps.length) {
      renderTrace(traceBox.querySelector(".trace-list"), res.steps);
      traceBox.hidden = false;
    }

    const details = $("#review-answer");
    renderAnswer(details.querySelector(".answer"), res);
    details.hidden = false;

    const stop = res.stop_reason !== "final_answer" ? `멈춘 이유: ${STOP_LABEL[res.stop_reason] || res.stop_reason}. ` : "";
    const perf = res.duration_ms ? ` · ${res.duration_ms}ms` : "";
    status.textContent = `${stop}요청 유형: ${TYPE_LABEL[res.request_type] || res.request_type}${perf}`;

    const apply = $("#apply");
    apply.disabled = !sr.improved_title && !(sr.tags && sr.tags.length);
    apply.dataset.title = sr.improved_title || "";
    apply.dataset.tags = JSON.stringify(sr.tags || []);
  }

  review.addEventListener("click", () =>
    withBusy(review, async () => {
      status.textContent = "Agent가 유사글 검색·상세 확인·제목/태그 추천을 실행 중입니다...";
      $("#cells").hidden = true;
      $("#review-cta").hidden = true;
      $("#review-trace").hidden = true;
      $("#review-answer").hidden = true;
      const draft = { title: form.elements.title.value, body: form.elements.body.value };
      const r = await api("/api/agent/run", { method: "POST", body: { mode: "draft_review", draft }, timeout: 30000 });
      if (failed(r)) {
        status.textContent = errorText(r);
        return;
      }
      renderReview(r);
    }).finally(syncReviewBtn)
  );

  $("#apply").addEventListener("click", (e) => {
    const { title, tags } = e.currentTarget.dataset;
    if (title && !form.elements.title.value.trim()) form.elements.title.value = title;
    const merged = [];
    for (const t of [...splitTags(form.elements.tags.value), ...JSON.parse(tags || "[]")]) {
      if (!merged.some((m) => m.toLowerCase() === t.toLowerCase())) merged.push(t);
    }
    form.elements.tags.value = merged.slice(0, 5).join(", ");
  });

  form.addEventListener("submit", (e) => {
    e.preventDefault();
    withBusy($("#save"), async () => {
      const note = $("#save-status");
      note.textContent = "저장하고 RAG 인덱싱 중...";
      const r = await api("/api/posts", {
        method: "POST",
        body: {
          title: form.elements.title.value,
          body: form.elements.body.value,
          author: form.elements.author.value,
          tags: splitTags(form.elements.tags.value),
        },
      });
      if (failed(r)) {
        note.textContent = errorText(r);
        return;
      }
      location.href = `/posts/${r.post.id}`;
    });
  });
}

// ---------- 4. AI 도우미 (/assistant) ----------
function initAssistant() {
  const form = $("#ask");
  const status = $("#status");
  const presetBox = $("#presets");

  for (const p of ASSISTANT_PRESETS) {
    const btn = el("button", p.label, { type: "button", class: "chip" });
    btn.addEventListener("click", () => {
      form.elements.mode.value = p.mode;
      form.elements.question.value = p.query;
      form.elements.question.focus();
    });
    presetBox.append(btn);
  }

  form.addEventListener("submit", (e) => {
    e.preventDefault();
    withBusy(form.querySelector("button[type='submit']"), async () => {
      const question = form.elements.question.value;
      const mode = form.elements.mode.value;
      status.textContent = mode === "rag" ? "하이브리드 RAG 검색 및 답변 생성 중..." : "Agent가 도구를 선택해 실행 중입니다...";
      $("#out").hidden = true;
      const t0 = performance.now();
      const r = mode === "rag"
        ? await api("/api/rag/quick", { method: "POST", body: { question }, timeout: 30000 })
        : await api("/api/agent/run", { method: "POST", body: { query: question }, timeout: 30000 });
      if (failed(r)) {
        status.textContent = errorText(r);
        return;
      }
      const elapsed = Math.round(performance.now() - t0);
      status.textContent = "";

      const warnEl = $("#out-warn");
      const toolsBox = $("#out-tools");
      const traceWrap = $("#out-trace-wrap");

      if (mode === "rag") {
        $("#out-type").textContent = r.cache_hit ? `⚡ 신경망 빠른 답변 (유사도 ${r.cache_similarity.toFixed(3)})` : "하이브리드 RAG";
        const stopEl = $("#out-stop");
        if (r.cache_hit) {
          stopEl.textContent = `캐시 적중 · LLM 0회 (${r.distilled ? "백그라운드 정리 완료" : "1차 요약"})`;
          stopEl.className = "pill pill-ok";
        } else {
          stopEl.textContent = r.sufficient_evidence ? "근거 충분 · 백그라운드 요약 저장" : "근거 부족 (LLM 호출 생략)";
          stopEl.className = r.sufficient_evidence ? "pill pill-ok" : "pill pill-warn";
        }
        $("#out-perf").textContent = `${elapsed}ms`;
        warnEl.hidden = true;
        toolsBox.replaceChildren(tagBadges(r.cache_hit ? ["qa_cache (Semantic Hit)"] : ["rag.search (Vector+BM25)", "rag.answer", "qa_cache (BG Distill)"]));
        const ansBox = $("#out-answer");
        ansBox.replaceChildren();
        if (r.quick_summary && r.sufficient_evidence && r.quick_summary !== r.answer) {
          ansBox.append(el("div", `[핵심 빠른 요약]\n${r.quick_summary}`, { class: "quick-highlight" }));
        }
        ansBox.append(el("div", r.answer, { class: "answer" }));
        traceWrap.hidden = true;
        renderReferences($("#out-refs"), r.references, false, true);
      } else {
        $("#out-type").textContent = TYPE_LABEL[r.request_type] || r.request_type;
        const stopEl = $("#out-stop");
        stopEl.textContent = STOP_LABEL[r.stop_reason] || r.stop_reason;
        stopEl.className = r.stop_reason === "final_answer" ? "pill pill-ok" : "pill pill-warn";
        const calls = r.llm_calls ? ` · chat ${r.llm_calls.chat} / embed ${r.llm_calls.embed}` : "";
        $("#out-perf").textContent = `${r.duration_ms ?? elapsed}ms${calls}`;
        if (r.warnings && r.warnings.length) {
          warnEl.textContent = `경고: ${r.warnings.join(", ")}`;
          warnEl.hidden = false;
        } else {
          warnEl.hidden = true;
        }
        toolsBox.replaceChildren(tagBadges(r.used_tools || []));
        renderAnswer($("#out-answer"), r);
        if (r.steps && r.steps.length) {
          renderTrace($("#out-trace"), r.steps);
          traceWrap.hidden = false;
        } else {
          traceWrap.hidden = true;
        }
        renderReferences($("#out-refs"), r.references, false, false);
      }
      $("#out").hidden = false;
    });
  });
}

// ---------- 5. AI 모니터 & MCP 워크벤치 (/monitor) ----------
async function initMonitor() {
  const select = $("#mcp-select");
  const desc = $("#mcp-desc");
  const argsInput = $("#mcp-args");
  const outBox = $("#mcp-output");
  let catalog = [];

  async function refreshAll() {
    const [stats, logs] = await Promise.all([api("/api/stats"), api("/api/logs")]);
    if (!failed(stats)) {
      $("#mk-indexed").textContent = `${stats.indexed_posts} / ${stats.total_posts}`;
      $("#mk-chunks").textContent = `${stats.total_chunks}개`;
      const th = stats.thresholds || {};
      $("#mk-ev").textContent = th.evidence ?? "미보정";
      $("#mk-dup").textContent = th.dup_high != null ? `${th.dup_high} / ${th.dup_medium}` : "미보정";
      const rt = stats.routing || {};
      const chain = (rt.chat_chain && rt.chat_chain.length) ? rt.chat_chain.join(" → ") : (stats.chat_model || "미설정");
      const emb = rt.embed_route || stats.embed_model || "미설정";
      $("#mon-models").textContent = `Chat 체인: ${chain} · Embed: ${emb} · 상태: ${stats.llm_configured ? "활성" : "비활성"}`;
    }
    if (!failed(logs)) {
      const list = $("#agent-log-list");
      list.replaceChildren();
      if (!logs.agent_logs.length) {
        list.append(el("p", "아직 Agent 실행 이력이 없습니다. AI 도우미나 글쓰기 'AI로 점검'을 실행해 보세요.", { class: "muted" }));
      }
      for (const a of logs.agent_logs) {
        const card = el("div", null, { class: "log-card" });
        const head = el("div", null, { class: "log-card-head" });
        const left = el("div", null, { class: "tags" });
        left.append(
          el("span", TYPE_LABEL[a.request_type] || a.request_type || "unknown", { class: "pill" }),
          el("span", STOP_LABEL[a.stop_reason] || a.stop_reason, { class: a.stop_reason === "final_answer" ? "pill pill-ok" : "pill pill-warn" }),
          el("span", `trace:${a.trace_id}`, { class: "mono small muted" })
        );
        const right = el("span", `${shortTime(a.created_at)}${a.duration_ms != null ? ` · ${a.duration_ms}ms` : ""}`, { class: "muted small" });
        head.append(left, right);
        card.append(head, el("p", a.user_request.slice(0, 140), { class: "small" }));
        if (a.steps && a.steps.length) {
          const det = el("details");
          det.append(el("summary", `단계 ${a.steps.length}건 · 도구: ${(a.used_tools || []).join(", ") || "없음"}`));
          const ol = el("ol", null, { class: "trace-list" });
          renderTrace(ol, a.steps);
          det.append(ol);
          card.append(det);
        }
        list.append(card);
      }

      const tbody = $("#tool-log-rows");
      tbody.replaceChildren();
      const statusCounts = { good: 0, ok: 0, poor: 0 };
      const toolCounts = {};
      for (const t of logs.tool_logs) {
        if (t.status === "success") statusCounts.good += 1;
        else if (t.status === "execution_error") statusCounts.poor += 1;
        else statusCounts.ok += 1;
        toolCounts[t.tool_name] = (toolCounts[t.tool_name] || 0) + 1;

        const tr = el("tr");
        const stTd = el("td");
        stTd.append(el("span", t.status, { class: STATUS_CLASS[t.status] || "pill pill-muted" }));
        const info = t.error_code ? `${t.error_code} | ${t.arguments_json}` : t.arguments_json;
        tr.append(
          el("td", shortTime(t.created_at)),
          el("td", t.trace_id, { class: "mono" }),
          el("td", t.tool_name, { class: "mono" }),
          stTd,
          el("td", String(t.duration_ms ?? 0), { class: "num" }),
          el("td", info.slice(0, 90), { class: "mono" })
        );
        tbody.append(tr);
      }

      const stackEl = $("#mon-status-stack");
      const barsEl = $("#mon-tool-bars");
      const cacheNote = $("#mon-cache-note");
      if (stackEl && barsEl) {
        stackEl.replaceChildren();
        barsEl.replaceChildren();
        const total = statusCounts.good + statusCounts.ok + statusCounts.poor;
        if (total > 0) {
          for (const [k, label] of [["good", "성공"], ["ok", "검증·미발견"], ["poor", "실행 오류"]]) {
            if (statusCounts[k] > 0) {
              const seg = el("span", null, { class: `seg ${k}`, title: `${label}: ${statusCounts[k]}회` });
              seg.style.flex = String(statusCounts[k]);
              stackEl.append(seg);
            }
          }
          const entries = Object.entries(toolCounts).sort((a, b) => b[1] - a[1]).slice(0, 6);
          const maxC = Math.max(...entries.map((e) => e[1]), 1);
          entries.forEach(([name, cnt], idx) => {
            const row = el("div", null, { class: "row", title: `${name}: ${cnt}회` });
            const track = el("span", null, { class: "track" });
            const bar = el("span", null, { class: `bar ${idx === 0 ? "hot" : idx === 1 ? "s2" : "s1"}` });
            bar.style.width = `${Math.max(5, Math.round((cnt / maxC) * 100))}%`;
            track.append(bar);
            row.append(el("span", name, { class: "lab mono" }), track, el("span", `${cnt}회`, { class: "val" }));
            barsEl.append(row);
          });
        } else {
          barsEl.append(el("p", "아직 Tool 호출 로그가 없습니다. 아래 워크벤치에서 실행해 보세요.", { class: "note" }));
        }
      }
      if (cacheNote && !failed(stats)) {
        const qc = stats.qa_cache || {};
        cacheNote.textContent = `QA 캐시 ${qc.entries ?? 0}건 (적중 ${qc.hits ?? 0}회 · 역인덱스 토큰 ${qc.indexed_tokens ?? 0}개) · 최근 호출 성공 ${statusCounts.good} / 경고 ${statusCounts.ok} / 오류 ${statusCounts.poor}`;
      }
    }
  }

  const toolsRes = await api("/api/mcp/tools");
  if (!failed(toolsRes)) {
    catalog = toolsRes.tools || [];
    for (const t of catalog) {
      select.append(el("option", `${t.name}${t.uses_llm ? " (LLM)" : ""}`, { value: t.name }));
    }
    const loadSelected = () => {
      const cur = catalog.find((t) => t.name === select.value);
      if (!cur) return;
      desc.textContent = cur.description;
      const sample = (MCP_SAMPLES[cur.name] || {}).ok || {};
      argsInput.value = JSON.stringify(sample, null, 2);
    };
    select.addEventListener("change", loadSelected);
    loadSelected();
  }

  $("#mcp-sample-ok").addEventListener("click", () => {
    argsInput.value = JSON.stringify((MCP_SAMPLES[select.value] || {}).ok || {}, null, 2);
  });
  $("#mcp-sample-err").addEventListener("click", () => {
    argsInput.value = JSON.stringify((MCP_SAMPLES[select.value] || {}).err || {}, null, 2);
  });
  $("#mcp-run").addEventListener("click", (e) =>
    withBusy(e.currentTarget, async () => {
      let parsed;
      try {
        parsed = JSON.parse(argsInput.value || "{}");
      } catch (err) {
        outBox.textContent = `JSON 문법 오류: ${err.message}`;
        return;
      }
      outBox.textContent = "MCP tool 실행 중...";
      const r = await api("/api/mcp/call", {
        method: "POST",
        body: { tool: select.value, arguments: parsed },
        timeout: 30000,
      });
      outBox.textContent = JSON.stringify(r, null, 2);
      refreshAll();
    })
  );

  $("#btn-refresh").addEventListener("click", refreshAll);
  $("#btn-reindex").addEventListener("click", (e) =>
    withBusy(e.currentTarget, async () => {
      const note = $("#reindex-status");
      note.textContent = "전체 게시글 배치 재인덱싱 중...";
      const r = await api("/api/rag/reindex", { method: "POST", timeout: 60000 });
      note.textContent = failed(r) ? errorText(r) : `완료: ${r.ok}/${r.posts}개 글, 총 ${r.chunks}개 청크 인덱싱됨`;
      refreshAll();
    })
  );

  refreshAll();
}

// ---------- 상단 공통 컨트롤 (뒤로가기 · 새로고침 · 라이트/다크 테마 전환) ----------
function initHeaderControls() {
  const savedTheme = localStorage.getItem("board-theme");
  if (savedTheme === "light" || savedTheme === "dark") {
    document.documentElement.setAttribute("data-theme", savedTheme);
  }
  const themeBtn = $("#nav-theme");
  const syncThemeLabel = () => {
    if (!themeBtn) return;
    const cur = document.documentElement.getAttribute("data-theme");
    const isDark = cur ? cur === "dark" : matchMedia("(prefers-color-scheme: dark)").matches;
    themeBtn.textContent = isDark ? "라이트" : "다크";
  };
  syncThemeLabel();
  if (themeBtn) {
    themeBtn.addEventListener("click", () => {
      const cur = document.documentElement.getAttribute("data-theme");
      const isDark = cur ? cur === "dark" : matchMedia("(prefers-color-scheme: dark)").matches;
      const next = isDark ? "light" : "dark";
      document.documentElement.setAttribute("data-theme", next);
      localStorage.setItem("board-theme", next);
      syncThemeLabel();
    });
  }
  const back = $("#nav-back");
  if (back) {
    back.addEventListener("click", () => {
      if (history.length > 1) history.back();
      else location.href = "/";
    });
  }
  const refresh = $("#nav-refresh");
  if (refresh) {
    refresh.addEventListener("click", () => location.reload());
  }
}

initHeaderControls();
const PAGES = { list: initList, detail: initDetail, new: initNew, assistant: initAssistant, monitor: initMonitor };
PAGES[document.body.dataset.page]?.();
