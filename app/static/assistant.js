// AI 도우미 화면: RAG 질문과 Agent 요청을 보내고 답변·근거 글·실행 과정을 보여 준다.

const MODE_HINTS = {
  rag: "게시판 글을 검색해서 근거가 있는 내용만 답합니다. 예: 프로세스와 스레드의 차이가 뭔가요?",
  agent:
    "요청에 맞는 tool을 골라 여러 단계를 거쳐 답합니다. 예: 이번 주 많이 나온 주제를 알려줘 / 이 게시글 댓글 흐름을 정리해줘",
};
const INTENT_LABELS = {
  qa: "게시판 질문 답변",
  duplicate_check: "중복 글 확인",
  writing_help: "글쓰기 보조",
  comment_summary: "댓글 요약",
  moderation: "운영자 보조",
  weekly_report: "주간 리포트",
};
const RISK_LABELS = { high: "높음", medium: "보통", low: "낮음" };
const RECOMMENDATION_LABELS = { new_post: "새 글로 작성", comment_on_existing: "기존 글에 댓글 작성" };

const form = document.getElementById("assistant-form");
const errorLine = document.getElementById("assistant-error");
const answer = document.getElementById("answer");
const answerBadge = document.getElementById("answer-badge");
const details = document.getElementById("details");
const sources = document.getElementById("sources");
const sourcesEmpty = document.getElementById("sources-empty");
const agentBox = document.getElementById("agent-box");

function currentMode() {
  return form.elements.mode.value;
}

function updateMode() {
  const mode = currentMode();
  document.getElementById("mode-hint").textContent = MODE_HINTS[mode];
  document.getElementById("post-id-field").hidden = mode !== "agent";
}

function showAnswer(text, badge) {
  document.getElementById("answer-empty").hidden = true;
  answer.textContent = text;
  answer.hidden = false;
  answerBadge.textContent = badge || "";
  answerBadge.hidden = !badge;
}

function showSources(posts, emptyMessage) {
  sources.replaceChildren(...posts.map((post) => el("li", {}, [postLink(post)])));
  showMessage(sourcesEmpty, posts.length ? "" : emptyMessage);
}

function detailBlock(title, content) {
  return el("div", {}, [el("h3", { textContent: title }), content]);
}

function textList(items) {
  return el("ul", { className: "points" }, items.map((item) => el("li", { textContent: item })));
}

// 요청 유형마다 다른 result 필드를 화면 블록으로 바꾼다.
function renderDetails(result) {
  const blocks = [];
  if (result.duplicate_risk) {
    const recommendation = RECOMMENDATION_LABELS[result.recommendation] || "";
    blocks.push(
      detailBlock(
        "중복 가능성",
        el("p", { textContent: `${RISK_LABELS[result.duplicate_risk]}${recommendation ? ` · 제안: ${recommendation}` : ""}` }),
      ),
    );
  }
  if (result.improved_title) {
    blocks.push(detailBlock("추천 제목", el("p", { textContent: result.improved_title })));
  }
  if (result.suggested_tags?.length) {
    const tags = result.suggested_tags.map((tag) => el("span", { className: "tag", textContent: tag }));
    blocks.push(detailBlock("추천 태그", el("div", { className: "tags" }, tags)));
  }
  if (result.body_outline?.length) {
    blocks.push(detailBlock("본문 구성", textList(result.body_outline)));
  }
  if (result.summary) {
    blocks.push(detailBlock("요약", el("p", { className: "answer", textContent: result.summary })));
  }
  if (result.key_points?.length) {
    blocks.push(detailBlock("핵심 포인트", textList(result.key_points)));
  }
  if (result.flagged) {
    const items = result.flagged.map((item) =>
      el("li", {}, [
        el("a", { href: `/posts/${item.post_id}`, textContent: `[게시글 ${item.post_id}] ${item.author}` }),
        `: "${item.excerpt}" → ${item.reason}`,
      ]),
    );
    const content = items.length
      ? el("ul", { className: "points" }, items)
      : el("p", { className: "status", textContent: "문제가 되는 댓글을 찾지 못했습니다." });
    blocks.push(detailBlock("확인이 필요한 댓글", content));
  }
  if (result.top_tags) {
    const tags = result.top_tags.map((item) => `${item.tag} ${item.count}건`).join(", ") || "없음";
    blocks.push(detailBlock(`많이 나온 태그 (${result.period || "기간 미지정"}, 글 ${result.post_count}개)`, el("p", { textContent: tags })));
  }
  details.replaceChildren(...blocks);
  details.hidden = blocks.length === 0;
}

function agentPosts(result) {
  if (result.related_posts) return result.related_posts;
  if (result.highlights) return result.highlights;
  if (result.post_id) return [{ post_id: result.post_id, title: result.title || "" }];
  return [];
}

function stepText(step) {
  if (step.kind === "classify") return `요청 유형 분류: ${INTENT_LABELS[step.intent] || step.intent} (${step.reason || "이유 없음"})`;
  if (step.kind === "nudge") return "tool을 사용하지 않아 다시 요청함";
  if (step.kind === "final") return "최종 답변 작성";
  const args = JSON.stringify(step.args ?? {});
  if (step.kind === "blocked") return `${step.tool} ${args} → 차단: ${step.reason}`;
  const forced = step.forced ? " (기본 tool 자동 실행)" : "";
  return `${step.tool} ${args} → ${step.ok ? "성공" : `실패: ${step.error?.code}`}${forced}`;
}

function renderAgent(response) {
  const suffix = response.status === "max_steps" ? " · 최대 반복 횟수 도달" : "";
  showAnswer(response.answer, `${INTENT_LABELS[response.intent] || response.intent}${suffix}`);
  renderDetails(response.result || {});
  showSources(agentPosts(response.result || {}), "관련 게시글이 없습니다.");

  document.getElementById("tools").textContent = response.tools_used.join(" → ") || "없음";
  document
    .getElementById("failures")
    .replaceChildren(
      ...response.failures.map((failure) => el("li", { textContent: `${failure.tool}: ${failure.message} (${failure.code})` })),
    );
  document.getElementById("failures-box").hidden = response.failures.length === 0;
  document.getElementById("steps").replaceChildren(...response.steps.map((step) => el("li", { textContent: stepText(step) })));
  document.getElementById("run-link").href = `/api/agent/runs/${response.run_id}`;
  agentBox.hidden = false;
}

function renderRag(response) {
  showAnswer(response.answer, response.insufficient ? "근거 부족" : "");
  details.hidden = true;
  showSources(response.sources, "근거로 쓸 게시글을 찾지 못했습니다.");
  agentBox.hidden = true;
}

async function ask(mode, question, postIdText) {
  if (mode === "rag") {
    renderRag(await api("/api/rag/ask", { method: "POST", body: { question } }));
    return;
  }
  const context = {};
  if (postIdText) {
    if (!/^[1-9]\d*$/.test(postIdText)) throw new Error("게시글 ID는 1 이상의 숫자로 입력하세요.");
    context.post_id = Number(postIdText);
  }
  renderAgent(await api("/api/agent/run", { method: "POST", body: { message: question, context } }));
}

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  const button = form.querySelector("button[type=submit]");
  button.disabled = true;
  setLabel(button, "답변을 만드는 중...");
  showMessage(errorLine, "");
  try {
    await ask(currentMode(), form.elements.question.value.trim(), form.elements.post_id.value.trim());
  } catch (error) {
    showMessage(errorLine, error.message);
  } finally {
    button.disabled = false;
    setLabel(button, "질문하기");
  }
});

for (const radio of form.elements.mode) {
  radio.addEventListener("change", updateMode);
}
updateMode();
