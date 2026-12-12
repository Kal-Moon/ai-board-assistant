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

// Day 3~5 연동 예정 버튼
document.getElementById("btn-ai-summarize").addEventListener("click", () => {
  const aiBox = document.getElementById("detail-ai-box");
  aiBox.textContent = "AI 요약 기능은 추후(Day 4~5 MCP/통합 단계) 연동될 예정입니다.";
  aiBox.classList.remove("hidden");
});

document.getElementById("btn-ai-check").addEventListener("click", () => {
  const aiBox = document.getElementById("write-ai-box");
  aiBox.textContent = '"AI로 점검" 기능은 추후(Day 5 통합 시나리오 단계) 연동될 예정입니다.';
  aiBox.classList.remove("hidden");
});

// 우측 하단 AI 도우미 봇 창 토글 및 질문
const aiPanel = document.getElementById("ai-panel");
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

  const answerEl = document.getElementById("ai-answer");
  const sourcesEl = document.getElementById("ai-sources");
  const sourcesBlock = sourcesEl.closest(".ai-result-block");

  submitBtn.disabled = true;
  answerEl.classList.remove("muted", "error");
  answerEl.textContent = "게시판에서 근거를 검색하고 답변을 생성하는 중...";
  sourcesEl.innerHTML = "";
  sourcesBlock?.classList.add("hidden");

  try {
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
    answerEl.textContent = data.answer;
    sourcesEl.innerHTML = "";

    const sources = data.grounded ? data.sources || [] : [];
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
    input.value = "";
  } catch (err) {
    answerEl.classList.add("error");
    answerEl.textContent = err.message;
    sourcesEl.innerHTML = "";
    sourcesBlock?.classList.add("hidden");
  } finally {
    submitBtn.disabled = false;
  }
});

// 초기 로드
showView("list");
fetchPosts();
