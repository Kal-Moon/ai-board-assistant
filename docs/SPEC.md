# AI 게시판 도우미 — 구현 명세

> 출처: 과제 "AI 응용한 게시판 도우미" (WEEK16). 체크박스 = 제출 전 확인할 항목.
> 마감: 발표 **목요일 13:00 (4분, README 기반)** · WIL 목요일 18:00 · 팀 리포/Projects 주소 금요일 자정.

---

## 0. 결정 사항 (제안 — 확정 필요)

| 항목 | 제안 | 이유 |
|---|---|---|
| Backend | Flask | 과제 권장 |
| DB | SQLite (posts / comments / tags / post_tags) | 설치 불필요, 파일 하나 |
| Frontend | HTML + CSS + vanilla JS (`fetch`) | 새 프레임워크 학습 금지 |
| LLM | **⚠ 결정 필요**: OpenAI 또는 Anthropic (API 키 필요) | 현재 환경에 API 키 없음 |
| Embedding | OpenAI `text-embedding-3-small` 또는 API 없이 numpy TF-IDF 벡터 | Anthropic은 임베딩 API 없음 |
| Vector Store | numpy 코사인 유사도 (단순 벡터 검색) | 30~100개 글에 충분, 과제 허용 |
| MCP | `mcp` Python SDK(FastMCP) 서버 + 같은 함수를 Agent가 직접 호출 | 실제 MCP 서버 + 테스트 가능 |
| 소스 관리 | 팀 리포 → 개인 branch | 과제 요구 |

---

## 1. 데이터

- [ ] seed 게시글 **30개 이상** DB 저장 (주제: 정글 Q&A, 알고리즘, OS/네트워크, 프로젝트 회고, RAG/AI)
- [ ] 의도적으로 **유사/중복 글** 몇 개 포함 (예: 프로세스 vs 스레드, 문맥 교환) → 중복 탐지 시연용
- [ ] **논쟁성 댓글** 있는 글 1~2개 → 운영자 보조 시연용
- [ ] **이번 주 날짜** 글 다수 → 주간 리포트 시연용

```json
{
  "id": 1,
  "title": "RAG에서 chunk size는 어떻게 정하나요?",
  "body": "문서를 나눌 때 chunk size와 overlap 기준이 궁금합니다.",
  "author": "student01",
  "tags": ["RAG", "embedding", "chunking"],
  "comments": [{"author": "student02", "body": "...", "created_at": "2026-08-05T10:00:00"}],
  "created_at": "2026-08-05T09:30:00"
}
```

테이블: `posts(id, title, body, author, created_at)`, `comments(id, post_id, author, body, created_at)`, `tags(id, name)`, `post_tags(post_id, tag_id)`, `chunks(id, post_id, text, embedding)`, `tool_logs`, `agent_logs`.

---

## 2. 웹 화면

| 화면 | 필수 요소 |
|---|---|
| 게시글 목록 | 제목, 작성자, 태그, 작성일 |
| 게시글 상세 | 본문, 댓글(+댓글 작성), **AI 요약 버튼** |
| 게시글 작성 | 제목, 본문, 태그 입력 → 저장, **"AI로 점검" 버튼** |
| AI 도우미 | 질문 입력, 답변 출력, **참고 게시글 목록** |

로그인/회원가입 없음. 작성자는 자유 문자열.

---

## 3. API

| Method | Path | 역할 |
|---|---|---|
| GET | `/api/posts` | 목록 |
| GET | `/api/posts/<id>` | 상세 (댓글 포함) |
| POST | `/api/posts` | 작성 (저장 시 chunk/embedding 갱신) |
| POST | `/api/posts/<id>/comments` | 댓글 작성 (embedding 갱신) |
| POST | `/api/rag/ask` | `{question}` → `{answer, sources:[{id,title,score}]}` |
| POST | `/api/agent/run` | `{request, draft?}` → `{answer, intent, tools_used, steps, log_id}` |
| POST | `/api/posts/<id>/summary` | (선택) AI 요약 버튼용 — `summarize_thread` 호출 |

---

## 4. RAG

흐름: 질문 → 관련 chunk 검색 → context 구성 → LLM(질문+context) → 출처 포함 답변

- [ ] 문서 변환: `제목 + 본문 + 태그 + 댓글` → 텍스트
- [ ] chunk 분할: 긴 본문은 N자 단위 + overlap (예: 500자 / 100자)
- [ ] chunk별 embedding 생성 후 저장
- [ ] 질문 embedding ↔ chunk embedding 코사인 유사도 **top-k** (k=5)
- [ ] 같은 게시글 chunk는 묶어서 context에 `[#id] 제목` 형식으로 삽입
- [ ] 답변에 **참고 게시글 ID + 제목** 표시
- [ ] **유사도 임계값 미만이면 "근거 부족"** 응답 (LLM 호출 전 차단 + 프롬프트에도 지시)

---

## 5. MCP tools (최소 3개, 제안 5개)

| Tool | 입력 | 출력 |
|---|---|---|
| `search_posts` | `query?`, `tag?`, `date_from?`, `date_to?`, `limit` | 게시글 목록 + 점수 |
| `get_post` | `post_id` | 본문 + 댓글 |
| `summarize_thread` | `post_id` | 본문/댓글 흐름 요약 |
| `suggest_tags` | `title`, `body` | 추천 태그 목록 |
| `detect_duplicate` | `title`, `body` | 유사 글 + 중복 판단 (임계값 기반) |

공통 필수:
- [ ] **입력값 검증** (타입, 필수값, 범위: `post_id` 양수, `limit` 1~20, 날짜 ISO 형식)
- [ ] **오류 응답** 형식 통일: `{"ok": false, "error": {"code": "...", "message": "..."}}`
- [ ] **호출 로그**: tool명, 입력, 성공 여부, 소요시간, 시각 → `tool_logs` 테이블 / 파일
- [ ] 클라이언트 연결 못해도 OK → **테스트 스크립트**로 요청/응답 확인 가능해야 함

---

## 6. Agent

흐름: 요청 이해 → 작업 판단 → tool 선택 → 실행 → 결과 확인 → 최종 답변

- [ ] **요청 유형 분류** (LLM 분류 + 키워드 fallback)
- [ ] RAG 또는 MCP tool **최소 1회** 호출
- [ ] **최대 반복 횟수** (예: 5)
- [ ] **같은 tool+같은 입력 반복 차단**
- [ ] tool 실패 시 **실패 이유를 최종 답변에 반영**
- [ ] 최종 답변에 **사용한 tool 목록** 표시
- [ ] **실행 과정 로그 저장** (`agent_logs`: 요청, 분류, 각 step, 최종 답변)

처리할 요청 유형 (최소 4개, 제안 5개):

| 유형 | 예시 | 주로 쓰는 tool |
|---|---|---|
| 게시판 질문 답변 | "프로세스와 스레드 차이를 설명한 글 찾아줘" | RAG, `search_posts` |
| 중복 글 확인 | "이 질문 새 글로 올려도 될까?" | `detect_duplicate`, `get_post` |
| 글쓰기 보조 | "제목과 태그 추천해줘" | `suggest_tags` |
| 댓글 요약 | "이 게시글 댓글 흐름 정리해줘" | `get_post`, `summarize_thread` |
| 주간 리포트 | "이번 주 많이 나온 주제 알려줘" | `search_posts`(기간) + 태그 집계 |

---

## 7. 통합 시나리오 (시연 필수)

1. 작성 화면에 질문 초안 입력
2. **"AI로 점검"** 클릭 → `/api/agent/run` (intent=중복 확인 + 글쓰기 보조)
3. Agent: `detect_duplicate` / `search_posts`로 유사 글 검색
4. Agent: `get_post`로 관련 글 상세 조회
5. 결과 표시 → 사용자가 참고해 저장

입력 예:
```
프로세스와 스레드 차이를 공부했는데 문맥 교환 비용이 아직 헷갈립니다.
이 질문을 게시판에 올려도 될까요?
```

출력에 반드시 포함:
- [ ] 중복 가능성 판단
- [ ] 관련 게시글 목록
- [ ] 새 글 작성 vs 기존 글 댓글 제안
- [ ] 개선된 제목
- [ ] 추천 태그
- [ ] 사용한 tool 목록

---

## 8. 제출물 / README

- [ ] 실행 가능한 소스 코드 (팀 리포 개인 branch)
- [ ] seed 30개+
- [ ] RAG / MCP / Agent 코드
- [ ] **테스트 질문 5개 + 실행 결과** (README에 실제 출력 붙이기)
- [ ] 배운 점 / 한계점

README 목차: 프로젝트 소개 · 사용 기술 · 실행 방법·환경 변수 · 화면 설명 · API 목록 · 데이터 구조 · RAG 방식 · MCP tool 목록 · Agent 흐름 · 통합 시나리오 결과 · 테스트 질문 5개 · 배운 점 · 한계/개선

---

## 9. 일정 (과제 권장)

| Day | 목표 | 완료 기준 |
|---|---|---|
| 1 | 게시판 기본 | 목록/상세/작성/댓글 API + 화면 |
| 2 | LLM 연결, RAG 준비 | LLM 호출 OK, 게시글 → RAG 문서 |
| 3 | RAG 질의응답 | 출처 있는 답변 |
| 4 | MCP tool | tool 3개+ 동작, 검증/오류/로그 |
| 5 | Agent + 통합 | 브라우저에서 "AI로 점검" 시연 |

## 10. 예상 파일 구조

```
app.py            # Flask 라우트
db.py             # SQLite 스키마, CRUD
seed.py           # 30+ 게시글
llm.py            # LLM/embedding 호출
rag.py            # 문서화, chunk, 검색, 답변
mcp_tools.py      # tool 함수 + 검증 + 로그
mcp_server.py     # FastMCP 서버 (mcp_tools 노출)
agent.py          # 분류, 루프, 로그
static/           # index.html, app.js, style.css
tests/test_tools.py, tests/run_questions.py
README.md
```
