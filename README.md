# AI Board Assistant

## 1. 프로젝트 소개

<!-- 프로젝트 목적, 해결하려는 사용자 문제, 핵심 기능 요약 -->

## 2. 사용 기술

- Language: Python 3, HTML / CSS / JavaScript
- Frontend: Vanilla HTML / CSS / JavaScript (`fetch` API)
- Backend: FastAPI, Uvicorn, Pydantic
- Database: SQLite (`sqlite3`)
- AI API: (Day 2 연동 예정)
- Vector Store: (Day 2~3 연동 예정)
- MCP / Agent: (Day 4~5 연동 예정)

### 언어 및 기술 선택 이유

- **Python / FastAPI (Backend)**
  - Day 2~5에서 구현할 LLM API 호출, RAG(임베딩·벡터 검색), MCP Tool, Agent까지 **Python 단일 생태계**에서 바로 연동하기 위해 Python을 선택했습니다.
  - Flask 대신 **FastAPI**를 선택한 이유는, Python 타입 힌트와 Pydantic을 통해 API 요청 데이터를 **자동 검증**해 주기 때문입니다.
- **SQLite (Database)**
  - 별도의 DB 서버 프로세스 없이 앱 내부에서 로컬 파일(`data/board.db`)을 직접 읽고 쓰는 내장형(Embedded) DB로, 로컬 개발·시연 환경에서 설치 부담 없이 빠르게 실행할 수 있어 선택했습니다.
- **Vanilla HTML / CSS / JavaScript (Frontend)**
  - 이번 과제의 핵심은 프런트엔드 고도화가 아니라 AI 기능(RAG·MCP·Agent) 구현이고, 게시판 UI는 최소 4개 화면만 필요하므로 React 별도 개발 서버·빌드 설정 없이 FastAPI 서버 하나로 단순하게 운영하기 위해 순수 HTML/CSS/JS(`fetch`)를 선택했습니다.

## 3. 실행 방법과 환경 변수

```bash
# 1. 의존성 설치
pip install -r requirements.txt

# 2. 초기 게시글 시드 데이터 적재 (재실행 시 중복 적재 방지, 초기화는 --reset)
python -m app.seed

# 3. 서버 실행 (접속: http://127.0.0.1:8000)
uvicorn app.main:app --reload
```

`.env` 환경 변수 (`.env.example` 참고):
- `OPENAI_API_KEY`: LLM API 키 (Day 2~5 연동 시 사용)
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
| `POST` | `/api/rag/ask` | 게시판 데이터 기반 RAG 질의응답 (Day 3 예정) |
| `POST` | `/api/agent/run` | 자연어 요청 기반 Agent 실행 (Day 5 예정) |

## 6. 데이터 구조

SQLite(`data/board.db`)에 아래 4개 테이블로 구성하며, [`data/seed_posts.json`](data/seed_posts.json)에 정글 학습 Q&A·알고리즘·OS/네트워크·RAG/MCP·회고 주제의 게시글 **32개**(댓글 40개) 시드 데이터를 포함합니다.

- `posts`: `id`, `title`, `body`, `author`, `created_at`
- `comments`: `id`, `post_id`, `author`, `body`, `created_at`
- `tags`: `id`, `name`
- `post_tags`: `post_id`, `tag_id`

## 7. RAG 구현 방식

<!-- 문서 변환(제목/본문/태그/댓글), Chunking, Embedding, Top-k 검색, 출처 표기, 근거 부족 처리 -->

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
