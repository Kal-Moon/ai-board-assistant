let currentPostId = null;
let currentPostData = null;
let editingPostId = null;

const views = {
  list: document.getElementById("view-list"),
  detail: document.getElementById("view-detail"),
  write: document.getElementById("view-write"),
};

const navButtons = {
  list: document.getElementById("nav-list"),
  write: document.getElementById("nav-write"),
};

function showView(name) {
  Object.entries(views).forEach(([key, el]) => {
    el.classList.toggle("hidden", key !== name);
  });
  Object.entries(navButtons).forEach(([key, btn]) => {
    btn.classList.toggle("active", key === name);
  });
}

function formatDate(isoString) {
  if (!isoString) return "";
  return isoString.replace("T", " ").slice(0, 16);
}

function renderTags(container, tags) {
  container.innerHTML = "";
  (tags || []).forEach((tag) => {
    const span = document.createElement("span");
    span.className = "tag";
    span.textContent = `#${tag}`;
    container.appendChild(span);
  });
}

function openCreateForm() {
  editingPostId = null;
  document.getElementById("write-heading").textContent = "게시글 작성";
  document.getElementById("btn-submit-post").textContent = "저장";
  document.getElementById("btn-cancel-edit").classList.add("hidden");

  const authorInput = document.getElementById("post-author");
  authorInput.readOnly = false;
  document.getElementById("post-form").reset();
  document.getElementById("post-error").classList.add("hidden");
  document.getElementById("write-ai-box").classList.add("hidden");

  showView("write");
}

function openEditForm() {
  if (!currentPostData) return;

  editingPostId = currentPostData.id;
  document.getElementById("write-heading").textContent = "게시글 수정";
  document.getElementById("btn-submit-post").textContent = "수정 저장";
  document.getElementById("btn-cancel-edit").classList.remove("hidden");

  document.getElementById("post-title").value = currentPostData.title;
  const authorInput = document.getElementById("post-author");
  authorInput.value = currentPostData.author;
  authorInput.readOnly = true;
  document.getElementById("post-tags").value = (currentPostData.tags || []).join(", ");
  document.getElementById("post-body").value = currentPostData.body || "";

  document.getElementById("post-error").classList.add("hidden");
  document.getElementById("write-ai-box").classList.add("hidden");

  showView("write");
}

async function fetchPosts() {
  const tbody = document.getElementById("post-list-body");
  const countEl = document.getElementById("post-count");
  tbody.innerHTML = '<tr><td colspan="5" class="muted">불러오는 중...</td></tr>';

  try {
    const res = await fetch("/api/posts");
    if (!res.ok) throw new Error("게시글 목록을 불러오지 못했습니다.");
    const posts = await res.json();

    countEl.textContent = `총 ${posts.length}건`;
    tbody.innerHTML = "";

    if (posts.length === 0) {
      tbody.innerHTML = '<tr><td colspan="5" class="muted">등록된 게시글이 없습니다.</td></tr>';
      return;
    }

    posts.forEach((post) => {
      const tr = document.createElement("tr");

      const tdId = document.createElement("td");
      tdId.textContent = post.id;

      const tdTitle = document.createElement("td");
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "post-link";
      btn.textContent =
        post.comment_count > 0 ? `${post.title} [${post.comment_count}]` : post.title;
      btn.addEventListener("click", () => openPostDetail(post.id));
      tdTitle.appendChild(btn);

      const tdAuthor = document.createElement("td");
      tdAuthor.textContent = post.author;

      const tdTags = document.createElement("td");
      renderTags(tdTags, post.tags);

      const tdDate = document.createElement("td");
      tdDate.textContent = formatDate(post.created_at);

      tr.append(tdId, tdTitle, tdAuthor, tdTags, tdDate);
      tbody.appendChild(tr);
    });
  } catch (err) {
    tbody.innerHTML = `<tr><td colspan="5" class="error">${err.message}</td></tr>`;
  }
}

async function openPostDetail(postId) {
  currentPostId = postId;
  currentPostData = null;
  showView("detail");

  const aiBox = document.getElementById("detail-ai-box");
  aiBox.classList.add("hidden");
  aiBox.textContent = "";

  const errEl = document.getElementById("comment-error");
  errEl.classList.add("hidden");

  try {
    const res = await fetch(`/api/posts/${postId}`);
    if (!res.ok) throw new Error("게시글을 불러오지 못했습니다.");
    const post = await res.json();
    currentPostData = post;

    document.getElementById("detail-title").textContent = post.title;
    document.getElementById("detail-author").textContent = `작성자: ${post.author}`;
    document.getElementById("detail-date").textContent = `작성일: ${formatDate(post.created_at)}`;
    renderTags(document.getElementById("detail-tags"), post.tags);
    document.getElementById("detail-body").textContent = post.body || "(본문 없음)";

    const comments = post.comments || [];
    document.getElementById("detail-comment-count").textContent = String(comments.length);

    const listEl = document.getElementById("comment-list");
    listEl.innerHTML = "";

    if (comments.length === 0) {
      const li = document.createElement("li");
      li.className = "muted";
      li.textContent = "아직 댓글이 없습니다.";
      listEl.appendChild(li);
    } else {
      comments.forEach((comment) => {
        const li = document.createElement("li");
        li.className = "comment-item";

        const meta = document.createElement("div");
        meta.className = "comment-meta";
        meta.textContent = `${comment.author} · ${formatDate(comment.created_at)}`;

        const body = document.createElement("p");
        body.className = "comment-body";
        body.textContent = comment.body;

        li.append(meta, body);
        listEl.appendChild(li);
      });
    }
  } catch (err) {
    document.getElementById("detail-title").textContent = "오류";
    document.getElementById("detail-body").textContent = err.message;
  }
}

async function handleSavePost(event) {
  event.preventDefault();
  const errEl = document.getElementById("post-error");
  errEl.classList.add("hidden");

  const title = document.getElementById("post-title").value.trim();
  const author = document.getElementById("post-author").value.trim();
  const tagsRaw = document.getElementById("post-tags").value;
  const body = document.getElementById("post-body").value.trim();

  const tags = tagsRaw
    .split(",")
    .map((t) => t.trim())
    .filter(Boolean);

  try {
    const isEdit = editingPostId !== null;
    const url = isEdit ? `/api/posts/${editingPostId}` : "/api/posts";
    const method = isEdit ? "PUT" : "POST";
    const payload = isEdit ? { title, tags, body } : { title, author, tags, body };

    const res = await fetch(url, {
      method,
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });

    if (!res.ok) {
      const errData = await res.json().catch(() => ({}));
      throw new Error(errData.detail || "게시글 저장에 실패했습니다.");
    }

    const saved = await res.json();
    editingPostId = null;
    document.getElementById("post-form").reset();
    document.getElementById("write-ai-box").classList.add("hidden");
    await openPostDetail(saved.id);
  } catch (err) {
    errEl.textContent = err.message;
    errEl.classList.remove("hidden");
  }
}

async function handleDeletePost() {
  if (!currentPostId) return;
  if (!window.confirm("이 게시글을 정말 삭제하시겠습니까?")) return;

  try {
    const res = await fetch(`/api/posts/${currentPostId}`, { method: "DELETE" });
    if (!res.ok) {
      const errData = await res.json().catch(() => ({}));
      throw new Error(errData.detail || "게시글 삭제에 실패했습니다.");
    }
    currentPostId = null;
    currentPostData = null;
    showView("list");
    await fetchPosts();
  } catch (err) {
    window.alert(err.message);
  }
}

async function handleCreateComment(event) {
  event.preventDefault();
  if (!currentPostId) return;

  const errEl = document.getElementById("comment-error");
  errEl.classList.add("hidden");

  const author = document.getElementById("comment-author").value.trim();
  const body = document.getElementById("comment-body").value.trim();

  try {
    const res = await fetch(`/api/posts/${currentPostId}/comments`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ author, body }),
    });

    if (!res.ok) {
      const errData = await res.json().catch(() => ({}));
      throw new Error(errData.detail || "댓글 등록에 실패했습니다.");
    }

    document.getElementById("comment-form").reset();
    await openPostDetail(currentPostId);
  } catch (err) {
    errEl.textContent = err.message;
    errEl.classList.remove("hidden");
  }
}

// 내비게이션 이벤트
navButtons.list.addEventListener("click", () => {
  showView("list");
  fetchPosts();
});

navButtons.write.addEventListener("click", openCreateForm);

document.getElementById("btn-back-list").addEventListener("click", () => {
  showView("list");
  fetchPosts();
});

document.getElementById("btn-edit-post").addEventListener("click", openEditForm);
document.getElementById("btn-delete-post").addEventListener("click", handleDeletePost);
document.getElementById("btn-cancel-edit").addEventListener("click", () => {
  if (editingPostId) {
    openPostDetail(editingPostId);
  } else {
    showView("list");
  }
});

// 폼 제출 이벤트
document.getElementById("post-form").addEventListener("submit", handleSavePost);
document.getElementById("comment-form").addEventListener("submit", handleCreateComment);

// Agent 공용 헬퍼
let aiMode = "rag";

const RISK_META = {
  high: { label: "중복 가능성: 높음", cls: "badge-high" },
  medium: { label: "중복 가능성: 보통", cls: "badge-medium" },
  low: { label: "중복 가능성: 낮음", cls: "badge-low" },
};

const RECOMMENDATION_LABELS = {
  comment_on_existing: "기존 게시글에 댓글로 질문 권장",
  create_new_post: "새 게시글 작성 권장",
};

function createBadge(text, extraClass = "") {
  const span = document.createElement("span");
  span.className = extraClass ? `badge ${extraClass}` : "badge";
  span.textContent = text;
  return span;
}

function renderToolPills(container, tools) {
  container.innerHTML = "";
  (tools || []).forEach((toolName) => {
    container.appendChild(createBadge(toolName, "badge-tool"));
  });
}

async function callAgentApi(payload) {
  const res = await fetch("/api/agent/run", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!res.ok) {
    const errData = await res.json().catch(() => ({}));
    throw new Error(errData.detail || "AI Agent 실행에 실패했습니다.");
  }
  return res.json();
}

// 게시글 상세: AI 요약 (Agent thread_summary)
document.getElementById("btn-ai-summarize").addEventListener("click", async () => {
  if (!currentPostId) return;
  const btn = document.getElementById("btn-ai-summarize");
  const aiBox = document.getElementById("detail-ai-box");

  btn.disabled = true;
  aiBox.classList.remove("hidden");
  aiBox.innerHTML = '<span class="muted">Agent가 MCP Tool로 게시글과 댓글을 조회해 요약하는 중...</span>';

  try {
    const data = await callAgentApi({
      message: "이 게시글의 본문과 댓글 흐름을 핵심 위주로 요약해 주세요.",
      post_id: currentPostId,
      request_type: "thread_summary",
    });

    aiBox.innerHTML = "";
    const card = document.createElement("div");
    card.className = "ai-review-card";

    const head = document.createElement("div");
    head.className = "ai-review-head";
    head.appendChild(createBadge(data.request_type_label, "badge-type"));
    head.appendChild(createBadge(`단계 ${data.steps_taken}/${data.max_steps}`));
    card.appendChild(head);

    const summaryP = document.createElement("p");
    summaryP.className = "ai-review-answer";
    summaryP.textContent = data.answer;
    card.appendChild(summaryP);

    if (data.used_tools && data.used_tools.length > 0) {
      const toolsSection = document.createElement("div");
      toolsSection.className = "ai-review-section";
      const h4 = document.createElement("h4");
      h4.textContent = "사용한 MCP Tool";
      const pillBox = document.createElement("div");
      pillBox.className = "tool-pill-list";
      renderToolPills(pillBox, data.used_tools);
      toolsSection.append(h4, pillBox);
      card.appendChild(toolsSection);
    }

    aiBox.appendChild(card);
  } catch (err) {
    aiBox.innerHTML = "";
    const errP = document.createElement("p");
    errP.className = "error";
    errP.textContent = err.message;
    aiBox.appendChild(errP);
  } finally {
    btn.disabled = false;
  }
});

// 게시글 작성: AI로 점검 (통합 시나리오 - Agent duplicate_check)
document.getElementById("btn-ai-check").addEventListener("click", async () => {
  const titleInput = document.getElementById("post-title");
  const bodyInput = document.getElementById("post-body");
  const tagsInput = document.getElementById("post-tags");
  const btn = document.getElementById("btn-ai-check");
  const aiBox = document.getElementById("write-ai-box");

  const draftTitle = titleInput.value.trim();
  const draftBody = bodyInput.value.trim();
  const draftTags = tagsInput.value
    .split(",")
    .map((t) => t.trim())
    .filter(Boolean);

  if (!draftTitle && !draftBody) {
    aiBox.classList.remove("hidden");
    aiBox.innerHTML = '<p class="error">점검할 제목이나 본문 초안을 먼저 입력해 주세요.</p>';
    return;
  }

  btn.disabled = true;
  aiBox.classList.remove("hidden");
  aiBox.innerHTML =
    '<span class="muted">Agent가 유사 게시글을 검색하고 MCP Tool로 상세 내용을 확인하는 중...</span>';

  try {
    const data = await callAgentApi({
      message:
        "작성 중인 게시글 초안을 점검해 주세요. 중복 가능성, 관련 게시글, 새 글/기존 글 댓글 제안, 개선된 제목, 추천 태그를 알려주세요.",
      draft_title: draftTitle || null,
      draft_body: draftBody || null,
      draft_tags: draftTags,
      request_type: "duplicate_check",
    });

    aiBox.innerHTML = "";
    const card = document.createElement("div");
    card.className = "ai-review-card";

    const head = document.createElement("div");
    head.className = "ai-review-head";
    head.appendChild(createBadge(data.request_type_label, "badge-type"));

    const draftCheck = data.draft_check;
    if (draftCheck) {
      const risk = RISK_META[draftCheck.duplicate_risk] || RISK_META.low;
      head.appendChild(createBadge(risk.label, risk.cls));
      head.appendChild(
        createBadge(RECOMMENDATION_LABELS[draftCheck.recommendation] || draftCheck.recommendation)
      );
    }
    card.appendChild(head);

    if (draftCheck) {
      // 1. 관련 게시글 목록
      const relSection = document.createElement("div");
      relSection.className = "ai-review-section";
      const relTitle = document.createElement("h4");
      relTitle.textContent = "관련 게시글 목록";
      relSection.appendChild(relTitle);

      if (draftCheck.related_posts && draftCheck.related_posts.length > 0) {
        const ul = document.createElement("ul");
        ul.className = "source-list";
        draftCheck.related_posts.forEach((post) => {
          const li = document.createElement("li");
          const linkBtn = document.createElement("button");
          linkBtn.type = "button";
          linkBtn.className = "post-link";
          linkBtn.textContent = `#${post.post_id} ${post.title}`;
          linkBtn.addEventListener("click", () => openPostDetail(post.post_id));
          li.appendChild(linkBtn);
          if (post.tags && post.tags.length > 0) {
            const meta = document.createElement("span");
            meta.className = "muted";
            meta.textContent = ` (${post.tags.map((t) => `#${t}`).join(" ")}, 댓글 ${post.comment_count})`;
            li.appendChild(meta);
          }
          ul.appendChild(li);
        });
        relSection.appendChild(ul);
      } else {
        const empty = document.createElement("p");
        empty.className = "muted";
        empty.textContent = "유사한 기존 게시글이 발견되지 않았습니다.";
        relSection.appendChild(empty);
      }
      card.appendChild(relSection);

      // 2. 개선된 제목 & 추천 태그 + 원클릭 적용
      if (draftCheck.suggested_title || (draftCheck.suggested_tags && draftCheck.suggested_tags.length > 0)) {
        const sugSection = document.createElement("div");
        sugSection.className = "ai-review-section";
        const sugHeading = document.createElement("h4");
        sugHeading.textContent = "개선된 제목 · 추천 태그 제안";
        sugSection.appendChild(sugHeading);

        if (draftCheck.suggested_title) {
          const titleP = document.createElement("p");
          titleP.style.margin = "0 0 6px";
          titleP.innerHTML = `<strong>추천 제목:</strong> `;
          const titleSpan = document.createElement("span");
          titleSpan.textContent = draftCheck.suggested_title;
          titleP.appendChild(titleSpan);
          sugSection.appendChild(titleP);
        }

        if (draftCheck.suggested_tags && draftCheck.suggested_tags.length > 0) {
          const tagRow = document.createElement("div");
          tagRow.className = "tags";
          renderTags(tagRow, draftCheck.suggested_tags);
          sugSection.appendChild(tagRow);
        }

        const actions = document.createElement("div");
        actions.className = "ai-apply-actions";

        const applyBtn = document.createElement("button");
        applyBtn.type = "button";
        applyBtn.id = "btn-apply-ai-suggestions";
        applyBtn.textContent = "추천 제목·태그 폼에 적용";
        applyBtn.addEventListener("click", () => {
          if (draftCheck.suggested_title) {
            titleInput.value = draftCheck.suggested_title;
          }
          if (draftCheck.suggested_tags && draftCheck.suggested_tags.length > 0) {
            tagsInput.value = draftCheck.suggested_tags.join(", ");
          }
        });
        actions.appendChild(applyBtn);

        if (draftCheck.body_structure && !bodyInput.value.trim()) {
          const applyBodyBtn = document.createElement("button");
          applyBodyBtn.type = "button";
          applyBodyBtn.textContent = "본문 구조 채우기";
          applyBodyBtn.addEventListener("click", () => {
            bodyInput.value = draftCheck.body_structure;
          });
          actions.appendChild(applyBodyBtn);
        }

        sugSection.appendChild(actions);
        card.appendChild(sugSection);
      }
    }

    // 3. Agent 상세 점검 의견
    const answerSection = document.createElement("div");
    answerSection.className = "ai-review-section";
    const answerTitle = document.createElement("h4");
    answerTitle.textContent = "Agent 점검 결과";
    const answerP = document.createElement("p");
    answerP.className = "ai-review-answer";
    answerP.textContent = data.answer;
    answerSection.append(answerTitle, answerP);
    card.appendChild(answerSection);

    // 4. 사용한 MCP Tool 목록
    if (data.used_tools && data.used_tools.length > 0) {
      const toolsSection = document.createElement("div");
      toolsSection.className = "ai-review-section";
      const toolsTitle = document.createElement("h4");
      toolsTitle.textContent = `사용한 MCP Tool (단계 ${data.steps_taken}/${data.max_steps})`;
      const pillBox = document.createElement("div");
      pillBox.className = "tool-pill-list";
      renderToolPills(pillBox, data.used_tools);
      toolsSection.append(toolsTitle, pillBox);
      card.appendChild(toolsSection);
    }

    aiBox.appendChild(card);
  } catch (err) {
    aiBox.innerHTML = "";
    const errP = document.createElement("p");
    errP.className = "error";
    errP.textContent = err.message;
    aiBox.appendChild(errP);
  } finally {
    btn.disabled = false;
  }
});

// 우측 하단 AI 도우미 봇 창 토글 및 RAG/Agent 모드 전환
const aiPanel = document.getElementById("ai-panel");
const aiQuestionInput = document.getElementById("ai-question");
const modeButtons = [
  document.getElementById("btn-mode-rag"),
  document.getElementById("btn-mode-agent"),
];

function setAiMode(mode) {
  aiMode = mode === "agent" ? "agent" : "rag";
  modeButtons.forEach((btn) => {
    btn?.classList.toggle("active", btn.dataset.mode === aiMode);
  });
  if (aiMode === "agent") {
    aiQuestionInput.placeholder = "질문, 중복 확인, 글쓰기 보조, 댓글 요약, 주간 리포트 요청";
  } else {
    aiQuestionInput.placeholder = "게시판 내용으로 질문하세요";
  }
}

modeButtons.forEach((btn) => {
  btn?.addEventListener("click", () => setAiMode(btn.dataset.mode));
});

document.getElementById("btn-ai-toggle").addEventListener("click", () => {
  aiPanel.classList.toggle("hidden");
});
document.getElementById("btn-ai-close").addEventListener("click", () => {
  aiPanel.classList.add("hidden");
});

document.getElementById("ai-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const input = document.getElementById("ai-question");
  const submitBtn = event.currentTarget.querySelector('button[type="submit"]');
  const question = input.value.trim();
  if (!question) return;

  const metaEl = document.getElementById("ai-meta");
  const answerEl = document.getElementById("ai-answer");
  const sourcesEl = document.getElementById("ai-sources");
  const sourcesBlock = document.getElementById("ai-sources-block");
  const toolsEl = document.getElementById("ai-tools");
  const toolsBlock = document.getElementById("ai-tools-block");

  submitBtn.disabled = true;
  metaEl.innerHTML = "";
  metaEl.classList.add("hidden");
  answerEl.classList.remove("muted", "error");
  answerEl.textContent =
    aiMode === "agent"
      ? "Agent가 요청을 분석하고 MCP Tool을 실행하는 중..."
      : "게시판에서 근거를 검색하고 답변을 생성하는 중...";
  sourcesEl.innerHTML = "";
  sourcesBlock?.classList.add("hidden");
  toolsEl.innerHTML = "";
  toolsBlock?.classList.add("hidden");

  try {
    let answer = "";
    let sources = [];
    let usedTools = [];

    if (aiMode === "agent") {
      const data = await callAgentApi({
        message: question,
        post_id: currentPostId && !views.detail.classList.contains("hidden") ? currentPostId : null,
      });
      answer = data.answer;
      sources = data.sources || [];
      usedTools = data.used_tools || [];

      metaEl.appendChild(createBadge(data.request_type_label, "badge-type"));
      metaEl.appendChild(createBadge(`단계 ${data.steps_taken}/${data.max_steps}`));
      metaEl.classList.remove("hidden");
    } else {
      const res = await fetch("/api/rag/ask", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ question }),
      });

      if (!res.ok) {
        const errData = await res.json().catch(() => ({}));
        throw new Error(errData.detail || "AI 답변 생성에 실패했습니다.");
      }

      const data = await res.json();
      answer = data.answer;
      sources = data.grounded ? data.sources || [] : [];
    }

    answerEl.textContent = answer;
    sourcesEl.innerHTML = "";

    if (sources.length === 0) {
      sourcesBlock?.classList.add("hidden");
    } else {
      sourcesBlock?.classList.remove("hidden");
      sources.forEach((src) => {
        const li = document.createElement("li");
        const btn = document.createElement("button");
        btn.type = "button";
        btn.className = "post-link";
        btn.textContent = `#${src.post_id} ${src.title}`;
        btn.addEventListener("click", () => openPostDetail(src.post_id));
        li.appendChild(btn);
        sourcesEl.appendChild(li);
      });
    }

    if (usedTools.length > 0) {
      renderToolPills(toolsEl, usedTools);
      toolsBlock?.classList.remove("hidden");
    } else {
      toolsBlock?.classList.add("hidden");
    }

    input.value = "";
  } catch (err) {
    answerEl.classList.add("error");
    answerEl.textContent = err.message;
    sourcesEl.innerHTML = "";
    sourcesBlock?.classList.add("hidden");
    toolsEl.innerHTML = "";
    toolsBlock?.classList.add("hidden");
  } finally {
    submitBtn.disabled = false;
  }
});

// 초기 로드
showView("list");
fetchPosts();

