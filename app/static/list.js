// 게시글 목록 화면: 검색·태그·정렬 조건을 주소(쿼리스트링)에 담고, 카드로 그린다.

const PAGE_SIZE = 20;

const params = new URLSearchParams(location.search);
const query = (params.get("q") || "").trim();
const tag = (params.get("tag") || "").trim();
const page = Math.max(1, parseInt(params.get("page"), 10) || 1);
const SORTS = ["latest", "comments", "views"];
const sort = SORTS.includes(params.get("sort")) ? params.get("sort") : "latest";

const cards = document.getElementById("post-cards");
const statusLine = document.getElementById("list-status");
const filterLine = document.getElementById("filter");
const pagination = document.getElementById("pagination");

// 지금 조건에서 일부만 바꾼 목록 주소를 만든다. 기본값은 주소에서 뺀다.
function listUrl(overrides = {}) {
  const next = new URLSearchParams();
  const values = { q: query, tag, page, sort, ...overrides };
  if (values.q) next.set("q", values.q);
  if (values.tag) next.set("tag", values.tag);
  if (values.sort !== "latest") next.set("sort", values.sort);
  if (values.page > 1) next.set("page", values.page);
  const text = next.toString();
  return text ? `/?${text}` : "/";
}

function renderFilter() {
  document.getElementById("search-q").value = query;
  if (!tag) return;

  const hiddenTag = document.getElementById("search-tag");
  hiddenTag.value = tag;
  hiddenTag.disabled = false;

  filterLine.append(
    "태그 필터 ",
    el("span", { className: "tag" }, [icon("tag"), tag]),
    " ",
    el("a", { className: "clear-filter", href: listUrl({ tag: "", page: 1 }), ariaLabel: "필터 해제" }, [icon("close")]),
  );
  filterLine.hidden = false;
}

function stat(name, value, label) {
  return el("span", { className: "stat", title: label }, [icon(name), String(value)]);
}

// 카드 전체가 글로 가는 클릭 영역이다. 제목 링크가 카드 전체를 덮고, 태그 링크만 그 위로 올라와 따로 눌린다.
function renderCard(post) {
  return el("li", { className: "post-card" }, [
    el("div", { className: "post-card-top" }, [
      el("span", { className: "author-chip" }, [
        el("span", { className: "author-initial", textContent: post.author.slice(0, 1) }),
        post.author,
      ]),
      timeTag(post.created_at),
    ]),
    el("h2", { className: "post-card-title" }, [
      el("a", { className: "post-card-link", href: `/posts/${post.id}`, textContent: post.title }),
    ]),
    el("p", { className: "post-card-snippet", textContent: post.snippet }),
    el("div", { className: "post-card-bottom" }, [
      el("div", { className: "tags" }, post.tags.map(tagLink)),
      el("div", { className: "post-card-stats" }, [
        stat("chat", post.comment_count, "댓글"),
        stat("eye", post.view_count, "조회"),
      ]),
    ]),
  ]);
}

function renderSort() {
  for (const link of document.querySelectorAll(".segmented a")) {
    link.href = listUrl({ sort: link.dataset.sort, page: 1 });
    if (link.dataset.sort === sort) {
      link.classList.add("active");
      link.setAttribute("aria-current", "true");
    }
  }
}

function renderPagination(total) {
  const lastPage = Math.max(1, Math.ceil(total / PAGE_SIZE));
  if (lastPage === 1) return;

  if (page > 1) {
    pagination.append(el("a", { href: listUrl({ page: page - 1 }), ariaLabel: "이전 페이지" }, [icon("prev")]));
  }
  pagination.append(el("span", { textContent: `${page} / ${lastPage}` }));
  if (page < lastPage) {
    pagination.append(el("a", { href: listUrl({ page: page + 1 }), ariaLabel: "다음 페이지" }, [icon("next")]));
  }
}

// API에서 한 페이지를 받아 카드, 전체 개수, 페이지 이동을 그린다.
async function loadPosts() {
  const apiParams = new URLSearchParams({ page, size: PAGE_SIZE, sort });
  if (query) apiParams.set("q", query);
  if (tag) apiParams.set("tag", tag);

  try {
    const data = await api(`/api/posts?${apiParams}`);
    cards.replaceChildren(...data.items.map(renderCard));
    document.getElementById("list-total").textContent = `게시글 ${data.total}개`;
    showMessage(
      statusLine,
      data.items.length ? "" : query || tag ? "조건에 맞는 게시글이 없습니다." : "아직 게시글이 없습니다.",
    );
    renderPagination(data.total);
  } catch (error) {
    showMessage(statusLine, error.message);
    statusLine.classList.add("error");
  }
}

renderFilter();
renderSort();
slideIndicator(document.querySelector(".segmented"), "slide-sort");
loadPosts();
