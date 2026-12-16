# AI Board Assistant

## 1. 프로젝트 소개

질문 게시판에 AI 도우미를 붙인 웹앱이다. 같은 질문이 반복해서 올라오고, 답이 이미 게시판 어딘가에 있는데 찾기 어렵다는 문제를 풀려고 만들었다.

- **게시판**: 목록(검색, 태그, 정렬), 상세, 글쓰기, 댓글. 로그인 없이 작성자 이름을 직접 입력한다.
- **RAG**: 게시글과 댓글만 근거로 답하고, 출처를 `[게시글 ID]`로 표시한다. 근거가 부족하면 답을 지어내지 않는다.
- **Tool 7개**: 검색, 조회, 중복 확인, 태그 추천, 요약, 초안 작성, 의미 검색. 웹 API, Agent, MCP가 같은 tool 계층(`tools.py`)을 쓴다.
- **MCP**: tool 7개를 MCP 서버(stdio)로 공개해 Claude Desktop 같은 외부 AI 클라이언트에서도 쓸 수 있다.
- **Agent**: 자연어 요청을 6가지 유형으로 분류하고, 유형에 맞는 tool을 골라 실행한 뒤 결과를 정리한다.
- **AI로 점검**: 글쓰기 화면에서 초안을 올리기 전에 중복 글, 더 나은 제목, 태그를 제안한다.

## 2. 사용 기술

- Frontend: Jinja 템플릿, 바닐라 JS, CSS
- Backend: Python 3.13, Flask, uv
- Database: SQLite
- AI API: OpenAI 호환 Chat Completions, 임베딩 `text-embedding-3-small`. `LLM_BASE_URL`과 `CHAT_MODEL`을 바꾸면 다른 호환 제공자도 쓸 수 있다.
- Vector Store: Chroma (로컬 `PersistentClient`, cosine 거리)
- MCP / Agent: MCP Python SDK(stdio 서버), 직접 구현한 Agent 실행 루프(tool calling)

## 3. 실행 방법

```bash
cp .env.example .env                       # 저장소 루트에 두고 LLM_API_KEY 입력
cd app
uv sync                                    # 의존성 설치
uv run python seed.py                      # DB 생성 + data/posts.json 게시글 35개 입력
uv run python rag.py                       # RAG 색인 생성 (Chroma)
uv run flask --app app run --debug         # http://127.0.0.1:5000
```

macOS에서는 `app/run.command`를 더블클릭하면 의존성 설치, 시드 입력(비어 있을 때만), 색인(비어 있을 때만), 서버 시작, 브라우저 열기를 순서대로 한다. 5000번 포트가 쓰이고 있으면 5001~5020번 중 빈 포트를 쓴다.

```bash
cd app && uv run pytest                    # 테스트 128개. LLM은 가짜 어댑터로 바꿔 끼워 API 키 없이 동작
cd app && uv run python mcp_server.py      # MCP 서버 (stdio)
```

### 환경 변수

`.env`는 저장소 루트에 둔다(`app/config.py`가 거기서 읽는다). 전체 항목과 기본값은 [.env.example](.env.example)에 있다.

| 변수 | 설명 |
|---|---|
| `LLM_API_KEY` | LLM API 키. 유일한 필수 값이다. `${OTHER_KEY}`처럼 셸 환경 변수를 참조할 수 있다. |
| `LLM_BASE_URL`, `CHAT_MODEL` | 제공자 주소와 채팅 모델. Agent가 동작하려면 tool calling을 지원해야 한다. |
| `LLM_JSON_MODE` | 모델이 `response_format`(JSON 모드)을 지원하지 않으면 `off` |
| `EMBEDDING_MODEL` | 임베딩 모델. 바꾸면 색인을 다시 만든다. `EMBEDDING_API_KEY` 등으로 제공자를 따로 둘 수 있다. |
| `RAG_MIN_SCORE`, `DUP_HIGH_SCORE`, `DUP_MEDIUM_SCORE` | 근거 부족·중복 판단 임계값(기본 0.37, 0.55, 0.40). 임베딩 모델마다 다르다. |
| `RAG_TOP_K`, `CHUNK_SIZE`, `CHUNK_OVERLAP`, `AGENT_MAX_STEPS` | 검색 개수(5), chunk 크기(500), 겹침(80), Agent 최대 반복(6) |
| `SECRET_KEY` | 세션 쿠키(조회수 중복 방지) 서명 키. 비워 두면 `app/.secret_key`를 자동으로 만든다. |

### MCP 클라이언트 연결 (Claude Desktop)

`claude_desktop_config.json`의 `mcpServers`에 추가한다. Claude Desktop이 띄운 프로세스는 셸 환경 변수를 받지 못하므로, `.env`에서 `${...}` 참조를 쓰고 있다면 실제 키를 `env`에 넣어야 한다.

```json
{
  "mcpServers": {
    "ai-board-helper": {
      "command": "/opt/homebrew/bin/uv",
      "args": ["run", "--directory", "/절대경로/ai-board-assistant/app", "python", "mcp_server.py"],
      "env": { "LLM_API_KEY": "..." }
    }
  }
}
```

## 4. 폴더 구조

`app/` 안은 기능마다 파일 하나다.

| 파일 | 하는 일 |
|---|---|
| `app.py` | Flask 앱 조립, 공통 오류 처리 |
| `routes.py` | 화면과 API 주소 |
| `db.py`, `schema.sql` | SQLite 연결과 테이블 |
| `llm.py` | 모델 호출 (OpenAI 형식 어댑터, 테스트용 fake) |
| `rag.py` | chunk 분할, Chroma 색인, 검색, 질문 답변 |
| `tools.py` | tool 7개, 입력 검증, 호출 로그 |
| `agent.py` | 요청 분류, tool 실행 루프, 최종 답변, 결과 검증 |
| `mcp_server.py` | tool을 MCP(stdio)로 노출 |
| `seed.py` | `data/posts.json`을 DB에 입력 (`--if-empty`, `--reset`) |
| `config.py` | 루트 `.env` 설정 읽기 |
| `templates/`, `static/`, `tests/` | 화면, JS·CSS, pytest |

문서는 `docs/`에 있다.

| 문서 | 내용 |
|---|---|
| [SITE_STRUCTURE.md](docs/SITE_STRUCTURE.md) | 화면, 주소, 파일, 데이터 구조 |
| [AI_FEATURES.md](docs/AI_FEATURES.md) | RAG, tool, Agent, MCP의 구현과 동작 방식 |
| [test_results.md](docs/test_results.md) | 실제 모델로 돌린 테스트 질문 결과 |
| [request_flow.html](docs/request_flow.html) | MCP, Agent, RAG 요청이 입력부터 화면 출력까지 거치는 코드를 단계별로 보여 주는 페이지(`docs/build_request_flow.py`로 생성) |
| [mcp_flow.html](docs/mcp_flow.html), [project_atlas.html](docs/project_atlas.html) | MCP 흐름도, 프로젝트 구성도 |
| [PLAN.md](docs/PLAN.md) | 처음 세운 구현 계획 |

## 5. 웹 화면

| 화면 | 주소 | 주요 기능 |
|---|---|---|
| 게시글 목록 | `/` | 제목, 작성자, 태그, 작성일, 댓글·조회 수. 검색, 인기 태그, 최신순·댓글순·조회순 정렬 |
| 게시글 상세 | `/posts/<id>` | 본문, 댓글 작성, AI 요약 버튼, 링크 복사 |
| 게시글 작성 | `/write` | 제목, 작성자, 본문, 태그 입력, "AI로 점검", 임시 저장 |
| AI 도우미 | `/assistant` | RAG 질문 또는 Agent 요청, 답변, 참고 게시글, 실행 과정 표시 |

AI 도우미 화면 캡처는 [docs/request_flow_shots](docs/request_flow_shots)에 있다.

## 6. API 목록

요청과 응답 본문은 모두 JSON 객체다. 오류는 `{"error": {"code", "message"}}` 형태로 돌려준다.

| Method | Path | 역할 |
|---|---|---|
| `GET` | `/api/posts` | 게시글 목록 조회 (`q`, `tag`, `page`, `sort`) |
| `GET` | `/api/posts/<id>` | 게시글 상세 조회 |
| `POST` | `/api/posts` | 게시글 작성 (`title`, `body`, `author` 1~50자, `tags` 최대 5개) |
| `POST` | `/api/posts/<id>/comments` | 댓글 작성 (`author`, `body`) |
| `POST` | `/api/posts/<id>/summary` | 게시글·댓글 AI 요약 |
| `POST` | `/api/rag/ask` | RAG 질의응답 (`question` 1000자 이하, `top_k` 1~10) |
| `POST` | `/api/rag/reindex` | RAG 색인 다시 만들기 |
| `POST` | `/api/agent/run` | Agent 실행 (`message` 2000자 이하, `context`: `draft_title`, `draft_body`, `post_id`) |
| `GET` | `/api/agent/runs/<id>` | Agent 실행 기록 조회 |

| 오류 코드 | HTTP | 상황 |
|---|---|---|
| `INVALID_INPUT` | 400 | 입력 형식이나 값이 잘못됨 |
| `NOT_FOUND` | 404 | 게시글이나 실행 기록이 없음 |
| `LLM_ERROR` | 502 | LLM 호출 실패 |
| `INDEX_NOT_READY` | 503 | 검색 색인이 비어 있음 |
| `INTERNAL` | 500 | 그 밖의 서버 오류 |

## 7. 데이터

| 테이블 | 내용 |
|---|---|
| `posts` | 제목, 본문, 작성자, 작성일, 조회수 |
| `comments` | 게시글, 작성자, 본문, 작성일 |
| `tags`, `post_tags` | 태그와 게시글-태그 연결 |
| `tool_logs` | tool 호출 기록(호출자, 실행 ID, 인자, 오류, 소요 시간) |
| `agent_runs`, `agent_steps` | Agent 실행과 단계별 기록 |

시드 데이터는 [data/posts.json](data/posts.json)의 게시글 35개(댓글 100개)다. 운영체제, 네트워크, 알고리즘, DB, 협업 등 학습 질문이고, 중복 글 탐지를 시험할 수 있도록 주제가 겹치는 글도 넣었다.

아래 테스트 결과는 시드보다 큰 로컬 DB(게시글 30,000개, 댓글 37,006개, 태그 29개, chunk 89,612개)로 실행했다. 이 DB와 색인은 저장소에 포함되지 않는다(`.gitignore`).

## 8. RAG 구현 방식

1. **문서 변환**: 게시글 하나를 본문 문서와 댓글 묶음 문서로 나눈다. 각 chunk 앞에 `[제목]`, `[태그]`를 붙여 chunk만 보고도 어떤 글인지 알 수 있게 한다.
2. **Chunking**: 500자 단위, 80자 겹침. chunk ID는 `post-<id>-<body|comments>-<n>`이다.
3. **Embedding**: `text-embedding-3-small`로 만들어 Chroma에 저장한다. 컬렉션 이름에 모델 이름이 들어가서(`posts-text-embedding-3-small`) 모델을 바꿔도 벡터가 섞이지 않는다.
4. **Top-k 검색**: 질문과 가까운 chunk를 `top_k × 3`개 찾고, 게시글 단위로 묶어 상위 `top_k`(기본 5)개를 쓴다. 게시글 점수는 그 글 chunk 중 가장 높은 점수다(점수 = 1 - cosine 거리).
5. **근거 부족 처리**: 점수가 `RAG_MIN_SCORE`(0.37) 미만인 chunk는 근거에서 뺀다. 남은 근거가 없으면 LLM을 부르지 않고 "게시판에서 관련 내용을 충분히 찾지 못했습니다"라고 답한다. 모델이 근거가 부족하다고 판단해도 같은 답을 돌려준다.
6. **출처 표기**: 답변 문장 끝에 `[게시글 ID]`를 붙인다. 응답의 참고 게시글은 모델 출력이 아니라 검색 결과에서 만든다.

글을 쓰거나 댓글을 달면 그 글의 색인을 바로 갱신한다. 색인에 실패해도 글은 저장된다.

## 9. Tool 목록 (웹·Agent·MCP 공통)

| Tool 이름 | 역할 | 입력 검증 / 오류 처리 |
|---|---|---|
| `search_posts` | 키워드, 태그, 작성일 범위로 게시글 검색 | 검색어 1~100자, 태그 최대 5개, `limit` 1~20 |
| `get_post` | 게시글 본문과 댓글 조회 | `post_id` 양의 정수. 없으면 `NOT_FOUND` |
| `rag_search` | 의미 기반 게시글 검색 | 문장 2~1000자, `top_k` 1~10. 색인이 비면 `INDEX_NOT_READY` |
| `detect_duplicate` | 초안과 비슷한 글을 찾아 중복 위험(high/medium/low) 판단 | 본문 10~5000자, 제목 200자 이하 |
| `suggest_tags` | 글에 맞는 태그 추천 | 본문 10~5000자, `max_tags` 1~5 |
| `summarize_thread` | 게시글과 댓글 흐름 요약 | `post_id` 양의 정수. 없으면 `NOT_FOUND` |
| `create_post_draft` | 주제와 메모로 제목·개요·태그 초안 작성 (DB에 저장하지 않음) | 주제 5~1000자, 메모 3000자 이하 |

모든 입력은 Pydantic 모델로 검증한다. 모르는 필드는 거부하고, 실패하면 `INVALID_INPUT`과 어떤 필드가 왜 틀렸는지를 돌려준다. tool은 예외를 밖으로 던지지 않고 항상 `{"ok": true, "tool", "data"}` 또는 `{"ok": false, "tool", "error": {"code", "message"}}`를 돌려준다. 모든 호출은 호출자(`agent`, `mcp`, `api`)와 함께 `tool_logs`에 남는다.

MCP 서버는 같은 결과 JSON을 `TextContent`에 담아 돌려주고, 실패하면 `isError`를 켠다. 호출마다 SQLite 연결을 새로 열어 스레드에서 실행한다.

## 10. Agent 처리 흐름

진입점은 `agent.run_agent()`이다.

1. **입력 검사**: `message` 2000자, 초안 제목 200자, 본문 5000자, `post_id` 양의 정수.
2. **요청 유형 분류(6종)**: 게시판 질문 답변(`qa`, 기본값), 중복 글 확인, 글쓰기 보조, 댓글 요약, 운영자 보조, 주간 리포트. 분류 결과를 해석하지 못하면 `qa`로 처리한다.
3. **Tool 선택**: 유형마다 쓸 수 있는 tool을 정해 두고 그 tool만 모델에 보여 준다. 다른 tool을 부르면 `NOT_ALLOWED`로 막는다.
4. **Tool 실행 반복**: 최대 `AGENT_MAX_STEPS`(6)회. 모델이 tool 없이 답하면(그리고 실행 기록이 있으면) 그 자리에서 끝난다.
5. **무한 반복 방지**: 같은 인자로 다시 부르거나 한 tool을 3번 넘게 부르면 `BLOCKED`로 막는다. 막힌 호출만 2라운드 연속 나오면 멈춘다.
6. **Tool 미사용 방지**: 모델이 tool 없이 답하려 하면 한 번 더 요구하고, 그래도 안 부르면 유형별 기본 tool을 코드가 직접 실행한다.
7. **최종 답변**: 대화 내용 대신 요청과 tool 실행 기록만 넣어 JSON 답변을 따로 받는다.
8. **결과 검증**: 관련 글, 중복 위험, 태그, 주간 집계처럼 실행 기록으로 채울 수 있는 값은 모델 출력보다 실행 기록을 우선한다. 모델이 tool 결과에 없던 게시글 ID를 말하면 버린다.
9. **실패 반영**: 실패한 tool과 이유를 답변 끝과 `failures`에 적는다.
10. **로그 저장**: 실행과 단계를 `agent_runs`, `agent_steps`에 저장하고 `GET /api/agent/runs/<id>`로 다시 볼 수 있다.

요청 한 번에 LLM을 최소 3~4번 부른다(분류 1, 루프 1 이상, 최종 답변 1). 아래 테스트에서 Agent 요청은 13~21초 걸렸다.

## 11. 테스트

### 자동 테스트 (pytest)

```bash
cd app && uv run pytest
```

2026-12-16 실행 결과: **128개 모두 통과** (약 2.1초). LLM과 임베딩은 가짜 어댑터로 바꿔 끼우므로 API 키나 네트워크 없이 돈다.

| 파일 | 개수 | 다루는 것 |
|---|---|---|
| `test_posts_api.py` | 28 | 게시글·댓글 API, 입력 검증, 오류 형식 |
| `test_tools.py` | 29 | tool 7개의 입력 검증, 결과 형식, 오류 코드, 로그 |
| `test_agent_guards.py` | 29 | 분류 대체, 허용 목록, 중복·횟수 차단, 기본 tool 강제 실행, 결과 검증 |
| `test_rag.py` | 16 | 검색, 게시글 단위 묶기, 근거 부족 처리, 출처 |
| `test_llm.py` | 13 | 어댑터, JSON 파싱, JSON 모드 재시도 |
| `test_chunker.py` | 11 | chunk 분할과 겹침 |
| `test_mcp_server.py` | 2 | MCP tool 목록과 호출 |

### 실제 모델 테스트 질문

모델 `gpt-6-luna`, 임베딩 `text-embedding-3-small`, 게시글 30,000개 DB의 복사본으로 2026-12-16에 실행했다. 전체 요청과 응답은 [docs/test_results.md](docs/test_results.md)에 있다.

| 번호 | 테스트 질문 | 결과 요약 (참고 게시글 / 사용 Tool) |
|---|---|---|
| 1 | (RAG) 프로세스와 스레드의 차이가 뭔가요? | 주소 공간 분리와 공유, 동기화 필요성을 설명. 참고 [게시글 15647] (0.50), [게시글 22647] (0.50) |
| 2 | (RAG) 김치찌개 맛있게 끓이는 법 알려줘 | 근거 부족으로 판단, 답을 지어내지 않음. 참고 게시글 없음 |
| 3 | (Agent) 이 초안 올려도 될까요? 비슷한 글 확인, 제목·태그 추천 | 중복 위험 high, [게시글 16524]에 댓글로 질문하기를 권함. `detect_duplicate`, `get_post`, `suggest_tags` |
| 4 | (Agent) DP 점화식 글의 제목과 태그 추천 | 제목 "동적 계획법 문제에서 점화식을 세우는 방법이 어려운데, 어떻게 접근하면 좋을까요?", 태그 `DP`, `algorithm`, `study`. `create_post_draft`, `suggest_tags` |
| 5 | (Agent) [게시글 4] 댓글 흐름 정리 | 페이지 테이블 교체, TLB 무효화, 캐시 미스 중심으로 요약. `summarize_thread` |
| 추가 | (Agent) 없는 [게시글 999999] 댓글 흐름 정리 | `NOT_FOUND` 실패를 답변과 `failures`에 반영. 단, `result`에 무관한 글 요약이 들어가는 문제를 발견해 고쳤다(아래 참고) |

확인 항목 22개 중 21개 통과, 1개 실패(추가 항목의 `result`). 모델이 없는 글 대신 다른 글을 검색해 요약하면 `result`에 그 글의 요약이 들어갔다. 대상 `post_id`가 있으면 그 글의 요약만 쓰도록 `_build_result`를 고치고 재현 테스트(`test_summary_of_other_post_is_not_shown_for_missing_target`)를 추가했다. 고친 뒤 같은 요청을 실제 모델로 두 번 다시 돌렸을 때 `result`에 다른 글은 나오지 않았다.

### 통합 시나리오: 글쓰기 화면의 "AI로 점검"

> 프로세스와 스레드 차이를 공부했는데 문맥 교환 비용이 아직 헷갈립니다. 이 질문을 게시판에 올려도 될까요?

1. Agent가 요청을 **중복 글 확인**으로 분류했다.
2. `detect_duplicate`로 비슷한 글을 찾았다(유사도 0.46 안팎의 문맥 교환 글 5개).
3. `get_post`로 가까운 글 두 개의 본문과 댓글을 확인했다.
4. `suggest_tags`로 `process`, `thread`, `context-switch`, `OS`, `study`를 추천했다.
5. 결과: [게시글 16524]의 댓글에 TLB 무효화와 캐시 미스 설명이 이미 있어서, 새 글보다 그 글에 댓글로 질문을 이어 가라고 권했다. 개선 제목은 "프로세스와 스레드 간 문맥 교환 비용은 왜 다를까요?"였다.

## 12. 구현하며 배운 점

- 유사도 임계값은 임베딩 모델마다 다르다. 관련 질문과 무관한 질문의 최고 점수를 직접 비교해 보고 0.37, 0.40, 0.55를 정했다.
- 모델에 맡기면 tool을 안 부르거나 같은 호출을 반복하는 경우가 있다. 반복 제한, 중복 호출 차단, 기본 tool 강제 실행은 프롬프트가 아니라 코드로 처리해야 안정적이었다.
- 모델이 말한 게시글 ID를 그대로 믿으면 없는 글이 출처로 나올 수 있다. tool 결과에 실제로 나온 글만 인정하도록 걸렀다.
- 색인이 일부만 만들어져 있으면 검색 품질이 크게 떨어진다. 게시글 30,000개 중 일부만 색인됐을 때 엉뚱한 글이 나왔고, 전체를 다시 색인해서 해결했다.
- DB 성능은 추측하지 않고 `EXPLAIN QUERY PLAN`으로 측정한 뒤, 전체 스캔이 나온 쿼리에만 인덱스를 추가했다.

## 13. 한계점과 개선 아이디어

- **의미 검색 tool의 점수 하한**: 웹 RAG는 0.37 미만 근거를 버리지만, Agent와 MCP가 쓰는 `rag_search` tool은 점수와 상관없이 상위 결과를 돌려준다. 짧고 일반적인 검색어에서는 관계없는 글이 섞일 수 있다.
- **비용·속도**: Agent 한 번에 LLM을 여러 번 부르고, 각 호출에 60초 제한과 재시도 2회가 있다. Flask가 동기로 처리해서 최악의 경우 요청 하나가 오래 붙잡힌다. 긴 작업을 큐로 옮기거나 분류를 규칙 기반으로 먼저 거르면 줄일 수 있다.
- **정책 위치**: tool 허용 목록과 호출 횟수 제한이 Agent 안에만 있어서 MCP 클라이언트는 7개 tool을 제한 없이 부를 수 있다. 호출자별 정책을 `call_tool` 입구로 옮기는 편이 낫다.
- **정확도**: 임계값이 고정값이라 게시글이 늘거나 주제가 바뀌면 다시 맞춰야 한다. 재순위(reranker) 모델을 붙이면 나아질 수 있다.
- **보안**: 로그인이 없어서 작성자 이름을 누구나 쓸 수 있고, 글·댓글을 고치거나 지울 수 없다. 운영하려면 계정 기능과 요청 제한이 필요하다.
- **확장성**: SQLite와 로컬 Chroma라서 서버 한 대 기준이다. 여러 대로 늘리려면 DB와 벡터 저장소를 외부 서비스로 옮겨야 한다.
