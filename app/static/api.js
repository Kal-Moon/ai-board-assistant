// 모든 화면이 공통으로 쓰는 도구: API 호출, DOM 생성, 아이콘, 시간 표시, 알림, 선택 상자 슬라이드.
// base.html에서 페이지별 스크립트보다 먼저 불러오므로 여기 함수들은 전역으로 쓴다.

// JSON API 호출. 실패하면 서버의 오류 메시지를 담은 Error를 던진다.
async function api(path, options = {}) {
  const init = { method: options.method || "GET", headers: {} };
  if (options.body !== undefined) {
    init.headers["Content-Type"] = "application/json";
    init.body = JSON.stringify(options.body);
  }

  let response;
  try {
    response = await fetch(path, init);
  } catch {
    throw new Error("서버에 연결할 수 없습니다.");
  }

  let data = null;
  try {
    data = await response.json();
  } catch {
    data = null;
  }

  if (!response.ok) {
    const error = new Error(data?.error?.message || `요청에 실패했습니다. (${response.status})`);
    error.code = data?.error?.code;
    error.status = response.status;
    throw error;
  }
  return data;
}

// 요소를 만들고 속성과 자식을 붙인다. textContent로만 글자를 넣어 HTML 주입을 막는다.
function el(tag, props = {}, children = []) {
  const node = document.createElement(tag);
  Object.assign(node, props);
  for (const child of [].concat(children)) {
    node.append(child);
  }
  return node;
}

// templates/_icons.html의 아이콘을 쓴다.
function icon(name) {
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  svg.setAttribute("class", "icon");
  svg.setAttribute("aria-hidden", "true");
  const use = document.createElementNS("http://www.w3.org/2000/svg", "use");
  use.setAttribute("href", `#i-${name}`);
  svg.append(use);
  return svg;
}

// 버튼 안의 아이콘은 두고 글자(.label)만 바꾼다.
function setLabel(button, text) {
  (button.querySelector(".label") || button).textContent = text;
}

function formatDate(iso) {
  return iso ? iso.slice(0, 16).replace("T", " ") : "";
}

// 누르면 그 태그로 목록을 거르는 태그 칩
function tagLink(name) {
  return el("a", {
    className: "tag",
    href: `/?tag=${encodeURIComponent(name)}`,
    textContent: name,
  });
}

// "[게시글 N] 제목" 링크. AI 결과의 근거 글 표시에 쓴다.
function postLink(post, newTab = false) {
  const link = el("a", { href: `/posts/${post.post_id}`, textContent: `[게시글 ${post.post_id}] ${post.title}` });
  if (newTab) {
    link.target = "_blank";
    link.rel = "noopener";
  }
  const nodes = [link];
  if (typeof post.score === "number") {
    nodes.push(el("span", { className: "count", textContent: ` 유사도 ${post.score.toFixed(2)}` }));
  }
  return el("span", {}, nodes);
}

// 메시지가 비어 있으면 요소를 숨긴다.
function showMessage(node, message) {
  node.textContent = message;
  node.hidden = !message;
}

// 짧은 알림. alert() 대신 화면 아래에 잠깐 떴다가 사라진다.
function toast(message) {
  let box = document.getElementById("toasts");
  if (!box) {
    box = el("div", { id: "toasts", className: "toasts" });
    box.setAttribute("role", "status");
    document.body.append(box);
  }
  const item = el("p", { className: "toast", textContent: message });
  box.append(item);
  setTimeout(() => {
    item.classList.add("leaving");
    item.addEventListener("animationend", () => item.remove(), { once: true });
  }, 2600);
}

// "3분 전" 같은 상대 시간. 일주일이 넘으면 날짜를 그대로 보여 준다.
function relativeTime(iso) {
  const seconds = (Date.now() - new Date(iso)) / 1000;
  if (!(seconds >= 0)) return formatDate(iso);
  if (seconds < 60) return "방금 전";
  if (seconds < 3600) return `${Math.floor(seconds / 60)}분 전`;
  if (seconds < 86400) return `${Math.floor(seconds / 3600)}시간 전`;
  if (seconds < 86400 * 7) return `${Math.floor(seconds / 86400)}일 전`;
  return formatDate(iso).slice(0, 10);
}

function timeTag(iso) {
  return el("time", { dateTime: iso, title: formatDate(iso), textContent: relativeTime(iso) });
}

// 맨 위로 버튼과 "/" 키로 검색창 열기
(() => {
  const top = el("button", { type: "button", className: "to-top", ariaLabel: "맨 위로" }, [icon("up")]);
  top.addEventListener("click", () => window.scrollTo({ top: 0, behavior: "smooth" }));
  document.body.append(top);
  const update = () => top.classList.toggle("show", window.scrollY > 400);
  window.addEventListener("scroll", update, { passive: true });
  update();

  document.addEventListener("keydown", (event) => {
    if (event.key !== "/" || event.target.closest("input, textarea, select, [contenteditable]")) return;
    const search = document.getElementById("search-q");
    if (search) {
      event.preventDefault();
      search.focus();
    } else if (!event.metaKey && !event.ctrlKey) {
      location.href = "/#search";
    }
  });
  if (location.hash === "#search") document.getElementById("search-q")?.focus();
})();

// <span class="counter" data-for="필드이름">이 있으면 같은 폼의 입력 글자 수를 보여 준다.
for (const counter of document.querySelectorAll(".counter[data-for]")) {
  const field = counter.closest("form")?.elements[counter.dataset.for];
  if (!field) continue;
  const update = () => {
    counter.textContent = field.maxLength > 0 ? `${field.value.length} / ${field.maxLength}자` : `${field.value.length}자`;
  };
  field.addEventListener("input", update);
  update();
}

// 메뉴·정렬에서 검은 선택 상자가 이전 페이지의 위치에서 지금 항목으로 미끄러져 온다.
// 페이지를 떠날 때 지금 선택된 링크 주소를 기억해 두고, 다음 페이지에서 그 자리부터 출발한다.
function slideIndicator(container, key) {
  const items = [...container.querySelectorAll(":scope > a")];
  const active = items.find((item) => item.classList.contains("active"));
  if (!active) return;

  const pill = el("span", { className: "indicator" });
  pill.setAttribute("aria-hidden", "true");
  container.prepend(pill);
  container.classList.add("has-indicator");

  const place = (item, animate) => {
    pill.classList.toggle("instant", !animate);
    pill.style.width = `${item.offsetWidth}px`;
    pill.style.height = `${item.offsetHeight}px`;
    pill.style.transform = `translate(${item.offsetLeft}px, ${item.offsetTop}px)`;
    for (const other of items) other.classList.toggle("on", other === item);
  };

  let from = null;
  try {
    from = items.find((item) => item.getAttribute("href") === sessionStorage.getItem(key));
  } catch {}
  place(from || active, false);
  if (from && from !== active) {
    pill.getBoundingClientRect(); // 시작 위치를 먼저 그린 뒤 움직이게 한다.
    requestAnimationFrame(() => place(active, true));
  }

  window.addEventListener("resize", () => place(active, false));
  // 폰트가 늦게 도착해 글자 폭이 바뀌면 크기를 다시 맞춘다. 미끄러지는 중이면 그 움직임을 이어 간다.
  document.fonts?.ready.then(() => place(active, true));
  window.addEventListener("pagehide", () => {
    try {
      sessionStorage.setItem(key, active.getAttribute("href"));
    } catch {}
  });
}

slideIndicator(document.querySelector(".site-header nav"), "slide-nav");
