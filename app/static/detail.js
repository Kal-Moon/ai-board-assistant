// 게시글 상세 화면: 본문·댓글 표시, 댓글 쓰기, AI 요약, 링크 복사.

const detail = document.getElementById("detail");
const postId = detail.dataset.postId;

const statusLine = document.getElementById("detail-status");
const commentList = document.getElementById("comments");
const commentCount = document.getElementById("comment-count");
const noComments = document.getElementById("no-comments");
const commentForm = document.getElementById("comment-form");
const commentError = document.getElementById("comment-error");
const summaryButton = document.getElementById("summary-button");
const summaryError = document.getElementById("summary-error");

let comments = [];

// 댓글 목록을 통째로 다시 그린다.
function renderComments() {
  commentList.replaceChildren(
    ...comments.map((comment) => {
      return el("li", {}, [
        el("p", { className: "meta comment-head" }, [comment.author, " · ", timeTag(comment.created_at)]),
        el("p", { className: "comment-body", textContent: comment.body }),
      ]);
    }),
  );
  commentCount.textContent = comments.length;
  noComments.hidden = comments.length > 0;
}

// 화면 뼈대는 서버가 그리고, 내용은 API로 받아 채운다.
async function loadPost() {
  try {
    const post = await api(`/api/posts/${postId}`);
    document.title = `${post.title} | AI 게시판 도우미`;
    document.getElementById("post-title").textContent = post.title;
    document.getElementById("post-author").textContent = post.author;
    document.getElementById("post-date").replaceChildren(timeTag(post.created_at));
    document.getElementById("post-views").textContent = post.view_count;
    // 한국어 글 기준 대략 분당 500자로 읽는다고 본다.
    document.getElementById("post-read-time").textContent = `${Math.max(1, Math.round(post.body.length / 500))}분 분량`;
    document.getElementById("post-tags").replaceChildren(...post.tags.map(tagLink));
    document.getElementById("post-body").textContent = post.body;
    comments = post.comments;
    renderComments();
    showMessage(statusLine, "");
    detail.hidden = false;
  } catch (error) {
    showMessage(statusLine, error.message);
    statusLine.classList.add("error");
  }
}

commentForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  const button = commentForm.querySelector("button[type=submit]");
  const body = { author: commentForm.elements.author.value, body: commentForm.elements.body.value };

  button.disabled = true;
  showMessage(commentError, "");
  try {
    const comment = await api(`/api/posts/${postId}/comments`, { method: "POST", body });
    comments.push(comment);
    renderComments();
    commentForm.elements.body.value = "";
    commentForm.elements.body.dispatchEvent(new Event("input"));
    toast("댓글을 등록했습니다.");
  } catch (error) {
    showMessage(commentError, error.message);
  } finally {
    button.disabled = false;
  }
});

summaryButton.addEventListener("click", async () => {
  const result = document.getElementById("summary-result");
  summaryButton.disabled = true;
  setLabel(summaryButton, "요약 중...");
  showMessage(summaryError, "");
  try {
    const summary = await api(`/api/posts/${postId}/summary`, { method: "POST" });
    document.getElementById("summary-text").textContent = summary.summary;
    document
      .getElementById("summary-points")
      .replaceChildren(...summary.key_points.map((point) => el("li", { textContent: point })));
    document.getElementById("summary-hint").hidden = true;
    result.hidden = false;
  } catch (error) {
    showMessage(summaryError, error.message);
  } finally {
    summaryButton.disabled = false;
    setLabel(summaryButton, "AI 요약");
  }
});

document.getElementById("copy-link-button").addEventListener("click", async () => {
  try {
    await navigator.clipboard.writeText(location.href);
    toast("링크를 복사했습니다.");
  } catch {
    toast("복사하지 못했습니다. 주소창의 링크를 직접 복사하세요.");
  }
});

loadPost();
