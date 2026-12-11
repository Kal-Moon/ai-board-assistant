# AI 게시판 도우미 기획서

작은 게시판 웹앱 위에 RAG, MCP, Agent 기능을 붙이는 1주 과제의 구현 기획이다.
게시판 자체는 단순하게 두고, 게시글 데이터가 검색, 도구 호출, 에이전트 판단에 어떻게 쓰이는지 설명할 수 있게 만드는 것이 목표다.

## 목차

1. [확정 사항과 미정 사항](#1-확정-사항과-미정-사항)
2. [기술 선택](#2-기술-선택)
3. [전체 구조](#3-전체-구조)
4. [폴더 구조](#4-폴더-구조)
5. [데이터 저장소](#5-데이터-저장소)
6. [Seed 데이터](#6-seed-데이터)
7. [웹 화면](#7-웹-화면)
8. [API 명세](#8-api-명세)
9. [RAG 설계](#9-rag-설계)
10. [MCP tool 설계](#10-mcp-tool-설계)
11. [Agent 설계](#11-agent-설계)
12. [통합 시나리오](#12-통합-시나리오)
13. [환경 변수와 실행 방법](#13-환경-변수와-실행-방법)
14. [테스트 계획](#14-테스트-계획)
15. [일정과 체크리스트](#15-일정과-체크리스트)
16. [README 목차](#16-readme-목차)
17. [위험 요소와 대응](#17-위험-요소와-대응)

---

## 1. 확정 사항과 미정 사항

### 1.1 확정

| 항목 | 결정 | 반영된 곳 |
|---|---|---|
| LLM API 설정 | `.env`에서만 관리한다. 필수 값은 `LLM_API_KEY` 하나이고, base URL과 API 형식은 환경 변수로 바꾼다 | 3.1, 13.1 |
| 모델 | 계속 바꿀 예정이다. 코드 수정 없이 환경 변수만 바꿔서 교체한다 | 3.1, 9.4, 13.1 |
| DB | SQLite (게시판 데이터와 로그) | 5.1, 5.3 |
| Vector Store | Chroma (로컬 파일 저장) | 5.2, 9.4 |
| 레포 | 이 폴더(`AI_계시판`)에서 로컬로 시작하고, 나중에 팀 레포에 브랜치를 만들어 연결한다 | 1.3 |

### 1.2 미정

| 항목 | 상태 | 영향받는 곳 |
|---|---|---|
| 진행 방식 | 미정 (뼈대만 받고 핵심은 직접 구현할지, 전체 구현 후 설명을 받을지) | 일정 |
| 팀 레포 URL, 브랜치 이름 | 미정 | git 설정 |
| 처음 사용할 모델과 API 제공자 | 구현 시작 시 정한다. 이후에도 바꿀 수 있다 | `.env` |

### 1.3 레포 연결 절차 (예정)

1. 구현을 시작할 때 이 폴더에서 `git init`을 하고 로컬에서 커밋한다.
2. 팀 레포가 만들어지면 `git remote add origin <팀 레포 URL>`로 연결한다.
3. 팀 레포의 기본 브랜치를 받아 온 뒤, 그 위에 개인 브랜치를 만들고 로컬 작업을 올린다.
4. 최종 제출물은 팀 레포 URL이다.

### 1.4 과제 조건

- 회원가입과 로그인은 만들지 않는다. 작성자는 입력받은 문자열을 그대로 쓴다.
- 새로운 웹 프레임워크를 배우지 않는다. 프런트는 빌드 도구 없이 HTML, CSS, JS로 작성한다.

---

## 2. 기술 선택

| 영역 | 선택 | 이유 |
|---|---|---|
| Frontend | HTML + CSS + JavaScript(fetch) | 빌드 없이 Flask가 그대로 서빙 |
| Backend | Flask (Python 3.13) | 과제 권장 스택 |
| DB | SQLite | 설치 불필요, 로컬에 이미 있음 |
| Vector Store | Chroma (`PersistentClient`) | 로컬 폴더에 저장되고 서버를 따로 띄울 필요가 없음 |
| LLM / Embedding | 환경 변수로 지정한 API (3.1) | 제공자와 모델을 코드 수정 없이 교체 |
| 입력 검증 | pydantic | tool 입력 스키마를 그대로 MCP와 Agent에 재사용 |
| MCP | 공식 `mcp` Python SDK (FastMCP, stdio) | 실제 MCP 서버로 동작 확인 가능 |
| Agent | 직접 작성한 tool-calling 루프 | 반복 제한, 중복 호출 방지를 직접 구현해야 함 |
| 패키지 관리 | uv | 로컬에 설치되어 있음 |
| 테스트 | pytest | tool 검증과 Agent 가드 테스트 |

Chroma에는 embedding을 **직접 만들어서 넣는다**. Chroma의 기본 embedding 함수에 맡기지 않는다. embedding 생성이 과제의 필수 구현 항목이고, 어떤 모델로 만들었는지 직접 제어해야 모델을 바꿀 수 있기 때문이다.

Chroma 호출은 `rag/store.py`에만 둔다. 다른 코드는 이 파일의 함수만 사용한다.

---

## 3. 전체 구조

```
브라우저 (HTML/JS)
   │ fetch
   ▼
Flask 라우트
   ├─ /api/posts ...        → db.py (SQLite)
   ├─ /api/rag/ask          → rag/ask.py
   └─ /api/agent/run        → agent/runner.py
                                   │
                                   ▼
                          tools/registry.py   ← mcp_server.py (stdio)
                          (검증, 실행, 로그)
                                   │
                 ┌─────────────────┼─────────────────┐
                 ▼                 ▼                 ▼
              db.py            rag/store.py        llm/
            (SQLite)            (Chroma)      (채팅, 임베딩 호출)
```

핵심 원칙은 두 가지다.

**tool 구현을 `tools/registry.py` 한 곳에 둔다.**

- Agent는 registry를 직접 호출한다.
- MCP 서버는 같은 registry를 감싸서 외부에 노출한다.
- 입력 검증, 오류 응답 형식, 호출 로그가 registry에만 있으므로 두 경로의 동작이 같다.

**LLM 호출을 `llm/` 한 곳에 둔다.**

- RAG, tool, Agent는 `llm.chat()`과 `llm.embed()`만 호출한다.
- 제공자, base URL, API 형식, 모델명은 `llm/` 밖의 코드가 알지 못한다.

### 3.1 LLM 호출 계층 (`llm/`)

#### 설정 원칙

- LLM 관련 설정은 전부 `.env`에 있다. 코드에 키, URL, 모델명을 쓰지 않는다.
- 필수 값은 `LLM_API_KEY` 하나다. 나머지는 `.env.example`에 기본값이 채워져 있어 키만 넣으면 동작한다.
- 제공자를 바꿀 때는 `LLM_BASE_URL`을, 요청 형식이 다른 API로 바꿀 때는 `LLM_API_FORMAT`을, 모델을 바꿀 때는 `CHAT_MODEL`을 바꾼다.

#### 공통 인터페이스

```
chat(messages, tools=None, json_mode=False) -> LLMReply
    LLMReply.text        # 답변 문자열
    LLMReply.tool_calls  # [ToolCall(id, name, args)], 없으면 빈 목록

embed(texts) -> list[list[float]]
```

- `messages`와 `tools`는 프로젝트 내부 형식 하나로 통일한다. 형식별 변환은 어댑터가 한다.
- Agent 루프와 RAG 코드는 `LLMReply`만 보므로 API 형식이 바뀌어도 수정할 필요가 없다.

#### API 형식 어댑터

| `LLM_API_FORMAT` | 대상 | 구현 시점 |
|---|---|---|
| `openai` (기본) | Chat Completions 형식을 따르는 API. `LLM_BASE_URL`만 바꾸면 같은 형식을 쓰는 다른 제공자나 로컬 서버에도 연결된다 | Day 2 |
| `anthropic` | Messages API 형식 | 필요해질 때 |
| `fake` | 정해진 응답을 돌려주는 테스트용 어댑터 | Day 2 |

새 형식을 추가할 때는 `llm/adapters/`에 파일 하나를 만들고 등록만 하면 된다. 어댑터가 구현할 것은 요청 변환, 응답을 `LLMReply`로 변환, 오류를 `LLMError`로 변환하는 세 가지다.

#### 임베딩 설정 분리

채팅 API 제공자가 임베딩을 제공하지 않을 수 있다. 그래서 임베딩용 설정을 따로 둘 수 있게 한다.

- `EMBEDDING_API_KEY`, `EMBEDDING_BASE_URL`, `EMBEDDING_API_FORMAT`을 지정하면 임베딩 호출에만 쓴다.
- 지정하지 않으면 `LLM_*` 값을 그대로 쓴다.

#### 모델을 자주 바꾸는 것에 대한 대비

| 상황 | 처리 |
|---|---|
| 채팅 모델 변경 | `CHAT_MODEL`만 바꾼다. 재색인이 필요 없다 |
| 임베딩 모델 변경 | 기존 벡터와 호환되지 않는다. 모델별로 Chroma 컬렉션을 따로 쓰고(9.4), 새 모델로 색인을 다시 만든다. 유사도 임계값도 다시 확인한다(9.5) |
| 모델이 JSON 모드를 지원하지 않음 | `LLM_JSON_MODE=off`로 두면 프롬프트 지시만으로 JSON을 받고, 응답 문자열에서 JSON 부분을 찾아 파싱한다 |
| 모델이 tool calling을 지원하지 않음 | Agent를 실행할 수 없다. `/api/agent/run`이 `LLM_ERROR`와 함께 이유를 알려준다. RAG 질문은 영향이 없다 |
| 어떤 모델로 나온 결과인지 추적 | `agent_runs`에 사용한 모델명을 저장하고, 테스트 결과 파일에도 모델명을 적는다 |

---

## 4. 폴더 구조

```
AI_계시판/
├── PLAN.md                    # 이 문서
├── README.md                  # 최종 제출 문서
├── pyproject.toml
├── .env.example
├── .gitignore                 # .env, *.db, chroma_data/, __pycache__ 등
├── app.py                     # Flask 앱 생성, 라우트 등록
├── config.py                  # 환경 변수 로딩
├── db.py                      # SQLite 연결, 공통 쿼리 함수
├── schema.sql
├── llm/
│   ├── __init__.py            # chat(), embed() 공개 함수, 어댑터 선택
│   ├── types.py               # LLMReply, ToolCall, LLMError
│   └── adapters/
│       ├── openai_format.py   # Chat Completions 형식
│       ├── anthropic_format.py  # 필요해질 때 추가
│       └── fake.py            # 테스트용
├── routes/
│   ├── pages.py               # HTML 화면 4개
│   ├── posts.py               # 게시글, 댓글 API
│   ├── rag.py                 # /api/rag/*
│   └── agent.py               # /api/agent/*
├── rag/
│   ├── documents.py           # 게시글 → RAG 문서 변환
│   ├── chunker.py             # chunk 분할
│   ├── embedder.py            # embedding 생성 (배치)
│   ├── store.py               # Chroma 컬렉션 접근, 저장, 검색, 삭제
│   ├── indexer.py             # 전체 색인, 게시글 단위 재색인
│   └── ask.py                 # 검색 → context 구성 → 답변 생성
├── tools/
│   ├── registry.py            # tool 등록, 검증, 실행, 로그
│   ├── schemas.py             # pydantic 입력 스키마
│   ├── errors.py              # ToolError, 오류 코드
│   ├── search_posts.py
│   ├── get_post.py
│   ├── detect_duplicate.py
│   ├── suggest_tags.py
│   ├── summarize_thread.py
│   ├── create_post_draft.py
│   └── rag_search.py          # Agent용 RAG 검색 tool
├── mcp_server.py              # FastMCP 서버 (registry 래핑)
├── agent/
│   ├── classifier.py          # 요청 유형 분류
│   ├── runner.py              # 실행 루프, 가드
│   ├── prompts.py             # 유형별 시스템 프롬프트
│   └── logs.py                # agent_runs, agent_steps 기록
├── seed/
│   ├── posts.json             # 게시글 35개 내외
│   └── seed.py                # DB 초기화 + 데이터 입력
├── scripts/
│   ├── build_index.py         # 전체 색인
│   ├── check_scores.py        # 유사도 점수 분포 확인 (임계값 조정용)
│   ├── mcp_client_demo.py     # MCP 서버에 붙어 tool 호출 시연
│   └── run_test_questions.py  # 테스트 질문 5개 실행, 결과 저장
├── templates/
│   ├── base.html
│   ├── list.html
│   ├── detail.html
│   ├── write.html
│   └── assistant.html
├── static/
│   ├── style.css
│   ├── api.js                 # fetch 공통 함수
│   ├── list.js
│   ├── detail.js
│   ├── write.js
│   └── assistant.js
├── tests/
│   ├── test_posts_api.py
│   ├── test_chunker.py
│   ├── test_tools.py
│   └── test_agent_guards.py
├── docs/
│   └── test_results.md        # 테스트 질문 실행 결과
├── board.db                   # 실행 시 생성 (커밋하지 않음)
└── chroma_data/               # 실행 시 생성 (커밋하지 않음)
```

---

## 5. 데이터 저장소

저장소는 두 개다. 게시판 데이터와 로그는 SQLite에, chunk와 embedding은 Chroma에 둔다.

### 5.1 게시판 테이블 (SQLite)

```sql
CREATE TABLE posts (
  id         INTEGER PRIMARY KEY AUTOINCREMENT,
  title      TEXT NOT NULL,
  body       TEXT NOT NULL,
  author     TEXT NOT NULL,
  created_at TEXT NOT NULL            -- ISO 8601, 예: 2026-12-05T09:30:00
);

CREATE TABLE comments (
  id         INTEGER PRIMARY KEY AUTOINCREMENT,
  post_id    INTEGER NOT NULL REFERENCES posts(id) ON DELETE CASCADE,
  author     TEXT NOT NULL,
  body       TEXT NOT NULL,
  created_at TEXT NOT NULL
);

CREATE TABLE tags (
  id   INTEGER PRIMARY KEY AUTOINCREMENT,
  name TEXT NOT NULL UNIQUE
);

CREATE TABLE post_tags (
  post_id INTEGER NOT NULL REFERENCES posts(id) ON DELETE CASCADE,
  tag_id  INTEGER NOT NULL REFERENCES tags(id),
  PRIMARY KEY (post_id, tag_id)
);
```

### 5.2 RAG 저장소 (Chroma)

`chromadb.PersistentClient(path=CHROMA_PATH)`로 로컬 폴더에 저장한다.

| 항목 | 값 |
|---|---|
| 컬렉션 이름 | `posts_<임베딩 모델명을 정리한 문자열>`. 임베딩 모델마다 컬렉션이 따로 생긴다 |
| 거리 함수 | cosine |
| 컬렉션 메타데이터 | `embedding_model`, `chunk_size`, `chunk_overlap` |

chunk 하나가 Chroma의 항목 하나다.

| 필드 | 내용 | 예시 |
|---|---|---|
| `id` | `post-<post_id>-<chunk_type>-<chunk_index>` | `post-7-body-0` |
| `embedding` | 직접 만든 벡터 | |
| `document` | chunk 본문 (접두어 포함) | `[제목] ... [태그] ... 본문` |
| `metadata.post_id` | 게시글 ID (정수) | `7` |
| `metadata.chunk_type` | `body` 또는 `comments` | `body` |
| `metadata.chunk_index` | 게시글 안에서의 순서 | `0` |
| `metadata.title` | 게시글 제목 | |
| `metadata.tags` | 쉼표로 이은 태그 문자열 | `OS,thread` |
| `metadata.created_at` | 게시글 작성일 | |

- Chroma 메타데이터에는 문자열, 숫자, 불리언만 넣을 수 있어서 태그는 문자열로 합쳐서 저장한다.
- 게시글의 chunk를 지울 때는 `where={"post_id": <id>}` 조건으로 삭제한다.
- 게시글 원문은 SQLite가 기준이다. Chroma는 언제든 `build_index.py`로 다시 만들 수 있다.

### 5.3 로그 테이블 (SQLite)

```sql
CREATE TABLE tool_logs (
  id            INTEGER PRIMARY KEY AUTOINCREMENT,
  run_id        INTEGER,              -- Agent 실행 중이면 agent_runs.id
  caller        TEXT NOT NULL,        -- 'agent', 'mcp', 'api', 'test'
  tool          TEXT NOT NULL,
  args_json     TEXT NOT NULL,
  ok            INTEGER NOT NULL,     -- 1 성공, 0 실패
  error_code    TEXT,
  error_message TEXT,
  duration_ms   INTEGER NOT NULL,
  created_at    TEXT NOT NULL
);

CREATE TABLE agent_runs (
  id              INTEGER PRIMARY KEY AUTOINCREMENT,
  request         TEXT NOT NULL,
  context_json    TEXT,               -- 초안, post_id 등
  intent          TEXT,
  status          TEXT NOT NULL,      -- 'running', 'done', 'max_steps', 'error'
  final_json      TEXT,
  chat_model      TEXT,               -- 실행에 사용한 채팅 모델
  embedding_model TEXT,               -- 실행에 사용한 임베딩 모델
  created_at      TEXT NOT NULL,
  finished_at     TEXT
);

CREATE TABLE agent_steps (
  id          INTEGER PRIMARY KEY AUTOINCREMENT,
  run_id      INTEGER NOT NULL REFERENCES agent_runs(id),
  step_no     INTEGER NOT NULL,
  kind        TEXT NOT NULL,          -- 'classify', 'tool_call', 'blocked', 'final'
  tool        TEXT,
  args_json   TEXT,
  result_json TEXT,
  ok          INTEGER,
  created_at  TEXT NOT NULL
);
```

### 5.4 API 응답에서의 게시글 형태

테이블은 나뉘어 있지만 API는 과제 예시와 같은 형태로 합쳐서 내려준다.

```json
{
  "id": 12,
  "title": "RAG에서 chunk size는 어떻게 정하나요?",
  "body": "문서를 나눌 때 chunk size와 overlap 기준이 궁금합니다.",
  "author": "student01",
  "tags": ["RAG", "embedding", "chunking"],
  "comments": [
    {
      "id": 31,
      "author": "student02",
      "body": "문서 종류에 따라 다르지만 overlap을 조금 두면 맥락 보존에 도움이 됩니다.",
      "created_at": "2026-12-05T10:00:00"
    }
  ],
  "created_at": "2026-12-05T09:30:00"
}
```

---

## 6. Seed 데이터

`seed/posts.json`에 35개 내외를 작성하고 `seed/seed.py`로 입력한다.

### 6.1 주제 분포

| 주제 | 개수 | 예시 제목 |
|---|---|---|
| 운영체제 | 8 | 프로세스와 스레드 차이, 문맥 교환 비용, 가상 메모리, 데드락 |
| 네트워크 | 6 | TCP 3-way handshake, HTTP와 HTTPS, 소켓 프로그래밍 |
| 알고리즘 스터디 | 7 | DP 점화식 세우는 법, BFS와 DFS 선택 기준, 이분 탐색 경계 |
| RAG / LLM | 6 | chunk size 정하기, embedding 모델 선택, 프롬프트 작성 |
| 정글 학습 Q&A | 4 | 학습 시간 관리, 코어타임 활용, 질문하는 방법 |
| 프로젝트 회고 | 4 | 팀 프로젝트 회고, 협업 도구, 코드 리뷰 경험 |

### 6.2 시연을 위해 일부러 넣는 데이터

| 데이터 | 개수 | 용도 |
|---|---|---|
| 내용이 비슷한 글 묶음 (프로세스/스레드, 문맥 교환 등) | 3~4쌍 | 중복 탐지, 통합 시나리오 |
| 본문이 긴 글 (1,500자 이상) | 3~4개 | chunk 분할 확인 |
| 댓글이 5개 이상인 글 | 5개 이상 | 댓글 요약 |
| 댓글에서 의견이 충돌하는 글 | 1~2개 | 운영자 보조 |
| 댓글이 없는 글 | 3~4개 | 예외 처리 확인 |
| 작성일을 최근 3주에 분산 | 전체 | 기간 검색, 주간 리포트 |

게시판에 없는 주제(예: 요리, 여행)는 일부러 넣지 않는다. "근거 부족" 응답을 시연할 때 쓴다.

---

## 7. 웹 화면

| 경로 | 화면 | 주요 요소 |
|---|---|---|
| `/` | 게시글 목록 | 제목, 작성자, 태그, 작성일. 태그 클릭 시 필터, 키워드 검색 |
| `/posts/<id>` | 게시글 상세 | 본문, 태그, 댓글 목록, 댓글 작성 폼, "AI 요약" 버튼과 결과 영역 |
| `/write` | 게시글 작성 | 제목, 본문, 태그, 작성자 입력. "AI로 점검" 버튼과 제안 패널, "저장" 버튼 |
| `/assistant` | AI 도우미 | 질문 입력창, 모드 선택(RAG 질문 / Agent 요청), 답변 영역, 참고 게시글 목록, 사용한 tool 목록 |

화면별 동작:

- **목록**: `GET /api/posts` 결과를 테이블로 그린다. 제목을 누르면 상세로 이동한다.
- **상세**: "AI 요약"을 누르면 `POST /api/posts/<id>/summary`를 호출하고, 로딩 표시 후 요약을 보여준다.
- **작성**: "AI로 점검"을 누르면 제안 패널에 중복 가능성, 관련 글, 추천 제목, 추천 태그가 나온다. 추천 제목과 태그 옆의 "적용" 버튼을 누르면 입력란에 반영된다.
- **AI 도우미**: 참고 게시글은 제목과 ID를 링크로 보여준다. Agent 모드에서는 실행 단계(어떤 tool을 어떤 순서로 호출했는지)를 접을 수 있는 영역에 보여준다.

모든 AI 호출 버튼은 요청 중 비활성화하고, 실패하면 오류 메시지를 화면에 표시한다.

---

## 8. API 명세

### 8.1 목록

| Method | Path | 역할 | 과제 필수 |
|---|---|---|---|
| GET | `/api/posts` | 게시글 목록 조회 | O |
| GET | `/api/posts/<id>` | 게시글 상세 조회 | O |
| POST | `/api/posts` | 게시글 작성 | O |
| POST | `/api/posts/<id>/comments` | 댓글 작성 | O |
| POST | `/api/rag/ask` | 게시판 데이터 기반 질문 답변 | O |
| POST | `/api/agent/run` | 자연어 요청으로 Agent 실행 | O |
| POST | `/api/posts/<id>/summary` | 게시글과 댓글 요약 | 추가 |
| POST | `/api/rag/reindex` | 전체 재색인 | 추가 |
| GET | `/api/agent/runs/<run_id>` | Agent 실행 로그 조회 | 추가 |

### 8.2 공통 오류 형식

```json
{ "error": { "code": "INVALID_INPUT", "message": "title은 비어 있을 수 없습니다." } }
```

| HTTP 상태 | code | 상황 |
|---|---|---|
| 400 | `INVALID_INPUT` | 필수 값 누락, 형식 오류 |
| 404 | `NOT_FOUND` | 없는 게시글 ID |
| 502 | `LLM_ERROR` | LLM API 호출 실패, 모델이 필요한 기능을 지원하지 않음 |
| 503 | `INDEX_NOT_READY` | 현재 임베딩 모델의 색인이 비어 있음 (재색인 필요) |
| 500 | `INTERNAL` | 그 외 |

### 8.3 게시글

`GET /api/posts?q=스레드&tag=OS&page=1&size=20`

```json
{
  "items": [
    { "id": 3, "title": "...", "author": "student01", "tags": ["OS"], "comment_count": 4, "created_at": "..." }
  ],
  "total": 35, "page": 1, "size": 20
}
```

`POST /api/posts`

```json
{ "title": "문맥 교환 비용이 헷갈립니다", "body": "...", "author": "junwoo", "tags": ["OS", "thread"] }
```

- 검증: `title` 1~200자, `body` 1자 이상, `author` 1~50자, `tags` 최대 5개.
- 저장 후 해당 게시글을 바로 색인한다. 색인이 실패해도 게시글 저장은 성공으로 처리하고 응답에 `indexed: false`를 넣는다.
- 응답: `201`과 5.4 형태의 게시글.

`POST /api/posts/<id>/comments`

```json
{ "author": "student02", "body": "PCB 저장 비용도 같이 보세요." }
```

- 저장 후 해당 게시글의 chunk를 다시 만든다.

### 8.4 RAG

`POST /api/rag/ask`

```json
{ "question": "프로세스와 스레드의 차이가 뭔가요?", "top_k": 5 }
```

```json
{
  "answer": "프로세스는 ... [게시글 3] ... 스레드는 ... [게시글 7]",
  "sources": [
    { "post_id": 3, "title": "프로세스와 스레드 차이 정리", "score": 0.62 },
    { "post_id": 7, "title": "문맥 교환 비용 질문", "score": 0.55 }
  ],
  "insufficient": false
}
```

근거가 부족한 경우:

```json
{
  "answer": "게시판에서 관련 내용을 충분히 찾지 못했습니다. 새 글로 질문해 보세요.",
  "sources": [],
  "insufficient": true
}
```

### 8.5 Agent

`POST /api/agent/run`

```json
{
  "message": "이 질문을 게시판에 올려도 될까요?",
  "context": {
    "draft_title": "",
    "draft_body": "프로세스와 스레드 차이를 공부했는데 문맥 교환 비용이 아직 헷갈립니다.",
    "post_id": null
  }
}
```

- `context`는 선택 값이다. 작성 화면에서는 초안을, 상세 화면에서는 `post_id`를 넣는다.

```json
{
  "run_id": 17,
  "intent": "duplicate_check",
  "answer": "비슷한 글이 이미 있습니다. ...",
  "result": {
    "duplicate_risk": "high",
    "recommendation": "comment_on_existing",
    "related_posts": [ { "post_id": 7, "title": "문맥 교환 비용 질문", "score": 0.71 } ],
    "improved_title": "프로세스와 스레드의 문맥 교환 비용 차이가 궁금합니다",
    "suggested_tags": ["OS", "process", "thread", "context-switch"]
  },
  "tools_used": ["detect_duplicate", "get_post", "suggest_tags"],
  "failures": [],
  "steps": [
    { "step": 1, "kind": "classify", "intent": "duplicate_check" },
    { "step": 2, "kind": "tool_call", "tool": "detect_duplicate", "ok": true },
    { "step": 3, "kind": "tool_call", "tool": "get_post", "ok": true },
    { "step": 4, "kind": "tool_call", "tool": "suggest_tags", "ok": true },
    { "step": 5, "kind": "final" }
  ],
  "model": "<CHAT_MODEL 값>"
}
```

`result`의 필드는 요청 유형마다 다르다(11.6 참고). `answer`, `tools_used`, `failures`, `steps`, `model`은 모든 유형에 공통이다.

---

## 9. RAG 설계

### 9.1 흐름

```
[색인]  게시글 → 문서 변환 → chunk 분할 → embedding → Chroma 컬렉션에 저장
[질의]  질문 → embedding → Chroma에서 top-k 검색 → 게시글 단위로 묶기
        → 근거 충분한지 판단 → context 구성 → LLM 답변 → 출처와 함께 반환
```

### 9.2 문서 변환 (`rag/documents.py`)

게시글 하나를 두 종류의 문서로 만든다.

| 종류 | 내용 |
|---|---|
| `body` | 제목, 태그, 본문 |
| `comments` | 댓글을 `작성자: 내용` 형태로 이어 붙인 것. 댓글이 없으면 만들지 않는다 |

본문과 댓글을 나누는 이유는 "댓글에서 나온 답"과 "질문 본문"이 서로 다른 내용이라 한 chunk에 섞이면 검색 정확도가 떨어지기 때문이다.

### 9.3 Chunk 분할 (`rag/chunker.py`)

| 항목 | 초기값 | 비고 |
|---|---|---|
| chunk 크기 | 500자 | 글자 수 기준 |
| overlap | 80자 | 앞 chunk의 끝부분을 다음 chunk 앞에 포함 |
| 분할 기준 | 문단(`\n\n`) → 문장 → 글자 수 순 | 문장 중간에서 끊기지 않게 한다 |
| 접두어 | `[제목] ... [태그] ...` | 모든 chunk 앞에 붙여 맥락을 유지한다 |

500자 이하의 본문은 chunk 하나로 둔다. 이 값들은 초기값이고, 테스트 질문으로 검색 결과를 보면서 조정한 뒤 README에 비교 결과를 적는다.

### 9.4 Embedding과 저장 (`rag/embedder.py`, `rag/store.py`)

- 여러 chunk를 한 번의 `llm.embed()` 호출로 묶어서 embedding한다.
- 만든 벡터를 5.2의 형태로 Chroma 컬렉션에 넣는다.
- 컬렉션은 cosine 거리로 만든다. Chroma는 거리(`distance`)를 돌려주므로 `score = 1 - distance`로 바꿔서 유사도로 쓴다.

임베딩 모델 교체 처리:

- 컬렉션 이름에 임베딩 모델명이 들어가므로, `EMBEDDING_MODEL`을 바꾸면 자동으로 다른 컬렉션을 보게 된다. 서로 다른 모델의 벡터가 한 컬렉션에 섞이지 않는다.
- 새 모델의 컬렉션이 비어 있으면 검색 API가 `INDEX_NOT_READY`를 반환하고, `build_index.py`나 `POST /api/rag/reindex`를 실행하라고 안내한다.
- 이전 모델로 돌아가면 그 모델의 컬렉션이 남아 있어 바로 쓸 수 있다. 단, 그 사이에 추가된 글은 빠져 있으므로 재색인하는 것이 안전하다.

### 9.5 검색과 근거 판단 (`rag/ask.py`)

1. 질문을 embedding한다.
2. Chroma에 `query_embeddings`로 질의해 상위 `top_k`(기본 5)개 chunk를 받는다.
3. 같은 게시글의 chunk를 묶고, 게시글 점수는 그 게시글 chunk 중 최고 점수로 한다.
4. 최고 점수가 `RAG_MIN_SCORE` 미만이면 LLM을 호출하지 않고 `insufficient: true`로 답한다.
5. 임계값 이상인 chunk만 context에 넣는다.

`RAG_MIN_SCORE`의 초기값은 0.3이다. 이 값은 임베딩 모델에 따라 크게 달라지므로 고정값으로 믿지 않는다.

- `scripts/check_scores.py`가 "관련 있는 질문"과 "무관한 질문" 목록을 검색해 최고 점수를 표로 출력한다.
- 임베딩 모델을 바꿀 때마다 이 스크립트를 돌려 두 그룹 사이의 값으로 임계값을 다시 정한다.
- 모델별로 정한 값을 README에 기록한다.

### 9.6 답변 생성

context 형식:

```
[게시글 3] 제목: 프로세스와 스레드 차이 정리 (태그: OS, process)
(본문) ...

[게시글 7] 제목: 문맥 교환 비용 질문
(댓글) student02: ...
```

시스템 프롬프트 요지:

- 주어진 context 안의 내용만으로 답한다.
- 사용한 근거는 `[게시글 ID]` 형태로 문장 끝에 표시한다.
- context로 답할 수 없으면 근거가 부족하다고 답한다.

`sources`는 LLM 출력에서 뽑지 않고 **검색 결과에서 직접 만든다**. LLM이 없는 게시글 ID를 지어내도 출처 목록에는 영향이 없다. 채팅 모델을 바꿔도 출처 목록의 정확성은 유지된다.

### 9.7 색인 동기화 (`rag/indexer.py`)

| 시점 | 동작 |
|---|---|
| `scripts/build_index.py` 실행 | 현재 임베딩 모델의 컬렉션을 비우고 전체 재생성 |
| 게시글 작성 | 해당 게시글 색인 |
| 댓글 작성 | 해당 게시글 chunk 삭제 후 재생성 |
| `POST /api/rag/reindex` | 전체 재색인 |

---

## 10. MCP tool 설계

### 10.1 tool 목록

과제 요구는 3개 이상이다. 6개를 모두 구현하되 우선순위 1을 먼저 끝낸다.

| 우선순위 | Tool | 역할 | 구현 방식 |
|---|---|---|---|
| 1 | `search_posts` | 키워드, 태그, 기간으로 검색 | SQL `LIKE`와 조건 조합 |
| 1 | `get_post` | ID로 본문과 댓글 조회 | SQL |
| 1 | `detect_duplicate` | 새 글과 유사한 기존 글 탐지 | Chroma 벡터 검색 |
| 1 | `suggest_tags` | 제목과 본문으로 태그 추천 | LLM + 기존 태그 목록 |
| 2 | `summarize_thread` | 게시글과 댓글 요약 | LLM |
| 2 | `create_post_draft` | 제목, 본문 구조, 태그 초안 생성 | LLM |
| 내부 | `rag_search` | 의미 기반 게시글 검색 | 9장의 검색 부분 재사용 |

`rag_search`는 Agent가 RAG 검색을 다른 tool과 같은 방식으로 호출하도록 registry에 함께 등록한다.

### 10.2 입력과 출력

| Tool | 입력 | 출력 |
|---|---|---|
| `search_posts` | `keyword?` (1~100자), `tags?` (최대 5개), `date_from?`, `date_to?` (YYYY-MM-DD), `limit` (1~20, 기본 10). 조건이 하나도 없으면 오류 | `posts: [{post_id, title, author, tags, created_at, snippet}]`, `count` |
| `get_post` | `post_id` (양의 정수) | `post` (5.4 형태) |
| `detect_duplicate` | `title?`, `body` (10자 이상), `top_k` (1~10, 기본 5) | `candidates: [{post_id, title, score}]`, `max_score`, `level` (`high`/`medium`/`low`) |
| `suggest_tags` | `title?`, `body` (10자 이상), `max_tags` (1~5, 기본 4) | `tags: [..]`, `existing: [..]` (기존 태그와 겹치는 것) |
| `summarize_thread` | `post_id` | `summary`, `key_points: [..]`, `comment_count` |
| `create_post_draft` | `topic` (5자 이상), `notes?` | `title`, `body_outline: [..]`, `tags: [..]` |
| `rag_search` | `query` (2자 이상), `top_k` (1~10, 기본 5) | `results: [{post_id, title, score, excerpt}]` |

`detect_duplicate`의 `level` 기준은 환경 변수 `DUP_HIGH_SCORE`(초기값 0.70)와 `DUP_MEDIUM_SCORE`(초기값 0.50)로 둔다. `RAG_MIN_SCORE`와 마찬가지로 임베딩 모델을 바꾸면 `check_scores.py`로 seed 데이터의 유사 글 쌍 점수를 확인하고 조정한다.

### 10.3 응답 형식

성공:

```json
{ "ok": true, "tool": "get_post", "data": { "post": { "...": "..." } } }
```

실패:

```json
{
  "ok": false,
  "tool": "get_post",
  "error": { "code": "NOT_FOUND", "message": "게시글 999를 찾을 수 없습니다." }
}
```

| 오류 코드 | 상황 |
|---|---|
| `UNKNOWN_TOOL` | 등록되지 않은 tool 이름 |
| `INVALID_INPUT` | 스키마 검증 실패. `message`에 어떤 필드가 왜 틀렸는지 적는다 |
| `NOT_FOUND` | 없는 게시글 ID |
| `LLM_ERROR` | LLM 호출 실패 또는 응답 파싱 실패 |
| `INDEX_NOT_READY` | 현재 임베딩 모델의 색인이 비어 있음 |
| `INTERNAL` | 그 외 예외 |

tool은 예외를 밖으로 던지지 않고 항상 위 형식으로 반환한다. Agent가 실패 이유를 읽고 다음 행동을 정할 수 있어야 하기 때문이다.

### 10.4 registry 동작 (`tools/registry.py`)

`call_tool(name, args, caller, run_id=None)` 하나로 모든 호출을 처리한다.

1. 이름으로 tool을 찾는다. 없으면 `UNKNOWN_TOOL`.
2. pydantic 스키마로 `args`를 검증한다. 실패하면 `INVALID_INPUT`.
3. 실행 시간을 재면서 tool 함수를 실행한다.
4. 예외를 오류 코드로 변환한다.
5. 성공과 실패 모두 `tool_logs`에 기록한다.
6. 응답을 반환한다.

Agent에 넘길 tool 정의(JSON Schema)도 같은 pydantic 스키마에서 생성한다. 이 정의는 프로젝트 내부 형식이고, API 형식에 맞게 바꾸는 일은 `llm/` 어댑터가 한다.

### 10.5 MCP 서버 (`mcp_server.py`)

- FastMCP로 stdio 서버를 만들고, 각 tool 함수가 `call_tool(..., caller="mcp")`를 호출하게 한다.
- `scripts/mcp_client_demo.py`가 서버를 자식 프로세스로 띄워 아래를 순서대로 실행하고 요청과 응답을 출력한다.
  1. tool 목록 조회
  2. `search_posts` 정상 호출
  3. `get_post` 정상 호출
  4. `get_post`에 없는 ID (`NOT_FOUND`)
  5. `search_posts`에 잘못된 날짜 형식 (`INVALID_INPUT`)
- 실행 후 `tool_logs`의 최근 기록을 출력해 로그가 남는 것을 보여준다.

---

## 11. Agent 설계

### 11.1 처리 흐름

```
요청 수신
  → agent_runs 기록 시작 (사용 모델명 포함)
  → 유형 분류 (LLM, JSON 출력)
  → 유형별 프롬프트와 허용 tool 선택
  → 루프 (최대 MAX_STEPS회)
       LLM이 tool 호출을 요청하면
         → 가드 검사 (중복 호출, 횟수 상한)
         → registry로 실행
         → 결과 또는 오류를 LLM에 전달
       LLM이 최종 답변을 내면 종료
  → 최종 답변 구성 (tools_used, failures 포함)
  → agent_runs, agent_steps 저장
```

Agent는 `llm.chat()`이 돌려주는 `LLMReply`만 사용한다. API 형식이나 모델이 바뀌어도 이 루프는 수정하지 않는다.

### 11.2 요청 유형

과제 요구는 4가지 이상이다. 앞의 4개를 필수로 하고 나머지 2개는 시간이 남으면 추가한다.

| 구분 | intent | 예시 | 허용 tool |
|---|---|---|---|
| 필수 | `qa` | "프로세스와 스레드 차이를 설명한 글을 찾아줘" | `rag_search`, `search_posts`, `get_post` |
| 필수 | `duplicate_check` | "이 질문을 새 글로 올려도 될까?" | `detect_duplicate`, `get_post`, `suggest_tags` |
| 필수 | `writing_help` | "제목과 태그를 추천해줘" | `suggest_tags`, `create_post_draft`, `detect_duplicate` |
| 필수 | `comment_summary` | "이 게시글 댓글 흐름을 정리해줘" | `get_post`, `summarize_thread`, `search_posts` |
| 선택 | `moderation` | "논쟁이 심한 댓글이 있는지 봐줘" | `search_posts`, `get_post` |
| 선택 | `weekly_report` | "이번 주 많이 나온 주제를 알려줘" | `search_posts`, `get_post` |

유형별로 tool을 제한하는 이유는 LLM이 관계없는 tool을 고르는 일을 줄이고, 동작을 예측하기 쉽게 하기 위해서다. 모델을 바꿨을 때 동작 차이를 줄이는 효과도 있다.

### 11.3 유형 분류 (`agent/classifier.py`)

- LLM에 요청 문장과 `context` 유무(초안이 있는지, `post_id`가 있는지)를 주고 `{"intent": "...", "reason": "..."}` JSON을 받는다.
- 응답이 목록에 없는 값이거나 파싱에 실패하면 `qa`로 처리한다.
- 분류 결과는 `agent_steps`에 `kind='classify'`로 남긴다.

### 11.4 과제 요구사항별 구현

| 요구사항 | 구현 |
|---|---|
| 요청 유형 분류 | 11.3 |
| tool 최소 1회 호출 | LLM이 tool 없이 답하려 하면 "tool을 먼저 사용하라"는 메시지를 한 번 넣는다. 그래도 호출하지 않으면 유형별 기본 tool(`qa`는 `rag_search`, `duplicate_check`는 `detect_duplicate` 등)을 코드에서 직접 실행한다 |
| 최대 반복 횟수 | `AGENT_MAX_STEPS`(기본 6). 초과하면 tool 없이 "지금까지의 결과로 답하라"고 한 번 더 호출하고 `status='max_steps'`로 기록한다 |
| 같은 tool 무한 반복 방지 | (1) 같은 `(tool, 정규화한 args)` 조합은 다시 실행하지 않고 "이미 호출했다"는 결과를 돌려준다. (2) tool 하나당 최대 3회까지만 허용한다. 차단은 `kind='blocked'`로 기록한다 |
| tool 실패 반영 | 실패한 호출을 `failures: [{tool, code, message}]`에 모은다. 최종 답변 프롬프트에 실패 목록을 넣어 답변 본문에서 언급하게 하고, 응답 JSON에도 그대로 넣는다 |
| 사용한 tool 목록 | 성공한 호출의 tool 이름을 순서대로 `tools_used`에 넣는다. LLM 출력이 아니라 실행 기록에서 만든다 |
| 실행 과정 로그 | `agent_runs`와 `agent_steps`에 저장하고 `GET /api/agent/runs/<run_id>`로 조회한다 |

가드와 `tools_used`, `failures`는 모두 코드에서 처리한다. 모델의 성능이나 성향에 의존하지 않으므로 모델을 바꿔도 과제 요구사항은 그대로 충족된다.

### 11.5 실행 루프 의사코드

```
run = start_run(message, context, chat_model, embedding_model)
intent = classify(message, context)
tools = ALLOWED_TOOLS[intent]
messages = [system_prompt(intent), user_message(message, context)]
seen, counts, used, failures = set(), {}, [], []
nudged = False

for step in 1..MAX_STEPS:
    reply = llm.chat(messages, tools)

    if reply.tool_calls가 비어 있음:
        if used가 비어 있고 not nudged:
            messages += "tool을 먼저 사용하세요"; nudged = True; continue
        if used가 비어 있음:
            DEFAULT_TOOL[intent]를 직접 실행하고 결과를 messages에 추가; continue
        break

    for call in reply.tool_calls:
        key = (call.name, normalize(call.args))
        if key in seen or counts[call.name] >= 3:
            결과 = "차단됨: 이미 호출했거나 횟수 초과"; log_blocked(); continue
        seen.add(key); counts[call.name] += 1
        result = call_tool(call.name, call.args, caller="agent", run_id=run.id)
        log_step(result)
        if result.ok: used.append(call.name)
        else:         failures.append(...)
        messages += tool_result(result)
else:
    status = "max_steps"

final = llm.chat(messages + 최종 답변 지시(유형별 JSON 형식, failures), json_mode=True)
finish_run(final, used, failures, status)
```

### 11.6 유형별 `result` 필드

| intent | `result` 필드 |
|---|---|
| `qa` | `related_posts: [{post_id, title, score}]` |
| `duplicate_check` | `duplicate_risk`, `recommendation` (`new_post`/`comment_on_existing`), `related_posts`, `improved_title`, `suggested_tags` |
| `writing_help` | `improved_title`, `suggested_tags`, `body_outline?` |
| `comment_summary` | `post_id`, `summary`, `key_points` |
| `moderation` | `flagged: [{post_id, comment_id, reason}]` |
| `weekly_report` | `period`, `top_tags: [{tag, count}]`, `highlights: [{post_id, title}]` |

최종 답변은 JSON으로 받고, 파싱에 실패하면 한 번 재시도한다. 그래도 실패하면 `answer`에 원문을 넣고 `result`는 실행 기록에서 채울 수 있는 값(`related_posts` 등)만 채운다.

---

## 12. 통합 시나리오

### 12.1 흐름

| 단계 | 사용자 / 시스템 | 동작 |
|---|---|---|
| 1 | 사용자 | `/write`에서 본문에 질문 초안을 입력한다 |
| 2 | 사용자 | "AI로 점검" 버튼을 누른다 |
| 3 | 프런트 | `POST /api/agent/run`에 `message`와 `context.draft_title`, `context.draft_body`를 보낸다 |
| 4 | Agent | 유형을 `duplicate_check`로 분류한다 |
| 5 | Agent | `detect_duplicate`로 유사 게시글을 찾는다 |
| 6 | Agent | 상위 1~2개 게시글을 `get_post`로 가져와 본문과 댓글을 확인한다 |
| 7 | Agent | `suggest_tags`로 태그를 추천받는다 |
| 8 | Agent | 중복 가능성, 제안, 개선된 제목, 추천 태그를 정리해 반환한다 |
| 9 | 프런트 | 제안 패널에 결과를 표시한다 |
| 10 | 사용자 | "적용"으로 제목과 태그를 반영하고 "저장"하거나, 관련 글 링크로 이동해 댓글을 단다 |

### 12.2 예시 입력

```
프로세스와 스레드 차이를 공부했는데 문맥 교환 비용이 아직 헷갈립니다.
이 질문을 게시판에 올려도 될까요?
```

### 12.3 제안 패널에 표시할 내용

| 항목 | 출처 |
|---|---|
| 중복 가능성 (높음/보통/낮음)과 이유 | `result.duplicate_risk`, `answer` |
| 관련 게시글 목록 (링크, 유사도) | `result.related_posts` |
| 새 글 작성 또는 기존 글 댓글 작성 제안 | `result.recommendation` |
| 개선된 제목 + "적용" 버튼 | `result.improved_title` |
| 추천 태그 + "적용" 버튼 | `result.suggested_tags` |
| 사용한 tool 목록 | `tools_used` |
| 실패한 tool과 이유 (있을 때만) | `failures` |

### 12.4 시연용 두 번째 입력

중복 가능성이 낮은 경우도 보여주기 위해, 게시판에 없는 주제의 초안을 하나 더 준비한다. 이때는 `recommendation`이 `new_post`로 나와야 한다.

---

## 13. 환경 변수와 실행 방법

### 13.1 `.env.example`

LLM 연결:

| 변수 | 기본값 | 설명 |
|---|---|---|
| `LLM_API_KEY` | 없음 (**필수**) | API 키. `.env`는 커밋하지 않는다 |
| `LLM_BASE_URL` | `https://api.openai.com/v1` | API 주소. 제공자를 바꿀 때 수정한다 |
| `LLM_API_FORMAT` | `openai` | 요청과 응답 형식. `openai`, `anthropic`, `fake` |
| `CHAT_MODEL` | `.env.example`에 채워 둠 | 답변, 분류, 요약에 쓰는 채팅 모델. 자유롭게 바꾼다 |
| `LLM_JSON_MODE` | `on` | 모델이 JSON 모드를 지원하지 않으면 `off` |

임베딩 연결:

| 변수 | 기본값 | 설명 |
|---|---|---|
| `EMBEDDING_MODEL` | `.env.example`에 채워 둠 | 임베딩 모델. 바꾸면 재색인이 필요하다 |
| `EMBEDDING_API_KEY` | `LLM_API_KEY` 값 | 임베딩을 다른 제공자에서 쓸 때만 지정 |
| `EMBEDDING_BASE_URL` | `LLM_BASE_URL` 값 | 위와 같음 |
| `EMBEDDING_API_FORMAT` | `LLM_API_FORMAT` 값 | 위와 같음 |

저장소:

| 변수 | 기본값 | 설명 |
|---|---|---|
| `DATABASE_PATH` | `board.db` | SQLite 파일 경로 |
| `CHROMA_PATH` | `chroma_data` | Chroma 저장 폴더 |

RAG와 Agent 조정값:

| 변수 | 기본값 | 설명 |
|---|---|---|
| `RAG_TOP_K` | `5` | 검색할 chunk 수 |
| `RAG_MIN_SCORE` | `0.3` | 근거 부족 판단 임계값. 임베딩 모델별로 조정 |
| `DUP_HIGH_SCORE` | `0.70` | 중복 가능성 "높음" 기준. 임베딩 모델별로 조정 |
| `DUP_MEDIUM_SCORE` | `0.50` | 중복 가능성 "보통" 기준. 임베딩 모델별로 조정 |
| `CHUNK_SIZE` | `500` | chunk 글자 수 |
| `CHUNK_OVERLAP` | `80` | overlap 글자 수 |
| `AGENT_MAX_STEPS` | `6` | Agent 최대 반복 횟수 |

변경 예시:

| 하고 싶은 것 | 바꿀 변수 |
|---|---|
| 같은 제공자에서 채팅 모델만 변경 | `CHAT_MODEL` |
| Chat Completions 형식을 쓰는 다른 제공자나 로컬 서버로 변경 | `LLM_BASE_URL`, `LLM_API_KEY`, `CHAT_MODEL` |
| 형식이 다른 API로 변경 | `LLM_API_FORMAT`, `LLM_BASE_URL`, `LLM_API_KEY`, `CHAT_MODEL` |
| 채팅 제공자에 임베딩이 없음 | `EMBEDDING_*` 세 개를 임베딩 제공자 값으로 지정 |
| 임베딩 모델 변경 | `EMBEDDING_MODEL` 변경 → `build_index.py` → `check_scores.py`로 임계값 확인 |

### 13.2 실행 순서 (예정)

```bash
uv sync                               # 의존성 설치
cp .env.example .env                  # LLM_API_KEY 입력
uv run python seed/seed.py            # DB 생성 + seed 입력
uv run python -m rag.build_index     # RAG 색인 (Chroma)
uv run flask --app app run --debug    # http://127.0.0.1:5000
```

확인용:

```bash
uv run pytest
```

### 13.3 의존성 (예정)

`flask`, `chromadb`, `openai`, `pydantic`, `mcp`, `python-dotenv`, `pytest`

- `openai` 패키지는 `openai` 형식 어댑터에서만 쓰고, `base_url`을 환경 변수에서 받는다.
- 다른 형식 어댑터를 추가할 때 필요한 패키지는 그때 추가한다.

---

## 14. 테스트 계획

### 14.1 테스트 질문 5개 (README 제출용)

`scripts/run_test_questions.py`가 실행하고 결과를 `docs/test_results.md`에 저장한다. 결과 파일 맨 위에 실행에 사용한 `CHAT_MODEL`과 `EMBEDDING_MODEL`을 적는다. 모델을 바꿔서 다시 돌리면 모델별 결과를 비교할 수 있다.

| 번호 | 경로 | 질문 | 확인할 것 |
|---|---|---|---|
| 1 | `/api/rag/ask` | "프로세스와 스레드의 차이가 뭔가요?" | 관련 게시글이 출처로 나오고 답변에 `[게시글 ID]`가 있다 |
| 2 | `/api/rag/ask` | "김치찌개 맛있게 끓이는 법 알려줘" | `insufficient: true`, 출처가 비어 있다 |
| 3 | `/api/agent/run` | 12.2의 예시 입력 (초안 포함) | `duplicate_check`, tool 3개 사용, 중복 가능성 높음 |
| 4 | `/api/agent/run` | "DP 점화식 세우는 게 어렵다는 글을 쓰려는데 제목과 태그를 추천해줘" | `writing_help`, 제목과 태그가 나온다 |
| 5 | `/api/agent/run` | "이 게시글 댓글 흐름을 정리해줘" (`post_id` 포함) | `comment_summary`, 요약과 핵심 포인트가 나온다 |

실패 처리 시연용으로 하나를 더 준비한다: 없는 `post_id`로 댓글 요약을 요청하면 `failures`에 `NOT_FOUND`가 들어가고 답변에 실패 이유가 언급되어야 한다.

### 14.2 자동 테스트 (pytest)

실제 API를 호출하지 않도록 `LLM_API_FORMAT=fake`로 실행한다. `fake` 어댑터는 정해진 채팅 응답과, 텍스트에서 계산한 고정 벡터를 돌려준다. SQLite와 Chroma는 테스트마다 임시 폴더를 쓴다.

| 파일 | 내용 |
|---|---|
| `test_posts_api.py` | 목록, 상세, 작성, 댓글, 검증 오류(400), 없는 ID(404) |
| `test_chunker.py` | 짧은 글은 1개, 긴 글은 여러 개, overlap 포함 여부, 접두어 포함 여부 |
| `test_tools.py` | tool별 정상 호출, `INVALID_INPUT`, `NOT_FOUND`, `UNKNOWN_TOOL`, 호출 후 `tool_logs` 기록 여부 |
| `test_agent_guards.py` | 최대 반복 초과 시 종료, 같은 호출 차단, tool 실패가 `failures`에 반영, tool 미호출 시 기본 tool 실행 |

---

## 15. 일정과 체크리스트

### Day 1: 게시판 웹앱

- [ ] `git init`, `pyproject.toml`, `.gitignore`, `.env.example` 작성
- [ ] 의존성 설치 확인 (특히 `chromadb`가 Python 3.13에서 설치되는지)
- [ ] `schema.sql`, `db.py` 작성
- [ ] `seed/posts.json` 35개 작성, `seed/seed.py` 작성
- [ ] 게시글, 댓글 API 4개 구현
- [ ] 목록, 상세, 작성 화면 구현
- [ ] `test_posts_api.py` 통과

완료 기준: 브라우저에서 목록 조회, 상세 조회, 글 작성, 댓글 작성이 된다.

### Day 2: LLM 연결과 RAG 준비

- [ ] `config.py`에 LLM, 임베딩 환경 변수 로딩 (임베딩 값이 없으면 LLM 값 사용)
- [ ] `llm/types.py`, `llm/__init__.py` 작성
- [ ] `openai` 형식 어댑터, `fake` 어댑터 작성
- [ ] 실제 키로 `chat()`, `embed()` 호출 확인
- [ ] `rag/documents.py`, `rag/chunker.py` 구현
- [ ] `rag/embedder.py`, `rag/store.py`(Chroma), `rag/indexer.py` 구현
- [ ] `scripts/build_index.py` 실행해 chunk 수 확인
- [ ] `test_chunker.py` 통과

완료 기준: 색인 스크립트가 게시글 수와 chunk 수를 출력하고 Chroma 컬렉션의 항목 수가 일치한다. `CHAT_MODEL`을 바꿔도 코드 수정 없이 호출된다.

### Day 3: RAG 질의응답

- [ ] 검색 함수 구현
- [ ] `scripts/check_scores.py` 작성, 점수 분포 확인
- [ ] `RAG_MIN_SCORE` 조정
- [ ] `rag/ask.py`, `POST /api/rag/ask` 구현
- [ ] AI 도우미 화면 구현 (질문, 답변, 참고 게시글)
- [ ] 게시글, 댓글 작성 시 재색인 연결
- [ ] 색인이 비어 있을 때 `INDEX_NOT_READY` 응답 확인

완료 기준: 관련 질문에는 출처 있는 답변이, 무관한 질문에는 근거 부족 응답이 나온다.

### Day 4: MCP tool

- [ ] `tools/errors.py`, `tools/schemas.py`, `tools/registry.py` 구현
- [ ] 우선순위 1 tool 4개 구현
- [ ] `DUP_HIGH_SCORE`, `DUP_MEDIUM_SCORE` 조정
- [ ] 우선순위 2 tool 2개, `rag_search` 구현
- [ ] `mcp_server.py`, `scripts/mcp_client_demo.py` 작성
- [ ] 상세 화면 "AI 요약" 버튼 연결
- [ ] `test_tools.py` 통과

완료 기준: 데모 스크립트에서 정상 호출과 오류 호출이 모두 확인되고 `tool_logs`에 기록이 남는다.

### Day 5: Agent와 통합

- [ ] `agent/classifier.py`, `agent/prompts.py` 구현
- [ ] `agent/runner.py` 구현 (가드 포함), `agent/logs.py` 구현
- [ ] `POST /api/agent/run`, `GET /api/agent/runs/<run_id>` 구현
- [ ] 작성 화면 "AI로 점검"과 제안 패널 구현
- [ ] AI 도우미 화면에 Agent 모드 추가
- [ ] `test_agent_guards.py` 통과
- [ ] 테스트 질문 5개 실행, 결과 저장
- [ ] 팀 레포에 브랜치를 만들어 연결 (1.3)
- [ ] README 작성

완료 기준: 12장의 통합 시나리오를 브라우저에서 처음부터 끝까지 시연할 수 있다.

### 시간이 부족할 때 줄이는 순서

1. `moderation`, `weekly_report` 유형
2. `create_post_draft` tool
3. `anthropic` 형식 어댑터 (`openai` 형식만으로 과제 요건은 충족된다)
4. 목록 화면의 검색과 태그 필터
5. Agent 실행 단계 표시 UI (로그는 저장하되 화면 표시만 생략)

---

## 16. README 목차

과제가 요구하는 항목 순서대로 작성한다.

1. 프로젝트 소개
2. 사용 기술
3. 실행 방법과 환경 변수 (제공자와 모델을 바꾸는 방법 포함)
4. 웹 화면 설명 (화면별 스크린샷)
5. API 목록
6. 데이터 구조 (SQLite 테이블, Chroma 컬렉션)
7. RAG 구현 방식 (문서 변환, chunk 기준, 검색, 근거 부족 처리)
8. MCP tool 목록 (입력, 출력, 오류 코드, 로그)
9. Agent 처리 흐름 (분류, 루프, 가드)
10. 통합 시나리오 실행 결과 (스크린샷과 응답 JSON)
11. 테스트 질문 5개와 결과 (사용한 모델명 포함)
12. 구현하며 배운 점
13. 한계점과 개선 아이디어

구현하면서 README에 쓸 내용을 그때그때 메모해 둔다. 특히 아래는 "배운 점"에 그대로 쓸 수 있다.

- chunk 크기나 임계값을 바꿨을 때 결과가 어떻게 달라졌는지
- 모델을 바꿨을 때 답변, tool 선택, 유사도 점수가 어떻게 달라졌는지

---

## 17. 위험 요소와 대응

| 위험 | 대응 |
|---|---|
| 유사도 임계값이 맞지 않아 근거 부족 판단이 틀린다 | Day 3에 `check_scores.py`로 점수 분포를 먼저 확인하고 값을 정한다 |
| 임베딩 모델을 바꾸면 기존 벡터와 호환되지 않는다 | 모델별 컬렉션으로 분리한다. 빈 컬렉션이면 `INDEX_NOT_READY`로 재색인을 안내한다 |
| 임베딩 모델을 바꾸면 임계값이 맞지 않게 된다 | 임계값 3개를 환경 변수로 두고, 모델 변경 때마다 `check_scores.py`로 다시 정한다 |
| 바꾼 채팅 모델이 tool calling을 지원하지 않는다 | Agent 실행 시 오류 메시지로 알려준다. Agent에는 tool calling을 지원하는 모델을 쓴다 |
| 바꾼 채팅 모델이 JSON 모드를 지원하지 않는다 | `LLM_JSON_MODE=off`로 프롬프트 지시와 문자열 파싱을 쓴다 |
| 채팅 제공자가 임베딩 API를 제공하지 않는다 | `EMBEDDING_*` 변수로 임베딩만 다른 제공자를 쓴다 |
| 제공자마다 오류 응답 형식이 다르다 | 어댑터가 모두 `LLMError`로 바꾼다. 밖에서는 `LLM_ERROR` 하나로 처리한다 |
| LLM이 JSON 형식을 지키지 않는다 | 파싱 실패 시 1회 재시도, 그래도 실패하면 실행 기록으로 `result`를 채운다 |
| LLM이 없는 게시글 ID를 출처로 만든다 | `sources`와 `tools_used`는 LLM 출력이 아니라 검색 결과와 실행 기록에서 만든다 |
| Agent가 같은 tool을 반복 호출한다 | 중복 호출 차단, tool당 3회 상한, 전체 6회 상한 |
| API 호출 실패나 속도 제한 | `llm/`에서 짧은 재시도 후 `LLMError`로 변환, 화면에 오류 표시 |
| API 비용 | 저가 모델 사용, embedding은 배치 호출, 색인은 변경된 게시글만 다시 한다 |
| API 키 유출 | `.env`를 `.gitignore`에 넣고 `.env.example`만 커밋한다 |
| `chromadb`가 Python 3.13에서 설치되지 않는다 | Day 1에 설치를 먼저 확인한다. 실패하면 `uv python pin 3.12`로 Python 버전을 낮춘다 |
| Chroma 버전에 따라 컬렉션 설정 방법이 다르다 | 설치된 버전의 문서를 확인하고, Chroma 호출을 `rag/store.py`에만 둬서 수정 범위를 한 파일로 제한한다 |
| MCP SDK 연결에 시간이 많이 든다 | registry가 먼저 동작하게 만들고, MCP 서버는 얇은 래퍼로 마지막에 붙인다. 과제도 실제 클라이언트 연결은 필수가 아니다 |
