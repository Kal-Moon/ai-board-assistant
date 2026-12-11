CREATE TABLE IF NOT EXISTS posts (
  id         INTEGER PRIMARY KEY AUTOINCREMENT,
  title      TEXT NOT NULL,
  body       TEXT NOT NULL,
  author     TEXT NOT NULL,
  created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS comments (
  id         INTEGER PRIMARY KEY AUTOINCREMENT,
  post_id    INTEGER NOT NULL REFERENCES posts(id) ON DELETE CASCADE,
  author     TEXT NOT NULL,
  body       TEXT NOT NULL,
  created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_comments_post ON comments(post_id);

CREATE TABLE IF NOT EXISTS tags (
  id   INTEGER PRIMARY KEY AUTOINCREMENT,
  name TEXT NOT NULL UNIQUE COLLATE NOCASE
);

CREATE TABLE IF NOT EXISTS post_tags (
  post_id INTEGER NOT NULL REFERENCES posts(id) ON DELETE CASCADE,
  tag_id  INTEGER NOT NULL REFERENCES tags(id),
  PRIMARY KEY (post_id, tag_id)
);

CREATE TABLE IF NOT EXISTS tool_logs (
  id            INTEGER PRIMARY KEY AUTOINCREMENT,
  run_id        INTEGER,
  caller        TEXT NOT NULL,
  tool          TEXT NOT NULL,
  args_json     TEXT NOT NULL,
  ok            INTEGER NOT NULL,
  error_code    TEXT,
  error_message TEXT,
  duration_ms   INTEGER NOT NULL,
  created_at    TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS agent_runs (
  id              INTEGER PRIMARY KEY AUTOINCREMENT,
  request         TEXT NOT NULL,
  context_json    TEXT,
  intent          TEXT,
  status          TEXT NOT NULL,
  final_json      TEXT,
  chat_model      TEXT,
  embedding_model TEXT,
  created_at      TEXT NOT NULL,
  finished_at     TEXT
);

CREATE TABLE IF NOT EXISTS agent_steps (
  id          INTEGER PRIMARY KEY AUTOINCREMENT,
  run_id      INTEGER NOT NULL REFERENCES agent_runs(id),
  step_no     INTEGER NOT NULL,
  kind        TEXT NOT NULL,
  tool        TEXT,
  args_json   TEXT,
  result_json TEXT,
  ok          INTEGER,
  created_at  TEXT NOT NULL
);

-- 목록 조회 성능용 인덱스 (EXPLAIN QUERY PLAN에서 전체 스캔/임시 정렬이 나오던 곳)
CREATE INDEX IF NOT EXISTS idx_posts_created ON posts(created_at DESC, id DESC);  -- 최신순 정렬
CREATE INDEX IF NOT EXISTS idx_post_tags_tag ON post_tags(tag_id);                -- 태그 필터, 인기 태그 집계
