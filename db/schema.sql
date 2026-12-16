-- 테이블 7개와 인덱스 (설계 §5.2). IF NOT EXISTS라서 서버 시작 때 다시 실행해도 기존 행을 건드리지 않는다.
-- 테이블을 지우고 새로 만드는 일은 db/seed.py만 한다.
-- --- 풀이: 1행은 '테이블 7개'라고 적지만 실제로는 9개다(posts, comments, tags, post_tags, rag_chunks, tool_logs, agent_logs, qa_cache, qa_tokens).
-- --- 빠른 답변 캐시용 qa_cache, qa_tokens가 1행 숫자와 맞지 않는다. 숫자가 다른 이유는 코드에서 확인하지 못했다.
-- 게시글 한 건 = 한 행
CREATE TABLE IF NOT EXISTS posts (
  id          INTEGER PRIMARY KEY AUTOINCREMENT,
  title       TEXT NOT NULL,
  body        TEXT NOT NULL,
  author      TEXT NOT NULL,
  author_ip   TEXT NOT NULL DEFAULT '',  -- 작성자 IP (같은 IP에서만 삭제 허용, 시드 글은 빈 문자열)
  -- --- 풀이: 로그인이 없어서 '같은 IP에서 쓴 사람 = 작성자'로 본다. seed 글은 빈 문자열이라 아무도 지울 수 없다.
  created_at  TEXT NOT NULL              -- ISO 8601, database.now_iso()로만 만든다 (§5.6)
-- --- 풀이: '2026-12-15T09:00:00+09:00' 형식. 형식이 모두 같아야 문자열 비교(>=)가 시간 비교와 같아진다(§5.6은 이 저장소에 없는 설계 문서 번호).
);
-- 댓글. 글이 지워지면 ON DELETE CASCADE로 함께 지워진다.
CREATE TABLE IF NOT EXISTS comments (
  id          INTEGER PRIMARY KEY AUTOINCREMENT,
  post_id     INTEGER NOT NULL REFERENCES posts(id) ON DELETE CASCADE,
  author      TEXT NOT NULL,
  body        TEXT NOT NULL,
  author_ip   TEXT NOT NULL DEFAULT '',
  created_at  TEXT NOT NULL
);
-- 태그 이름 목록. COLLATE NOCASE: 'RAG'와 'rag'를 같은 이름으로 보고 UNIQUE가 중복을 막는다.
CREATE TABLE IF NOT EXISTS tags (
  id    INTEGER PRIMARY KEY AUTOINCREMENT,
  name  TEXT NOT NULL UNIQUE COLLATE NOCASE
);
-- 글-태그 연결표 (글 하나에 태그 여러 개, 태그 하나에 글 여러 개). 같은 쌍은 PRIMARY KEY라 두 번 못 들어간다.
CREATE TABLE IF NOT EXISTS post_tags (
  post_id  INTEGER NOT NULL REFERENCES posts(id) ON DELETE CASCADE,
  tag_id   INTEGER NOT NULL REFERENCES tags(id),
  PRIMARY KEY (post_id, tag_id)
);
-- RAG 검색 단위: 글을 잘라 만든 조각(chunk)과 그 벡터. 글 하나 → 조각 여러 개
CREATE TABLE IF NOT EXISTS rag_chunks (
  id               INTEGER PRIMARY KEY AUTOINCREMENT,
  post_id          INTEGER NOT NULL REFERENCES posts(id) ON DELETE CASCADE,
  chunk_index      INTEGER NOT NULL,
  chunk_text       TEXT NOT NULL,
  embedding        BLOB NOT NULL,         -- float32 배열의 bytes
  -- --- 풀이: 벡터(숫자 목록)를 float32 4바이트씩 이어 붙인 값. database.vec_to_blob/blob_to_vec 두 함수로만 쓰고 읽는다.
  embedding_model  TEXT NOT NULL,         -- 어떤 모델로 만든 벡터인가
  -- --- 풀이: 모델이 바뀌면 벡터끼리 비교할 수 없어서 기록해 둔다. 설정과 다르면 rag.check_index가 전체를 다시 만든다.
  updated_at       TEXT NOT NULL,
  UNIQUE (post_id, chunk_index)
-- 한 글 안에서 조각 번호는 하나씩만
);
-- tool 호출 1번 = 1행 (mcp_tools.run_tool이 매번 남긴다)
CREATE TABLE IF NOT EXISTS tool_logs (
  id              INTEGER PRIMARY KEY AUTOINCREMENT,
  trace_id        TEXT NOT NULL,          -- Agent 밖 단독 호출은 'standalone'
  -- --- 풀이: Agent 요청 하나에 속한 호출들은 같은 trace_id를 가진다. 웹 워크벤치에서 직접 부른 호출은 'workbench'다(app.py).
  tool_name       TEXT NOT NULL,
  arguments_json  TEXT NOT NULL,
  status          TEXT NOT NULL,          -- success | validation_error | not_found | execution_error | blocked_repeat
  -- --- 풀이: 오류 코드(VALIDATION_ERROR 등)를 mcp_tools.STATUS 표로 바꾼 값. blocked_repeat는 Agent guard가 막은 호출이다.
  error_code      TEXT,
  result_summary  TEXT,                   -- 결과 앞 200자
  duration_ms     INTEGER,
  created_at      TEXT NOT NULL
);
-- Agent 요청 1번 = 1행 (단계 기록, 사용 tool, 최종 답, 멈춘 이유)
CREATE TABLE IF NOT EXISTS agent_logs (
  id               INTEGER PRIMARY KEY AUTOINCREMENT,
  trace_id         TEXT NOT NULL UNIQUE,
  user_request     TEXT NOT NULL,
  request_type     TEXT,
  steps_json       TEXT NOT NULL,
  used_tools_json  TEXT NOT NULL,
  final_answer     TEXT NOT NULL,
  stop_reason      TEXT NOT NULL,
  response_json    TEXT NOT NULL,         -- failures, warnings까지 담은 응답 전체
  created_at       TEXT NOT NULL
);
-- 빠른 답변 캐시: 질문과 답을 저장해 두고 비슷한 질문이 오면 LLM을 부르지 않고 돌려준다
CREATE TABLE IF NOT EXISTS qa_cache (
  id                  INTEGER PRIMARY KEY AUTOINCREMENT,
  source_post_id      INTEGER REFERENCES posts(id) ON DELETE CASCADE,  -- 특정 글에서 사전 생성된 Q&A일 때 연결
  -- --- 풀이: 글을 저장할 때 그 글로 미리 만들어 둔 캐시면 글 번호가 들어간다. 글이 지워지면 캐시도 함께 지워진다.
  question            TEXT NOT NULL,
  question_norm       TEXT NOT NULL DEFAULT '',    -- 공백/대소문자 정규화 키 (0ms 완전일치 조회)
  -- --- 풀이: 앞뒤 공백을 지우고 소문자로 바꾸고 끝의 ?!. 를 뺀 질문. '0ms'는 측정값이 아니라 'API 호출 없이 문자열 일치로 찾는다'는 뜻이다.
  question_tokens     TEXT NOT NULL DEFAULT '[]',  -- JSON 질문 핵심 토큰 배열
  answer_tokens       TEXT NOT NULL DEFAULT '[]',  -- JSON 답변 핵심 토큰 배열
  question_embedding  BLOB NOT NULL,               -- float32 질문 벡터 (신경망 의미 매칭용)
  -- --- 풀이: '신경망 의미 매칭'은 질문 벡터끼리 코사인 유사도를 비교한다는 뜻이다.
  embedding_model     TEXT NOT NULL,
  quick_summary       TEXT NOT NULL,               -- 백그라운드 정리 요약 (빠른 답변용)
  answer              TEXT NOT NULL,               -- 전체 RAG 답변
  references_json     TEXT NOT NULL,
  ref_post_ids_json   TEXT NOT NULL DEFAULT '[]',  -- 참조 글 ID 목록 (해당 글 변경 시만 선택 무효화)
  -- --- 풀이: 이 답이 참고한 글 번호들. 그 글이 바뀌거나 지워지면 이 캐시만 골라 지운다(database.invalidate_qa_cache_for_post).
  board_stamp         TEXT NOT NULL DEFAULT '',
  -- 저장 당시 청크 상태(rag._board_stamp_str). 코드에서 읽어 쓰는 곳은 찾지 못했다(기록용으로만 쓰는지 미확인).
  distilled           INTEGER NOT NULL DEFAULT 0,  -- 0: 1차 저장, 1: 백그라운드 LLM 정리 완료
  hit_count           INTEGER NOT NULL DEFAULT 0,
  created_at          TEXT NOT NULL,
  updated_at          TEXT NOT NULL
);
-- 단어 → 캐시 번호 색인. 질문 단어로 캐시 후보를 빨리 좁힌다(질문 단어 weight 2.0, 답 단어 1.0).
CREATE TABLE IF NOT EXISTS qa_tokens (
  token     TEXT NOT NULL,
  cache_id  INTEGER NOT NULL REFERENCES qa_cache(id) ON DELETE CASCADE,
  field     TEXT NOT NULL,                         -- 'q' (질문) | 'a' (답변)
  weight    REAL NOT NULL DEFAULT 1.0,
  PRIMARY KEY (token, cache_id, field)
);
-- 인덱스: 자주 거는 조건(작성 시각, 글 번호, trace_id, 단어)으로 찾을 때 테이블 전체를 훑지 않게 한다
CREATE INDEX IF NOT EXISTS idx_posts_created      ON posts(created_at);
CREATE INDEX IF NOT EXISTS idx_comments_post      ON comments(post_id);
CREATE INDEX IF NOT EXISTS idx_chunks_post        ON rag_chunks(post_id);
CREATE INDEX IF NOT EXISTS idx_tool_logs_trace    ON tool_logs(trace_id);
CREATE INDEX IF NOT EXISTS idx_qa_tokens_token    ON qa_tokens(token);
