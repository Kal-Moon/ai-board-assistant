# AI Board Assistant

## 1. 프로젝트 소개

정글 학습 게시판(Flask + SQLite) 위에 **RAG · MCP · Agent**를 붙인 개인 프로젝트입니다.
게시글 데이터가 검색(RAG), 외부 AI 앱 연결(MCP tool · prompt · resource), 판단(Agent)에 어떻게 쓰이는지 보여 주는 것이 목표입니다.

```text
ai-board-assistant/
├── app/            # Flask 앱, RAG · MCP · Agent, 화면(static/), 테스트(tests/)
├── data/           # 게시글 seed 데이터 33개 (seed_posts.json), 연습용 글 재료 (bulk_facts.txt)
└── docs/           # 구현 명세(SPEC.md), 첫 버전(TF-IDF 검색) 기준 학습 페이지(study-trainer.html, rag-explained.html)
```

## 2. 사용 기술

| 영역 | 기술 |
|---|---|
| Frontend | HTML + CSS + vanilla JS (`fetch`, 해시 라우팅) |
| Backend | Flask 3 |
| DB | SQLite (`posts`, `comments`, `tags`, `post_tags`, `tool_logs`, `agent_logs`, `embeddings`) |
| LLM | Google Gemini (`google-genai` SDK, 기본 모델 `gemini-3.5-flash-lite`, 무료 등급) |
| Embedding / Vector | **Gemini 의미 임베딩** (`gemini-embedding-001`) + numpy 코사인 유사도. 쓸 수 없으면 **로컬 TF-IDF** (한글 2-gram + 단어) |
| MCP | `mcp` Python SDK 2.x 저수준 `Server` (stdio), 스펙 2026-07-28 (`server/discover`, 이전 `initialize` 방식도 받음) |

## 3. 실행 방법과 환경 변수

```bash
pip install -r requirements.txt
cp .env.example .env          # .env에 GEMINI_API_KEY 입력 (Google AI Studio 무료 키, git에 안 올라감)
python app/seed.py            # app/board.db 생성, data/seed_posts.json의 게시글 33개
python app/seed_bulk.py       # (선택) 연습용 글을 더해 1만 개로. 원래 글은 그대로
python app/embed_posts.py     # (선택) 글을 한꺼번에 많이 넣었을 때 임베딩 채우기. 무료 한도 때문에 하루 800개씩
python app/app.py             # http://localhost:5000  (PORT 환경 변수로 변경 가능)
```

| 환경 변수 | 기본값 | 설명 |
|---|---|---|
| `GEMINI_API_KEY` | 없음 | Gemini 호출용 (환경 변수 또는 리포 루트의 `.env`). **없거나 한도 초과면 규칙 기반 fallback**으로 동작 |
| `GEMINI_MODEL` | `gemini-3.5-flash-lite` | 사용할 Gemini 모델 |
| `GEMINI_EMBED_MODEL` | `gemini-embedding-001` | 검색용 임베딩 모델. 바꾸면 `app/rag.py`의 `LIMITS`도 다시 맞춰야 함 |
| `FLASK_DEBUG` | 꺼짐 | `true`면 코드를 고칠 때 서버가 자동으로 다시 시작 |
| `PORT` | `5000` | Flask 포트 |
| `BOARD_DB` | `app/board.db` | SQLite 파일 경로 |

Windows에서 한글 출력이 깨지면 `$env:PYTHONUTF8 = "1"`을 먼저 설정하세요.

테스트:

```bash
python app/tests/test_tools.py      # tool 검증/오류/로그, Agent 가드, 분류, 목록 나누기 (임시 DB, API 키 불필요)
python app/tests/mcp_client.py      # 실제 MCP 프로토콜(stdio)로 tool 목록 조회 + 호출, prompt·resource 확인
python app/tests/run_questions.py   # 테스트 질문 5개 + 통합 시나리오 -> app/tests/results.md (임시 DB 사용)
python app/tests/try_topk.py        # 넘길 글 수와 기준 점수에 따른 검색 성능 비교 (--embedding: 의미 임베딩)
```

## 4. 웹 화면 설명

| 화면 | 주소 | 기능 |
|---|---|---|
| 게시글 목록 | `#/` | 제목, 댓글 수, 작성자, 태그, 작성일 |
| 태그별 목록 | `#/tag/:이름` | 목록이나 상세에서 태그를 누르면 같은 태그의 글만 표시 (대소문자 구분 없음) |
| 게시글 상세 | `#/post/:id` | 본문, 태그, 댓글 + 댓글 작성, **수정 · 숨기기(다시 표시) · 삭제**, **AI 요약** 버튼 (`summarize_thread`), **비슷한 글** 최대 3개 |
| 숨긴 글 | `#/hidden` | 숨긴 글만 표시 (숨긴 글이 있으면 목록 위에 링크) |
| 게시글 수정 | `#/edit/:id` | 작성 화면과 같은 칸에 원래 내용을 채워 수정 |
| 게시글 작성 | `#/new` | 제목, 작성자, 태그, 본문 입력 → 저장, **AI로 점검** 버튼 (Agent) |
| AI 도우미 | `#/ai` | 질문 입력, **RAG 질문**(답변 + 참고 게시글 + 유사도 + LLM에 넘긴 청크를 펼쳐 보는 **근거 보기**) / **Agent 실행**(답변 + 사용 tool + 실행 단계) |

## 5. API 목록

| Method | Path | 역할 |
|---|---|---|
| GET | `/api/posts?page=&tag=&hidden=` | 게시글 목록 한 쪽(50개) `{total, page_size, posts, hidden_total}`. `hidden=1`이면 숨긴 글만 |
| GET | `/api/posts/<id>` | 게시글 상세 (댓글 포함) |
| GET | `/api/posts/<id>/similar` | 비슷한 글 최대 3개 `[{id, title, score, mode}]` |
| POST | `/api/posts` | 게시글 작성 `{title, body, author, tags}` |
| PUT | `/api/posts/<id>` | 게시글 수정 (작성과 같은 입력) |
| DELETE | `/api/posts/<id>` | 게시글과 댓글 삭제. 되돌릴 수 없음 |
| POST | `/api/posts/<id>/hidden` | `{hidden: true}` 숨기기, `{hidden: false}` 다시 표시 |
| POST | `/api/posts/<id>/comments` | 댓글 작성 `{author, body}` |
| POST | `/api/posts/<id>/summary` | AI 요약 (`summarize_thread` tool) |
| POST | `/api/rag/ask` | `{question}` → `{answer, sources[{id,title,score,chunks}], insufficient}` |
| POST | `/api/agent/run` | `{request, draft?: {title, body}, post_id?}` → `{intent, answer, tools_used, failures, steps, log_id}` |
| GET | `/api/logs/tool`, `/api/logs/agent` | 최근 tool 호출 로그 / Agent 실행 로그 |

입력이 잘못되면 `400 {"error": "..."}`, 없는 글은 `404`.

## 6. 데이터 구조

```json
{
  "id": 14,
  "title": "RAG에서 chunk size는 어떻게 정하나요?",
  "body": "문서를 나눌 때 chunk size와 overlap 기준이 궁금합니다. ...",
  "author": "student01",
  "tags": ["RAG", "chunking", "embedding"],
  "comments": [{"id": 20, "author": "student02", "body": "...", "created_at": "2026-12-07T10:00:00"}],
  "created_at": "2026-12-07T09:30:00",
  "updated_at": null,
  "hidden": 0
}
```

`updated_at`은 수정하지 않은 글이면 `null`, `hidden`은 숨긴 글이면 `1`입니다.

Seed 33개 (`data/seed_posts.json`, `python app/seed.py`로 적재) — 운영체제, 네트워크, 알고리즘, RAG/MCP/Agent, 프로젝트 회고, 협업.
시연용으로 **비슷한 글**(#1 프로세스/스레드, #2·#29 문맥 교환), **논쟁 댓글**(#23 탭 vs 스페이스), **이번 주 글**(12/7~12/11)을 일부러 넣었습니다.

연습용 글 9,967개 (`python app/seed_bulk.py`) — 실제로 사람이 쓴 글이 아니라, `data/bulk_facts.txt`의 설명 168개를 서로 다른 주제끼리 둘씩 짝지어 만든 글입니다. 작성자가 모두 `연습봇01`처럼 번호 붙은 `연습봇`이고 날짜는 2024-01-01부터 2026-11-19까지라 주간 리포트에는 나오지 않습니다.

## 7. RAG 구현 방식 (`app/rag.py`)

```
게시글 -> 문서(제목+태그+본문+댓글) -> chunk(300자, overlap 60, 앞에 "[#id] 제목" 부착)
       -> Gemini 의미 임베딩 (실패하면 로컬 TF-IDF) -> 질문 벡터와 코사인 유사도 top-k(5)
       -> 같은 글의 chunk를 글 순서대로 묶어(글당 최대 20개) <post id author date> context 구성 -> Gemini 답변
       -> 출처 [#id] 검사
```

- **의미 임베딩**: 글자가 달라도 뜻이 같으면 찾습니다. 예를 들어 "동적 계획법"으로 물어도 "DP" 글이 나옵니다.
- **로컬 TF-IDF로 대체**: 키가 없거나 한도 초과, 연결 실패면 직접 만든 TF-IDF로 검색해 앱이 멈추지 않습니다. 한국어는 조사 때문에 단어가 잘 안 맞아서 **한글 글자 2-gram + 영문/숫자 단어**를 토큰으로 쓰고, "방법/궁금/나요" 같은 질문 상투어는 불용어로 뺐습니다.
- **임베딩 캐시**: chunk 벡터를 `embeddings` 테이블에 저장해, 글이나 댓글이 추가돼도 새로 생긴 chunk만 API로 보냅니다.
- **근거 부족 처리**: 유사도가 기준 미만이면 LLM을 부르지 않고 "근거가 부족합니다"로 답합니다 (예: "쿠버네티스 배포 방법"). 두 방식은 점수 단위가 달라서 기준을 따로 둡니다(`LIMITS`). 프롬프트에도 "context에 없으면 지어내지 말 것"을 넣었습니다. LLM이 글을 읽고 근거가 부족하다고 하면 참고 글도 보여 주지 않습니다.
- **글이 바뀌었을 때**: 수정, 숨기기, 삭제하면 다음 검색에서 인덱스를 새로 만들고, 쓰지 않게 된 벡터는 지웁니다. 숨긴 글은 목록과 검색에서 빠지고, 번호를 알아도 AI 도구로 읽을 수 없습니다. 수정과 삭제는 화면에서만 할 수 있고 AI 도구로는 만들지 않았습니다.
- **출처 검사**: LLM에 주지 않은 글 번호를 출처로 적으면 "(출처 확인 안 됨)"으로 바꿉니다. 준 글을 엉뚱한 문장에 붙인 것까지는 잡지 못합니다.
- **구분 태그 보호**: 글 속에 `</context>`나 `<post>`가 있으면 힘을 잃게 바꿔 LLM에 넘깁니다.

| 방식 | 근거 부족 기준 | 중복 있음 / 높음 | 비슷한 글 |
|---|---|---|---|
| 의미 임베딩 | 0.66 미만 | 0.72 / 0.78 이상 | 0.81 이상 |
| TF-IDF | 0.16 미만 | 0.2 / 0.35 이상 | 0.1 이상 |

**비슷한 글**: 저장된 벡터끼리 비교하므로 LLM을 쓰지 않고, 이미 임베딩한 글이면 API도 부르지 않습니다. 글끼리 비교하면 점수가 전체적으로 높게 나와 기준을 따로 뒀고, 넘는 글이 없으면 표시하지 않습니다.

**바꾼 이유 (검색 방식 비교)**: 게시글과 다른 말로 쓴 질문 20개와 게시판에 답이 없는 질문 6개로 쟀습니다. 질문 수가 적어 경향으로만 봅니다.

| 방식 | 1등이 정답 | 기준 점수 적용 후 찾은 정답 (k=5) | 답이 없는 질문의 잘못된 통과 |
|---|---|---|---|
| TF-IDF | 11 / 20 | 57% | 1 / 6 |
| 의미 임베딩 | 20 / 20 | 95% | 0 / 6 |
| 하이브리드 (RRF) | 16~18 / 20 | - | - |

질문 목록과 계산은 `app/tests/try_topk.py`에 있고, `--embedding`을 붙이면 의미 임베딩과 세 방식 비교를 다시 실행합니다. 하이브리드는 등수만으로 합쳐 공동 1등이 생기고, 임베딩 값도 호출마다 조금씩 달라 범위로 적었습니다.

하이브리드는 TF-IDF의 오답이 순위를 끌어내려 이 데이터에서는 의미 임베딩만 쓰는 것보다 낮았습니다. 기준 0.66은 새로 만든 질문 30개(답 있음 15, 없음 15)에서도 모두 맞게 갈랐습니다.

**더 큰 시험 (2026-12-14)**: Gemini가 게시글 33개로 만든 질문 132개로, chunk는 그대로 두고 순위 방식만 바꿔 쟀습니다.

| 방식 | 1등이 정답 | 5등 안에 정답 | 쉬운 말·상황으로 쓴 질문 66개 중 1등 |
|---|---|---|---|
| **의미 임베딩 (사용 중)** | **132 (100%)** | **132** | **66** |
| 하이브리드 (RRF, BM25+임베딩) | 125 (95%) | 130 | 59 |
| BM25 | 115 (87%) | 127 | 49 |
| TF-IDF (예비용) | 113 (86%) | 127 | 47 |

- 글에 나온 용어를 그대로 쓴 질문 66개는 네 방식 모두 100%였고, 차이는 쉬운 말로 풀어 쓴 질문에서 났습니다.
- 답이 없는 짧은 질문 60개 중 의미 임베딩은 53개, TF-IDF는 41개를 "근거 부족"으로 걸렀습니다. 기준 0.66도 완벽하지는 않습니다.
- 사람이 만든 공개 질문(KorQuAD) 150개에서는 TF-IDF와 BM25가 97.3%, 의미 임베딩이 94.7%로 오차 범위 안이었습니다. 질문이 본문 단어를 그대로 쓰면 임베딩의 장점이 줄어듭니다.
- 질문과 임베딩이 모두 Gemini 것이라 임베딩에 유리했을 수 있습니다. 이 시험의 질문과 스크립트는 리포에 넣지 않았습니다.

## 8. MCP tool 목록 (+ prompt · resource) (`app/mcp_tools.py`, `app/mcp_server.py`)

MCP 서버가 내놓는 세 가지는 **누가 고르느냐**로 나뉩니다.

| 종류 | 누가 고르나 | 이 서버 |
|---|---|---|
| tool | LLM이 필요할 때 부름 | 5개 (아래 표) |
| prompt | 사용자가 목록에서 고름 | 4개 |
| resource | 앱이나 사용자가 자료로 붙임 | 게시글 하나 = `board://posts/{id}` |

**MCP tool**

| Tool | 입력 | 역할 |
|---|---|---|
| `search_posts` | `query?`, `tag?`, `date_from?`, `date_to?`, `limit(1~50)` | 유사도/태그/기간 검색 + 태그 빈도(`tag_counts`) |
| `get_post` | `post_id` | 본문 + 댓글 조회 |
| `summarize_thread` | `post_id` | LLM으로 질문 요지·댓글 흐름·결론·**분위기(논쟁 여부)** 요약 |
| `suggest_tags` | `title`, `body?` | 유사 글의 태그 + 본문에 나온 기존 태그로 추천 (LLM 불필요) |
| `detect_duplicate` | `title`, `body?` | 유사 글과 중복 수준 `high / possible / low` (기준 점수는 7번 표) |

모든 호출은 `call_tool()` 한 곳을 지납니다.

- **입력 검증**: 모르는 필드, 필수값, 타입(`"1"` ≠ `1`), 범위, 날짜 형식(`YYYY-MM-DD`), 길이
- **오류 응답**: `{"ok": false, "error": {"code": "INVALID_INPUT | NOT_FOUND | UNKNOWN_TOOL | INTERNAL_ERROR", "message": "..."}}`
- **호출 로그**: `tool_logs` 테이블(tool, 입력, 성공 여부, 출력, ms, 시각) + stderr 한 줄 (stdout은 MCP stdio 통신에 쓰이므로)

같은 함수와 설명(`TOOLS`)을 MCP 서버(`mcp_server.py`, 외부 클라이언트용)와 Agent(Gemini 함수 호출)가 함께 씁니다. `app/tests/mcp_client.py`는 실제 MCP 클라이언트로 서버를 띄워 확인합니다:

```
tools: ['search_posts', 'get_post', 'summarize_thread', 'suggest_tags', 'detect_duplicate']
> get_post {'post_id': 99999}
{"ok": false, "error": {"code": "NOT_FOUND", "message": "게시글 #99999이(가) 없습니다"}}
```

**MCP prompt** (`mcp_server.py`의 `PROMPTS`): 사용자가 직접 골라 쓰는 요청서입니다. tool은 LLM이 언제 부를지 정하고, prompt는 사람이 언제 쓸지 정합니다. 지시문은 Agent의 요청 유형별 지시(`agent.EXTRA`)를 그대로 써서 웹의 Agent와 같은 순서로 tool을 부르게 합니다.

| Prompt | 인자 | Agent 요청 유형 |
|---|---|---|
| `check_draft` | `title`(필수), `body` | 중복 글 확인 |
| `weekly_report` | 없음 | 주간 리포트 |
| `thread_summary` | `post_id`(필수, 양의 정수) | 댓글 요약 |
| `moderation` | 없음 | 운영자 보조 |

없는 prompt, 빠진 필수 인자, 숫자가 아닌 `post_id`는 MCP 오류(`-32602`)로 거절합니다. `mcp_client.py`가 prompt 목록, 받은 내용, 세 가지 거절을 확인합니다.

**MCP resource** (`mcp_server.py`의 `list_resources`, `read_resource`): 앱이나 사용자가 대화에 자료로 붙이는 읽기 전용 글입니다. 글 하나가 주소 `board://posts/{id}` 하나이고, 읽으면 `get_post` tool과 같은 본문과 댓글(JSON)이 나옵니다. `call_tool()`을 거치므로 숨긴 글은 tool처럼 없는 글로 보고, 읽은 기록도 `tool_logs`에 남습니다.

| 요청 | 결과 |
|---|---|
| `resources/list` | 최신 글 50개씩. 다음 쪽은 `next_cursor`(마지막으로 받은 글의 `created_at\|id`)로 받음 |
| `resources/templates/list` | `board://posts/{post_id}` 한 개 |
| `resources/read` | 글 하나. 없는 글, 숫자가 아닌 번호, 다른 주소는 `-32602`로 거절 |

글이 1만 개라 목록을 한 번에 보내지 않습니다. 웹 목록처럼 "몇 번째부터"(offset)로 나누면 쪽을 넘기는 사이 새 글이 올라올 때 본 글이 다시 나오므로, "이 글 다음부터" 읽는 키셋 방식(`db.posts_before`)을 씁니다. `test_tools.py`가 중간에 새 글을 넣어 offset은 밀리고 키셋은 밀리지 않는 것을 확인합니다. `mcp_client.py`는 최신 스펙(2026-07-28)의 연결 방식(`initialize` 대신 `server/discover`)으로 서버에 붙고, 두 쪽(100개)이 최신순 목록과 빈틈없이 이어지는지, 글 읽기와 `tool_logs` 기록, 잘못된 주소 4가지와 잘못된 cursor 4가지 거절을 확인합니다.

```
protocol: 2026-07-28
resources: ['[#31] 이번 주 AI 과제 진도 공유', ...] ... next_cursor 2026-11-18T01:52:29|9984
> read_resource board://posts/31 -> [#31] 이번 주 AI 과제 진도 공유 (댓글 1개)
> read_resource board://posts/99999 -> 게시글 #99999이(가) 없습니다
> list_resources cursor=50 -> 잘못된 cursor: 50
```

**외부 AI 앱에 연결하기**: 리포 루트의 `.mcp.json`에 서버 설정이 있습니다. Claude Code로 이 폴더를 열고 `board-helper` 사용을 허용하면, "게시판에서 문맥 교환 글 찾아 줘"처럼 요청할 수 있습니다. prompt는 `/mcp__board-helper__weekly_report`처럼 슬래시 명령으로 고를 수 있습니다. resource는 `@board-helper:board://posts/31`처럼 `@`로 대화에 붙인다고 알려져 있습니다(테스트 클라이언트로만 확인함). 이때 게시글 내용이 그 AI 앱으로도 전송됩니다.

## 9. Agent 처리 흐름 (`app/agent.py`)

```
요청 (+ 작성 중 초안)
 -> 1. 유형 분류 (키워드 규칙, 초안이 있으면 중복 확인)
 -> 2. 유형별 지시를 넣은 system prompt + tool 5개로 Gemini 호출
 -> 3. Gemini가 tool 선택(function_call) -> Runner가 실행 (반복/횟수 가드, 실패 기록)
 -> 4. function_response로 결과를 돌려주고 반복 (최대 6회)
 -> 5. 최종 답변 + 실패한 tool + 사용한 tool 목록 -> agent_logs 저장
```

| 요청 유형 | 예시 | 주로 쓰는 tool |
|---|---|---|
| 게시판 질문 답변 (`qa`) | "프로세스와 스레드 차이를 설명한 글을 찾아줘" | `search_posts`, `get_post` |
| 중복 글 확인 (`duplicate_check`) | "이 질문을 새 글로 올려도 될까?" / AI로 점검 | `detect_duplicate`, `get_post`, `suggest_tags` |
| 글쓰기 보조 (`writing_help`) | "제목과 태그를 추천해줘" | `suggest_tags`, `detect_duplicate` |
| 댓글 요약 (`thread_summary`) | "#16 게시글 댓글 흐름을 정리해줘" | `summarize_thread` |
| 운영자 보조 (`moderation`) | "논쟁이 심한 댓글이 있는지 봐줘" | `search_posts`, `summarize_thread` |
| 주간 리포트 (`weekly_report`) | "이번 주 많이 나온 주제를 알려줘" | `search_posts`(기간, `tag_counts`) |

안전장치:

- **최대 반복** `MAX_STEPS = 6` — 넘으면 함수 호출 모드 `NONE`으로 지금까지 결과만으로 마무리
- **무한 반복 방지** — 같은 tool + 같은 입력은 실행하지 않고 `DUPLICATE_CALL`을 돌려줌, 같은 tool은 최대 3회(`TOO_MANY_CALLS`)
- **tool 최소 1회** — tool 없이 답하려 하면 한 번 "먼저 tool로 확인하라"고 되돌림
- **실패 반영** — 실패한 tool과 이유를 `{"ok": false, "error": ...}` 응답으로 모델에 돌려주고, 최종 답변 아래 "실패한 tool"로도 붙임
- **LLM 장애 시 fallback** — 키 없음/한도 초과 등이면 유형별 고정 계획(같은 tool 사용)으로 답하고 그 사실을 답변 첫 줄에 표시
- **로그** — 매 단계(LLM 응답, tool 입력/출력, 한도 도달, 오류)를 `agent_logs.steps`에 JSON으로 저장, 화면의 "Agent 실행 과정"에서도 볼 수 있음

## 10. 통합 시나리오 실행 결과

작성 화면에 아래 초안을 넣고 **AI로 점검** 클릭 → `/api/agent/run {draft}`.

```
제목: 문맥 교환 비용이 헷갈립니다
본문: 프로세스와 스레드 차이를 공부했는데 문맥 교환 비용이 아직 헷갈립니다. 이 질문을 게시판에 올려도 될까요?
```

Agent 실행 결과 (Gemini `gemini-3.5-flash-lite`, tool 호출 순서: `detect_duplicate` → `get_post` → `suggest_tags`):

```
## 중복 가능성
- 가능성: 있음 (possible)
- 이유: 문맥 교환 비용과 프로세스/스레드의 차이에 관해 이미 토론된 유사한 글이 존재합니다. ...

## 관련 게시글
- [#2] 문맥 교환(context switch) 비용은 정확히 무엇인가요?
- [#29] 스레드 문맥 교환이 프로세스보다 빠른 이유

## 제안
- 새 글 작성 추천 (단, 기존 글에 답변된 내용 외에 헷갈리는 구체적인 지점(캐시 미스, TLB 등)을 추가해서 질문)
- 혹은 [#2] 글의 댓글을 먼저 읽고, 여전히 이해되지 않는 부분을 추가 질문으로 남기기

## 개선된 제목
- 문맥 교환 비용의 정확한 원인(캐시, TLB)이 헷갈립니다

## 추천 태그
- 문맥교환, 운영체제, 스레드, 프로세스

사용한 tool: detect_duplicate, get_post, suggest_tags
```

중복 가능성 · 관련 게시글 · 새 글/댓글 제안 · 개선된 제목 · 추천 태그 · 사용한 tool이 모두 포함됩니다.

## 11. 테스트 질문 5개와 결과

전체 출력은 [app/tests/results.md](app/tests/results.md) (Gemini `gemini-3.5-flash-lite`로 실행).

| # | 질문 | 경로 | 결과 요약 |
|---|---|---|---|
| 1 | 프로세스와 스레드 차이를 설명한 글을 찾아줘 | RAG | 메모리 공유·스택·TLB flush 차이를 문장마다 [#1]·[#29]·[#2] 출처와 함께 설명. 참고: #1 (0.809), #29 (0.76), #2 (0.733) 등 |
| 2 | 쿠버네티스 배포 방법 알려줘 | RAG | 최고 유사도가 기준 0.66 미만 → LLM 호출 없이 **"근거 부족"** (연습용 글을 넣으면 배포 관련 글이 기준을 넘어, LLM이 읽고 "근거 부족"으로 답함) |
| 3 | 이번 주 많이 나온 주제를 알려줘 | Agent · 주간 리포트 | 이번 주 16건을 LLM/RAG/Agent, 협업, 웹, 알고리즘으로 묶어 정리 (`search_posts`) |
| 4 | 논쟁이 심한 댓글이 있는지 봐줘 | Agent · 운영자 보조 | #23 탭 vs 스페이스에서 student20의 공격적 표현과 코치 중재를 찾아냄 (`search_posts`, `summarize_thread`, `get_post`) |
| 5 | #16 게시글 댓글 흐름을 정리해줘 | Agent · 댓글 요약 | 질문 → 설명 → 반문 → 재사용성 답변 흐름, 분위기 "평온한 기술 Q&A" (`summarize_thread`, `get_post`) |

`app/tests/test_tools.py`는 잘못된 tool 입력 8가지와 없는 글·없는 tool 오류, 로그 저장, 반복/횟수 가드, 요청 분류 6종, 임베딩 캐시와 TF-IDF 대체, 목록 나누기(쪽 사이에 새 글이 끼어들 때 offset은 밀리고 키셋은 안 밀림)를 assert로 확인합니다 (LLM 없이 실행되므로 무료 한도를 쓰지 않음).

## 12. 구현하며 배운 점

- **RAG의 품질은 검색이 결정한다.** 처음에는 TF-IDF만 썼는데, 재 보니 정답 글이 기준 점수에서 먼저 버려지고 있었습니다. 의미 임베딩으로 바꾸자 크게 나아졌습니다. TF-IDF를 만들 때는 한국어 단어 단위 TF-IDF는 "스레드와/스레드는"이 다른 단어가 되어 검색이 안 됐고, 2-gram으로 바꾸자 해결됐습니다. 반대로 "방법" 같은 흔한 말이 엉뚱한 글 점수를 올려서 불용어가 필요했습니다.
- **"근거 부족"은 프롬프트만으로는 부족하다.** 유사도 임계값으로 LLM 호출 전에 막아야 안정적입니다. 임계값은 실제 질문(관련/무관)으로 점수를 찍어 보고 정했습니다.
- **MCP tool = 함수 + 스키마 + 검증 + 로그.** tool 본체를 한 곳(`call_tool`)에 두니 MCP 서버와 Agent가 같은 검증·로그를 공유했습니다. stdio MCP 서버에서 `print`가 stdout을 오염시켜 연결이 끊기는 것도 배웠습니다.
- **Agent는 루프 + 가드레일이다.** LLM이 tool을 고르지만 최대 반복, 중복 호출 차단, 실패 전달, 로그는 코드가 책임져야 합니다.
- **SQLite 연결은 직접 닫아야 한다.** `with sqlite3.connect()`는 commit만 하고 close하지 않아서, Windows에서 서버가 켜져 있으면 `seed.py`가 `board.db`를 지우지 못했습니다. `db.conn()`을 commit + close까지 하는 contextmanager로 바꿨습니다.
- **무료 API에는 하루 한도가 있다.** Gemini 무료 등급은 모델마다 하루 요청 수가 정해져 있어서(`gemini-3.5-flash`는 20회), Agent 테스트 몇 번 만에 429가 났습니다. 처음엔 분당 한도로 보고 재시도만 넣었는데, 오류 상세(`QuotaFailure`)를 읽고 하루 한도임을 알았습니다. 한도가 따로 잡히는 lite 모델로 바꾸고, 자체 테스트는 LLM 없이 돌게 했습니다. 한도 초과에도 fallback 덕분에 앱이 멈추지 않았습니다.
- **LLM이 주는 tool 입력도 검증해야 한다.** Gemini는 정수 `16`을 `16.0`으로 보내기도 해서 입력 검증에서 걸렸습니다. Agent에서 정수형 float를 int로 되돌린 뒤 tool을 부르게 했습니다.
- **목록을 나누는 방법은 쓰임새로 고른다.** 웹 목록은 "N쪽으로 바로 가기"가 필요해 offset을 쓰고, MCP resource 목록은 앞으로만 넘기므로 "이 글 다음부터" 읽는 키셋을 썼습니다. offset은 쪽을 넘기는 사이 새 글이 올라오면 본 글이 다시 나옵니다. 키셋은 정렬 순서(`created_at DESC, id DESC`)와 비교 조건을 같게 맞춰야 빠지거나 겹치는 글이 없습니다.
- **MCP 스펙은 계속 바뀐다.** 2026-07-28 스펙에서 `initialize` 인사와 세션이 없어졌습니다. 서버(SDK 2.3)는 옛 방식과 새 방식을 둘 다 받았지만, 테스트가 옛 방식으로만 붙고 있어서 `server/discover`로 바꿨습니다. 테스트가 통과해도 **어느 버전으로 통과했는지**는 따로 확인해야 했습니다.
- **클라이언트가 보내는 값은 숫자처럼 보여도 검사한다.** prompt 인자와 resource 주소는 글자로 옵니다. `"²".isdigit()`은 `True`인데 `int("²")`는 실패해서, `isascii()`도 함께 검사합니다.

## 13. 한계점과 개선 아이디어

- 검색할 때마다 임베딩 API를 부르고 질문과 게시글이 Google로 전송됩니다. 무료 등급은 **분당 한도**가 있어 짧은 시간에 많이 쓰면 TF-IDF로 바뀌고, 이때는 동의어("문맥 교환" ↔ "컨텍스트 스위칭")를 못 찾습니다
- 질문을 **모든 chunk와 비교**합니다. 글 1만 개에서 검색 계산은 0.1초 안쪽이지만, 글이 추가된 뒤 첫 검색은 인덱스를 새로 만드느라 1~2초 걸립니다. 수만 개 이상이면 벡터 DB 필요
- 무료 등급은 임베딩이 **하루 1000개**(검색 질문 포함)라 1만 개를 다 채우는 데 12일쯤 걸립니다. 아직 벡터가 없는 글은 의미 검색에 나오지 않습니다 (`app/embed_posts.py`로 이어서 채움). 최근 7일 안에 쓰거나 댓글이 달린 글은 검색할 때 바로 채웁니다
- 글이 늘면 단어 검색(TF-IDF)이 더 약해집니다. 같은 질문 20개에서 1등이 정답인 경우가 글 33개일 때 11개, 1만 개일 때 9개였습니다
- **원인이 여러 글에 이어진 질문**은 근본 원인까지 잘 찾지 못합니다. 마지막 원인 글은 질문과 닮지 않아 점수가 낮기 때문입니다. 시험용 글을 더해 58개로 만들고 질문 5개를 두 번씩 물은 결과, 근본 원인까지 답한 횟수는 지금 방식 0/10, 점수 순으로 글 2개 더 넣기 2/10, 원인 연결 따라가기(그래프 RAG) 10/10이었습니다. 그래프 없이도 글 20개에 "원인을 끝까지 따라가라"는 지시 한 줄을 더하면 9/10(지시가 없으면 3/10), LLM이 다음 검색어를 정해 다시 찾으면 8/10이었습니다. 지금처럼 글을 최대 5개만 주면 지시를 더해도 0/5였습니다. 다만 AI 코딩 도구로 만든 글 다섯 묶음에 원인 연결을 미리 정확히 적어 둔 작은 시험이고, 글 1만 개에서는 재지 않았습니다. 지금 게시판에는 이런 글이 거의 없고, 어느 방법이든 입력이나 API 호출이 늘어서 넣지 않았습니다. 시험용 글과 스크립트는 리포에 넣지 않았습니다
- 요청 분류가 **키워드 규칙**이라 표현이 다르면 `qa`로 떨어집니다 (LLM이 tool을 고르므로 대부분 복구되지만). → LLM 분류로 개선
- 기준 점수(`LIMITS`)는 seed 데이터와 따로 만든 질문(실제 사용자 질문이 아님)으로만 정했습니다
- 무료 등급 하루 한도 때문에 시연 중 많이 쓰면 fallback으로 바뀔 수 있습니다. → 유료 키 또는 응답 캐시
- 게시글 속에 숨긴 명령(프롬프트 인젝션)은 이 앱이 Gemini를 부를 때마다 붙는 규칙(`llm.GUARD`)으로 줄이지만 **완전히 막지는 못합니다**. 글을 바꾸거나 지우는 tool이 없어 게시글은 안전하고, 답변 내용만 영향을 받을 수 있습니다
- MCP로 연결한 외부 AI 앱(Claude Code 등)에는 `llm.GUARD`가 **전달되지 않습니다**. tool 결과, resource, prompt 모두 그 앱의 LLM이 그대로 읽으므로, 거기서는 그 앱 자체의 방어에 맡겨집니다
- MCP resource 목록은 최신순으로 50개씩 넘기기만 합니다. 태그나 검색어로 거르려면 `search_posts` tool을 써야 합니다. Claude Code에서 `@`로 붙이는 것은 아직 실제 앱에서 확인하지 않았습니다
- 로그인 없음, 작성자는 자유 문자열. 그래서 **누구나 모든 글을 수정, 숨기기, 삭제할 수 있습니다.** 공개 서비스로 쓰려면 로그인과 작성자 확인이 먼저 필요합니다
