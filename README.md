# AI 게시판 도우미

## 1. 개요

AI 도우미 기능을 붙이기 위한 최소 게시판입니다 (이슈 #2: API 4개 + 화면 4개).
AI 요약, AI로 점검, AI 도우미는 **화면 배치까지만** 되어 있고, 누르면 "아직 연결되지 않았습니다"가 표시됩니다.

| 위치 | 역할 |
| :--- | :--- |
| `app/main.py` | Flask 라우팅 (화면 4개, API 4개, 오류 응답) |
| `app/schemas.py` | 요청 입력 검증 |
| `app/database.py` | SQLite 스키마, 조회와 저장 |
| `app/seed.py`, `data/seed_posts.json` | 예시 게시글 적재 |
| `app/__init__.py` | `.env` 읽기와 설정값 |
| `app/static/` | 화면 HTML, JS, CSS |
| `tests/test_board.py` | API와 화면 주소 검사 |

## 2. 사용 기술

- Python 3.9 이상, Flask
- SQLite (표준 라이브러리 `sqlite3`)
- HTML, CSS, 바닐라 JavaScript (`fetch`)

## 3. 실행 방법과 환경 변수

프로젝트 폴더에서 실행합니다 (Windows PowerShell).

```powershell
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env
python -m app.seed
python -m app.main
```

macOS/Linux는 `source .venv/bin/activate`, `cp .env.example .env`를 씁니다.
브라우저에서 http://127.0.0.1:5000 을 엽니다.

> `python -m app.seed`는 표를 지우고 새로 만듭니다. 직접 쓴 글도 지워집니다.

| 환경 변수 | 기본값 | 설명 |
| :--- | :--- | :--- |
| `DB_PATH` | `board.db` | SQLite 파일 경로 (상대 경로는 프로젝트 폴더 기준) |
| `PORT` | `5000` | 웹 서버 포트 |

테스트:

```powershell
python -m unittest discover -s tests -v
```

## 4. 웹 화면 설명

| 주소 | 화면 | 구성 |
| :--- | :--- | :--- |
| `/` | 게시글 목록 | 제목, 작성자, 태그, 작성일 |
| `/posts/<id>` | 게시글 상세 | 본문, AI 요약 버튼, 댓글 목록과 작성 |
| `/posts/new` | 게시글 작성 | 제목, 작성자, 본문, 태그, AI로 점검 버튼, 저장 |
| `/assistant` | AI 도우미 | 질문 입력창, 답변 영역, 참고 게시글 목록 |

## 5. API 목록

| 메서드와 경로 | 설명 | 요청 본문 | 성공 응답 |
| :--- | :--- | :--- | :--- |
| `GET /api/posts` | 목록 조회 (최신순) | 없음 | 200 `{"posts": [...]}` |
| `GET /api/posts/<id>` | 상세 조회 (댓글 포함) | 없음 | 200 게시글 객체 |
| `POST /api/posts` | 게시글 작성 | `title`, `body`, `author`, `tags` | 201 `{"post": {...}}` |
| `POST /api/posts/<id>/comments` | 댓글 작성 | `author`, `body` | 201 `{"comment": {...}}` |

회원가입과 로그인은 없으며 `author`는 임의 문자열을 받습니다.

입력 제한: 제목 2~100자, 본문 5~5000자, 작성자 1~30자, 태그 0~5개(각 1~20자), 댓글 1~2000자.

오류 응답은 `{"ok": false, "error_code": "...", "message": "...", "field": "..."}` 모양입니다 (`field`는 해당할 때만).
상태 코드는 400(입력 오류), 404(없음), 413(본문 64KB 초과) 등을 씁니다.
