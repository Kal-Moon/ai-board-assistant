# AI Board Assistant

## 1. 프로젝트 소개

<!-- 프로젝트 목적, 해결하려는 사용자 문제, 핵심 기능 요약 -->

## 2. 사용 기술

- Language: Python 3, HTML / CSS / JavaScript
- Frontend: Vanilla HTML / CSS / JavaScript (`fetch` API)
- Backend: FastAPI, Uvicorn, Pydantic
- Database: SQLite (`sqlite3`)
- AI API: Google Gemini API Free Tier (`gemini-3.5-flash-lite`, `gemini-embedding-001`)
- Vector Store: SQLite `post_chunks` + `post_chunks_fts` (FTS5 `trigram`) 기반 **하이브리드 검색 (Vector + BM25 + RRF)**
- MCP / Agent: (Day 4~5 연동 예정)

### 언어 및 기술 선택 이유

- **Python / FastAPI (Backend)**
  - Day 2~5에서 구현할 LLM API 호출, RAG(임베딩·벡터 검색), MCP Tool, Agent까지 **Python 단일 생태계**에서 바로 연동하기 위해 Python을 선택했습니다.
  - Flask 대신 **FastAPI**를 선택한 이유는, Python 타입 힌트와 Pydantic을 통해 API 요청 데이터를 **자동 검증**해 주기 때문입니다.
- **SQLite (Database & Hybrid Search Store)**
  - 별도의 DB/검색 서버 프로세스 없이 앱 내부에서 로컬 파일(`data/board.db`)을 직접 읽고 쓰는 내장형(Embedded) DB로, 로컬 개발·시연 환경에서 설치 부담 없이 빠르게 실행할 수 있어 선택했습니다.
  - `post_chunks` 테이블(임베딩 벡터)과 SQLite 내장 전문 검색 엔진인 `post_chunks_fts`(FTS5 `trigram` BM25)를 하나의 DB 파일에서 함께 관리해, 추가 인프라나 API 비용 없이 **하이브리드 RAG**를 구현했습니다.
- **Vanilla HTML / CSS / JavaScript (Frontend)**
  - 이번 과제의 핵심은 프런트엔드 고도화가 아니라 AI 기능(RAG·MCP·Agent) 구현이고, 게시판 UI는 최소 4개 화면만 필요하므로 React 별도 개발 서버·빌드 설정 없이 FastAPI 서버 하나로 단순하게 운영하기 위해 순수 HTML/CSS/JS(`fetch`)를 선택했습니다.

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
python -m uvicorn app.main:app --reload
```

`.env` 환경 변수 (`.env.example` 참고):
- `GEMINI_API_KEY`: Google AI Studio 무료 티어 API 키 (필수, RAG 임베딩 및 답변 생성에 사용)
- `GEMINI_CHAT_MODEL`: 답변 생성 모델 (선택, 기본값: `gemini-3.5-flash-lite`, 필요 시 `gemini-4-hydrogen` 등 변경 가능)
- `GEMINI_EMBEDDING_MODEL`: 임베딩 모델 (선택, 기본값: `gemini-embedding-001`)
- `RAG_MIN_SCORE`: 최소 코사인 유사도 임계값 (선택, 기본값: `0.65`)
- `DATABASE_PATH`: SQLite DB 파일 경로 (기본값: `data/board.db`)
- `PORT`: 서버 포트 (기본값: `8000`)

## 4. 웹 화면 설명

| 화면 | 주요 기능 |
|---|---|
| 게시글 목록 | 제목, 작성자, 태그, 작성일 표시 |
| 게시글 상세 | 본문, 댓글 목록/작성, 수정·삭제, AI 요약 버튼 |
| 게시글 작성 / 수정 | 제목, 작성자, 태그(선택), 본문(선택) 입력 및 "AI로 점검" |
| AI 도우미 (우측 하단 창) | 어느 화면에서나 열고 닫는 플로팅 봇 창, 질문 입력, 답변 출력, 참고 게시글 표시 |

## 5. API 목록

| Method | Path | 역할 |
|---|---|---|
| `GET` | `/api/posts` | 게시글 목록 조회 |
| `GET` | `/api/posts/<id>` | 게시글 상세 조회 |
| `POST` | `/api/posts` | 게시글 작성 |
| `PUT` | `/api/posts/<id>` | 게시글 수정 |
| `DELETE` | `/api/posts/<id>` | 게시글 삭제 |
| `POST` | `/api/posts/<id>/comments` | 댓글 작성 |
| `POST` | `/api/rag/ask` | 게시판 데이터 기반 RAG 질의응답 |
| `POST` | `/api/agent/run` | 자연어 요청 기반 Agent 실행 (Day 5 예정) |

## 6. 데이터 구조

SQLite(`data/board.db`)에 아래 5개 일반 테이블 + 1개 FTS5 가상 테이블로 구성하며, [`data/seed_posts.json`](data/seed_posts.json)에 정글 학습 Q&A·알고리즘·OS/네트워크·RAG/MCP·회고 주제의 게시글 **32개**(댓글 40개) 시드 데이터를 포함합니다.

- `posts`: `id`, `title`, `body`, `author`, `created_at`
- `comments`: `id`, `post_id`, `author`, `body`, `created_at`
- `tags`: `id`, `name`
- `post_tags`: `post_id`, `tag_id`
- `post_chunks`: `id`, `post_id`, `post_title`, `chunk_index`, `content`, `embedding`, `updated_at`
- `post_chunks_fts` (FTS5 `trigram` 가상 테이블): `chunk_id`, `post_id`, `post_title`, `content`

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

| Tool 이름 | 역할 | 입력 검증 / 오류 처리 |
|---|---|---|
| | | |

## 9. Agent 처리 흐름

<!-- 요청 유형 분류(4종 이상), Tool 선택/실행, 최대 반복 제한, 무한 반복 방지, 실패 반영, 로그 저장 -->

## 10. 통합 시나리오 실행 결과

<!-- 초안 입력 → "AI로 점검" → 유사 글 검색 → MCP 상세 조회 → 중복/제목/태그/참고 글/사용 Tool 제안 결과 -->

## 11. 테스트 질문 5개와 결과

| 번호 | 테스트 질문 | 실행 결과 요약 (참고 게시글 / 사용 Tool 포함) |
|---|---|---|
| 1 | | |
| 2 | | |
| 3 | | |
| 4 | | |
| 5 | | |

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

