# AI Board Assistant

## 1. 프로젝트 소개

<!-- 프로젝트 목적, 해결하려는 사용자 문제, 핵심 기능 요약 -->

## 2. 사용 기술

- Language: Python 3, HTML / CSS / JavaScript
- Frontend: Vanilla HTML / CSS / JavaScript (`fetch` API)
- Backend: FastAPI, Uvicorn, Pydantic
- Database: SQLite (`sqlite3`)
- AI API: Google Gemini API Free Tier (`gemini-4-hydrogen`, `gemini-embedding-001`)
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
- `GEMINI_CHAT_MODEL`: 답변 생성 모델 (선택, 기본값: `gemini-4-hydrogen`, 필요 시 `gemini-3.5-flash-lite` 등 변경 가능)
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

### 비교 실험: 기존 Vector 단독 RAG vs 하이브리드 RAG (Vector + SQLite FTS5 + RRF)

동일한 Gemini 임베딩(`gemini-embedding-001`, 768차원)과 평가 질문 22개(일반 자연어 8개 + 짧은 약어·코드·명령어 10개 + 게시판 외 무관 질문 4개)를 기준으로, **소규모(32개)**와 **중규모(300개, 유사 주제 밀집 확장)** 환경에서 성능을 실측 비교했습니다.  
*(재현 명령어: `python scripts/benchmark_rag.py`)*

| 데이터 규모 | 검색 방식 | 전체 Hit@1 | 전체 Hit@3 | MRR | 일반 질문 Hit@1 | 약어·코드 Hit@1 | 약어·코드 Hit@3 | 무관 질문 1차 거절률 | 평균 검색 시간 |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| **32개** | 기존 Vector 단독 | 94.4% | 94.4% | 0.944 | 100.0% | 90.0% | 90.0% | 100.0% | 14.06ms |
| **32개** | **하이브리드 (Vector+FTS5+RRF)** | **100.0%** | **100.0%** | **1.000** | 100.0% | **100.0%** | **100.0%** | 100.0% | 15.28ms |
| **300개** | 기존 Vector 단독 | 94.4% | 94.4% | 0.944 | 100.0% | 90.0% | 90.0% | 100.0% | 114.68ms |
| **300개** | **하이브리드 (Vector+FTS5+RRF)** | **100.0%** | **100.0%** | **1.000** | 100.0% | **100.0%** | **100.0%** | 100.0% | 114.84ms |

### 실험을 통해 직접 발견한 차별점과 인사이트

1. **짧은 약어·하드웨어 용어 검색 누락(False Negative) 해결**
   - `"CR3 TLB"` 질의 시 정답 게시글(#2 *멀티프로세스 vs 멀티스레드 컨텍스트 스위칭 비용 비교*)의 벡터 코사인 유사도는 `0.6350`으로 임계값(`0.65`)에 간발의 차로 미달했습니다.
   - **Vector 단독**에서는 0건(`[]`)으로 오거절되었으나, **하이브리드 RAG**는 SQLite FTS5가 본문·댓글의 `CR3`, `TLB`를 정확히 포착하고 RRF로 결합해 **1위(`#2`)로 복구**했습니다. (약어·코드 Hit@1 `90.0% → 100.0%`, MRR `0.944 → 1.000`)
2. **무관한 질문 거절률 100% 유지 (이중 방어선)**
   - 초기 `min_score=0.55` 설정에서는 `"안녕하세요"`에 무관한 게시글 3개가 딸려 나오는 문제가 있었으나, 임계값을 `0.65`로 조정하고 LLM 거절 응답 시 출처(`sources`)를 비우는 이중 방어를 적용해 32개·300개 모두에서 **무관 질문 4종 100% 1차 거절**을 달성했습니다.
3. **추가 비용·지연 거의 0에 가까운 하이브리드 결합**
   - SQLite 내장 FTS5를 사용하므로 외부 인프라·추가 API 비용이 0원이며, 300개 기준 하이브리드 추가 지연 시간은 **`+0.16ms` (`114.68ms → 114.84ms`)**에 불과했습니다.
4. **32개 → 300개 확장 시 확인한 현실적 트레이드오프**
   - Pure Python 전체 코사인 유사도 스캔 시간은 게시글 수가 약 9.4배 늘어나자 **`14.06ms → 114.68ms`(약 8.1배 선형 증가)**했습니다.
   - Gemini 무료 티어 임베딩 한도(분당 100건)로 인해 32개 인덱싱은 `0.94s`였지만, 300개 인덱싱은 429 대기·재시도를 포함해 `257.86s`가 소요되었습니다.
   - 일부 일반 자연어 질문에서는 1위 정답은 유지하되 FTS5 부분 일치로 인해 2·3위 후보에 관련성이 낮은 글이 소폭 유입되는 현상도 확인했습니다.

## 13. 한계점과 개선 아이디어

- **확장성 · 속도**: 현재 Pure Python 선형 코사인 스캔은 300개에서 `~115ms` 수준으로 실용적이지만, 수천~수만 건 이상으로 커지면 수 초 단위로 느려집니다. → **NumPy 행렬 연산 벡터화** 또는 **pgvector / Qdrant / FAISS(HNSW ANN 인덱스)** 도입이 필요합니다.
- **정밀도 (2·3위 노이즈 감소)**: 하이브리드 검색에서 FTS5 부분 일치로 유입된 2·3위 후보를 **Cross-Encoder Reranker**나 동적 점수 격차 컷오프로 한 번 더 걸러내면 컨텍스트 품질과 토큰 효율을 함께 높일 수 있습니다.
- **비용 · API 한도**: Gemini 무료 티어 임베딩 한도(분당 100건)로 대량 초기 인덱싱 시간이 길어집니다. → 변경된 게시글만 갱신하는 증분 동기화(현재 적용)에 더해, 대규모 초기 적재 시 로컬 임베딩 모델 또는 유료 티어 배치 API를 고려할 수 있습니다.
- **보안 · 운영**: 현재는 로그인 없이 작성자 문자열만 입력하는 구조이므로, 실제 서비스 전환 시 인증/인가, 프롬프트 인젝션 방어, 무료 티어 약관(입력 데이터 학습 활용 가능성) 검토가 필요합니다.
