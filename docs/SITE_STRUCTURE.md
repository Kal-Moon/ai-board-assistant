# AI 게시판 도우미 사이트 구조

2026-12-11 기준

## 한눈에 보기

AI 게시판 도우미는 Flask 한 서버가 화면 4개와 API 9개를 내주는 학습 질문 게시판이다. 게시판 데이터는 SQLite, 의미 검색용 벡터는 Chroma에 두고, AI 기능은 모두 tool 7개를 거쳐 동작한다.

- **화면 4개**: 게시글 목록, 게시글 상세, 글쓰기, AI 도우미. 로그인은 없고 글과 댓글에 작성자 이름을 직접 쓴다.
- **AI 기능 3갈래**: RAG 질문 답변(`/api/rag/ask`), Agent 실행(`/api/agent/run`), 게시글 요약(`/api/posts/<id>/summary`).
- **tool 7개**는 `tools.py`의 `call_tool()` 한 곳으로 실행된다. 웹 API, Agent, MCP 서버가 모두 이 함수를 거치므로 입력 검증과 호출 로그가 한 번만 구현돼 있다.
- **코드 규모**: Python 9개 파일과 `schema.sql` 약 2,700줄, 템플릿 8개, JS 5개와 CSS 1개.

아래 구조도에서 화살표는 "부른다"는 뜻이다.

```mermaid
flowchart TD
    browser["브라우저<br/>화면 4개 + JS"] --> routes["app.py · routes.py<br/>화면 4개, API 9개"]
    mcpc["MCP 클라이언트<br/>stdio로 연결"] --> mcp["mcp_server.py<br/>tool 목록·실행 전달"]
    routes --> agent["agent.py<br/>유형 분류, tool 반복"]
    routes --> tools
    routes --> db
    agent --> tools["tools.py<br/>tool 7개, 검증, 로그"]
    mcp --> tools
    tools --> db["db.py<br/>쿼리, 테이블 생성"]
    tools --> rag["rag.py<br/>chunk, 색인, 검색"]
    rag --> db
    rag --> llm["llm.py<br/>모델 호출 어댑터"]
    db --> sqlite[("SQLite<br/>app/board.db")]
    rag --> chroma[("Chroma<br/>app/chroma_data")]
    llm --> api[("모델 API<br/>OpenAI 형식")]
    style tools stroke-width:3px
```

화면 요청은 `routes.py`에서 시작해 `db.py`, `rag.py`, `tools.py`, `agent.py`로 나뉜다. RAG 질문과 색인은 `routes.py`가 `rag.py`를 바로 부르고, `llm.py`는 `rag.py`, `tools.py`, `agent.py`가 함께 쓴다. 강조된 `tools.py`가 웹, Agent, MCP의 공통 관문이다.

## 저장소 폴더 구조

저장소 맨 위는 `app/`(코드), `data/`(시드 데이터), `docs/`(문서) 세 폴더로 나뉜다. `app/` 안에는 하위 폴더 없이 기능마다 Python 파일이 하나씩 있다.

```
ai-board-assistant/
├── README.md          과제 템플릿 13개 항목
├── .env.example       환경 변수 예시 (복사해서 .env로 쓴다)
├── data/posts.json    시드 게시글 35개
├── docs/              PLAN.md, test_results.md, SITE_STRUCTURE.md, screenshots/
└── app/
    ├── app.py  config.py  db.py  schema.sql
    ├── routes.py  llm.py  rag.py  tools.py  agent.py
    ├── mcp_server.py  seed.py  run.command
    ├── templates/     HTML 8개
    ├── static/        JS 5개, style.css
    └── tests/         pytest 8개 파일
```

| 파일 | 줄 수 | 하는 일 |
| --- | --- | --- |
| `app.py` | 98 | Flask 앱 조립. 블루프린트 4개 등록, 세션 쿠키, 정적 파일 버전(`?v=`)과 1년 캐시, 공통 오류 처리 |
| `config.py` | 61 | 저장소 루트 `.env`를 읽어 경로, 모델, 임계값을 상수로 만든다 |
| `routes.py` | 262 | 화면 주소 4개와 API 9개. 블루프린트 `pages_bp`, `posts_bp`, `rag_bp`, `agent_bp` |
| `db.py` | 209 | SQLite 연결, 테이블 생성, 게시글·댓글·태그 쿼리 |
| `schema.sql` | 69 | 테이블 7개와 인덱스 |
| `llm.py` | 312 | 모델 호출 계층. OpenAI 형식 어댑터와 테스트용 fake 어댑터 |
| `rag.py` | 383 | chunk 분할, Chroma 색인, 검색, 출처 있는 답변. `python rag.py`로 색인을 만든다 |
| `tools.py` | 479 | tool 7개의 입력 스키마, 구현, 등록, 실행, 호출 로그 |
| `agent.py` | 711 | 요청 유형 분류, tool 호출 반복, 최종 답변, 실행 기록 |
| `mcp_server.py` | 63 | tool 7개를 MCP(stdio)로 노출 |
| `seed.py` | 74 | `data/posts.json`을 DB에 넣는다 |
| `run.command` | 58 | macOS 더블클릭 실행: 의존성, 시드, 색인, 서버, 브라우저 순서 |

실행하면 `app/` 안에 `board.db`, `chroma_data/`, `.secret_key`가 생긴다. 셋 다 `.gitignore`로 저장소에서 빠진다.

## 화면 구조

모든 화면은 `base.html`을 상속하고, 서버는 틀만 그린 뒤 화면의 JS가 `/api/`에서 데이터를 받아 채운다. 상단 메뉴는 게시글, 글쓰기, AI 도우미 세 개이며 선택된 메뉴 뒤로 검정 상자가 미끄러져 움직인다.

| 화면 | 주소 | 템플릿 / JS | 구성 요소 | 부르는 API |
| --- | --- | --- | --- | --- |
| 게시글 목록 | `/` | `list.html` / `list.js` | 검색창, 인기 태그 12개, 정렬(최신순·댓글순·조회순), 게시글 카드, 페이지 이동 | `GET /api/posts` |
| 게시글 상세 | `/posts/<id>` | `detail.html` / `detail.js` | 제목, 작성자, 작성일, 조회수, 읽는 시간, 태그, 본문, 링크 복사, AI 요약 상자, 댓글 목록과 댓글 폼(작성자, 내용) | `GET /api/posts/<id>`, `POST …/comments`, `POST …/summary` |
| 글쓰기 | `/write` | `write.html` / `write.js` | 제목, 작성자, 태그, 본문 입력, 임시 저장 표시, AI로 점검 버튼과 점검 결과(중복 위험, 비슷한 글, 추천 제목·태그) | `POST /api/posts`, `POST /api/agent/run` |
| AI 도우미 | `/assistant` | `assistant.html` / `assistant.js` | RAG·Agent 모드 선택, 질문 입력, 대상 게시글 ID(선택), 답변, 참고 게시글, Agent 실행 과정(사용 tool, 실패, 단계, 실행 로그 링크) | `POST /api/rag/ask`, `POST /api/agent/run` |
| 오류 | 없는 주소 | `error.html` | 상태 코드와 안내 문구 | 없음 |

### 공통 레이아웃 (`base.html`)

- `_icons.html`: 손으로 그린 SVG 아이콘 20개를 `<symbol>`로 한 번 넣어 두고 `icon('이름')`으로 쓴다.
- `_macros.html`: 템플릿의 `icon()` 매크로.
- 상단 헤더: 로고와 메뉴 3개.
- `main` 영역: 각 화면의 `content` 블록이 들어간다.
- 맨 아래에서 `api.js`를 먼저 불러오고, 화면별 JS는 `scripts` 블록으로 붙는다.

### 화면별 동작

- **목록**: 카드 어디를 눌러도 글로 간다. 태그만 따로 눌려 그 태그로 거른다. 카드에 마우스를 올리면 카드가 10px 떠오르고, 비워진 아래 자리를 검정 그림자가 채운다. `/` 키를 누르면 검색창으로 간다.
- **상세**: 같은 브라우저에서 처음 열 때만 조회수가 1 오른다. 본 글 번호를 세션 쿠키에 최대 200개 남긴다.
- **글쓰기**: 입력 중인 제목, 작성자, 태그, 본문을 브라우저 localStorage에 임시 저장한다. 글을 올리면 임시 저장을 지우고 상세 화면으로 간다.
- **AI 도우미**: RAG 모드는 근거 게시글과 유사도를, Agent 모드는 분류된 요청 유형, 사용한 tool, 단계별 기록을 함께 보여 준다.

## 주소와 API 구조

주소는 `routes.py`의 블루프린트 4개가 나눠 맡는다. 화면 주소는 HTML을, `/api/`로 시작하는 주소는 항상 JSON을 돌려준다. API는 읽기 3개와 쓰기·AI 실행 6개, 모두 9개다.

| 블루프린트   | Method | 주소                         | 하는 일                           | 입력                                                                      |
| ------- | ------ | -------------------------- | ------------------------------ | ----------------------------------------------------------------------- |
| `pages` | GET    | `/`                        | 게시글 목록 화면                      | `tag`                                                                   |
| `pages` | GET    | `/posts/<id>`              | 게시글 상세 화면, 조회수 증가              |                                                                         |
| `pages` | GET    | `/write`                   | 글쓰기 화면                         |                                                                         |
| `pages` | GET    | `/assistant`               | AI 도우미 화면                      |                                                                         |
| `posts` | GET    | `/api/posts`               | 게시글 목록                         | `q`, `tag`, `page`, `size`(1~100, 기본 20), `sort`(latest·comments·views) |
| `posts` | GET    | `/api/posts/<id>`          | 게시글 상세와 댓글 전체                  |                                                                         |
| `posts` | POST   | `/api/posts`               | 게시글 작성 후 색인                    | `title`(200자 이하), `body`, `author`(50자 이하), `tags`(최대 5개, 각 30자 이하)     |
| `posts` | POST   | `/api/posts/<id>/comments` | 댓글 작성 후 색인                     | `author`, `body`                                                        |
| `posts` | POST   | `/api/posts/<id>/summary`  | AI 요약(`summarize_thread` tool) |                                                                         |
| `rag`   | POST   | `/api/rag/ask`             | 게시판 근거로 답변                     | `question`(1000자 이하), `top_k`(1~10)                                     |
| `rag`   | POST   | `/api/rag/reindex`         | 색인 전체 다시 만들기                   |                                                                         |
| `agent` | POST   | `/api/agent/run`           | Agent 실행                       | `message`(2000자 이하), `context`(`post_id`, `draft_title`, `draft_body`)  |
| `agent` | GET    | `/api/agent/runs/<id>`     | Agent 실행 기록과 단계                |                                                                         |

### 오류 형식

API 오류는 모두 `{"error": {"code", "message"}}` 한 모양이다. 화면 주소의 오류는 `error.html`을 보여 준다.

| code | HTTP | 언제 |
| --- | --- | --- |
| `INVALID_INPUT` | 400 | 입력 값이 틀리거나 JSON이 아닐 때 |
| `NOT_FOUND` | 404 | 없는 게시글, 없는 주소 |
| `METHOD_NOT_ALLOWED` | 405 | 허용되지 않은 요청 방식 |
| `LLM_ERROR` | 502 | 모델 호출 실패, 모델이 형식에 맞지 않게 답함 |
| `INDEX_NOT_READY` | 503 | RAG 색인이 비어 있음 |
| `INTERNAL` | 500 | 예상하지 못한 서버 오류 |

## 요청 흐름

대표 요청 4개가 어떤 파일을 어떤 순서로 거치는지 정리했다. 공통으로, DB 연결은 요청마다 `routes.get_db()`가 열고 요청이 끝나면 `app.py`가 닫는다.

### 게시글 작성

1. `write.js`가 `POST /api/posts`로 제목, 본문, 작성자, 태그를 보낸다.
2. `routes.create_post`가 길이와 형식을 검사하고 `db.create_post`로 저장한다.
3. 임베딩 설정이 있으면 `rag.index_post`가 이 글의 chunk를 다시 만들어 Chroma에 넣는다. 색인이 실패해도 글은 저장되고 응답의 `indexed`만 `false`가 된다.
4. 화면은 새 글의 상세 주소로 이동한다. 댓글 작성도 같은 순서를 따른다.

### RAG 질문

1. `assistant.js`가 `POST /api/rag/ask`로 질문을 보낸다.
2. `rag.search_chunks`가 질문을 임베딩하고 Chroma에서 가까운 chunk 5개를 찾는다.
3. 유사도가 `RAG_MIN_SCORE`(0.37) 미만인 chunk를 빼고, 남은 것을 게시글 단위로 묶는다.
4. `rag.answer_question`이 묶은 자료를 `llm.chat`에 넘겨 JSON 답변을 받는다.
5. 출처는 모델 출력이 아니라 검색 결과에서 만든다. 모델이 고른 ID는 검색된 글 안에서만 인정한다.

### AI 요약 (상세 화면)

1. `detail.js`가 `POST /api/posts/<id>/summary`를 부른다.
2. `routes.summarize_post`가 `tools.call_tool("summarize_thread")`를 실행한다. 입력 검증과 `tool_logs` 기록은 여기서 한 번에 처리된다.
3. tool이 본문과 댓글을 읽고 `llm.chat_json`으로 요약과 핵심 3~5개를 받는다.

### Agent 실행 (AI 도우미, 글쓰기의 AI로 점검)

1. 화면이 `POST /api/agent/run`으로 요청과 `context`를 보낸다. 글쓰기 화면은 초안 제목과 본문을 `context`에 담는다.
2. `agent.run_agent`가 실행 기록(`agent_runs`)을 열고 `classify`로 요청 유형을 정한다.
3. 그 유형에 허용된 tool만 모델에 보여 주고, 최대 6번 tool 호출을 반복한다. 호출은 모두 `tools.call_tool`을 거친다.
4. 실행 기록으로 최종 답변을 만들고, 단계마다 `agent_steps`에 남긴다.
5. 응답의 `run_id`로 `GET /api/agent/runs/<id>`에서 전체 기록을 다시 볼 수 있다.

## 데이터 구조

데이터는 두 곳에 저장된다. 게시판 내용과 로그는 SQLite(`app/board.db`) 테이블 7개에, 의미 검색용 벡터는 Chroma(`app/chroma_data/`)에 들어 간다. Chroma 내용은 SQLite에서 언제든 다시 만들 수 있다.

### SQLite 테이블

| 테이블 | 주요 열 | 쓰임 |
| --- | --- | --- |
| `posts` | `id`, `title`, `body`, `author`, `created_at`, `view_count` | 게시글. `view_count`는 `db.py`가 시작할 때 없으면 추가한다 |
| `comments` | `post_id`, `author`, `body`, `created_at` | 댓글. 게시글이 지워지면 함께 지워진다 |
| `tags` | `name`(대소문자 무시, 중복 불가) | 태그 이름 |
| `post_tags` | `post_id`, `tag_id` | 게시글과 태그 연결 |
| `tool_logs` | `run_id`, `caller`(api·agent·mcp), `tool`, `args_json`, `ok`, `error_code`, `duration_ms` | tool 호출 기록 전부 |
| `agent_runs` | `request`, `context_json`, `intent`, `status`, `final_json`, 모델 이름 | Agent 실행 한 번 |
| `agent_steps` | `run_id`, `step_no`, `kind`, `tool`, `args_json`, `result_json`, `ok` | Agent 실행의 단계별 기록 |

인덱스는 `EXPLAIN QUERY PLAN`으로 전체 스캔이나 임시 정렬이 나온 곳에만 두었다.

- `idx_posts_created`: 최신순 정렬
- `idx_posts_views`: 조회순 정렬
- `idx_comments_post`: 글별 댓글 수
- `idx_post_tags_tag`: 태그 필터와 인기 태그

댓글순 정렬만 댓글 수를 그때그때 세서 임시로 정렬한다. 게시글 35개 규모에서는 문제가 없다.

### Chroma 색인

- 게시글 하나는 본문 문서와 댓글 묶음 문서로 나뉘고, 각각 500자 단위에 80자 겹침으로 chunk가 된다.
- chunk 아이디는 `post-<글 ID>-<body|comments>-<번호>`이다. 각 chunk 앞에 `[제목] … [태그] …` 머리말을 붙인다.
- 컬렉션 이름에 임베딩 모델 이름이 들어간다(예: `posts-text-embedding-3-small`). 모델을 바꿔도 벡터가 섞이지 않는다.
- 시드 글 35개를 색인하면 chunk는 86개다.

### 시드 데이터

`data/posts.json`에 게시글 35개와 댓글 100개가 있다. 주제는 운영체제, 네트워크, 알고리즘, DB, 협업이고, 중복 탐지를 시험하려고 주제가 겹치는 글도 넣었다. `seed.py`는 세 가지로 실행된다.

- `uv run python seed.py`: 글이 없을 때만 넣는다.
- `--if-empty`: 글이 있으면 그냥 끝난다.
- `--reset`: 지우고 다시 넣는다.

## AI 구조

AI 기능은 아래에서 위로 `llm.py` → `rag.py` → `tools.py` → `agent.py` 네 층으로 쌓여 있다. 위 층은 바로 아래 층의 함수만 부른다. 모델 제공자와 모델 이름을 아는 것은 `llm.py`뿐이다.

### `llm.py`: 모델 호출

- 공개 함수는 `chat()`, `chat_json()`, `embed()`, `parse_json()`이다.
- 어댑터는 두 개다. `openai`는 Chat Completions 형식이라 base URL만 바꾸면 같은 형식의 다른 제공자에도 쓴다. `fake`는 테스트용으로, 미리 넣어 둔 응답을 돌려주고 글자 2-gram 해시로 임베딩을 만든다.
- 모델이 JSON 모드를 지원하지 않으면 프롬프트 지시만으로 다시 요청한다. `chat_json()`은 JSON을 못 읽으면 한 번 더 시도한다.
- 모든 실패는 `LLMError` 하나로 바뀌고, API에서는 `LLM_ERROR`(502)가 된다.

### `rag.py`: 색인과 질문 답변

- 파일 안 구역은 chunk 분할, 게시글→chunk, embedding, Chroma 저장소, 색인, 검색, 질문 답변, 명령줄 실행 순서다.
- Chroma를 직접 다루는 함수는 `store_*`(`store_count`, `store_add`, `store_query`, `store_reset`, `store_delete`)뿐이다.
- 색인이 비어 있으면 `IndexNotReady`를 던지고, API에서는 `INDEX_NOT_READY`(503)가 된다.

### `tools.py`: tool 7개

| tool | 하는 일 | 쓰는 것 |
| --- | --- | --- |
| `search_posts` | 키워드, 태그, 작성일 범위로 게시글 검색 | DB |
| `get_post` | 게시글 본문과 댓글 전체 | DB |
| `rag_search` | 문장과 의미가 비슷한 게시글 | Chroma |
| `detect_duplicate` | 초안과 비슷한 글, 중복 위험(high ≥ 0.55, medium ≥ 0.40, 그 아래 low) | Chroma |
| `suggest_tags` | 기존 태그를 우선해 태그 추천 | DB, 모델 |
| `summarize_thread` | 본문과 댓글 흐름 요약, 핵심 3~5개 | DB, 모델 |
| `create_post_draft` | 주제로 제목, 본문 개요, 태그 초안 | DB, 모델 |

- 입력은 Pydantic 모델로 검증한다. 같은 모델에서 LLM과 MCP에 넘길 JSON Schema도 만든다.
- `call_tool()`은 예외를 밖으로 던지지 않고 항상 `{"ok": true, "data"}` 또는 `{"ok": false, "error"}`를 돌려준다.
- 모든 호출은 호출자(`api`, `agent`, `mcp`)와 함께 `tool_logs`에 남는다.

### `agent.py`: 요청 유형 6개

| 유형 | 쓸 수 있는 tool | 모델이 tool을 안 부르면 실행할 기본 tool |
| --- | --- | --- |
| 게시판 질문 답변 (`qa`) | `rag_search`, `search_posts`, `get_post` | `rag_search` |
| 중복 글 확인 (`duplicate_check`) | `detect_duplicate`, `get_post`, `suggest_tags` | `detect_duplicate` |
| 글쓰기 보조 (`writing_help`) | `suggest_tags`, `create_post_draft`, `detect_duplicate` | `suggest_tags` |
| 댓글 요약 (`comment_summary`) | `summarize_thread`, `get_post`, `search_posts`, `rag_search` | `summarize_thread`(글 ID가 있을 때) |
| 운영자 보조 (`moderation`) | `get_post`, `search_posts`, `rag_search` | `get_post`(글 ID가 있을 때), 없으면 이번 주 `search_posts` |
| 주간 리포트 (`weekly_report`) | `search_posts`, `get_post` | 이번 주 `search_posts` |

- 분류 결과를 읽지 못하면 `qa`로 처리한다.
- 반복은 최대 6번(`AGENT_MAX_STEPS`)이다. 같은 인자로 다시 부르거나 한 tool을 3번 넘게 부르면 막고, 막힌 호출만 2라운드 연속 나오면 멈춘다.
- 최종 답변의 관련 글, 중복 위험, 태그는 모델 출력보다 실행 기록을 우선한다. tool 결과에 없던 게시글 ID는 버린다.

### `mcp_server.py`: MCP 서버

`uv run python mcp_server.py`로 stdio 서버를 띄운다. tool 목록과 실행은 `tools.py`의 `tool_definitions()`와 `call_tool()`에 그대로 넘긴다. SQLite 연결은 만든 스레드에서만 쓸 수 있어 호출마다 새로 연다.

## 프론트엔드 구조

프레임워크 없이 Jinja 템플릿, 순수 JS, CSS 한 파일로 만들었다. 공통 함수는 `api.js` 한 곳에 모여 있고, 화면별 JS는 그 함수를 불러 화면을 그린다.

### `api.js` 공통 함수

| 함수 | 하는 일 |
| --- | --- |
| `api(path, options)` | JSON API 호출. 실패하면 서버 오류 메시지를 담은 Error를 던진다 |
| `el(tag, props, children)` | DOM 요소 만들기 |
| `icon(name)` | `_icons.html`의 SVG 아이콘 참조 |
| `tagLink`, `postLink` | 태그 링크, 게시글 링크 |
| `formatDate`, `relativeTime`, `timeTag` | 날짜 표시. "3분 전"처럼 상대 시간으로 보여 주고 마우스를 올리면 정확한 시각 |
| `showMessage`, `toast` | 오류 문구, 화면 아래에서 올라오는 알림 |
| `setLabel` | 버튼 문구 바꾸기("점검 중…" 등) |
| `slideIndicator(container, key)` | 상단 메뉴·정렬에서 선택 상자가 미끄러져 움직이게 한다. 직전 위치를 sessionStorage에 남겨 페이지를 옮겨도 이어진다 |

그 밖에 맨 위로 버튼과 `/` 키로 검색창 열기도 `api.js`에 있다.

### 디자인 규칙 (`style.css`, 380줄)

- **색**: 흑백만 쓴다. 글자와 강조 `#111`, 배경 `#efefed`, 카드 흰색, 채움 `#f1f1f0`·`#e3e3e1`, 흐린 글자 `#707070`.
- **모서리**: 많이 둥글다. 카드 32px, 중간 24px·18px, 버튼과 태그는 알약 모양(999px).
- **테두리 없음**: 구분은 배경 색 차이와 아주 옅은 그림자로만 한다.
- **글꼴**: 나눔스퀘어라운드 400·700·800.
- **아이콘**: 이모지 없이 손으로 그린 선 아이콘 20개.
- **움직임**: 모든 전환은 같은 곡선(`cubic-bezier(0.22, 1, 0.36, 1)`)을 쓴다. 시스템에서 움직임 줄이기를 켜 두면 모두 거의 즉시 끝난다.
- **페이지 이동**: 본문은 움직이지 않고 스크롤바 자리를 항상 비워 둬서, 화면을 옮겨도 내용이 흔들리지 않는다. 요약·AI 답변처럼 나중에 나타나는 부분만 살짝 떠오른다.
- **검정 버튼**: 마우스를 올리면 1px 떠오르고, 그림자는 버튼 아래에만 생긴다.
- **캐시**: 정적 파일 주소에 수정 시각(`?v=`)이 붙어 1년 캐시해도 고치면 바로 새 파일을 받는다.

## 설정, 실행, 테스트

실행에 꼭 필요한 설정은 `LLM_API_KEY` 하나다. 설정은 저장소 루트의 `.env`에 두고 `config.py`가 읽는다.

### 실행 순서

```bash
cp .env.example .env            # LLM_API_KEY 입력
cd app
uv sync                         # 의존성 설치
uv run python seed.py           # DB 생성 + 게시글 35개
uv run python rag.py            # RAG 색인 (최초 1회, 임베딩 API 호출)
uv run flask --app app run      # http://127.0.0.1:5000
```

macOS에서는 `app/run.command`를 더블클릭하면 위 과정을 차례로 실행한다. 비어 있는 5000~5020번 포트를 골라 서버를 띄우고 브라우저를 연다. 색인을 못 만들어도 게시판 기능은 그대로 동작한다.

### 환경 변수

| 이름 | 기본값 | 뜻 |
| --- | --- | --- |
| `LLM_API_KEY` | (필수) | 모델 API 키 |
| `LLM_BASE_URL` | `https://api.openai.com/v1` | 제공자 주소 |
| `CHAT_MODEL` | (없음) | 채팅 모델. Agent는 tool calling을 지원하는 모델이 필요하다 |
| `EMBEDDING_MODEL` | (없음) | 임베딩 모델. 바꾸면 `python rag.py`로 다시 색인한다 |
| `EMBEDDING_API_KEY`, `EMBEDDING_BASE_URL` | LLM 값과 같음 | 임베딩만 다른 제공자를 쓸 때 |
| `LLM_JSON_MODE` | `on` | JSON 모드 요청 여부 |
| `RAG_TOP_K` | 5 | 검색할 chunk 수 |
| `RAG_MIN_SCORE` | 0.37 | 근거로 인정할 최소 유사도 |
| `DUP_HIGH_SCORE`, `DUP_MEDIUM_SCORE` | 0.55, 0.40 | 중복 위험 기준 |
| `CHUNK_SIZE`, `CHUNK_OVERLAP` | 500, 80 | chunk 길이와 겹침(글자 수) |
| `AGENT_MAX_STEPS` | 6 | Agent tool 호출 반복 한도 |
| `DATABASE_PATH`, `CHROMA_PATH` | `board.db`, `chroma_data` | 저장 위치(`app/` 기준) |
| `SECRET_KEY` | (자동 생성) | 세션 쿠키 서명. 비우면 `app/.secret_key`를 만든다 |
| `SESSION_COOKIE_SECURE` | `off` | HTTPS로 서비스할 때 `on` |

### 테스트

`cd app && uv run pytest`로 127개가 돈다. 모든 테스트는 fake 어댑터와 임시 DB를 쓰므로 API 키 없이 약 2초 안에 끝난다.

| 파일 | 테스트 수 | 다루는 것 |
| --- | --- | --- |
| `test_agent_guards.py` | 28 | 반복 제한, 중복 호출 차단, 기본 tool 강제, 실패 반영 |
| `test_tools.py` | 29 | tool 7개의 입력 검증, 오류 코드, 호출 로그 |
| `test_posts_api.py` | 28 | 게시글·댓글 API, 검색, 정렬, 조회수 |
| `test_rag.py` | 16 | 색인, 검색, 근거 부족 처리, 출처 거르기 |
| `test_llm.py` | 13 | 어댑터 변환, JSON 파싱 |
| `test_chunker.py` | 11 | chunk 분할과 겹침 |
| `test_mcp_server.py` | 2 | MCP tool 목록과 호출 |

합계 127개(`uv run pytest --collect-only`로 확인).

## 최근 바뀐 점과 한계

2026년 12월 작업으로 로그인을 빼고 파일 구조를 단순하게 바꿨다.

| 바뀐 점 | 내용 |
| --- | --- |
| 로그인 제거 | 회원가입, 로그인, 마이페이지, 북마크, 즐겨찾기 태그, CSRF, 글·댓글 수정과 삭제를 버렸다. `users`, `bookmarks`, `favorite_tags` 테이블도 없앴다 |
| 작성자 직접 입력 | 글쓰기와 댓글 폼에 작성자 칸(1~50자)을 넣었다 |
| 파일 구조 단순화 | `agent/`, `llm/`, `rag/`, `routes/`, `seed/`, `tools/` 폴더 6개를 기능당 파일 하나로 합쳤다. 동작은 그대로고, 명령어는 `python seed.py`, `python rag.py`가 됐다 |
| 디자인 | 카드는 떠오른 자리를 검정으로 채우고, 검정 버튼 그림자는 아래로만 생긴다. 페이지를 옮겨도 화면이 흔들리지 않는다 |
| 정리 | 안 쓰는 아이콘 11개와 CSS 약 60줄을 지웠다. 테스트는 145개에서 127개가 됐다(로그인 테스트 삭제) |

### 한계

- **작성자 확인 없음**: 누구나 아무 이름으로 글을 쓸 수 있고, 올린 글과 댓글은 고치거나 지울 수 없다. 운영하려면 계정 기능과 요청 제한이 필요하다.
- **임계값 고정**: 유사도 기준(0.37, 0.40, 0.55)은 현재 임베딩 모델과 글 35개에 맞춘 값이다. 글이 늘거나 모델을 바꾸면 다시 맞춰야 한다.
- **Agent 비용**: 한 번 실행에 모델을 여러 번 부른다(분류, tool 반복, 최종 답변).
- **긴 파일**: 파일을 합치면서 `agent.py` 711줄, `tools.py` 479줄로 길어졌다. 파일 안은 `# --- 구역 ---` 주석으로 나뉜다.
- **예전 문서**: `docs/PLAN.md`는 처음 계획이라 예전 폴더 구조가 적혀 있다.
