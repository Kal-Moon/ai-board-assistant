# AI Board Assistant

## 1. 프로젝트 소개

질문 게시판에 AI 도우미를 붙인 웹앱이다. 같은 질문이 반복해서 올라오고, 답이 이미 게시판 어딘가에 있는데 찾기 어렵다는 문제를 풀려고 만들었다.

- **게시판**: 목록(검색, 태그, 정렬), 상세, 글쓰기, 댓글. 로그인 없이 작성자 이름을 직접 입력한다.
- **RAG**: 게시글과 댓글만 근거로 답하고, 출처를 `[게시글 ID]`로 표시한다. 근거가 부족하면 답을 지어내지 않는다.
- **MCP**: 게시판 tool 7개를 MCP 서버로 공개해 외부 AI 클라이언트에서도 쓸 수 있다.
- **Agent**: 자연어 요청을 6가지 유형으로 분류하고, 알맞은 tool을 골라 실행한 뒤 결과를 정리한다.
- **AI로 점검**: 글쓰기 화면에서 초안을 올리기 전에 중복 글, 더 나은 제목, 태그를 제안한다.

## 2. 사용 기술

- Frontend: Jinja 템플릿, 바닐라 JS, CSS(흑백 라운드 디자인, 직접 그린 SVG 아이콘)
- Backend: Python 3.13, Flask, uv
- Database: SQLite
- AI API: OpenAI 호환 Chat Completions(기본 `gpt-6-luns`), 임베딩 `text-embedding-3-small`. `LLM_BASE_URL`을 바꾸면 다른 호환 제공자도 쓸 수 있다.
- Vector Store: Chroma
- MCP / Agent: MCP Python SDK(stdio 서버), 직접 구현한 Agent 실행 루프(tool calling)

## 3. 실행 방법과 환경 변수

```bash
cp .env.example .env                       # LLM_API_KEY 입력
cd app
uv sync                                    # 의존성 설치
uv run python seed.py                      # DB 생성 + data/posts.json 게시글 35개 입력
uv run python rag.py                       # RAG 색인 생성 (Chroma)
uv run flask --app app run --debug         # http://127.0.0.1:5000
```

macOS에서는 `app/run.command`를 더블클릭하면 위 과정을 순서대로 실행하고 브라우저를 연다.

`app/` 안은 기능마다 파일 하나다.

| 파일 | 하는 일 |
|---|---|
| `app.py` | Flask 앱 조립, 공통 오류 처리 |
| `routes.py` | 화면과 API 주소 |
| `db.py`, `schema.sql` | SQLite 테이블과 쿼리 |
| `llm.py` | 모델 호출 (OpenAI 형식 어댑터, 테스트용 fake) |
| `rag.py` | chunk 분할, Chroma 색인, 검색, 질문 답변 |
| `tools.py` | tool 7개와 입력 검증, 호출 로그 |
| `agent.py` | Agent 실행 루프 |
| `mcp_server.py` | tool을 MCP(stdio)로 노출 |
| `seed.py` | `data/posts.json`을 DB에 입력 |
| `config.py` | 루트 `.env` 설정 읽기 |
| `templates/`, `static/`, `tests/` | 화면, JS·CSS, pytest |

```bash
cd app && uv run pytest                    # 테스트 127개 (LLM은 가짜 어댑터로 바꿔 끼워 API 키 없이 동작)
cd app && uv run python mcp_server.py      # MCP 서버 (stdio)
```

`.env` 환경 변수 (`.env.example` 참고, 저장소 루트에 둔다):
- `LLM_API_KEY`: LLM API 키. 유일한 필수 값이다.
- `LLM_BASE_URL`, `CHAT_MODEL`: 제공자 주소와 채팅 모델. tool calling을 지원해야 Agent가 동작한다.
- `EMBEDDING_MODEL`: 임베딩 모델. 바꾸면 색인을 다시 만든다.
- `RAG_MIN_SCORE`, `DUP_HIGH_SCORE`, `DUP_MEDIUM_SCORE`: 근거 부족·중복 판단 임계값(임베딩 모델마다 다르다)
- `SECRET_KEY`: 세션 쿠키(조회수 중복 방지) 서명 키. 비워 두면 `app/.secret_key`를 자동으로 만든다.

## 4. 웹 화면 설명

| 화면 | 주요 기능 |
|---|---|
| 게시글 목록 | 제목, 작성자, 태그, 작성일, 댓글·조회 수 표시. 검색, 인기 태그, 최신순·댓글순·조회순 정렬, 카드 전체 클릭 |
| 게시글 상세 | 본문, 댓글(작성자 입력), AI 요약 버튼, 링크 복사 |
| 게시글 작성 | 제목, 작성자, 본문, 태그 입력 및 "AI로 점검", 임시 저장 |
| AI 도우미 | RAG 질문 또는 Agent 요청 입력, 답변 출력, 참고 게시글과 실행 과정 표시 |

화면 캡처는 [docs/screenshots](docs/screenshots)에 있다. 화면·주소·파일·데이터 구조 전체는 [docs/SITE_STRUCTURE.md](docs/SITE_STRUCTURE.md)에 정리했다. RAG·tool·Agent·MCP의 구현과 동작 방식은 [docs/AI_FEATURES.md](docs/AI_FEATURES.md)에 있다.

## 5. API 목록

| Method | Path | 역할 |
|---|---|---|
| `GET` | `/api/posts` | 게시글 목록 조회 (`q`, `tag`, `page`, `sort`) |
| `GET` | `/api/posts/<id>` | 게시글 상세 조회 |
| `POST` | `/api/posts` | 게시글 작성 (`title`, `body`, `author` 1~50자, `tags` 최대 5개) |
| `POST` | `/api/posts/<id>/comments` | 댓글 작성 (`author`, `body`) |
| `POST` | `/api/posts/<id>/summary` | 게시글·댓글 AI 요약 |
| `POST` | `/api/rag/ask` | 게시판 데이터 기반 RAG 질의응답 |
| `POST` | `/api/rag/reindex` | RAG 색인 다시 만들기 |
| `POST` | `/api/agent/run` | 자연어 요청 기반 Agent 실행 |
| `GET` | `/api/agent/runs/<id>` | Agent 실행 기록 조회 |

## 6. 데이터 구조

| 테이블                         | 내용                             |
| --------------------------- | ------------------------------ |
| `posts`                     | 제목, 본문, 작성자, 작성일, 조회수          |
| `comments`                  | 게시글, 작성자, 본문, 작성일              |
| `tags`, `post_tags`         | 태그와 게시글-태그 연결                  |
| `tool_logs`                 | tool 호출 기록(호출자, 인자, 오류, 소요 시간) |
| `agent_runs`, `agent_steps` | Agent 실행과 단계별 기록               |

Seed data는 [data/posts.json](data/posts.json)의 게시글 35개다. 운영체제, 네트워크, 알고리즘, DB, 협업 등 학습 질문이며, 각 글에 태그와 댓글이 달려 있다. 중복 글 탐지를 시험할 수 있도록 주제가 겹치는 글도 일부 넣었다.

## 7. RAG 구현 방식

1. **문서 변환**: 게시글 하나를 본문 문서와 댓글 묶음 문서로 나눈다. 각 chunk 앞에 제목과 태그를 붙여 chunk만 보고도 어떤 글인지 알 수 있게 한다.
2. **Chunking**: 500자 단위, 80자 겹침(`CHUNK_SIZE`, `CHUNK_OVERLAP`)
3. **Embedding**: `text-embedding-3-small`로 만들어 Chroma에 저장한다. 컬렉션 이름에 임베딩 모델 이름이 들어가서, 모델을 바꿔도 다른 모델의 벡터와 섞이지 않는다.
4. **Top-k 검색**: 질문과 가까운 chunk 5개를 찾고 게시글 단위로 묶는다.
5. **근거 부족 처리**: 유사도가 `RAG_MIN_SCORE`(0.37) 미만이면 근거에서 뺀다. 남은 근거가 없거나 모델이 부족하다고 판단하면 "게시판에서 관련 내용을 충분히 찾지 못했습니다"라고 답한다.
6. **출처 표기**: 답변 문장 끝에 `[게시글 ID]`를 붙이고, 응답에 참고 게시글과 유사도를 함께 돌려준다.

글을 쓰거나 고치면 그 글의 색인을 바로 갱신하고, 지우면 색인에서도 지운다.

## 8. MCP tool 목록

| Tool 이름             | 역할                                      | 입력 검증 / 오류 처리                                      |
| ------------------- | --------------------------------------- | -------------------------------------------------- |
| `search_posts`      | 키워드, 태그, 작성일 범위로 게시글 검색                 | 검색어 1~100자, 태그 최대 5개, `limit` 1~20                 |
| `get_post`          | 게시글 본문과 댓글 조회                           | `post_id` 양의 정수. 없으면 `NOT_FOUND`                   |
| `rag_search`        | 의미 기반 게시글 검색                            | 문장 2~1000자, `top_k` 1~10. 색인이 비면 `INDEX_NOT_READY` |
| `detect_duplicate`  | 초안과 비슷한 글을 찾아 중복 위험(high/medium/low) 판단 | 본문 10~5000자, 제목 200자 이하                            |
| `suggest_tags`      | 글에 맞는 태그 추천                             | 본문 10~5000자, `max_tags` 1~5                        |
| `summarize_thread`  | 게시글과 댓글 흐름 요약                           | `post_id` 양의 정수. 없으면 `NOT_FOUND`                   |
| `create_post_draft` | 주제와 메모로 제목·개요·태그 초안 작성                  | 주제 5~1000자, 메모 3000자 이하                            |

모든 입력은 Pydantic 모델로 검증하고, 실패하면 `INVALID_INPUT`과 어떤 필드가 왜 틀렸는지를 돌려준다. tool은 예외를 밖으로 던지지 않고 항상 `{"ok": true, "data"}` 또는 `{"ok": false, "error": {"code", "message"}}`를 돌려준다. LLM 호출 실패는 `LLM_ERROR`, 없는 tool은 `UNKNOWN_TOOL`이다. 모든 호출은 `tool_logs`에 남는다.

## 9. Agent 처리 흐름

1. **요청 유형 분류(6종)**: 게시판 질문 답변, 중복 글 확인, 글쓰기 보조, 댓글 요약, 운영자 보조, 주간 리포트
2. **Tool 선택**: 유형마다 쓸 수 있는 tool을 정해 두고 그 tool만 모델에 보여 준다. 다른 tool을 부르면 `NOT_ALLOWED`로 막는다.
3. **Tool 실행 반복**: 최대 `AGENT_MAX_STEPS`(6)회 반복한다.
4. **무한 반복 방지**: 같은 인자로 다시 부르거나 한 tool을 3번 넘게 부르면 막는다. 막힌 호출만 2라운드 연속 나오면 멈춘다.
5. **tool 미사용 방지**: 모델이 tool 없이 답하려 하면 한 번 더 요구하고, 그래도 안 부르면 유형별 기본 tool을 코드가 직접 실행한다.
6. **최종 답변**: 실행 기록을 바탕으로 JSON 답변을 받는다. 관련 글, 중복 위험, 태그처럼 실행 기록으로 채울 수 있는 값은 모델 출력보다 실행 기록을 우선한다. 모델이 tool 결과에 없던 게시글 ID를 말하면 버린다.
7. **실패 반영**: 실패한 tool과 이유를 답변 끝과 `failures`에 적는다.
8. **로그 저장**: 실행과 단계를 `agent_runs`, `agent_steps`에 저장하고 `GET /api/agent/runs/<id>`로 다시 볼 수 있다.

## 10. 통합 시나리오 실행 결과

글쓰기 화면에서 아래 초안을 넣고 "AI로 점검"을 눌렀다.

> 프로세스와 스레드 차이를 공부했는데 문맥 교환 비용이 아직 헷갈립니다. 이 질문을 게시판에 올려도 될까요?

1. Agent가 요청을 **중복 글 확인**으로 분류했다.
2. `detect_duplicate`로 비슷한 글을 찾았다(유사도 검색).
3. `get_post`로 가장 가까운 [게시글 4]의 본문과 댓글을 상세 조회했다.
4. `suggest_tags`로 태그를 추천했다.
5. 결과: [게시글 4]가 문맥 교환 비용을 직접 다루고 댓글에 답도 있어서, 새 글보다 그 글에 댓글로 추가 질문하기를 권했다. 참고 글로 [게시글 4]와 [게시글 2]를 보여 주고, 개선 제목과 태그, 사용한 tool(`detect_duplicate`, `get_post`, `suggest_tags`)을 함께 표시했다.

전체 응답은 [docs/test_results.md](docs/test_results.md) 3번 항목에 있다.

## 11. 테스트 질문 5개와 결과

모델 `gpt-5.4-mini`, 임베딩 `text-embedding-3-small`로 실행했다. 전체 응답은 [docs/test_results.md](docs/test_results.md)에 있다.

| 번호 | 테스트 질문 | 실행 결과 요약 (참고 게시글 / 사용 Tool 포함) |
|---|---|---|
| 1 | (RAG) 프로세스와 스레드의 차이가 뭔가요? | 주소 공간 분리와 공유 차이를 설명. 참고 [게시글 2](0.47), [게시글 14](0.38) |
| 2 | (RAG) 김치찌개 맛있게 끓이는 법 알려줘 | 근거 부족으로 판단, 답을 지어내지 않음. 참고 게시글 없음 |
| 3 | (Agent) 이 초안 올려도 될까요? 비슷한 글 확인, 제목·태그 추천 | 중복 위험 판단, [게시글 4]에 댓글 권장. `detect_duplicate`, `get_post`, `suggest_tags` |
| 4 | (Agent) 글쓰기 보조 | 제목 "DP 점화식을 세우는 게 왜 이렇게 어려울까요?", 태그 `DP`, `study`, 본문 개요 제안. `create_post_draft`, `suggest_tags` |
| 5 | (Agent) 댓글 요약 | [게시글 4] 댓글을 TLB 무효화와 캐시 미스 중심으로 요약. `summarize_thread` |

추가로, 없는 게시글을 요약하라고 하면 `NOT_FOUND` 실패를 답변과 `failures`에 반영하는 것도 확인했다.

## 12. 구현하며 배운 점

- 유사도 임계값은 임베딩 모델마다 다르다. 관련 질문과 무관한 질문의 최고 점수를 직접 비교해 보고 0.37, 0.40, 0.55를 정했다.
- 모델에 맡기면 tool을 안 부르거나 같은 호출을 반복하는 경우가 있다. 반복 제한, 중복 호출 차단, 기본 tool 강제 실행은 프롬프트가 아니라 코드로 처리해야 안정적이었다.
- 모델이 말한 게시글 ID를 그대로 믿으면 없는 글이 출처로 나올 수 있다. tool 결과에 실제로 나온 글만 인정하도록 걸렀다.
- DB 성능은 추측하지 않고 `EXPLAIN QUERY PLAN`으로 측정한 뒤, 전체 스캔이 나온 쿼리에만 인덱스를 추가했다.

## 13. 한계점과 개선 아이디어

- **정확도**: 임계값이 고정값이라 게시글이 늘거나 주제가 바뀌면 다시 맞춰야 한다. 재순위(reranker) 모델을 붙이면 나아질 수 있다.
- **비용·속도**: Agent 한 번에 LLM을 여러 번 부른다(분류, tool 반복, 최종 답변). 분류를 규칙 기반으로 먼저 거르거나 결과를 캐시하면 줄일 수 있다.
- **보안**: 로그인이 없어서 작성자 이름을 누구나 쓸 수 있고, 글·댓글을 고치거나 지울 수 없다. 운영하려면 계정 기능과 앞단 서버의 요청 제한이 필요하다.
- **확장성**: SQLite와 로컬 Chroma라서 서버 한 대 기준이다. 여러 대로 늘리려면 DB와 벡터 저장소를 외부 서비스로 옮겨야 한다.
