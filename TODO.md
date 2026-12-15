# Q&A 게시판 + AI Agent (RAG / MCP)

React · Flask · MySQL · (D2~) 벡터 DB · LLM

## 폴더 구조

```
ai_agent/
├── backend/                 Flask API
│   ├── run.py               실행 진입점                          (완성)
│   └── app/
│       ├── __init__.py      create_app: 조립만                   (완성)
│       ├── config.py        설정 (.env 에서 읽음)                (완성)
│       ├── extensions.py    db, cors 객체                        (완성)
│       ├── serializers.py   모델 → 응답 dict                     TODO(D1)
│       ├── models/          테이블 정의                          TODO(D1)
│       ├── services/        비즈니스 로직 (Agent/MCP 가 재사용)  TODO(D1)
│       ├── api/             라우트 (얇게)                        TODO(D1)
│       ├── utils/           에러, 비밀번호 해시, 페이지네이션    (완성)
│       └── ai/              llm / rag / agent / mcp_client       TODO(D2~D4)
├── frontend/                React (Vite)
│   └── src/
│       ├── api/             axios 호출 함수                      TODO(D1)
│       ├── components/      common / post / comment / agent      TODO(D1)
│       ├── pages/           목록 / 상세 / 작성·수정              TODO(D1)
│       ├── hooks/ utils/
│       ├── App.jsx          라우트                               (완성)
│       └── main.jsx                                              (완성)
├── mcp_server/              게시판 기능을 MCP 도구로 노출        TODO(D4)
└── infra/
    ├── mysql/schema.sql     DB 스키마 (분류는 태그로만)        (완성)
    └── docker-compose.yml   로컬 MySQL (선택)
```

**흐름:** `api`(요청 꺼내기) → `services`(로직, 검증, DB) → `models`(테이블) / 응답은 `serializers`

## 실행

### 1. DB
```powershell
# 로컬 MySQL 이 있으면
mysql -u root -p < infra/mysql/schema.sql
# 없으면 Docker
docker compose -f infra/docker-compose.yml up -d
```

### 2. 백엔드
```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
copy .env.example .env        # DB_PASSWORD 등 채우기
python run.py                 # http://localhost:5000/api/health
```

### 3. 프론트
```powershell
cd frontend
npm install
npm run dev                   # http://localhost:5173  (/api 는 Flask 로 프록시됨)
```

## TODO 찾기
```powershell
# 오늘 할 것만
rg "TODO\(D1" backend frontend/src
```
VS Code 에서는 검색창에 `TODO(D1` 을 입력하면 됩니다.

## 일정 / 체크리스트

### D1: 게시판 기본
- [o] `models/` tag.py → post.py → comment.py
- [o] `serializers.py`
- [o] `services/` post_service → comment_service → tag_service
- [o] `api/` posts.py → comments.py → tags.py
- [o] `frontend/src/api/` posts.js, comments.js
- [o] 페이지: 목록 → 상세(+댓글) → 작성/수정
- [o] 컴포넌트: PasswordModal, CommentItem/Form/List, PostForm, Pagination, TagInput

### D2: RAG
- [o] `ai/llm/client.py` embed
- [o] `ai/rag/` chunker → vector_store → indexer → retriever
- [o] post/comment service 에서 인덱싱 호출, 글 작성 화면 "비슷한 질문"

### D3: Agent
- [o] `ai/agent/` tools → runner → prompts/system.md
- [o] `api/agent.py` 등록, 프론트 AiAnswerButton, AI 댓글 근거 표시
- [o] 챗봇 사이드 패널 `ChatPanel` (접기/펼치기, 대화 유지, 근거 글 링크, 상세 페이지에선 그 글을 맥락으로)

### D4: MCP
- [o] `mcp_server/server.py` 도구 구현
- [o] `ai/mcp_client/` 연결 → Agent 에 도구 추가 (`USE_MCP=1`, 서버 꺼지면 로컬 도구로 대체)

### D5: 버그 수정 · 배포 · 발표

## API 요약

| Method | URL | Body |
|---|---|---|
| GET | /api/posts?tag&q&sort&page&size | |
| POST | /api/posts | author_name, password, title, content, tags[] |
| GET | /api/posts/similar?q&tag&size&exclude | (RAG 의미 검색) |
| GET | /api/posts/:id | |
| PATCH | /api/posts/:id | password, (title, content, tags) |
| DELETE | /api/posts/:id | password |
| POST | /api/posts/:id/verify-password | password |
| POST | /api/posts/:id/like | |
| POST | /api/posts/:id/accept | comment_id, password |
| GET | /api/posts/:id/comments | |
| POST | /api/posts/:id/comments | author_name, password, content, parent_id? |
| PATCH | /api/comments/:id | password, content |
| DELETE | /api/comments/:id | password |
| POST | /api/comments/:id/like | |
| GET | /api/tags | |
| POST | /api/posts/:id/answer | (AI 답변 댓글 생성) |
| POST | /api/chat | (Agent 대화) |

에러 응답 형식: `{"error": "WRONG_PASSWORD", "message": "비밀번호가 일치하지 않습니다."}`
AI 에러: `429 AI_RATE_LIMITED` (Gemini 무료 등급 한도: 모델별 분당 5회·하루 20회, 에이전트 1번 = LLM 3~4회) / `503 AI_UNAVAILABLE` (그 밖의 Gemini 오류·과부하). 원인은 서버 로그 `Gemini API 오류 ...`
