# 정글 AI 게시판 도우미 (`feat/board-agent-jh`)

정글 학습 게시판(Flask + SQLite + Vanilla JS) 위에 **하이브리드 RAG + 2단계 토큰·신경망 고속 캐시**, **과제 명세 MCP Tool 6종 + 운영자 보조 Tool(총 7종)**, **6가지 요청 유형 자율 Agent**, 그리고 **AI 모니터 · MCP 워크벤치**를 통합 구현한 웹 애플리케이션입니다.

---

## 1. 프로젝트 소개 및 핵심 고도화 포인트

단순 게시판에 LLM을 붙이는 것을 넘어, **게시글 데이터가 RAG 검색 → MCP 도구 호출 → Agent 판단으로 연결되는 전체 파이프라인**을 코드와 UI에서 투명하게 확인·시연할 수 있도록 설계했습니다.

| 영역 | 과제 필수 요구사항 | 이 프로젝트의 구현 & 고도화 |
| :--- | :--- | :--- |
| **게시판 데이터** | Seed 데이터 30개 이상 | **60개 게시글, 99개 댓글, 25개 태그** (운영체제·네트워크·알고리즘·회고 + 운영자 보조용 과열 논쟁 스레드 2건) |
| **RAG** | 문서 변환, 청킹, 임베딩, Top-k 검색, 출처 표시, 근거 부족 처리 | **Vector Cosine + BM25 + RRF 하이브리드 검색**, 선택 2단계 Reranker, **2단계 의미 캐시(`qa_cache`)**, 배치 재인덱싱, 쿼리 임베딩 LRU 캐시, `ai/eval_rag.py` 정량 평가, **`--calibrate` 실측 임계값 보정**, **LLM 호출 0회 유사 게시글 추천** |
| **MCP** | Tool 최소 3개 + 입력 검증·오류 응답·호출 로그 | 과제 명세 **6종 전체**(`search_posts`, `get_post`, `summarize_thread`, `suggest_tags`, `detect_duplicate`, `create_post_draft`) + **`analyze_moderation`** = **총 7종 stdio MCP 서버** 및 웹 워크벤치 |
| **Agent** | 요청 분류, 최소 1회 tool 호출, 반복 방지, 실패 반영, 로그 저장, 최소 4유형 | 과제 명세 **6유형 전체**(`board_qa`, `duplicate_check`, `writing_assist`, `thread_summary`, `moderation`, `weekly_report`) + **단계별 실행 트레이스(소요시간·인자·차단 이유) UI 시각화** |
| **통합 시나리오** | 글쓰기 화면 "AI로 점검" → 중복 판단·제목/태그·참고글 제안 | **"AI 초안 생성"(`create_post_draft`) + "AI로 점검"** 스튜디오, 중복 높음 시 **"기존 글 #N에 댓글 달기" 바로가기 배너**, 원클릭 제목/태그 적용 |

---

## 2. 사용 기술

- **Frontend**: HTML5, CSS3, Vanilla JavaScript (`fetch` API, `textContent` 전용 XSS 안전 렌더링)
- **Backend**: Python 3.14, Flask 3.1
- **Database**: SQLite3 (`WAL` 모드, 외래 키 `ON DELETE CASCADE`, 9개 테이블)
- **AI / LLM**: 멀티 프로바이더 라우터 (`ai/llm_client.py`) — Google Gemini API(`gemini-3.5-flash-lite` + 자동 폴백 `gemini-3.1-flash-lite` → `gemini-2.5-flash-lite`, `gemini-embedding-2` 3072차원) 및 OpenAI 호환 API(**Ollama 로컬 무제한 · Groq 무료 1,000 RPD · OpenRouter**) 지원, 외부 SDK 없이 표준 라이브러리 `urllib` 직접 호출
- **Vector Store & Retrieval**: SQLite `BLOB`(float32) + NumPy 코사인 유사도 행렬 캐시 + 순수 Python BM25·RRF 하이브리드 랭킹 + SQLite 의미 캐시(`qa_cache`, `qa_tokens`)
- **MCP**: `mcp` Python SDK (버전은 `requirements.txt`에 고정하지 않음) (`MCPServer` stdio 전송 + `Client` 데모 스크립트)
- **Testing**: `pytest` (`tests/`의 테스트 함수 **109개**(정적 집계, 실행 통과 여부는 이번에 확인하지 않음))

---

## 3. 실행 방법과 환경 변수

### 환경 변수 (`.env`)
`.env.example`을 복사해 `.env`를 만들고 Gemini API 키를 입력합니다. (`.env`는 `.gitignore`에 포함)

```env
LLM_PROVIDER=gemini
LLM_API_KEY=여기에_Google_AI_Studio_API_키_입력
CHAT_MODEL=gemini-3.5-flash-lite
CHAT_FALLBACK_MODELS=gemini-3.1-flash-lite,gemini-2.5-flash-lite
EMBED_MODEL=gemini-embedding-2
DB_PATH=board.db

# (선택) 2순위 자동 폴백으로 Groq(하루 1,000회) 또는 로컬 Ollama(무제한) 연결 가능 (.env.example 참고)
```

### 설치 및 실행 순서

```powershell
pip install -r requirements.txt
python -m db.seed              # 스키마 생성 + 60개 시드 게시글 적재 (멱등)
python -m ai.rag --reindex     # 전체 게시글 배치 임베딩 (45개 청크)
python app.py                  # http://127.0.0.1:5000 실행
```

### 보조 CLI 명령어

```powershell
python -m ai.rag --calibrate         # 인-도메인/아웃-오브-도메인/중복 초안 임계값 실측
python scripts/mcp_client_demo.py    # stdio MCP 서버 7종 도구 목록·호출·오류 검증 (docs/mcp_demo_output.txt 저장)
pytest -q --ignore=tests/test_scenarios.py   # 오프라인 전체 테스트 (100 passed, 네트워크 호출 0회)
pytest -q tests/test_scenarios.py            # 실제 Gemini API 시나리오 테스트 (docs/results/ 저장)
```

---

## 4. 웹 화면 설명

1. **게시글 목록 (`/`)**
   - 상단 현황 카드(전체 게시글, 최근 7일, RAG 인덱싱 현황, MCP 도구 수)
   - 키워드 검색, 태그 필터(드롭다운 + 인기 태그 빠른 필터 칩), 최근 7일 필터, **의미 검색(RAG) 체크박스**
2. **게시글 상세 (`/posts/<id>`)**
   - 본문, 클릭 가능한 태그, 댓글 목록 및 작성 폼(댓글 저장 시 해당 글 자동 재인덱싱)
   - **AI 스레드 요약** 버튼: `summarize_thread` 결과를 **핵심 질문 / 논의 흐름 / 결론** 구조화 카드로 표시 + 실행 트레이스
   - **비슷한 게시글**: 저장된 `rag_chunks` 벡터 평균 코사인 유사도로 계산 (**추가 LLM 호출 0회**)
3. **게시글 작성 & AI 스튜디오 (`/posts/new`)**
   - **AI 초안 생성** (`create_post_draft` MCP tool): 주제 한 줄 + 글 형식(질문/토론/회고) 선택 → 제목·구조화 본문·태그·체크리스트 자동 생성
   - **AI로 점검** (통합 시나리오): 중복 가능성 배지(`높음/중간/낮음`), 관련 게시글(유사도), 새 글/댓글 제안, 중복 높음 시 **기존 글 #N 댓글 바로가기 버튼**, 개선 제목·추천 태그, **제목/태그 적용**, Agent 실행 트레이스
4. **AI 도우미 (`/assistant`)**
   - **RAG 모드** vs **Agent + MCP 모드** 전환
   - **원클릭 시연 프리셋 9종** (RAG 2건 + Agent 6유형 + 오류 복구 1건)
   - 답변, 근거 청크 스니펫과 벡터/BM25 점수 분해, Agent 단계별 트레이스 타임라인 표시
5. **AI 모니터 · MCP 워크벤치 (`/monitor`)**
   - RAG 인덱스 상태·임계값 확인 및 **전체 배치 재인덱싱** 버튼
   - **MCP Tool 7종 인터랙티브 테스트**: 정상 예시/검증 오류 예시 원클릭 입력 및 실시간 JSON 응답 확인
   - 최근 `agent_logs`(단계별 펼치기) 및 `tool_logs`(상태·소요시간·오류 코드) 실시간 조회

---

## 5. API 목록

### 과제 필수 API (6종)

| Method | Path | 역할 |
| :--- | :--- | :--- |
| `GET` | `/api/posts` | 게시글 목록 조회 (`q`, `tag`, `days`, `limit`, 선택 `semantic=1` 의미 검색) |
| `GET` | `/api/posts/<id>` | 게시글 상세 조회 (본문, 태그, 댓글 포함) |
| `POST` | `/api/posts` | 게시글 작성 + 자동 RAG 인덱싱 (`index_status` 반환) |
| `POST` | `/api/posts/<id>/comments` | 댓글 작성 + 해당 게시글 자동 재인덱싱 |
| `POST` | `/api/rag/ask` | 하이브리드 RAG 기반 질문 답변 (근거 부족 시 LLM 채팅 미호출) |
| `POST` | `/api/agent/run` | 자연어 요청 또는 UI 모드(`draft_review`, `thread_summary`, `create_draft`, `moderation_scan`)로 Agent 실행 |

### 고도화 지원 API (10종)

| Method | Path | 역할 |
| :--- | :--- | :--- |
| `GET` | `/api/posts/<id>/related` | 저장된 임베딩 벡터 재사용 유사 게시글 추천 (LLM 호출 0회) |
| `GET` | `/api/stats` | 게시판 통계, 태그별 건수, RAG 인덱스 현황, 모델·임계값 조회 |
| `GET` | `/api/logs` | 최근 `agent_logs` 및 `tool_logs` 실행 이력 조회 |
| `GET` | `/api/mcp/tools` | 노출된 MCP Tool 7종 메타데이터 및 JSON Schema 조회 |
| `POST` | `/api/mcp/call` | MCP Tool 직접 호출 (공통 래퍼 `run_tool` 검증 및 `tool_logs` 기록) |
| `POST` | `/api/rag/reindex` | 전체 게시글 배치 재인덱싱 실행 |
| `POST` | `/api/rag/quick` | 의미 캐시(`qa_cache`) 우선 빠른 RAG 답변, 미스 시 RAG 후 캐시 저장 |
| `GET` | `/api/rag/cache` | 최근 캐시 항목과 적중 통계 조회 |
| `DELETE` | `/api/rag/cache/<id>` | 캐시 항목 하나 삭제 |
| `POST` | `/api/board/summarize` | 검색 조건(`q`, `tag`, `days`)에 맞는 게시글 목록 요약 |

---

## 6. 데이터 구조

### 게시글 JSON 형식 (`GET /api/posts/<id>`)
```json
{
  "id": 1,
  "title": "프로세스와 스레드는 무엇이 다른가요?",
  "body": "운영체제 수업에서 프로세스와 스레드를 배웠는데...",
  "author": "student01",
  "tags": ["운영체제", "프로세스", "스레드"],
  "comments": [
    {
      "author": "student02",
      "body": "스레드는 같은 프로세스의 코드, 데이터, 힙 영역과 열린 파일을 공유합니다...",
      "created_at": "2026-12-10T21:30:00+09:00"
    }
  ],
  "created_at": "2026-12-10T21:00:00+09:00"
}
```

### SQLite 테이블 (9개, `db/schema.sql`)
- `posts`, `comments`, `tags`, `post_tags`: 게시판 정규화 스키마 (`ON DELETE CASCADE`)
- `rag_chunks`: `post_id`, `chunk_index`, `chunk_text`, `embedding (BLOB float32)`, `embedding_model`, `updated_at`
- `tool_logs`: `trace_id`, `tool_name`, `arguments_json`, `status`, `error_code`, `result_summary`, `duration_ms`, `created_at`
- `agent_logs`: `trace_id`, `user_request`, `request_type`, `steps_json`, `used_tools_json`, `final_answer`, `stop_reason`, `response_json`, `created_at`
- `qa_cache`, `qa_tokens`: 의미 캐시 질문·답변과 토큰 역인덱스 (`qa_tokens`는 `ON DELETE CASCADE`)

---

## 7. RAG 구현 방식 (`ai/rag.py`)

1. **문서 변환 (`build_document`)**: 제목, 작성자, 작성일, 태그, 본문, 댓글 전체를 구조화된 텍스트 문서로 조합합니다.
2. **문장 경계 청킹 (`split_chunks`)**: 500자 초과는 `CHUNK_SIZE=500`, `CHUNK_OVERLAP=100`으로 분할하며, 끝 80자 이내 문장 경계(`. `, `? `, `! `, `\n`)에서 자연스럽게 절단합니다. 각 청크 앞에는 `[제목] ... [태그] ...` 헤더를 붙여 맥락 손실을 방지합니다.
3. **배치 임베딩 & 정규화**: `gemini-embedding-2`로 3072차원 L2-정규화 벡터를 생성해 `rag_chunks`에 저장합니다. `reindex_all()`은 전체 청크를 `EMBED_BATCH=32` 단위로 묶어 HTTP 호출 수를 청크 수÷32회로 줄입니다.
4. **하이브리드 검색 (`search`)**: NumPy 내적(코사인 유사도 `score`)을 중심으로, 순수 Python BM25 어휘 점수(`lexical_score`)와 RRF 순위 융합 점수(`RRF_K=60`)를 조금 보탭니다: `hybrid_score = score + 0.12 * (0.5 * lexical_score + 0.5 * rrf_norm)` (`_rrf_fusion`). `search(rerank=True)`면 제목 커버리지·구문 일치로 다시 채점하는 2단계 경량 Reranker(`rerank_results`, 규칙 기반)를 거칩니다. `TLB`, `TCP 3-way handshake`, `O(n^2)` 같은 전문 용어 검색에 쓰이며, 임계값 판정은 순수 코사인 `score`를 기준으로 정직하게 수행합니다.
5. **실측 임계값 보정 (`--calibrate`)**: `gemini-embedding-2` 실측 결과 인-도메인 질문(`0.7519~0.8371`)과 아웃-오브-도메인 질문(`0.4968~0.6129`), 중복 프로브(`high=0.8076`, `low=0.7329`)를 바탕으로 처음에는 `0.65`로 잡았고, 현재 코드는 `EVIDENCE_THRESHOLD = 0.55`(`config.py`)입니다. `DUP_HIGH = 0.78`, `DUP_MEDIUM = 0.70`을 설정했습니다.
6. **근거 부족 차단 & 효율화**: 최고 코사인 점수가 `0.55` 미만이면 LLM 채팅을 **0회** 호출하고 즉시 `"게시판에서 충분한 근거를 찾지 못했습니다."`를 반환합니다. 또한 동일 질문 임베딩을 LRU 캐시(최대 128건)에 보관하고, 게시글 상세의 유사 게시글 추천은 저장된 벡터를 재사용해 **LLM 호출 0회**로 동작합니다. 부모 글 문맥 확장(`PARENT_CONTEXT_EXPAND`)으로 찾은 청크의 원래 게시글 전체를 답변 문맥으로 넘깁니다.
7. **2단계 의미 캐시 (`lookup_semantic_cache`, `/api/rag/quick`)**: 비슷한 질문이 다시 오면 LLM을 부르지 않고 저장된 답을 돌려줍니다.
   - Stage 0-A: 정규화한 질문이 완전히 같으면 즉시 반환 (임베딩 API 0회)
   - Stage 0-B: 핵심 토큰 Jaccard 유사도 `≥ 0.90`이면 반환 (`qa_tokens` 역인덱스)
   - Stage 1: 후보 최대 64건만 벡터 코사인으로 비교해 `SEMANTIC_CACHE_THRESHOLD = 0.85` 이상이면 반환
   - 근거 부족 답변은 캐시에 넣지 않습니다. 글·댓글이 바뀌면 그 글과 연관된 캐시만 지우고(`invalidate_qa_cache_for_post`), 저장된 벡터를 재사용해 다시 미리 채웁니다(`prewarm_post_qa`, 임베딩 API 0회)
8. **정량 평가 (`python -m ai.eval_rag`)**: 시드 게시글 기준 평가셋으로 Recall@1, Recall@3, MRR, OOD 차단율을 계산하고 순수 벡터와 RRF+Reranker를 비교합니다.

---

## 8. MCP Tool 목록 (`ai/mcp_tools.py`, `ai/mcp_server.py`)

Agent와 stdio MCP 서버(`ai/mcp_server.py`)가 **동일한 `run_tool()` 래퍼**를 공유하므로, 입력 검증(`VALIDATION_ERROR`), 대상 없음(`NOT_FOUND`), 실행 오류(`EXECUTION_ERROR`), 호출 로그(`tool_logs`) 규칙이 일관되게 보장됩니다.

| Tool 이름 | MCP 노출 | 역할 | LLM 사용 |
| :--- | :---: | :--- | :---: |
| `search_posts` | O | 키워드·태그·최근 N일 게시글 검색 및 태그별 빈도 집계 | X |
| `get_post` | O | 게시글 ID로 본문·태그·댓글 전체 조회 | X |
| `summarize_thread` | O | 게시글과 댓글 흐름을 `core_question / flow / conclusion` JSON으로 요약 | O |
| `suggest_tags` | O | 기존 태그 목록을 참고해 제목 후보(1~3개)와 태그(2~5개) 추천 | O |
| `detect_duplicate` | O | 새 글 초안과 유사한 기존 글을 찾고 `high / medium / low` 중복 판정 | X (Embed) |
| `create_post_draft` | O | 주제·메모·형식(question/discussion/retrospective)으로 제목·구조화 본문·태그·체크리스트 생성 | O |
| `analyze_moderation` | O | 최근 다댓글 스레드(또는 특정 글)의 공격적 어조·감정 격화·설전 횟수 탐지 | X |
| `rag_search` | Agent 전용 | 하이브리드 의미 검색 + 근거 충분 여부(`sufficient_evidence`) 반환 | X (Embed) |

### MCP stdio 클라이언트 실측 결과 (`docs/mcp_demo_output.txt`)
- `tools/list`: 7개 tool 및 JSON Schema 정상 응답 확인
- `get_post {post_id: 1}`: `ok: true` + 1번 글 본문/댓글 정상 반환
- `get_post {post_id: 0}`: `ok: false, error_code: "VALIDATION_ERROR", field: "post_id"`
- `analyze_moderation {days: 30}`: `scanned_posts: 9, flagged_count: 2` (`#33`, `#34` high 심각도 탐지)
- `search_posts {days: 7}` × 10회 연속 호출: `10/10` 성공 (stdout JSON-RPC 오염 없음 확인)

---

## 9. Agent 처리 흐름 (`ai/agent.py`)

```text
사용자 요청
  → [Step 0] 유형 분류 (UI mode → LLM JSON → 키워드 폴백 + 정규식 post_id 추출)
  → 필수 입력 사전 검증 (누락 시 missing_input 종료 + 기본 tool 검증 오류 기록)
  → [Loop 1..MAX_STEPS(5)]
       ├─ LLM 호출 (Step 1은 tool_choice="required" 강제)
       ├─ Guard 검증: 허용 tool 목록 / 중복 인자 차단(정규화 비교) / tool당 최대 2회 / 초안 인자 고정
       ├─ run_tool 실행 → 결과/실패 누적 + tool_logs 기록 + 단계별 duration_ms 기록
       └─ LLM 최종 답변 반환 시 종료
  → 필수 tool 미호출 시 코드가 자동 보충(supplemented) 후 tools=None 마무리 호출
  → 인용 검증(citation_mismatch 경고), 실패 tool 사유 병기, agent_logs 저장
```

### 지원 요청 유형 (과제 6유형 전체)
1. **`board_qa`** (게시판 질문 답변): `rag_search`, `search_posts`, `get_post`
2. **`duplicate_check`** (중복 글 확인 / 통합 시나리오): `detect_duplicate`, `get_post`, `suggest_tags`
3. **`writing_assist`** (글쓰기 보조): `suggest_tags`, `create_post_draft`, `search_posts`
4. **`thread_summary`** (댓글 요약): `get_post`, `summarize_thread`
5. **`moderation`** (운영자 보조): `analyze_moderation`, `get_post`, `search_posts`
6. **`weekly_report`** (주간 리포트): `search_posts`, `get_post`

---

## 10. 통합 시나리오 및 테스트 질문 실행 결과

실제 Gemini API(`gemini-3.6-flash` + `gemini-embedding-2`)로 실행한 JSON 원문은 `docs/results/`에 저장되어 있습니다.

### 통합 시나리오 (`docs/results/q2.json`)
- **입력 초안**: `"프로세스와 스레드 차이를 공부했는데 문맥 교환 비용이 아직 헷갈립니다.\n이 질문을 게시판에 올려도 될까요?"`
- **실행 흐름**: `detect_duplicate`(812ms, 성공) → `get_post(#2)`(7ms) → `get_post(#1)`(8ms) + `suggest_tags`(30초 시간 초과 발생 시 오류 사유 투명 보고)
- **구조화 결과**:
  - 중복 가능성: **`high`** (`#2 문맥 교환(context switching) 비용은 왜 생기나요?`, 유사도 `0.8076`)
  - 관련 게시글: `#2 (0.8076)`, `#1 (0.7588)`, `#3 (0.7216)`
  - 제안: **`기존 글 #2에 댓글로 질문`** (UI에서 `#2` 댓글 폼 바로가기 버튼 표시)
  - 사용한 tool: `detect_duplicate`, `suggest_tags`, `get_post`

### 테스트 질문 6건 실측 요약

| 번호       | 유형              | 테스트 질문                                  | 핵심 실행 결과                                                                                                                                    | 저장 파일                   |
| :------- | :-------------- | :-------------------------------------- | :------------------------------------------------------------------------------------------------------------------------------------------ | :---------------------- |
| **Q1**   | RAG 질문 답변       | "프로세스와 스레드 차이를 설명한 글을 찾아줘"              | 근거 충분(`score 0.7519`, `lexical 1.0`). `#1, #3, #2` 출처를 정확히 인용해 주소 공간·스택·TLS·TLB 비용 정리                                                       | `docs/results/q1.json`  |
| **Q2**   | 통합 시나리오 (중복 확인) | 문맥 교환 질문 초안 점검 (`mode=draft_review`)    | `duplicate_level: high`, `#2` 글 댓글 질문 제안, 도구 부분 타임아웃 시에도 중복 결과 + 실패 사유 정상 보고                                                                | `docs/results/q2.json`  |
| **Q3**   | 댓글 요약           | "3번 게시글의 본문과 댓글 흐름을 정리해줘"               | `summarize_thread` 30초 타임아웃 발생 시 **Agent가 자율적으로 `get_post(3)`로 전환**해 본문·댓글 5개를 읽고 핵심 질문/흐름/결론 완성 + 실패 사유 명시                                 | `docs/results/q3.json`  |
| **Q4**   | 주간 리포트          | "이번 주 게시판에 가장 많이 나온 주제와 핵심 질문을 정리해줘"    | `search_posts(days=7, limit=20)` + `get_post(#1, #2)` 호출, 3번째 이후 `get_post`는 `per_tool_limit` 가드로 안전 차단 후 1위 운영체제(4건)·2위 협업(3건)·알고리즘(3건) 정리 | `docs/results/q4.json`  |
| **Q5-a** | RAG 근거 부족       | "양자 컴퓨터 큐비트 에러 정정 알고리즘에 대한 게시글을 찾아줘"    | `sufficient_evidence: false`, `references: []`, **LLM 채팅 0회 호출** 후 근거 부족 반환                                                                 | `docs/results/q5a.json` |
| **Q5-b** | Tool 오류 복구      | "9999번 게시글을 요약해줘"                       | `summarize_thread(9999)` → `NOT_FOUND` 오류 사유를 최종 답변에 반영(`stop_reason: final_answer`) + 모델의 오타 `#999`까지 `citation_mismatch` 경고가 자동 포착        | `docs/results/q5b.json` |
| **Q6**   | 운영자 보조 (보너스)    | "최근 게시판에 논쟁이 심하거나 감정적으로 과열된 댓글이 있는지 봐줘" | `analyze_moderation`(14ms) 실행 → `#33`(Heat 22, high), `#34`(Heat 16, high) 문제 발언 인용 및 건설적 중재안 생성 (`9.9초`, 채팅 3회)                            | `docs/results/q6.json`  |
|          |                 |                                         |                                                                                                                                             |                         |

---

## 11. 구현하며 배운 점과 한계,그리고 개선(top-down 방식기준)
