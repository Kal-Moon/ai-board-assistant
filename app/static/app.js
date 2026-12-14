// 해시 라우팅 SPA: #/ 목록, #/page/:쪽, #/tag/:이름/:쪽 태그별 목록, #/hidden/:쪽 숨긴 글, #/post/:id 상세, #/new 작성, #/edit/:id 수정, #/ai AI 도우미
const app = document.getElementById("app");

const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const tags = (ts) => ts.map((t) => `<a class="tag" href="#/tag/${encodeURIComponent(t)}">${esc(t)}</a>`).join("");
const day = (s) => s.replace("T", " ").slice(0, 16);

// 최소 마크다운: 이스케이프 후 제목/굵게/목록/[#id] 링크만 변환
function md(text) {
  return esc(text).split("\n").map((line) => {
    line = line.replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>")
               .replace(/\[#(\d+)\]/g, '<a href="#/post/$1">[#$1]</a>');
    if (line.startsWith("### ")) return `<h3>${line.slice(4)}</h3>`;
    if (line.startsWith("## ")) return `<h2>${line.slice(3)}</h2>`;
    if (/^\s*[-*] /.test(line)) return `<p>• ${line.replace(/^\s*[-*] /, "")}</p>`;
    if (line.startsWith("&gt; ")) return `<p class="meta">${line.slice(5)}</p>`;
    return line.trim() ? `<p>${line}</p>` : "";
  }).join("");
}

async function api(path, body, method = body === undefined ? "GET" : "POST") {
  const res = await fetch(path, body === undefined ? { method } : {
    method, headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
  });
  const data = await res.json();
  if (!res.ok) throw new Error(data.error || res.statusText);
  return data;
}

async function busy(button, fn) {
  const label = button.textContent;
  button.disabled = true; button.textContent = "처리 중…";
  try { await fn(); } finally { button.disabled = false; button.textContent = label; }
}

function agentResult(r) {
  return `<div class="card ai">
    <div class="meta">요청 유형: <strong>${esc(r.intent_desc)}</strong> · 모드: ${esc(r.mode)} · 로그 #${r.log_id}</div>
    <div class="answer">${md(r.answer)}</div>
    <details><summary>Agent 실행 과정 (${r.steps.length} 단계)</summary><pre>${esc(JSON.stringify(r.steps, null, 2))}</pre></details>
  </div>`;
}

// ---------- 화면 ----------
async function listView(tag = "", page = 1, hidden = false) {
  const { total, page_size, posts, hidden_total } = await api(`/api/posts?page=${page}&tag=${encodeURIComponent(tag)}${hidden ? "&hidden=1" : ""}`);
  const last = Math.max(Math.ceil(total / page_size), 1);
  const base = hidden ? "#/hidden" : tag ? `#/tag/${encodeURIComponent(tag)}` : "#/page";
  app.innerHTML = `<h1>${hidden ? "숨긴 글" : tag ? `태그: ${esc(tag)}` : "게시글 목록"} (${total.toLocaleString()})</h1>
    ${tag || hidden ? `<p><a href="#/">← 전체 글 보기</a></p>` : hidden_total ? `<p><a href="#/hidden">숨긴 글 ${hidden_total}개 보기</a></p>` : ""}
    <table><thead><tr><th>제목</th><th>작성자</th><th>태그</th><th>작성일</th></tr></thead><tbody>
    ${posts.map((p) => `<tr>
      <td><a href="#/post/${p.id}">${esc(p.title)}</a> <span class="meta">[${p.comment_count}]</span></td>
      <td>${esc(p.author)}</td><td>${tags(p.tags)}</td><td class="meta">${day(p.created_at)}</td></tr>`).join("")}
    </tbody></table>
    ${last > 1 ? `<nav aria-label="쪽 이동"><p>${page > 1 ? `<a href="${base}/${page - 1}">← 이전</a> ` : ""}${page} / ${last.toLocaleString()}쪽${page < last ? ` <a href="${base}/${page + 1}">다음 →</a>` : ""}</p></nav>` : ""}`;
  scrollTo(0, 0);
}

async function postView(id) {
  const p = await api(`/api/posts/${id}`);
  app.innerHTML = `<div class="card">
      <h1>${esc(p.title)}</h1>
      <div class="meta">#${p.id} · ${esc(p.author)} · ${day(p.created_at)}${p.updated_at ? ` · 수정됨 ${day(p.updated_at)}` : ""}${p.hidden ? " · <strong>숨긴 글 (목록, 검색, AI에 나오지 않음)</strong>" : ""}</div>
      <div>${tags(p.tags)}</div>
      <p class="body">${esc(p.body)}</p>
      ${p.hidden ? "" : `<button id="summarize">AI 요약</button>`}
      <button id="edit" class="secondary">수정</button>
      <button id="hide" class="secondary">${p.hidden ? "다시 표시" : "숨기기"}</button>
      <button id="del" class="secondary">삭제</button>
      <p id="manageErr" class="error" role="alert"></p>
      <div id="summary"></div>
    </div>
    <div id="similar"></div>
    <div class="card">
      <h2>댓글 ${p.comments.length}</h2>
      ${p.comments.map((c) => `<div class="comment"><strong>${esc(c.author)}</strong> <span class="meta">${day(c.created_at)}</span><div class="body">${esc(c.body)}</div></div>`).join("")}
      <form id="cform">
        <label for="cauthor">작성자</label><input id="cauthor" required maxlength="50">
        <label for="cbody">댓글</label><textarea id="cbody" required maxlength="2000" style="min-height:70px"></textarea>
        <button>댓글 등록</button>
        <p id="cerr" class="error" role="alert"></p>
      </form>
    </div>`;
  const box = document.getElementById("similar");  // 응답 전에 다른 글로 옮겨도 그 화면에 섞이지 않게 잡아 둔다
  api(`/api/posts/${id}/similar`).then((posts) => {
    if (posts.length) box.innerHTML = `<div class="card"><h2>비슷한 글</h2><ul class="sources">${posts.map((s) =>
      `<li><a href="#/post/${s.id}">[#${s.id}] ${esc(s.title)}</a> <span class="meta">유사도 ${s.score}</span></li>`).join("")}</ul></div>`;
  }).catch(console.error);  // 부가 기능이라 실패해도 글은 그대로 보여 준다
  const summary = document.getElementById("summary");
  const manage = (button, fn) => (document.getElementById(button).onclick = (e) => {
    manageErr.textContent = "";
    busy(e.target, fn).catch((err) => (manageErr.textContent = err.message));
  });
  document.getElementById("edit").onclick = () => (location.hash = `#/edit/${id}`);
  manage("hide", async () => { await api(`/api/posts/${id}/hidden`, { hidden: !p.hidden }); await postView(id); });
  manage("del", async () => {
    if (!confirm(`이 글과 댓글 ${p.comments.length}개를 삭제할까요? 되돌릴 수 없습니다.`)) return;
    await api(`/api/posts/${id}`, undefined, "DELETE");
    location.hash = "#/";
  });
  if (!p.hidden) document.getElementById("summarize").onclick = (e) => busy(e.target, async () => {
    const out = await api(`/api/posts/${id}/summary`, {});
    summary.innerHTML = out.ok
      ? `<div class="card ai"><div class="answer">${md(out.result.summary)}</div><div class="meta">tool: summarize_thread · ${esc(out.result.mode)}</div></div>`
      : `<p class="error">${esc(out.error.message)}</p>`;
  }).catch((err) => (summary.innerHTML = `<p class="error">${esc(err.message)}</p>`));
  const cerr = document.getElementById("cerr");
  document.getElementById("cform").onsubmit = (e) => {
    e.preventDefault();
    cerr.textContent = "";
    busy(e.target.querySelector("button"), async () => {
      await api(`/api/posts/${id}/comments`, { author: cauthor.value, body: cbody.value });
      await postView(id);
    }).catch((err) => (cerr.textContent = err.message));
  };
}

async function formView(id) {  // id가 있으면 그 글을 수정한다
  const old = id ? await api(`/api/posts/${id}`) : { title: "", author: "", tags: [], body: "" };
  app.innerHTML = `<h1>${id ? `게시글 수정 #${id}` : "게시글 작성"}</h1>
    <form id="pform" class="card">
      <label for="title">제목</label><input id="title" required maxlength="200" value="${esc(old.title)}">
      <label for="author">작성자</label><input id="author" required maxlength="50" value="${esc(old.author)}">
      <label for="tagsInput">태그 (쉼표로 구분)</label><input id="tagsInput" placeholder="운영체제, 스레드" value="${esc(old.tags.join(", "))}">
      <label for="body">본문</label><textarea id="body" required maxlength="5000">
${esc(old.body)}</textarea>
      <button type="button" id="check" class="secondary">AI로 점검</button>
      <button>저장</button>
      <p id="perr" class="error"></p>
    </form>
    <div id="checkResult"></div>`;
  document.getElementById("check").onclick = (e) => busy(e.target, async () => {
    if (!title.value.trim() && !body.value.trim()) { perr.textContent = "제목이나 본문을 먼저 입력하세요."; return; }
    perr.textContent = "";
    const r = await api("/api/agent/run", { request: "", draft: { title: title.value, body: body.value } });
    checkResult.innerHTML = agentResult(r);
  }).catch((err) => (perr.textContent = err.message));
  document.getElementById("pform").onsubmit = async (e) => {
    e.preventDefault();
    try {
      const p = await api(`/api/posts${id ? `/${id}` : ""}`, { title: title.value, author: author.value, body: body.value, tags: tagsInput.value.split(",") }, id ? "PUT" : "POST");
      location.hash = `#/post/${p.id}`;
    } catch (err) { perr.textContent = err.message; }
  };
}

function aiView() {
  const examples = ["프로세스와 스레드 차이를 설명한 글을 찾아줘", "이번 주 많이 나온 주제를 알려줘",
    "논쟁이 심한 댓글이 있는지 봐줘", "#16 게시글 댓글 흐름을 정리해줘", "쿠버네티스 배포 방법 알려줘"];
  app.innerHTML = `<h1>AI 도우미</h1>
    <div class="card">
      <label for="q">질문 또는 요청</label>
      <textarea id="q" style="min-height:80px"></textarea>
      <div class="examples">${examples.map((x) => `<button type="button">${esc(x)}</button>`).join("")}</div>
      <button id="ask">RAG 질문</button>
      <button id="run" class="secondary">Agent 실행</button>
      <p id="qerr" class="error"></p>
    </div>
    <div id="result"></div>`;
  app.querySelectorAll(".examples button").forEach((b) => (b.onclick = () => (q.value = b.textContent)));
  const guard = (fn) => (e) => busy(e.target, fn).catch((err) => (qerr.textContent = err.message));
  document.getElementById("ask").onclick = guard(async () => {
    qerr.textContent = "";
    const r = await api("/api/rag/ask", { question: q.value });
    result.innerHTML = `<div class="card ai"><div class="answer">${md(r.answer)}</div>
      <h3>참고 게시글</h3>
      <ul class="sources">${r.sources.map((s) => `<li><a href="#/post/${s.id}">[#${s.id}] ${esc(s.title)}</a> <span class="meta">유사도 ${s.score}</span>
        <details><summary>근거 보기 (청크 ${s.chunks.length}개)</summary>${s.chunks.map((c) => `<pre>${esc(c)}</pre>`).join("")}</details></li>`).join("") || "<li>없음 (근거 부족)</li>"}</ul></div>`;
  });
  document.getElementById("run").onclick = guard(async () => {
    qerr.textContent = "";
    result.innerHTML = agentResult(await api("/api/agent/run", { request: q.value }));
  });
}

async function route() {
  const [, page, id, n] = location.hash.split("/");
  const menu = page === "new" || page === "ai" ? `#/${page}` : "#/";  // 글 상세는 목록에 속한다
  document.querySelectorAll("header nav a").forEach((a) => a.setAttribute("aria-current", a.hash === menu ? "page" : "false"));
  try {
    if (page === "post" && id) await postView(Number(id));
    else if (page === "new") await formView();
    else if (page === "edit" && id) await formView(Number(id));
    else if (page === "hidden") await listView("", Number(id) || 1, true);
    else if (page === "ai") aiView();
    else if (page === "tag" && id) await listView(decodeURIComponent(id), Number(n) || 1);
    else if (page === "page") await listView("", Number(id) || 1);
    else await listView();
  } catch (err) {
    app.innerHTML = `<p class="error">${esc(err.message)}</p>`;
  }
}
window.addEventListener("hashchange", route);
route();
