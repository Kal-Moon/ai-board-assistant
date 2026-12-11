// 글쓰기 화면: 저장, 임시 저장 복원, Agent로 중복·제목·태그 점검.

const CHECK_MESSAGE =
  "이 글 초안을 게시판에 올려도 될까요? 비슷한 글이 이미 있는지 확인하고, 더 좋은 제목과 태그를 추천해 주세요.";
const MIN_DRAFT_LENGTH = 10;
const MAX_TAGS = 5;

const RISK_LABELS = { high: "중복 가능성 높음", medium: "중복 가능성 보통", low: "중복 가능성 낮음" };
const RECOMMENDATION_LABELS = {
  new_post: "새 글로 올리는 것을 추천합니다.",
  comment_on_existing: "기존 글에 댓글로 이어서 질문하는 것을 추천합니다.",
};

const writeForm = document.getElementById("write-form");
const writeError = document.getElementById("write-error");
const checkButton = document.getElementById("check-button");
const checkStatus = document.getElementById("check-status");
const checkError = document.getElementById("check-error");
const checkResult = document.getElementById("check-result");

// 쓰던 글은 이 브라우저에 임시 저장해 두고, 다시 열면 되살린다.
const DRAFT_KEY = "board-draft";
const draftStatus = document.getElementById("draft-status");
const draftFields = ["title", "author", "tags", "body"];

function saveDraft() {
  const draft = Object.fromEntries(draftFields.map((name) => [name, writeForm.elements[name].value]));
  try {
    if (draftFields.some((name) => draft[name].trim())) {
      localStorage.setItem(DRAFT_KEY, JSON.stringify(draft));
      draftStatus.textContent = `임시 저장됨 · ${new Date().toTimeString().slice(0, 5)}`;
    } else {
      localStorage.removeItem(DRAFT_KEY);
      draftStatus.textContent = "";
    }
  } catch {
    // 저장소를 쓸 수 없는 브라우저에서는 임시 저장 없이 그대로 쓴다.
  }
}

function restoreDraft() {
  let draft = null;
  try {
    draft = JSON.parse(localStorage.getItem(DRAFT_KEY));
  } catch {
    return;
  }
  if (!draft) return;
  for (const name of draftFields) writeForm.elements[name].value = draft[name] || "";
  writeForm.elements.body.dispatchEvent(new Event("input"));
  draftStatus.textContent = "임시 저장해 둔 글을 불러왔습니다.";
}

let draftTimer;
writeForm.addEventListener("input", () => {
  clearTimeout(draftTimer);
  draftTimer = setTimeout(saveDraft, 600);
});

let suggestedTitle = "";
let suggestedTags = [];

writeForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  const button = writeForm.querySelector("button[type=submit]");
  const fields = writeForm.elements;
  const body = {
    title: fields.title.value,
    author: fields.author.value,
    body: fields.body.value,
    tags: fields.tags.value.split(",").map((tag) => tag.trim()).filter(Boolean),
  };

  button.disabled = true;
  showMessage(writeError, "");
  try {
    const post = await api("/api/posts", { method: "POST", body });
    clearTimeout(draftTimer);
    try {
      localStorage.removeItem(DRAFT_KEY);
    } catch {}
    location.href = `/posts/${post.id}`;
  } catch (error) {
    showMessage(writeError, error.message);
    button.disabled = false;
  }
});

// Agent 점검 결과(중복 위험, 관련 글, 추천 제목·태그, 사용한 tool)를 화면에 채운다.
function renderCheck(response) {
  const result = response.result || {};

  const risk = document.getElementById("check-risk");
  risk.textContent = RISK_LABELS[result.duplicate_risk] || "";
  risk.className = `risk ${result.duplicate_risk || ""}`;
  risk.hidden = !RISK_LABELS[result.duplicate_risk];
  document.getElementById("check-recommendation").textContent = RECOMMENDATION_LABELS[result.recommendation] || "";
  document.getElementById("check-answer").textContent = response.answer;

  const related = result.related_posts || [];
  document.getElementById("check-related").replaceChildren(...related.map((post) => el("li", {}, [postLink(post, true)])));
  document.getElementById("check-related-empty").hidden = related.length > 0;

  suggestedTitle = result.improved_title || "";
  document.getElementById("check-title").textContent = suggestedTitle;
  document.getElementById("check-title-box").hidden = !suggestedTitle;

  suggestedTags = result.suggested_tags || [];
  document
    .getElementById("check-tags")
    .replaceChildren(...suggestedTags.map((tag) => el("span", { className: "tag", textContent: tag })));
  document.getElementById("check-tags-box").hidden = suggestedTags.length === 0;

  document.getElementById("check-tools").textContent = response.tools_used.join(" → ") || "없음";

  const failures = response.failures || [];
  document
    .getElementById("check-failures")
    .replaceChildren(
      ...failures.map((failure) => el("li", { textContent: `${failure.tool}: ${failure.message} (${failure.code})` })),
    );
  document.getElementById("check-failures-box").hidden = failures.length === 0;

  checkResult.hidden = false;
}

checkButton.addEventListener("click", async () => {
  const fields = writeForm.elements;
  const draftBody = fields.body.value.trim();
  showMessage(checkError, "");
  if (draftBody.length < MIN_DRAFT_LENGTH) {
    showMessage(checkError, `본문을 ${MIN_DRAFT_LENGTH}자 이상 입력한 뒤 점검하세요.`);
    return;
  }

  checkButton.disabled = true;
  setLabel(checkButton, "점검 중...");
  checkResult.hidden = true;
  showMessage(checkStatus, "Agent가 비슷한 글을 찾고 있습니다. 잠시 걸릴 수 있습니다.");
  try {
    const response = await api("/api/agent/run", {
      method: "POST",
      body: { message: CHECK_MESSAGE, context: { draft_title: fields.title.value.trim(), draft_body: draftBody } },
    });
    renderCheck(response);
    showMessage(checkStatus, "");
  } catch (error) {
    showMessage(checkError, error.message);
    showMessage(checkStatus, "");
  } finally {
    checkButton.disabled = false;
    setLabel(checkButton, "AI로 점검");
  }
});

document.getElementById("apply-title").addEventListener("click", () => {
  writeForm.elements.title.value = suggestedTitle;
  saveDraft();
});

document.getElementById("apply-tags").addEventListener("click", () => {
  writeForm.elements.tags.value = suggestedTags.slice(0, MAX_TAGS).join(", ");
  saveDraft();
});

restoreDraft();
