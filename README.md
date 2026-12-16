# AI Board Assistant

## 1. 프로젝트 소개

**AI Board Assistant**는 크래프톤 정글 학습 게시판에 **하이브리드 RAG**, **표준 `stdio` MCP 서버**, **Gemini Function Calling 기반 AI Agent**를 단계적으로 결합한 AI 게시판 도우미 웹 애플리케이션입니다.

- **해결하려는 사용자 문제**
  - 학습 게시판에 유사한 개념 질문(예: 프로세스/스레드, 컨텍스트 스위칭, RAG chunking)이 반복 등록되어 검색·아카이브 효율이 떨어집니다.
  - 댓글이 긴 게시글의 핵심 결론을 파악하거나, 질문 초안의 제목·태그를 정리하고, 최근 게시판의 주요 주제를 한눈에 보기 어렵습니다.
- **핵심 기능 요약**
  1. **게시판 CRUD & 시드 데이터**: 게시글 작성/조회/수정/삭제, 댓글 작성, 태그 관리 및 정글 학습 주제 시드 데이터 32개(댓글 40개)
  2. **하이브리드 RAG 질의응답**: SQLite 벡터 검색 + FTS5 `trigram` BM25 + RRF 결합, 출처 표기 및 근거 부족 시 거절·출처 숨김
  3. **표준 `stdio` MCP 서버**: FastAPI 백엔드를 감싼 5개 MCP Tool(`list_posts`, `get_post`, `search_posts`, `ask_board_rag`, `generate_post_draft`) + 입력 검증·오류 응답·JSONL 호출 로그
  4. **MCP 연동 AI Agent & 통합 시나리오**: 5가지 요청 유형 자동 분류, 실제 MCP `stdio` 클라이언트 Tool 호출, 가드레일(최대 반복·무한 루프 방지·실패 반영), 게시글 작성 **"AI로 점검"** · 상세 **"AI 요약"** · 플로팅 **"AI 도우미(RAG/Agent 전환)"** 연동

## 2. 사용 기술

- Language: Python 3, HTML / CSS / JavaScript
- Frontend: Vanilla HTML / CSS / JavaScript (`fetch` API)
- Backend: FastAPI, Uvicorn, Pydantic
- Database: SQLite (`sqlite3`)
- AI API: Google Gemini API Free Tier (`gemini-3.5-flash-lite`, `gemini-embedding-001`)
- Vector Store: SQLite `post_chunks` + `post_chunks_fts` (FTS5 `trigram`) 기반 **하이브리드 검색 (Vector + BM25 + RRF)**
- MCP / Agent: MCP Python SDK (`mcp`, FastMCP `stdio` 서버/클라이언트), Gemini Function Calling 기반 ReAct Agent, JSONL 실행 로그 (`logs/mcp_calls.jsonl`, `logs/agent_runs.jsonl`)

### 언어 및 기술 선택 이유

- **Python / FastAPI (Backend)**
  - Day 2~5에서 구현할 LLM API 호출, RAG(임베딩·벡터 검색), MCP Tool, Agent까지 **Python 단일 생태계**에서 바로 연동하기 위해 Python을 선택했습니다.
  - Flask 대신 **FastAPI**를 선택한 이유는, Python 타입 힌트와 Pydantic을 통해 API 요청 데이터를 **자동 검증**해 주고 `async` 엔드포인트로 Agent의 `stdio` MCP 클라이언트 호출과 내부 HTTP 요청을 블로킹 없이 처리할 수 있기 때문입니다.
- **SQLite (Database & Hybrid Search Store)**
  - 별도의 DB/검색 서버 프로세스 없이 앱 내부에서 로컬 파일(`data/board.db`)을 직접 읽고 쓰는 내장형(Embedded) DB로, 로컬 개발·시연 환경에서 설치 부담 없이 빠르게 실행할 수 있어 선택했습니다.
  - `post_chunks` 테이블(임베딩 벡터)과 SQLite 내장 전문 검색 엔진인 `post_chunks_fts`(FTS5 `trigram` BM25)를 하나의 DB 파일에서 함께 관리해, 추가 인프라나 API 비용 없이 **하이브리드 RAG**를 구현했습니다.
- **Vanilla HTML / CSS / JavaScript (Frontend)**
  - 이번 과제의 핵심은 프런트엔드 고도화가 아니라 AI 기능(RAG·MCP·Agent) 구현이고, 게시판 UI는 최소 4개 화면만 필요하므로 React 별도 개발 서버·빌드 설정 없이 FastAPI 서버 하나로 단순하게 운영하기 위해 순수 HTML/CSS/JS(`fetch`)를 선택했습니다.
- **표준 `stdio` MCP + JSONL 실행 로그**
  - MCP 서버([`app/mcp/server.py`](app/mcp/server.py))가 SQLite에 직접 의존하지 않고 FastAPI HTTP API만 호출하도록 계층을 분리했고, Agent는 실제 MCP `stdio` `ClientSession`으로 연결해 표준 프로토콜 기반 동적 도구 발견·호출을 구현했습니다.
  - MCP 호출 로그와 Agent 실행 로그는 멀티 프로세스 SQLite 쓰기 잠금 충돌을 피하고 시연·디버깅 시 바로 확인할 수 있도록 `logs/*.jsonl`로 통일했습니다.

## 3. 실행 방법과 환경 변수

```bash
# 1. 의존성 설치
pip install -r requirements.txt

# 2. 환경 변수 설정 (.env 생성 후 GEMINI_API_KEY 입력)
cp .env.example .env

# 3. 초기 게시글 시드 데이터 적재 (재실행 시 중복 적재 방지, 초기화는 --reset)
python -m app.seed

# 4. (선택) LLM 연동 및 RAG 인덱스 사전 구축 확인
python -m app.rag --ping "안녕하세요"
python -m app.rag --reindex

# 5. 서버 실행 (접속: http://127.0.0.1:8000)
#    Agent 실행 시 MCP stdio 서버(python -m app.mcp.server)가 자동으로 연결됩니다.
python -m uvicorn app.main:app --reload

# 6. (선택) 전체 자동화 테스트 실행 (Board + RAG + MCP + Agent 48건)
python -m pytest -v
```

`.env` 환경 변수 (`.env.example` 참고):
- `GEMINI_API_KEY`: Google AI Studio 무료 티어 API 키 (필수, RAG 임베딩 및 답변/Agent 추론에 사용)
- `GEMINI_CHAT_MODEL`: 답변 생성 모델 (선택, 기본값: `gemini-3.5-flash-lite`, 필요 시 `gemini-4-hydrogen` 등 변경 가능)
- `GEMINI_EMBEDDING_MODEL`: 임베딩 모델 (선택, 기본값: `gemini-embedding-001`)
- `RAG_MIN_SCORE`: 최소 코사인 유사도 임계값 (선택, 기본값: `0.65`)
- `DATABASE_PATH`: SQLite DB 파일 경로 (기본값: `data/board.db`)
- `PORT`: 서버 포트 (기본값: `8000`)
- `BOARD_API_BASE_URL`: MCP 서버가 호출할 FastAPI 주소 (기본값: `http://127.0.0.1:8000`)
- `AGENT_MAX_STEPS`: Agent 최대 도구 호출 반복 횟수 (선택, 기본값: `5`, 범위 `1~10`)
- `MCP_LOG_PATH`: MCP Tool 호출 로그 JSONL 경로 (선택, 기본값: `logs/mcp_calls.jsonl`)
- `AGENT_LOG_PATH`: Agent 실행 과정 로그 JSONL 경로 (선택, 기본값: `logs/agent_runs.jsonl`)

## 4. 웹 화면 설명

| 화면 | 주요 기능 |
|---|---|
| 게시글 목록 | 제목, 댓글 수, 작성자, 태그, 작성일 표시 및 상세 이동 |
| 게시글 상세 | 본문, 댓글 목록/작성, 수정·삭제, **AI 요약** 버튼 (Agent `thread_summary` 실행 및 사용 Tool 표시) |
| 게시글 작성 / 수정 | 제목, 작성자, 태그(선택), 본문(선택) 입력 및 **"AI로 점검"** (중복 가능성·관련 글·새 글/댓글 제안·추천 제목/태그 원클릭 반영·사용 Tool 표시) |
| AI 도우미 (우측 하단 창) | 어느 화면에서나 열고 닫는 플로팅 봇 창, **`RAG` / `Agent` 모드 전환 토글**, 질문/자연어 요청 입력, 요청 유형 배지·답변·참고 게시글·사용한 Tool 표시 |

## 5. API 목록

| Method | Path | 역할 |
|---|---|---|
| `GET` | `/api/posts` | 게시글 목록 조회 |
| `GET` | `/api/posts/<id>` | 게시글 상세 조회 |
| `POST` | `/api/posts` | 게시글 작성 (RAG 인덱스 자동 동기화) |
| `PUT` | `/api/posts/<id>` | 게시글 수정 (RAG 인덱스 자동 동기화) |
| `DELETE` | `/api/posts/<id>` | 게시글 삭제 (RAG 인덱스 자동 제거) |
| `POST` | `/api/posts/<id>/comments` | 댓글 작성 (RAG 인덱스 자동 동기화) |
| `POST` | `/api/posts/search` | LLM 생성 없이 하이브리드/벡터/키워드 및 태그·기간 필터로 유사 게시글 검색 |
| `POST` | `/api/rag/ask` | 게시판 데이터 기반 하이브리드 RAG 질의응답 |
| `POST` | `/api/agent/run` | 자연어 요청 및 초안/게시글 컨텍스트 기반 MCP 연동 Agent 실행 |

## 6. 데이터 구조

SQLite(`data/board.db`)에 아래 5개 일반 테이블 + 1개 FTS5 가상 테이블로 구성하며, [`data/seed_posts.json`](data/seed_posts.json)에 정글 학습 Q&A·알고리즘·OS/네트워크·RAG/MCP·회고 주제의 게시글 **32개**(댓글 40개) 시드 데이터를 포함합니다.

- `posts`: `id`, `title`, `body`, `author`, `created_at`
- `comments`: `id`, `post_id`, `author`, `body`, `created_at`
- `tags`: `id`, `name`
- `post_tags`: `post_id`, `tag_id`
- `post_chunks`: `id`, `post_id`, `post_title`, `chunk_index`, `content`, `embedding`, `updated_at`
- `post_chunks_fts` (FTS5 `trigram` 가상 테이블): `chunk_id`, `post_id`, `post_title`, `content`

실행 과정 추적을 위한 JSONL 로그 파일(`logs/`, `.gitignore` 제외 대상):
- `logs/mcp_calls.jsonl`: MCP Tool 호출 시각, Tool 이름, 입력 인자, 성공/오류 상태, 소요 시간(ms), 요약/오류 메시지
- `logs/agent_runs.jsonl`: Agent 실행 ID(`log_id`), 요청 유형, 입력/컨텍스트, 단계 수, 사용 Tool 목록, 단계별 호출 트레이스, 참고 출처, 최종 답변, 소요 시간(ms)

## 7. RAG 구현 방식

1. **문서 변환 (`build_post_document`)**: 게시글의 `제목`, `태그`, `본문`, `댓글(작성자·내용)`을 하나의 검색용 텍스트 문서로 결합합니다.
2. **Chunking (`chunk_text`)**: 긴 문서를 `chunk_size=500`, `chunk_overlap=100` 기준으로 줄바꿈/공백 경계를 우선해 분할하며, 여러 chunk로 나뉠 경우 각 후속 chunk 상단에 `[게시글 #ID | 제목: ...]` 헤더를 붙여 문맥을 유지합니다.
3. **Embedding 및 저장 (`embed_texts`, `post_chunks`, `post_chunks_fts`)**: Gemini `gemini-embedding-001` 모델(768차원, 문서 인덱싱 시 `RETRIEVAL_DOCUMENT`, 질문 시 `RETRIEVAL_QUERY`)로 임베딩 벡터를 생성해 SQLite `post_chunks` 테이블에 메타데이터(`post_id`, `post_title`, `chunk_index`)와 함께 저장하고, 동일한 텍스트를 SQLite 내장 FTS5 가상 테이블(`post_chunks_fts`, `trigram` 토크나이저)에도 동기화합니다. (무료 티어 분당 100건 임베딩 한도 대응을 위해 80건 배치 + 429 자동 대기 재시도 포함)
4. **인덱스 갱신**: 게시글 작성/수정 및 댓글 작성 시 해당 게시글의 `post_chunks`와 `post_chunks_fts`를 함께 재동기화하고, 게시글 삭제 시 함께 제거됩니다. 최초 질의 시 미인덱싱 게시글은 자동으로 지연 인덱싱(`ensure_indexed`)되며, `python -m app.rag --reindex`로 전체 재구축할 수 있습니다.
5. **하이브리드 Top-k 검색 (`search_chunks`, Vector + FTS5 + RRF)**:
   - **벡터 검색**: 질문 임베딩과 저장된 chunk 임베딩의 코사인 유사도(`RAG_MIN_SCORE`, 기본 `0.65`)로 의미 기반 순위 산출
   - **키워드 검색**: 한국어 조사 제거 및 불용어 필터링(`extract_query_terms`) 후 SQLite FTS5 `trigram` BM25 + 2글자 기술 용어(`-p`, `-v`, `bt` 등) 매칭으로 키워드 순위 산출
   - **RRF 결합 (`k=60`)**: 스케일이 다른 두 검색 결과를 순위 기반 공식 $\text{RRF}(d) = \frac{1}{60 + \text{rank}_{\text{vector}}(d)} + \frac{1}{60 + \text{rank}_{\text{fts}}(d)}$ 로 통합해 상위 `top_k=3`개 추출 (`mode="vector"` / `mode="hybrid"` 전환 가능)
6. **근거 부족 거절 및 출처 숨김 (`ask_rag`)**: 벡터 유사도 기준을 넘는 글이 없고 키워드 매칭도 없거나(1차 방어), LLM이 게시판에 없는 내용으로 판단하면(2차 방어) `grounded=false`와 빈 출처(`sources: []`)를 반환해 UI에서 참고 게시글 영역을 숨깁니다.

## 8. MCP tool 목록

[`app/mcp/server.py`](app/mcp/server.py)는 `mcp` Python SDK(`MCPServer`) 기반의 **표준 `stdio` MCP 서버**로 구현했습니다. SQLite에 직접 접근하지 않고 [`BoardApiClient`](app/mcp/client.py)를 통해 FastAPI REST API를 호출해 계층을 분리했으며, 모든 Tool 호출은 `stdout`(JSON-RPC 전용)을 오염시키지 않고 [`logs/mcp_calls.jsonl`](app/mcp/logging.py)에 `(timestamp, tool_name, arguments, status, duration_ms, result_summary, error)` 형식으로 기록됩니다.

| Tool 이름 | 역할 | 입력 검증 / 오류 처리 |
|---|---|---|
| `list_posts` | 최신 게시글 목록 조회 (개수 제한 `limit`, 선택적 `tag` 필터 적용) | `limit`: `1~100` 정수(bool 거부), `tag`: 50자 이하 문자열 / 연결 실패·타임아웃·서버 오류 시 표준 `ToolError` 반환 |
| `get_post` | 특정 게시글 ID(`post_id`)의 본문·태그·댓글 전체 상세 조회 | `post_id`: `1` 이상 정수(bool 거부) / 존재하지 않는 ID(`404`)·API 오류 시 `ToolError` 반환 |
| `search_posts` | LLM 답변 생성 없이 하이브리드/벡터/키워드 검색과 `tag`·`days` 필터로 유사 게시글 목록 조회 | `query`(2000자 이하)·`tag`·`days`(`1~365`) 중 최소 1개 필수, `top_k`: `1~20`, `mode`: `hybrid`/`vector`/`keyword` / 조건 누락·오류 시 `ToolError` |
| `ask_board_rag` | FastAPI `/api/rag/ask`를 호출해 게시판 근거 기반 RAG 답변과 출처 조회 | `question`: 공백 불가·2000자 이하, `top_k`: `1~10`, `mode`: `hybrid`/`vector` / 503·502 등 백엔드 오류 시 `ToolError` |
| `generate_post_draft` | DB에 저장하지 않고 기존 게시판 태그를 참고해 제목·본문 구조·추천 태그 초안 생성 (LLM 비용 0원) | `topic`: 공백 불가·200자 이하, `key_points`: 문자열 최대 10개, `post_type`: `question`/`troubleshooting`/`sharing`/`discussion` / 유효성 실패 시 `ToolError` |

## 9. Agent 처리 흐름

```text
사용자 자연어 요청 (+ 선택적 post_id / 초안 컨텍스트)
  → 1. 요청 유형 분류 (5종: board_qa / duplicate_check / writing_assist / thread_summary / weekly_report)
  → 2. 실제 MCP stdio 클라이언트(ClientSession)로 app.mcp.server 연결 및 Tool 스키마 동적 조회
  → 3. Gemini Function Calling 루프 (Tool 선택 → MCP call_tool 실행 → 결과 확인 → 추가 호출 또는 종료)
  → 4. 가드레일 적용 (최소 1회 Tool 호출, 최대 반복 제한, 동일 호출 무한 반복 차단, 실패 사유 반영)
  → 5. 최종 답변 + 참고 출처 + 사용 Tool 목록 반환 및 logs/agent_runs.jsonl 저장
```

1. **요청 유형 분류 ([`app/agent/classifier.py`](app/agent/classifier.py))**: 5가지 유형을 지원합니다.
   - `board_qa` (게시판 질문 답변) · `duplicate_check` (중복 글 확인 / 작성 전 점검) · `writing_assist` (글쓰기 보조) · `thread_summary` (게시글·댓글 요약) · `weekly_report` (주간 리포트)
2. **실제 MCP `stdio` 연결 ([`app/agent/mcp_client.py`](app/agent/mcp_client.py))**:
   - 운영 시 `StdioMcpToolExecutor`가 `python -m app.mcp.server` 프로세스를 표준 `stdio` JSON-RPC `ClientSession`으로 연결해 `list_tools()`로 스키마를 동적 수집하고 Gemini `FunctionDeclaration`으로 변환합니다.
   - FastAPI `POST /api/agent/run`을 `async def`로 구현해 MCP 서브프로세스가 FastAPI로 HTTP 콜백을 보낼 때도 이벤트 루프 블로킹 없이 처리합니다.
3. **가드레일 4종 ([`app/agent/runner.py`](app/agent/runner.py))**:
   - **최소 1회 Tool 호출 보장**: 1턴째 `FunctionCallingConfigMode.ANY` 적용 및 미호출 시 유형별 기본 MCP Tool 폴백 실행
   - **최대 반복 횟수 제한**: `AGENT_MAX_STEPS`(기본 `5`, 상한 `10`) 도달 시 도구 없이 최종 정리 턴을 실행해 안전 종료
   - **같은 Tool 무한 반복 방지**: `(tool_name, canonical_json_args)` 조합을 추적해 중복 재호출 시 `blocked_duplicate`로 차단하고 모델에 안내
   - **Tool 실패 사유 반영**: MCP `ToolError`나 예외 발생 시 오류 내용을 모델에 전달하며, 최종 답변에도 실패 사유가 반드시 포함되도록 후처리 보장
4. **실행 로그 저장 ([`app/agent/logging.py`](app/agent/logging.py))**: 매 요청마다 `logs/agent_runs.jsonl`에 실행 ID, 요청 유형, 단계 수, 사용 Tool 목록, 단계별 호출 트레이스, 소요 시간(ms), 오류 여부를 기록합니다.

## 10. 통합 시나리오 실행 결과

웹 UI의 **게시글 작성 → "AI로 점검"** 흐름이 아래 6단계로 동작합니다:

1. 사용자가 게시글 작성 화면에 질문 초안(제목·본문)을 입력합니다.
2. **"AI로 점검"** 버튼을 클릭해 `POST /api/agent/run` (`request_type: "duplicate_check"`)을 호출합니다.
3. Agent가 MCP `search_posts`로 유사 게시글을 하이브리드 검색합니다.
4. Agent가 MCP `get_post`로 상위 유사 게시글의 본문·댓글 상세 내용을 조회하고, `generate_post_draft`로 개선 제목·추천 태그를 생성합니다.
5. 백엔드(`_build_draft_check`)에서 강한 중복 의심(`strong_matches`)과 보조 참고 글(`reference_posts`)을 2등급 분리해 **중복 가능성 판단, 관련 게시글 목록, 새 글 vs 기존 글 댓글 제안, 개선된 제목, 추천 태그, 사용한 MCP Tool 목록**을 화면에 표시합니다.
6. 사용자는 **"추천 제목·태그 폼에 적용"** 버튼으로 제안을 바로 반영해 게시글을 저장하거나 기존 게시글로 이동해 댓글을 작성합니다.

### LMS 예시 입력 실측 결과
- **입력 초안**: 제목 `프로세스와 스레드 문맥 교환 비용 질문` / 본문 `프로세스와 스레드 차이를 공부했는데 문맥 교환 비용이 아직 헷갈립니다. 이 질문을 게시판에 올려도 될까요?`
- **호출된 MCP Tool (실제 `stdio` JSON-RPC)**: `search_posts` → `get_post(#2)` → `generate_post_draft`
- **출력 요약**:
  - **중복 가능성 / 제안**: `높음` (`#2 멀티프로세스 vs 멀티스레드 컨텍스트 스위칭 비용 비교` 확인 후 댓글 작성 우선 권장, 새 글 작성 시 구체화 필요)
  - **관련 게시글**: `#2 멀티프로세스 vs 멀티스레드 컨텍스트 스위칭 비용 비교` (유사도 `0.8011`)
  - **개선 제목 / 추천 태그**: `[질문] 프로세스와 스레드 문맥 교환 비용` / `OS`, `프로세스`, `스레드`, `컨텍스트스위칭`
- *(실제 브라우저 화면 캡처 및 `#26` 복붙 케이스 Before/After 비교는 아래 `12. 구현하며 배운 점` → `비교 실험 ③` 참고)*

## 11. 테스트 질문 5개와 결과

5가지 Agent 요청 유형 전체를 실제 `gemini-3.5-flash-lite` + `stdio` MCP 서버 환경에서 실행한 실측 결과입니다.

| 번호 | 요청 유형 / 테스트 질문 | 실행 결과 요약 (참고 게시글 / 사용 Tool 포함) |
|---|---|---|
| 1 | **게시판 질문 답변**<br>`"프로세스와 스레드 차이를 설명한 글을 찾아줘"` | 프로세스(Code·Data·Heap·Stack 독립)와 스레드(Code·Data·Heap 공유, Stack·레지스터 독립) 및 컨텍스트 스위칭 비용 차이를 출처와 함께 정리.<br>**참고 게시글**: `#1 프로세스와 스레드의 핵심 차이가 헷갈립니다`, `#2 멀티프로세스 vs 멀티스레드 컨텍스트 스위칭 비용 비교`, `#3 Race Condition과 Mutex`<br>**사용 Tool**: `ask_board_rag` |
| 2 | **중복 글 확인 (통합 시나리오)**<br>`"프로세스와 스레드 차이를 공부했는데 문맥 교환 비용이 아직 헷갈립니다. 이 질문을 게시판에 올려도 될까요?"` | 중복 가능성 판단, 기존 `#2` 글 본문·댓글(CR3/TLB 플러시) 확인 결과, 기존 글 댓글/새 글 구체화 제안, 개선 제목(`[질문] 프로세스와 스레드 문맥 교환 비용`) 및 추천 태그(`OS`, `프로세스`, `스레드`, `컨텍스트스위칭`) 제시.<br>**참고 게시글**: `#2 멀티프로세스 vs 멀티스레드 컨텍스트 스위칭 비용 비교`<br>**사용 Tool**: `search_posts`, `get_post`, `generate_post_draft` |
| 3 | **글쓰기 보조**<br>`"FastAPI와 SQLite 연동 시 잠금 오류 해결 글의 제목과 태그를 추천해줘"` | DB 미저장 초안으로 추천 제목(`[트러블슈팅] FastAPI SQLite 잠금 오류 해결`), 추천 태그(`API`, `SQLite`, `FastAPI`, `백엔드`, `DB`), 4단계 마크다운 본문 구조(문제 상황·원인 분석·해결 방법·배운 점) 생성.<br>**참고 게시글**: `#28 SQLite 사용 시 foreign_keys=ON과 WAL 모드 설정 기록`, `#27 FastAPI와 Flask 중 AI 게시판 프로젝트 백엔드 선택 비교`<br>**사용 Tool**: `generate_post_draft`, `search_posts` |
| 4 | **게시글·댓글 요약**<br>`"2번 글 댓글 흐름을 정리해줘"` (`post_id=2`) | 질문(스레드 컨텍스트 스위칭 비용·TLB 차이) → 태훈 댓글(동일 주소 공간 유지로 CR3 교체·TLB 플러시 불필요) → 민수 댓글(멀티프로세스의 장애 격리·안정성 장점 보완) 순으로 흐름 요약.<br>**참고 게시글**: `#2 멀티프로세스 vs 멀티스레드 컨텍스트 스위칭 비용 비교`<br>**사용 Tool**: `get_post` |
| 5 | **주간 리포트**<br>`"이번 주 많이 나온 주제를 알려줘"` | 최근 게시글 기준 주요 태그 Top 항목(`AI`, `RAG`, `Agent`, `MCP`, `회고`, `백엔드`, `PintOS`)과 핵심 논의 주제(RAG 검색 최적화, MCP Agent 설계, 백엔드/회고)를 주간 리포트로 정리.<br>**참고 게시글**: `#29 Git 협업`, `#30 PintOS 회고`, `#31 REST API 상태 코드`, `#32 중복 글 탐지 아이디어`<br>**사용 Tool**: `search_posts`, `list_posts` |

## 12. 구현하며 배운 점

### 비교 실험 ①: 기존 Vector 단독 RAG vs 하이브리드 RAG 정확도 (32개 / 300개 / 132개 Hard Negative)

동일한 Gemini 임베딩(`gemini-embedding-001`, 768차원)과 평가 질문 22개(일반 자연어 8개 + 짧은 약어·코드·명령어 10개 + 게시판 외 무관 질문 4개)를 기준으로, **기본 시드(32개)**, **중규모 확장(300개)**, 그리고 **에러코드·레지스터·옵션만 다른 유사 글 100개를 집중 배치한 Hard Negative 환경(132개)**에서 성능을 실측 비교했습니다.  
*(재현 명령어: `python scripts/benchmark_rag.py`, `python scripts/benchmark_rag_extended.py`)*

| 데이터 구성 | 검색 방식 | 전체 Hit@1 | 전체 Hit@3 | MRR | 일반 질문 Hit@1 | 약어·코드 Hit@1 | 약어·코드 Hit@3 | 무관 질문 1차 거절률 |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| **32개 (기본 시드)** | 기존 Vector 단독 | 94.4% | 94.4% | 0.944 | 100.0% | 90.0% | 90.0% | 100.0% |
| **32개 (기본 시드)** | **하이브리드 (Vector+FTS5+RRF)** | **100.0%** | **100.0%** | **1.000** | 100.0% | **100.0%** | **100.0%** | 100.0% |
| **300개 (일반 확장)** | 기존 Vector 단독 | 94.4% | 94.4% | 0.944 | 100.0% | 90.0% | 90.0% | 100.0% |
| **300개 (일반 확장)** | **하이브리드 (Vector+FTS5+RRF)** | **100.0%** | **100.0%** | **1.000** | 100.0% | **100.0%** | **100.0%** | 100.0% |
| **132개 (Hard Negative +100)** | 기존 Vector 단독 | 94.4% | 94.4% | 0.944 | 100.0% | 90.0% | 90.0% | 100.0% |
| **132개 (Hard Negative +100)** | **하이브리드 (Vector+FTS5+RRF)** | **100.0%** | **100.0%** | **1.000** | 100.0% | **100.0%** | **100.0%** | 100.0% |

### 비교 실험 ②: 게시글 규모 확장(32개 → 5,000개)에 따른 검색 속도 · DB 용량 실측

게시글 수를 **32 / 300 / 1,000 / 3,000 / 5,000개**까지 늘려 실제 SQLite DB(`post_chunks` + `post_chunks_fts`, 768차원 벡터)에서 순수 로컬 검색 지연 시간과 DB 크기를 측정했습니다.

| 게시글 수 | SQLite DB 크기 | FTS5 역색인 단독 | 기존 Vector 선형 스캔 | 하이브리드 (Vector+FTS5+RRF) | FTS5+RRF 추가 지연 |
|---:|---:|---:|---:|---:|---:|
| **32개** | 0.57 MB | 1.02ms | 13.69ms | 15.74ms | +2.05ms |
| **300개** | 5.89 MB | 1.05ms | 187.06ms | 195.69ms | +8.62ms |
| **1,000개** | 19.84 MB | 1.29ms | 638.86ms | 642.10ms | +3.25ms |
| **3,000개** | 59.61 MB | 1.55ms | 1,995.71ms | 2,158.16ms | +162.45ms |
| **5,000개** | 99.36 MB | **1.70ms** | **3,207.53ms** | **3,331.73ms** | +124.20ms |

### 실험을 통해 직접 발견한 차별점과 인사이트

1. **1글자 차이 식별자(`CR3` vs `CR0`)에서 Vector 단독은 "오거절 → 오답"으로 악화, 하이브리드는 1위 방어**
   - 32개 환경에서 `"CR3 TLB"` 질의 시 Vector 단독은 정답(#2 *컨텍스트 스위칭 비용 비교*) 유사도가 `0.6350`으로 임계값(`0.65`)에 미달해 **0건(오거절)**이었습니다.
   - 그런데 Hard Negative(`#34 x86 보호 모드 전환 시 CR0 레지스터...`)가 추가된 132개 환경에서는 **Vector 단독이 정답(`#2`, `0.6332`) 대신 엉뚱한 `CR0` 글(`#34, #84`, `0.6641`)을 선택해 오답(False Positive)**을 냈습니다.
   - 반면 **하이브리드 RAG**는 SQLite FTS5가 `CR3`·`TLB` 정확 일치를 포착해 32개·300개·132개 Hard Negative 환경 모두에서 **정답 `#2`를 1위로 정확히 반환**했습니다. (약어·코드 Hit@1 `90.0% → 100.0%`, MRR `0.944 → 1.000`)
2. **최신 임베딩의 높은 기본 성능과 "개수"보다 "유사 글 밀도"의 중요성**
   - `gemini-embedding-001`의 한국어·기술 용어 임베딩 품질이 높아서, 300개로 단순히 다른 주제 글만 늘려서는 정확도 격차가 크게 벌어지지 않았습니다. 정확도 격차는 **전체 개수보다 `CR3` vs `CR0` 같은 고밀도 유사 글(Hard Negative) 여부**에서 결정적으로 나타났습니다.
3. **규모 확장(32개 → 5,000개)의 진짜 병목은 "Pure Python 선형 스캔"**
   - 게시글이 156배 증가해도 **SQLite FTS5 역색인은 `1.02ms → 1.70ms`로 거의 일정**한 반면, **Pure Python 코사인 선형 스캔은 `13.69ms → 3,207.53ms` (약 234배)**로 급증하고 SQLite JSON 벡터 DB 크기도 **99.36 MB**까지 커졌습니다.
   - 즉, 수백 건 규모까지는 SQLite + 하이브리드 RAG가 추가 인프라 없이 최적의 가성비를 보이지만, **3,000~5,000건 이상에서는 벡터 검색 구조 자체의 전환(ANN 인덱스 등)이 필수**임을 수치로 확인했습니다.
4. **무관한 질문 거절률 100% 유지 및 무료 티어 운영 교훈**
   - 임계값 `0.65` + LLM 거절 시 `sources: []` 숨김 이중 방어로 무관 질문 4종 **100% 1차 거절**을 유지했습니다.
   - Gemini 무료 티어 임베딩 한도(분당 100건)로 인해 32개 인덱싱은 `0.94s`였지만 300개는 429 대기 포함 `257.86s`가 소요되어, 배치 크기 제어(80건)와 429 자동 재시도가 필수였습니다.

### 실제 테스트 중 발견한 Agent 이슈와 책임 경계 (MCP vs Agent)

실제 웹 UI에서 Agent를 직접 테스트하며 **"이 문제는 MCP의 문제인가, Agent의 문제인가?"**를 구분해 보는 중요한 트러블슈팅 인사이트를 얻었습니다.

1. **단순 질문(`"RAG가 뭐야?"`)에서 Agent 답변이 RAG보다 과도하게 길어지는 현상 → MCP가 아닌 `Agent` 계층의 문제**
   - **역할 분리 진단**: MCP Tool(`search_posts`, `get_post`, `ask_board_rag`)은 요청받은 데이터를 정확히 반환하는 **도구 제공 계층**으로 정상 동작했습니다. 답변이 길어진 원인은 **언제 Tool 호출을 멈추고 어떤 분량으로 요약할지 결정하는 `Agent` 계층**에 있었습니다.
   - **구체적 원인 3가지**:
     1. **과도한 연쇄 Tool 호출**: 일반 RAG(`/api/rag/ask`)는 상위 `top_k=3` chunk만 보고 즉시 답을 끝내지만, Agent(`board_qa`)는 관련 글이 많은 개념 질문에서도 `search_posts` 이후 `get_post`로 여러 게시글의 본문·댓글 전체를 추가로 읽어와 컨텍스트가 커졌습니다.
     2. **출력 분량 제약 부재**: 시스템 프롬프트에 `"간결하게 답변하세요"`라는 추상적 지시만 있고 구체적 분량 규칙(예: 3~5문장/불릿 3개 이내)이나 `max_output_tokens` 제한이 없어, 모델이 소제목·구분선까지 포함한 긴 보고서 형태로 응답했습니다.
     3. **플로팅 UI 표현 한계**: 우측 하단 `AI 도우미` 창(`360px`)이 좁고 마크다운 원문(`###`, `**`, `---`)이 그대로 줄바꿈 출력되어 체감 길이가 더 커졌습니다.
   - **해결 방향**: `board_qa`에서 단순 질문은 `ask_board_rag` 1회로 충분하면 추가 `get_post`를 생략하는 **Stopping Policy**를 명시하고, 요청 유형별 분량 가이드·`max_output_tokens`를 적용합니다. *(추가로 MCP `get_post`에도 본문 요약/길이 제한 옵션을 두면 토큰 효율까지 함께 높일 수 있습니다.)*
2. **무관한 입력(`"ㅎㅇ"`) 거절과 RAG vs Agent의 `sources` 일관성**
   - RAG는 유사도 컷오프(1차) + LLM 거절 시 `sources: []` 숨김(2차)을 적용했지만, Agent는 여러 MCP Tool의 출력을 통합하므로 `ask_board_rag` 외의 Tool(`search_posts`, `list_posts`)이 호출된 뒤 거절할 경우 참고 게시글이 남을 수 있는 경계 조건이 존재합니다. → Agent 최종 출력에도 RAG와 동일한 거절 감지 시 `sources: []` 숨김 2차 방어가 필요합니다.
3. **상용 LLM 무료 티어 일시 혼잡(`503 UNAVAILABLE`) 실측**
   - 실제 브라우저 테스트 중 Google Gemini 무료 티어 트래픽 급증으로 `503 UNAVAILABLE (This model is currently experiencing high demand)` 오류가 발생했습니다.
   - 임베딩(`429` 자동 재시도)과 마찬가지로, Agent/채팅 LLM 호출부에도 **짧은 지수 백오프 재시도 + 경량 폴백 모델(`GEMINI_FALLBACK_MODEL`) 전환**을 두어야 실제 시연·서비스 가용성을 확보할 수 있음을 확인했습니다.

### 비교 실험 ③: "AI로 점검" 중복 글 탐지 개선 (Before vs After — Precision vs Recall 균형)

기존 게시글 `#26 Agent 구현 시 무한 루프 방지와 최대 반복 횟수 제한 설계`의 제목·본문을 그대로 붙여넣고 **"AI로 점검"**을 실행했을 때, 정확히 동일한 글 1개만 잡히지 않고 관련 게시글 5개가 함께 노출되는 문제를 발견하고 이를 개선했습니다.

#### 1) 기존(Before)에 관련 게시글이 여러 개 나온 원인
1. **고정 임계값 + `top_k=5` 1차 검색 결과의 무필터 노출**: `search_posts`는 최소 기준(`vector >= 0.65` 또는 FTS5 키워드 일치 + `vector >= 0.45`)만 넘으면 상위 5건을 모두 반환합니다. 그 결과 `#26`(유사도 `0.8735`) 외에도 `Agent/MCP` 주제가 겹친 `#25·#24·#32`와, 본문의 `"무한 루프"` 키워드가 FTS5에 걸린 **`#12 이분 탐색 경계 조건 무한 루프 안 빠지는 팁`(`0.5719`)**까지 함께 반환되었습니다.
2. **RRF 점수의 절대 유사도 격차 평탄화**: 하이브리드 검색의 RRF 공식 $\frac{1}{60+\text{rank}}$ 는 순위만 반영하므로 1위(`0.8735`)와 2~5위(`0.7192~0.5719`) 사이의 큰 유사도 격차(`0.15~0.30`)를 구분하지 못했습니다.
3. **상단 카드와 하단 Agent 판단의 괴리 및 태그 오염**: 하단 `Agent 점검 결과`에서 LLM은 `get_post(26)`을 확인한 뒤 `#26` 1건만 정확히 지목했지만, 상단 카드(`_build_draft_check`)는 `search_posts` 원본 5건을 그대로 표시했고 2위 `#25`의 태그(`#예외처리`, `#로깅`)까지 추천 태그에 섞였습니다.

#### 2) 수정 방향과 변경 내용 (재현율을 해치지 않는 2등급 분리)
단순히 1차 검색(`search_posts`)의 임계값을 높이면 표현을 바꿔 질문한 유사 글까지 놓치는 **재현율(Recall) 하락**이 발생합니다. 따라서 **UI는 그대로 유지한 채**, 검색 계층(Recall)과 표시·판정 계층(Precision)을 분리하도록 백엔드([`app/agent/runner.py`](app/agent/runner.py) `_build_draft_check`, [`app/schemas.py`](app/schemas.py) `AgentDraftCheck`)를 수정했습니다.

- **1차 검색(`search_posts`, `top_k=5`)은 그대로 넓게 유지**하고, 후처리에서 후보를 **`strong_matches`(강한 중복 의심)**와 **`reference_posts`(보조 참고 후보)** 2등급으로 분리했습니다.
- **강한 중복 의심 선별 기준**:
  - 정규화 제목이 기존 게시글과 일치하는 경우 → 완전 일치 글만 `strong_matches`로 선별하고 나머지는 `reference_posts`로 분리
  - 제목이 다르더라도 `vector_score >= 0.78`이면, `vector_score >= 0.70`이면서 1위와의 유사도 격차가 `0.09` 이내인 핵심 유사 글만 `strong_matches`에 포함 *(표현을 바꾼 유사 질문의 재현율 보존)*
  - `strong_matches`가 없을 때는 `vector_score >= 0.65` 후보만 표시하고, 약한 FTS5 일반 단어 일치(`< 0.65`)는 `중복 가능성: 낮음`으로 판정해 신규 주제 오탐을 방지
- **추천 태그 정제**: `strong_matches`가 존재할 때는 해당 핵심 게시글의 태그를 우선 반영해 하위 후보 태그가 섞이지 않도록 수정했습니다.

#### 3) Before vs After 비교 결과

| 구분 | Before (수정 전) | After (수정 후) |
|---|---|---|
| **상단 `관련 게시글 목록`** | `#26`, `#25`, `#24`, `#32`, `#12` (**5건**, 무관한 이분 탐색 글 포함) | **`#26` 1건만 정확히 표시** (`#25·#24·#32·#12`는 API `reference_posts`에 보존) |
| **추천 태그** | `#AI`, `#MCP`, `#Agent`, `#예외처리`, `#로깅` (`#25` 태그 오염) | **`#AI`, `#MCP`, `#Agent`** (`#26` 주제와 100% 일치) |
| **상단 카드 ↔ 하단 Agent 일관성** | 상단 5건 vs 하단 `#26` 1건 (불일치) | **상단 `#26` 1건 ↔ 하단 `#26` 1건 (완전 일치)** |
| **표현 변경 유사 질문 재현율** | 상위 5건 노출 | 1위와 격차 `0.09` 이내 핵심 유사 글(예: `#2`, `#1`) 함께 유지 |

**Before — 수정 전 (`#26` 복붙 시 관련 게시글 5건 노출)**

![AI로 점검 수정 전 화면](docs/images/draft_check_before.png)

**After ① — 수정 후 상단 카드 (`#26` 1건 + `#AI #MCP #Agent` 태그만 깔끔하게 선별)**

![AI로 점검 수정 후 상단 결과](docs/images/draft_check_after_top.png)

**After ② — 수정 후 하단 Agent 점검 결과 및 사용한 MCP Tool (`search_posts`, `get_post`, `generate_post_draft`)**

![AI로 점검 수정 후 하단 상세 및 사용 Tool](docs/images/draft_check_after_detail.png)

## 13. 한계점과 개선 아이디어

- **확장성 · 속도 (실측 근거)**: Pure Python 선형 스캔은 1,000개(`0.64초`)까지는 실용적이지만 **3,000개(`2.0초`), 5,000개(`3.2초`)에서 명확한 병목**이 발생하고 JSON 문자열 저장으로 5,000개당 약 `100 MB`를 차지합니다. → **Float32 바이너리(`BLOB`) + NumPy 벡터화**, 더 커지면 **pgvector / Qdrant / FAISS(HNSW ANN 인덱스)** 또는 **FTS5(`1.7ms`) 기반 1차 후보 축소(2-Stage Retrieval)**로 전환해야 합니다.
- **정밀도 (2·3위 노이즈 감소)**: 하이브리드 검색에서 FTS5 부분 일치로 유입된 2·3위 후보를 **Cross-Encoder Reranker**나 동적 점수 격차 컷오프로 한 번 더 걸러내면 컨텍스트 품질과 토큰 효율을 함께 높일 수 있습니다.
- **Agent 출력 제어 · Tool 호출 효율 · LLM 가용성**: 단순 질문(`"RAG가 뭐야?"`)에서 Agent가 불필요하게 여러 `get_post`를 연쇄 호출해 답변이 장황해지는 문제, 무관 입력 거절 시 `sources` 일관성, 그리고 무료 티어 `503 UNAVAILABLE` 혼잡 오류를 직접 확인했습니다. → **Agent Stopping Policy 강화 + 요청 유형별 분량/`max_output_tokens` 제어 + 거절 시 `sources: []` 2차 방어 + 503 백오프 재시도/폴백 모델 + 플로팅 창 마크다운 렌더링**으로 개선할 수 있습니다.
- **거절 및 참고 글 숨김의 양면성**: 무관한 질문 시 모순을 없애기 위해 참고 게시글을 함께 숨기도록 설계했으나, 반대로 사용자가 **질문을 모호하게 쓰거나 짧은 키워드만 입력해 점수가 문턱을 못 넘거나, AI가 보수적으로 거절 문구를 출력하면 실제 관련 글까지 화면에서 통째로 가려지는 한계**가 있습니다. → 검색 결과는 존재하지만 LLM이 거절한 경우, *"정확한 답변은 어렵지만 유사할 수 있는 글"* 형태로 접힌(토글) 추천 목록을 제공하거나 질의 재작성(Query Expansion)을 붙이는 개선이 가능합니다.
- **비용 · API 한도**: Gemini 무료 티어 임베딩 한도(분당 100건)로 대량 초기 인덱싱 시간이 길어집니다. → 변경된 게시글만 갱신하는 증분 동기화(현재 적용)에 더해, 대규모 초기 적재 시 로컬 임베딩 모델 또는 유료 티어 배치 API를 고려할 수 있습니다.
- **보안 · 운영**: 현재는 로그인 없이 작성자 문자열만 입력하는 구조이므로, 실제 서비스 전환 시 인증/인가, 프롬프트 인젝션 방어, 무료 티어 약관(입력 데이터 학습 활용 가능성) 검토가 필요합니다.

