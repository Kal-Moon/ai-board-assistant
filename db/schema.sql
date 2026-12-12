-- 테이블 7개와 인덱스 (설계 §5.2). IF NOT EXISTS라서 서버 시작 때 다시 실행해도 기존 행을 건드리지 않는다.
-- 테이블을 지우고 새로 만드는 일은 db/seed.py만 한다.
CREATE TABLE IF NOT EXISTS posts (
  id          INTEGER PRIMARY KEY AUTOINCREMENT,
  title       TEXT NOT NULL,
  body        TEXT NOT NULL,
  author      TEXT NOT NULL,
  author_ip   TEXT NOT NULL DEFAULT '',  -- 작성자 IP (같은 IP에서만 삭제 허용, 시드 글은 빈 문자열)
  created_at  TEXT NOT NULL              -- ISO 8601, database.now_iso()로만 만든다 (§5.6)
);
CREATE TABLE IF NOT EXISTS comments (
  id          INTEGER PRIMARY KEY AUTOINCREMENT,
  post_id     INTEGER NOT NULL REFERENCES posts(id) ON DELETE CASCADE,
  author      TEXT NOT NULL,
  body        TEXT NOT NULL,
  author_ip   TEXT NOT NULL DEFAULT '',
  created_at  TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS tags (
  id    INTEGER PRIMARY KEY AUTOINCREMENT,
  name  TEXT NOT NULL UNIQUE COLLATE NOCASE
);
CREATE TABLE IF NOT EXISTS post_tags (
  post_id  INTEGER NOT NULL REFERENCES posts(id) ON DELETE CASCADE,
  tag_id   INTEGER NOT NULL REFERENCES tags(id),
  PRIMARY KEY (post_id, tag_id)
);
CREATE TABLE IF NOT EXISTS rag_chunks (
  id               INTEGER PRIMARY KEY AUTOINCREMENT,
  post_id          INTEGER NOT NULL REFERENCES posts(id) ON DELETE CASCADE,
  chunk_index      INTEGER NOT NULL,
  chunk_text       TEXT NOT NULL,
  embedding        BLOB NOT NULL,         -- float32 배열의 bytes
  embedding_model  TEXT NOT NULL,         -- 어떤 모델로 만든 벡터인가
  updated_at       TEXT NOT NULL,
  UNIQUE (post_id, chunk_index)
);
CREATE TABLE IF NOT EXISTS tool_logs (
  id              INTEGER PRIMARY KEY AUTOINCREMENT,
  trace_id        TEXT NOT NULL,          -- Agent 밖 단독 호출은 'standalone'
  tool_name       TEXT NOT NULL,
  arguments_json  TEXT NOT NULL,
  status          TEXT NOT NULL,          -- success | validation_error | not_found | execution_error | blocked_repeat
  error_code      TEXT,
  result_summary  TEXT,                   -- 결과 앞 200자
  duration_ms     INTEGER,
  created_at      TEXT NOT NULL
);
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
CREATE TABLE IF NOT EXISTS qa_cache (
  id                  INTEGER PRIMARY KEY AUTOINCREMENT,
  source_post_id      INTEGER REFERENCES posts(id) ON DELETE CASCADE,  -- 특정 글에서 사전 생성된 Q&A일 때 연결
  question            TEXT NOT NULL,
  question_norm       TEXT NOT NULL DEFAULT '',    -- 공백/대소문자 정규화 키 (0ms 완전일치 조회)
  question_tokens     TEXT NOT NULL DEFAULT '[]',  -- JSON 질문 핵심 토큰 배열
  answer_tokens       TEXT NOT NULL DEFAULT '[]',  -- JSON 답변 핵심 토큰 배열
  question_embedding  BLOB NOT NULL,               -- float32 질문 벡터 (신경망 의미 매칭용)
  embedding_model     TEXT NOT NULL,
  quick_summary       TEXT NOT NULL,               -- 백그라운드 정리 요약 (빠른 답변용)
  answer              TEXT NOT NULL,               -- 전체 RAG 답변
  references_json     TEXT NOT NULL,
  ref_post_ids_json   TEXT NOT NULL DEFAULT '[]',  -- 참조 글 ID 목록 (해당 글 변경 시만 선택 무효화)
  board_stamp         TEXT NOT NULL DEFAULT '',
  distilled           INTEGER NOT NULL DEFAULT 0,  -- 0: 1차 저장, 1: 백그라운드 LLM 정리 완료
  hit_count           INTEGER NOT NULL DEFAULT 0,
  created_at          TEXT NOT NULL,
  updated_at          TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS qa_tokens (
  token     TEXT NOT NULL,
  cache_id  INTEGER NOT NULL REFERENCES qa_cache(id) ON DELETE CASCADE,
  field     TEXT NOT NULL,                         -- 'q' (질문) | 'a' (답변)
  weight    REAL NOT NULL DEFAULT 1.0,
  PRIMARY KEY (token, cache_id, field)
);
CREATE INDEX IF NOT EXISTS idx_posts_created      ON posts(created_at);
CREATE INDEX IF NOT EXISTS idx_comments_post      ON comments(post_id);
CREATE INDEX IF NOT EXISTS idx_chunks_post        ON rag_chunks(post_id);
CREATE INDEX IF NOT EXISTS idx_tool_logs_trace    ON tool_logs(trace_id);
CREATE INDEX IF NOT EXISTS idx_qa_tokens_token    ON qa_tokens(token);
