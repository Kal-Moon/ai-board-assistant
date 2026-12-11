"use strict";
// 화면 4개 공통 스크립트. 서버 값은 모두 textContent로만 넣는다 (게시글에 HTML이 섞여도 실행되지 않게).

// AI 기능은 이번 범위 밖이다. 버튼과 영역만 배치했고, 후속 작업에서 이 안내 대신 API를 호출한다.
const AI_PENDING = "AI 기능은 아직 연결되지 않았습니다.";

const $ = (sel) => document.querySelector(sel);
const status = $("#status");

async function api(path, body) {
  const init = body === undefined ? {} : {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  };
  const res = await fetch(path, init);
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(`오류 (${data.error_code || res.status}): ${data.message || ""}`);
  return data;
}

function el(tag, text, className) {
  const node = document.createElement(tag);
  node.textContent = text ?? "";
  if (className) node.className = className;
  return node;
}

const shortTime = (iso) => iso.slice(0, 16).replace("T", " ");
const tagBadges = (tags) => tags.map((t) => el("span", t, "tag"));
const splitTags = (text) => text.split(",").map((t) => t.trim().replace(/^#+/, "").trim()).filter(Boolean);

// 저장 중에는 버튼을 막아 같은 내용이 두 번 저장되지 않게 한다
async function submit(button, fn) {
  button.disabled = true;
  status.textContent = "저장 중";
  try {
    await fn();
  } catch (e) {
    status.textContent = e.message;
  } finally {
    button.disabled = false;
  }
}

async function initList() {
  const { posts } = await api("/api/posts");
  $("#rows").replaceChildren(...posts.map((p) => {
    const title = el("td");
    const link = el("a", p.title);
    link.href = `/posts/${p.id}`;
    title.append(link);
    const tags = el("td");
    const badges = el("span", "", "tags");
    badges.append(...tagBadges(p.tags));
    tags.append(badges);
    const row = el("tr");
    row.append(title, el("td", p.author), tags, el("td", shortTime(p.created_at)));
    return row;
  }));
  if (!posts.length) status.textContent = "게시글이 없습니다";
}

function commentItem(c) {
  const li = el("li");
  li.append(el("p", `${c.author} · ${shortTime(c.created_at)}`, "meta"), el("p", c.body, "body"));
  return li;
}

async function initDetail() {
  const id = Number(location.pathname.split("/").pop());
  const list = $("#comments");
  const countComments = () => ($("#comment-count").textContent = `${list.children.length}개`);
  $("#summarize").addEventListener("click", () => ($("#summary").textContent = AI_PENDING));

  const form = $("#comment-form");
  form.addEventListener("submit", (e) => {
    e.preventDefault();
    submit(form.querySelector("button"), async () => {
      const { author, body } = form.elements;
      const r = await api(`/api/posts/${id}/comments`, { author: author.value, body: body.value });
      list.append(commentItem(r.comment));
      countComments();
      body.value = "";
      status.textContent = "저장했습니다";
    });
  });

  const post = await api(`/api/posts/${id}`);
  document.title = post.title;
  $("#title").textContent = post.title;
  $("#author").textContent = post.author;
  $("#created").textContent = shortTime(post.created_at);
  $("#tags").replaceChildren(...tagBadges(post.tags));
  $("#body").textContent = post.body;
  list.replaceChildren(...post.comments.map(commentItem));
  countComments();
  $("#post").hidden = false;
}

function initNew() {
  const form = $("#post-form");
  $("#review").addEventListener("click", () => (status.textContent = AI_PENDING));
  form.addEventListener("submit", (e) => {
    e.preventDefault();
    submit($("#save"), async () => {
      const { title, body, author, tags } = form.elements;
      const r = await api("/api/posts", {
        title: title.value, body: body.value, author: author.value, tags: splitTags(tags.value),
      });
      location.href = `/posts/${r.post.id}`;
    });
  });
}

function initAssistant() {
  $("#ask").addEventListener("submit", (e) => {
    e.preventDefault();
    $("#answer").textContent = AI_PENDING;
  });
}

const path = location.pathname;
const page = { "/": "list", "/posts/new": "new", "/assistant": "assistant" }[path] || "detail";
$(`#page-${page}`).hidden = false;
const init = { list: initList, detail: initDetail, new: initNew, assistant: initAssistant }[page];
Promise.resolve(init()).catch((e) => (status.textContent = e.message));
