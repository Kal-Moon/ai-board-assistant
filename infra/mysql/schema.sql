-- 게시판 스키마 (posts/comments/tags/post_tags)  분류는 카테고리 없이 태그로만
-- 실행: mysql -u root -p < infra/mysql/schema.sql
-- ⚠ 기존 qna_board DB 가 있으면 DROP 됨 (개발용)

-- 접속 문자셋을 utf8mb4 로 (docker 초기화 스크립트는 기본 latin1 이라 한글이 깨짐)
SET NAMES utf8mb4;

DROP DATABASE IF EXISTS qna_board;
CREATE DATABASE qna_board DEFAULT CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
USE qna_board;

CREATE TABLE posts (
  post_id             INT AUTO_INCREMENT PRIMARY KEY,
  author_name         VARCHAR(50)  NOT NULL,
  password_hash       VARCHAR(255) NOT NULL,
  title               VARCHAR(200) NOT NULL,
  content             TEXT         NOT NULL,
  view_count          INT NOT NULL DEFAULT 0,
  like_count          INT NOT NULL DEFAULT 0,
  accepted_comment_id INT NULL,
  created_at          DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at          DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  deleted_at          DATETIME NULL,
  INDEX ix_posts_created_at (created_at)
) ENGINE=InnoDB;

CREATE TABLE comments (
  comment_id    INT AUTO_INCREMENT PRIMARY KEY,
  post_id       INT NOT NULL,
  parent_id     INT NULL,
  author_name   VARCHAR(50)  NOT NULL,
  password_hash VARCHAR(255) NOT NULL,
  content       TEXT         NOT NULL,
  like_count    INT NOT NULL DEFAULT 0,
  created_at    DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at    DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  deleted_at    DATETIME NULL,
  CONSTRAINT fk_comments_post   FOREIGN KEY (post_id)   REFERENCES posts(post_id) ON DELETE CASCADE,
  CONSTRAINT fk_comments_parent FOREIGN KEY (parent_id) REFERENCES comments(comment_id),
  INDEX ix_comments_post_id (post_id)
) ENGINE=InnoDB;

-- posts ↔ comments 순환 참조: comments 테이블이 생긴 뒤에 FK 추가
ALTER TABLE posts
  ADD CONSTRAINT fk_posts_accepted_comment
  FOREIGN KEY (accepted_comment_id) REFERENCES comments(comment_id) ON DELETE SET NULL;

CREATE TABLE tags (
  tag_id INT AUTO_INCREMENT PRIMARY KEY,
  name   VARCHAR(50) NOT NULL UNIQUE
) ENGINE=InnoDB;

CREATE TABLE post_tags (
  post_id INT NOT NULL,
  tag_id  INT NOT NULL,
  PRIMARY KEY (post_id, tag_id),
  CONSTRAINT fk_post_tags_post FOREIGN KEY (post_id) REFERENCES posts(post_id) ON DELETE CASCADE,
  CONSTRAINT fk_post_tags_tag  FOREIGN KEY (tag_id)  REFERENCES tags(tag_id)   ON DELETE CASCADE
) ENGINE=InnoDB;
