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

- Python 3.9 이상, Flask 3.x (`flask>=3.0,<4`)
- SQLite (표준 라이브러리 `sqlite3`)
- HTML, CSS, 바닐라 JavaScript (`fetch`)
- 테스트: Python 표준 라이브러리 `unittest`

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
브라우저에서 http://127.0.0.1:5000 을 엽니다 (`PORT`를 바꾸면 해당 포트로 접속).

`python -m app.seed`는 예시 게시글 32개(댓글 포함)를 적재합니다. `python -m app.main`만 실행해도 빈 테이블은 자동 생성됩니다.

> `python -m app.seed`는 표를 지우고 새로 만듭니다. 직접 쓴 글도 지워집니다.

| 환경 변수 | 기본값 | 설명 |
| :--- | :--- | :--- |
| `DB_PATH` | `board.db` | SQLite 파일 경로 (상대 경로는 프로젝트 폴더 기준) |
| `PORT` | `5000` | 웹 서버 포트 |

`.env` 파일이 없어도 기본값으로 실행되며, 쉘에 이미 설정된 환경 변수가 `.env`보다 우선합니다.

테스트 (임시 DB를 사용하므로 기존 `board.db`는 건드리지 않습니다):

```powershell
python -m unittest discover -s tests -v
```

## 4. 웹 화면 설명

| 주소 | 화면 | 구성 |
| :--- | :--- | :--- |
| `/` | 게시글 목록 | 제목(상세 이동), 작성자, 태그, 작성일 (최신순) |
| `/posts/<id>` | 게시글 상세 | 제목, 작성자, 작성일, 태그, 본문, AI 요약 버튼·결과 영역(미연결), 댓글 수, 댓글 목록과 작성 |
| `/posts/new` | 게시글 작성 | 제목, 작성자, 본문, 태그(쉼표 구분·최대 5개), AI로 점검 버튼(미연결), 저장(완료 시 상세 이동) |
| `/assistant` | AI 도우미 | 질문 입력창(최대 500자)·보내기(미연결), 답변 영역, 참고 게시글 목록 |

## 5. API 목록

| 메서드와 경로 | 설명 | 요청 본문 (`application/json`) | 성공 응답 |
| :--- | :--- | :--- | :--- |
| `GET /api/posts` | 목록 조회 (최신순) | 없음 | 200 `{"posts": [...]}` |
| `GET /api/posts/<id>` | 상세 조회 (댓글 포함) | 없음 | 200 게시글 객체 |
| `POST /api/posts` | 게시글 작성 | `title`, `body`, `author`, `tags`(선택) | 201 `{"post": {...}}` |
| `POST /api/posts/<id>/comments` | 댓글 작성 | `author`, `body` | 201 `{"comment": {...}}` |

회원가입과 로그인은 없으며 `author`는 임의 문자열을 받습니다.

응답 필드 (`created_at`은 `+09:00` 초 단위 ISO-8601 문자열):
- 목록 항목(`posts[]`): `id`, `title`, `author`, `tags`, `created_at` (`body`, `comments` 미포함)
- 상세·작성 응답(`GET /api/posts/<id>`, `post`): `id`, `title`, `body`, `author`, `tags`, `comments`, `created_at`
- 댓글 항목(`comments[]`, `comment`): `author`, `body`, `created_at` (작성순 정렬)

입력 규칙:
- 제목 2~100자, 본문 5~5000자, 작성자 1~30자, 태그 0~5개(각 1~20자), 댓글 1~2000자
- `POST` 요청은 `Content-Type: application/json` 객체 본문이 필요하며, 문자열 필드는 앞뒤 공백을 제거해 검증·저장합니다.
- `tags`는 문자열 배열(생략 시 `[]`)로 받으며, 앞쪽 `#`·공백 제거와 대소문자 무시 중복 제거를 수행합니다.

오류 응답(`/api/` 경로 적용)은 `{"ok": false, "error_code": "...", "message": "...", "field": "..."}` 모양입니다 (`field`는 해당할 때만).
- `400` `VALIDATION_ERROR`: 입력값 검증 실패 또는 잘못된 JSON 본문
- `404` `NOT_FOUND`: 없는 게시글 ID 또는 없는 API 경로
- `405` `METHOD_NOT_ALLOWED`: 지원하지 않는 HTTP 메서드
- `413` `PAYLOAD_TOO_LARGE`: 요청 본문 64KB 초과
- `500` `INTERNAL_ERROR`: 서버 내부 오류
