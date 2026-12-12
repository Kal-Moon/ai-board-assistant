# AI Board Assistant

## 1. 프로젝트 소개

<!-- 프로젝트 목적, 해결하려는 사용자 문제, 핵심 기능 요약 -->

## 2. 사용 기술

- Language: Python 3, HTML / CSS / JavaScript
- Frontend: Vanilla HTML / CSS / JavaScript (`fetch` API)
- Backend: FastAPI, Uvicorn, Pydantic
- Database: SQLite (`sqlite3`)
- AI API: Google Gemini API Free Tier (`gemini-4-hydrogen`, `gemini-embedding-001`)
- Vector Store: SQLite `post_chunks` 테이블 + 코사인 유사도 Top-k 검색
- MCP / Agent: (Day 4~5 연동 예정)

### 언어 및 기술 선택 이유

- **Python / FastAPI (Backend)**
  - Day 2~5에서 구현할 LLM API 호출, RAG(임베딩·벡터 검색), MCP Tool, Agent까지 **Python 단일 생태계**에서 바로 연동하기 위해 Python을 선택했습니다.
  - Flask 대신 **FastAPI**를 선택한 이유는, Python 타입 힌트와 Pydantic을 통해 API 요청 데이터를 **자동 검증**해 주기 때문입니다.
- **SQLite (Database & Vector Store)**
  - 별도의 DB/벡터 서버 프로세스 없이 앱 내부에서 로컬 파일(`data/board.db`)을 직접 읽고 쓰는 내장형(Embedded) DB로, 로컬 개발·시연 환경에서 설치 부담 없이 빠르게 실행할 수 있어 선택했습니다.
  - 게시글 수(수십~수백 건) 규모에서는 `post_chunks` 테이블에 chunk 텍스트·메타데이터(`post_id`, `post_title`)·임베딩 벡터를 함께 저장하고 코사인 유사도로 Top-k 검색을 수행하는 방식이 가장 단순하고 `ON DELETE CASCADE`로 삭제 동기화까지 깔끔합니다.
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
- `RAG_MIN_SCORE`: 최소 코사인 유사도 임계값 (선택, 기본값: `0.55`)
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

SQLite(`data/board.db`)에 아래 5개 테이블로 구성하며, [`data/seed_posts.json`](data/seed_posts.json)에 정글 학습 Q&A·알고리즘·OS/네트워크·RAG/MCP·회고 주제의 게시글 **32개**(댓글 40개) 시드 데이터를 포함합니다.

- `posts`: `id`, `title`, `body`, `author`, `created_at`
- `comments`: `id`, `post_id`, `author`, `body`, `created_at`
- `tags`: `id`, `name`
- `post_tags`: `post_id`, `tag_id`
- `post_chunks`: `id`, `post_id`, `post_title`, `chunk_index`, `content`, `embedding`, `updated_at`

## 7. RAG 구현 방식

1. **문서 변환 (`build_post_document`)**: 게시글의 `제목`, `태그`, `본문`, `댓글(작성자·내용)`을 하나의 검색용 텍스트 문서로 결합합니다.
2. **Chunking (`chunk_text`)**: 긴 문서를 `chunk_size=500`, `chunk_overlap=100` 기준으로 줄바꿈/공백 경계를 우선해 분할하며, 여러 chunk로 나뉠 경우 각 후속 chunk 상단에 `[게시글 #ID | 제목: ...]` 헤더를 붙여 문맥을 유지합니다.
3. **Embedding 및 저장 (`embed_texts`, `post_chunks`)**: Gemini `gemini-embedding-001` 모델(768차원, 문서 인덱싱 시 `RETRIEVAL_DOCUMENT`, 질문 시 `RETRIEVAL_QUERY`)로 임베딩 벡터를 생성해 SQLite `post_chunks` 테이블에 메타데이터(`post_id`, `post_title`, `chunk_index`)와 함께 저장합니다.
4. **인덱스 갱신**: 게시글 작성/수정 및 댓글 작성 시 해당 게시글의 chunk만 재임베딩해 동기화하고, 게시글 삭제 시 `ON DELETE CASCADE`로 자동 삭제됩니다. 최초 질의 시 미인덱싱 게시글은 자동으로 지연 인덱싱(`ensure_indexed`)되며, `python -m app.rag --reindex`로 전체 재구축할 수 있습니다.
5. **Top-k 검색 및 근거 부족 처리 (`search_chunks`, `ask_rag`)**: 질문 임베딩과 저장된 chunk 임베딩의 코사인 유사도를 계산해 `RAG_MIN_SCORE`(기본 `0.55`) 이상인 상위 `top_k=3`개 chunk를 추출합니다. 기준을 넘는 게시글이 없으면 LLM을 호출하지 않고 근거 부족 안내를 반환하며, 기준을 넘는 경우에만 `질문 + context`를 `gemini-4-hydrogen`에 전달해 출처(`post_id`, `title`)와 함께 답변합니다.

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

<!-- 핵심 개념 이해, 비교 실험을 통해 직접 발견한 점 -->

## 13. 한계점과 개선 아이디어

<!-- 정확도, 비용, 속도, 보안, 확장성 등 현재 한계와 향후 개선 방향 -->
