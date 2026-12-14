[[]]# AI 기능 구현과 동작 방식

2026-12-11 기준 · 코드: `app/llm.py`, `app/rag.py`, `app/tools.py`, `app/agent.py`, `app/mcp_server.py`

이 게시판의 AI 기능은 아래 네 층과 MCP 서버로 이루어진다. 위 층은 바로 아래 층의 공개 함수만 부르므로, 모델 제공자를 바꾸거나 tool을 추가해도 고칠 곳이 한 층에 그친다.

| 층 | 파일 | 맡은 일 | 위 층에 내주는 것 |
| --- | --- | --- | --- |
| 1 | `llm.py` | 모델 API 호출, 응답 형식 통일 | `chat()`, `chat_json()`, `embed()`, `parse_json()`, `LLMError` |
| 2 | `rag.py` | 게시글을 chunk로 나눠 색인하고, 비슷한 chunk를 찾아 출처 있는 답을 만든다 | `index_post()`, `rebuild()`, `search_chunks()`, `search_posts()`, `answer_question()` |
| 3 | `tools.py` | tool 7개의 입력 검증, 실행, 오류 처리, 호출 로그 | `call_tool()`, `tool_definitions()` |
| 4 | `agent.py` | 요청 유형을 나누고 tool을 반복 호출해 최종 답을 만든다 | `run_agent()` |
| 옆 | `mcp_server.py` | tool 7개를 MCP(stdio)로 외부에 노출 | MCP `list_tools`, `call_tool` |

```mermaid
flowchart LR
    web["웹 API<br/>routes.py"] --> agent["agent.py"]
    web --> tools
    web --> rag
    mcp["mcp_server.py"] --> tools
    agent --> tools["tools.py<br/>call_tool()"]
    agent --> llm
    tools --> rag["rag.py"]
    tools --> llm
    rag --> llm["llm.py"]
    rag --> chroma[("Chroma")]
    tools --> db[("SQLite")]
    llm --> api[("모델 API")]
```

---

## 1. LLM 호출 계층 (`llm.py`)

### 1.1 하는 일

프로젝트의 다른 코드는 모델 제공자, base URL, 모델 이름을 모른다. 모두 `.env`에서 읽은 설정으로 `llm.py`가 처리하고, 나머지 코드는 아래 함수만 쓴다.

| 함수 | 입력 | 출력 | 쓰는 곳 |
| --- | --- | --- | --- |
| `chat(messages, tools=None, json_mode=False)` | 대화 메시지, tool 정의 | `LLMReply(text, tool_calls)` | RAG 답변, Agent 분류·반복·최종 답변 |
| `chat_json(messages)` | 대화 메시지 | JSON 객체(dict) | tool 4개(태그 추천, 요약, 초안) |
| `embed(texts)` | 문자열 목록 | 벡터 목록 | RAG 색인과 검색 |
| `parse_json(text)` | 모델 응답 문자열 | dict 또는 None | RAG, Agent |

### 1.2 메시지 형식

프로젝트 안에서는 한 가지 형식만 쓰고, 어댑터가 제공자 형식으로 바꾼다.

```
{"role": "system" | "user", "content": str}
{"role": "assistant", "content": str, "tool_calls": [ToolCall(id, name, args), ...]}
{"role": "tool", "tool_call_id": str, "content": str}
```

tool 정의는 `{"name", "description", "parameters": JSON Schema}`이다.

### 1.3 어댑터 두 개

- **`openai`**: Chat Completions 형식. OpenAI뿐 아니라 같은 형식을 따르는 제공자나 로컬 서버에도 `LLM_BASE_URL`만 바꿔 쓴다.
  - 요청 제한 시간 60초, 재시도 2번.
  - 임베딩은 64개씩 나눠 요청하고, 응답의 `index` 순서로 다시 정렬한다.
  - tool 호출 인자가 JSON 객체가 아니면 `args=None`으로 넘긴다. 이 호출은 `tools.py`에서 `INVALID_INPUT`이 된다.
- **`fake`**: 테스트용. API를 부르지 않는다.
  - 채팅: `fake.push()`로 미리 넣어 둔 응답을 차례로 돌려준다. 문자열, `LLMReply`, 예외, 함수를 넣을 수 있다. 비어 있으면 고정 응답을 돌려준다.
  - 임베딩: 공백을 뺀 글자 2-gram을 MD5로 256차원에 해싱한 벡터. 같은 글자 조합이 많을수록 유사도가 높아서, 실제 모델 없이도 검색 테스트가 된다.

### 1.4 실패와 JSON 처리

- 설정이 빠졌거나(키, 모델 이름) API 호출이 실패하면 모두 `LLMError`가 된다. 웹 API에서는 `LLM_ERROR`(HTTP 502)로 바뀐다.
- `json_mode=True`이면 `response_format: json_object`를 보낸다. 모델이 이를 지원하지 않아 400 오류가 나면 이 옵션을 빼고 한 번 더 요청한다. 이때는 프롬프트 지시만으로 JSON을 받는다.
- `parse_json()`은 응답 전체, ```` ```json ```` 코드 블록 안, 첫 `{`부터 마지막 `}`까지를 차례로 JSON으로 읽어 본다. 처음 성공한 dict를 돌려준다.
- `chat_json()`은 JSON을 못 읽으면 같은 요청을 한 번 더 보내고, 그래도 안 되면 `LLMError`를 던진다.

---

## 2. RAG (`rag.py`)

RAG는 게시판에 실제로 있는 글만 근거로 답하게 하는 기능이다. 색인 만들기와 질문 답변 두 단계로 나뉜다.

### 2.1 색인 만들기

```mermaid
flowchart LR
    post["게시글<br/>(DB)"] --> docs["문서 2개<br/>본문 / 댓글 묶음"]
    docs --> chunks["chunk<br/>500자, 80자 겹침"]
    chunks --> prefix["머리말 붙이기<br/>[제목] [태그] [본문|댓글]"]
    prefix --> embed["embed()<br/>한 번에 묶어서"]
    embed --> chroma[("Chroma<br/>모델별 컬렉션")]
```

1. **문서 변환** (`post_to_documents`): 게시글 하나를 본문 문서와 댓글 묶음 문서로 나눈다. 댓글 묶음은 `작성자: 내용`을 빈 줄로 이은 것이다. 댓글이 없으면 본문 문서만 만든다.
2. **chunk 분할** (`split_text`): 문단 단위로 나눈 뒤, 500자(`CHUNK_SIZE`)보다 긴 문단은 문장 단위로, 그래도 긴 문장은 글자 수로 자른다. 조각을 500자가 넘지 않게 이어 붙여 chunk를 만든다. 두 번째 chunk부터는 앞 chunk의 마지막 80자(`CHUNK_OVERLAP`)를 앞에 붙여 문맥이 끊기지 않게 한다.
3. **머리말** (`chunk_prefix`): 각 chunk 앞에 `[제목] … [태그] … [본문]` 한 줄을 붙인다. chunk만 봐도 어느 글의 어느 부분인지 알 수 있어 검색 정확도가 오른다. 답변을 만들 때는 이 머리말을 뗀다(`strip_prefix`).
4. **메타데이터**: `post_id`, `chunk_type`(body·comments), `chunk_index`, `title`, `tags`, `created_at`를 함께 저장한다. chunk 아이디는 `post-<ID>-<body|comments>-<번호>`이다.
5. **임베딩과 저장**: chunk 본문을 한 번에 `embed()`로 보내고 200개씩 Chroma에 넣는다.
6. **컬렉션 이름**: `posts-<임베딩 모델 이름>`(예: `posts-text-embedding-3-small`). 모델마다 컬렉션이 따로라서 모델을 바꿔도 서로 다른 벡터가 섞이지 않는다. 거리 계산은 코사인이다.

색인이 만들어지는 때는 세 가지다.

| 때 | 함수 | 동작 |
| --- | --- | --- |
| 처음 실행, 모델 변경 | `python rag.py` → `rebuild()` | 현재 모델의 컬렉션을 비우고 모든 글을 다시 색인한다. `--if-empty`면 비어 있을 때만 |
| `POST /api/rag/reindex` | `rebuild()` | 위와 같다 |
| 글·댓글 작성 | `index_post()` | 그 글의 chunk만 지우고 다시 만든다. 실패해도 글은 저장되고 응답의 `indexed`가 `false`가 된다 |

시드 게시글 35개(댓글 100개)를 색인하면 chunk는 86개다.

### 2.2 질문 답변 (`answer_question`)

```mermaid
flowchart TD
    q["질문"] --> search["search_chunks()<br/>질문 임베딩 → Chroma에서 5개"]
    search --> filter{"유사도 ≥ 0.37?"}
    filter -- "남은 것 없음" --> none["근거 부족 답변<br/>출처 없음"]
    filter -- "남은 것 있음" --> group["게시글 단위로 묶기"]
    group --> llm["llm.chat(json_mode)<br/>자료 + 질문"]
    llm --> check{"JSON 답변?"}
    check -- "아니오" --> raw["응답 문장 그대로,<br/>검색된 글 모두 출처"]
    check -- "insufficient: true" --> none2["모델이 근거 부족 판단<br/>출처 없음"]
    check -- "예" --> src["모델이 고른 ID 중<br/>검색된 글만 출처로"]
```

1. **검색** (`search_chunks`): 색인이 비어 있으면 `IndexNotReady`(HTTP 503 `INDEX_NOT_READY`)를 던진다. 아니면 질문을 임베딩해 가장 가까운 chunk `RAG_TOP_K`(5)개를 가져온다. 점수는 `1 - 코사인 거리`, 즉 코사인 유사도다.
2. **근거 거르기**: 점수가 `RAG_MIN_SCORE`(0.37) 미만인 chunk는 버린다. 하나도 남지 않으면 모델을 부르지 않고 "게시판에서 관련 내용을 충분히 찾지 못했습니다. 새 글로 질문해 보세요."로 답한다.
3. **게시글 단위로 묶기** (`group_by_post`): 같은 글의 chunk를 모으고, 그 글의 점수는 chunk 중 최고 점수로 한다.
4. **자료 만들기** (`build_context`): 글마다 `[게시글 ID] 제목:` 줄 아래에 `(본문)`, `(댓글)` chunk를 순서대로 놓는다.
5. **모델 호출**: 시스템 프롬프트는 아래를 지키게 한다.
   - 자료에 있는 내용만 근거로 쓰고, 추측이나 일반 지식으로 보충하지 않는다.
   - 근거로 쓴 문장 끝에 `[게시글 ID]`를 붙인다.
   - 자료가 부족하면 `insufficient: true`로 답한다.
   - 출력은 `{"answer", "used_post_ids", "insufficient"}` JSON 하나다.
6. **출처 정하기**: 출처 목록은 모델 출력이 아니라 검색 결과에서 만든다. 모델이 `used_post_ids`로 고른 글 가운데 실제로 검색된 글만 남기고, 하나도 없으면 검색된 글을 모두 출처로 둔다. 모델이 없는 글 번호를 지어내도 출처에 나오지 않는다.

응답 형식은 `{"answer": str, "sources": [{"post_id", "title", "score"}], "insufficient": bool}`이다.

### 2.3 의미 검색 (`search_posts`)

tool `rag_search`와 `detect_duplicate`가 쓰는 함수다. 게시글 `top_k`개를 얻으려고 chunk를 `top_k × 3`개 찾은 뒤 게시글 단위로 묶어 앞에서부터 `top_k`개를 돌려준다. 이 경로에는 `RAG_MIN_SCORE` 거르기가 없고, 점수 판단은 각 tool이 한다.

### 2.4 임계값

| 설정 | 값 | 쓰임 |
| --- | --- | --- |
| `RAG_MIN_SCORE` | 0.37 | RAG 답변 근거로 인정할 최소 유사도 |
| `DUP_MEDIUM_SCORE` | 0.40 | 이 이상이면 중복 위험 medium |
| `DUP_HIGH_SCORE` | 0.55 | 이 이상이면 중복 위험 high |

값은 `text-embedding-3-small`로 관련 질문과 무관한 질문의 최고 점수를 직접 비교해서 정했다. 임베딩 모델을 바꾸면 다시 맞춰야 한다.

---

## 3. tool (`tools.py`)

### 3.1 tool 7개

| tool | 하는 일 | 입력 (검증 규칙) | 돌려주는 것 |
| --- | --- | --- | --- |
| `search_posts` | 키워드, 태그, 작성일 범위로 DB 검색. 최신 글부터 | `keyword` 1~100자, `tags` 최대 5개, `date_from`·`date_to` YYYY-MM-DD, `limit` 1~20(기본 10). 조건이 하나 이상 있어야 하고 시작일이 끝일보다 늦으면 안 된다 | `posts`, `count` |
| `get_post` | 게시글 본문과 댓글 전체 | `post_id` 양의 정수 | `post` (없으면 `NOT_FOUND`) |
| `rag_search` | 의미가 비슷한 게시글 | `query` 2~1000자, `top_k` 1~10(기본 5) | `results`: 글 ID, 제목, 점수, 발췌 200자 |
| `detect_duplicate` | 초안과 비슷한 글과 중복 위험 | `body` 10~5000자, `title` 200자 이하, `top_k` 1~10 | `candidates`, `max_score`, `level`(high·medium·low) |
| `suggest_tags` | 태그 추천. 기존 태그 표기를 우선 | `body` 10~5000자, `title`, `max_tags` 1~5(기본 4) | `tags`, `existing`(이미 있던 태그) |
| `summarize_thread` | 본문과 댓글 흐름 요약 | `post_id` 양의 정수 | `summary`, `key_points` 최대 5개, `comment_count` |
| `create_post_draft` | 주제로 글 초안 | `topic` 5~1000자, `notes` 3000자 이하 | `title`, `body_outline` 최대 6개, `tags` 최대 4개 |

`suggest_tags`, `summarize_thread`, `create_post_draft`는 모델을 부른다(`chat_json`). 모델이 쓸 만한 값을 돌려주지 않으면 `LLM_ERROR`가 된다.

### 3.2 입력 검증

- 입력 모델은 모두 Pydantic `ToolInput`을 상속한다. 정의에 없는 인자는 거절하고(`extra="forbid"`), 문자열 앞뒤 공백을 지운다.
- 모델이 선택 인자를 `""`나 `[]`로 채워 보내는 일이 잦아서, 비어 있는 선택 인자는 없는 값으로 취급한다.
- 같은 Pydantic 모델에서 JSON Schema를 만들어 LLM과 MCP에 tool 정의로 넘긴다. 검증 규칙과 모델이 보는 설명이 어긋나지 않는다.
- 검증 실패 메시지는 `필드: 이유; 필드: 이유` 형태로 어느 값이 왜 틀렸는지 알려 준다.

### 3.3 태그 정리 (`clean_tags`)

모델이 만든 태그는 그대로 쓰지 않는다.

- 문자열이 아니거나 30자를 넘으면 버린다. 앞의 `#`은 뗀다.
- 대소문자만 다른 중복은 하나만 남긴다.
- 기존 태그와 대소문자만 다르면 기존 표기로 바꾼다(`os` → `OS`).
- 정해진 개수까지만 남긴다.

### 3.4 실행: `call_tool(conn, name, args, caller, run_id=None)`

웹 API, Agent, MCP 서버가 모두 이 함수 하나로 tool을 실행한다.

1. 등록되지 않은 이름이면 `UNKNOWN_TOOL`.
2. `args`가 dict가 아니면 `INVALID_INPUT`.
3. Pydantic 검증. 실패하면 `INVALID_INPUT`.
4. tool 실행. `LLMError`는 `LLM_ERROR`로, `IndexNotReady`는 `INDEX_NOT_READY`로 바꾼다. 그 밖의 예외는 서버 로그에 남기고 `INTERNAL`로 바꾼다.
5. 걸린 시간과 결과를 `tool_logs`에 저장한다. 로그 저장이 실패해도 tool 결과는 그대로 돌려준다.
6. 예외를 밖으로 던지지 않고 항상 아래 두 모양 중 하나를 돌려준다.

```
{"ok": true,  "tool": "get_post", "data": {...}}
{"ok": false, "tool": "get_post", "error": {"code": "NOT_FOUND", "message": "게시글 999을(를) 찾을 수 없습니다."}}
```

`tool_logs`에는 `caller`(`api`, `agent`, `mcp`), Agent 실행이면 `run_id`, 인자(4000자까지), 성공 여부, 오류 코드와 메시지, 소요 시간(ms)이 남는다.

---

## 4. Agent (`agent.py`)

Agent는 자연어 요청 하나를 받아 알맞은 tool을 골라 여러 번 실행하고, 그 결과로 답을 만든다. 모델에게 맡기면 불안정한 부분(반복 제한, 중복 호출 차단, tool 미사용, 출처 검증)은 모두 코드가 처리한다.

### 4.1 전체 흐름

```mermaid
flowchart TD
    in["요청 + context"] --> clean["입력 검사<br/>message ≤ 2000자, 초안 제목 ≤ 200자, 본문 ≤ 5000자"]
    clean --> start["agent_runs 기록 시작"]
    start --> classify["1. 유형 분류<br/>llm.chat(json_mode)"]
    classify --> loop["2. tool 반복<br/>최대 6번"]
    loop --> final["3. 최종 답변<br/>실행 기록만 근거로 JSON"]
    final --> build["4. 결과 조립<br/>실행 기록 우선"]
    build --> finish["agent_runs 종료 기록<br/>응답 반환"]
```

`POST /api/agent/run`이 `run_agent(conn, message, context)`를 부른다. `context`에는 `post_id`(대상 글), `draft_title`, `draft_body`(글 초안)를 넣을 수 있다. 입력이 잘못되면 `INVALID_INPUT`(400)이다.

### 4.2 1단계: 요청 유형 분류

모델에 요청과 힌트(초안 첨부 여부, 대상 게시글 ID)를 주고 `{"intent", "reason"}` JSON을 받는다. 결과를 읽지 못하거나 없는 유형이면 `qa`로 처리하고 `fallback: true`를 남긴다.

| 유형 | 언제 | 모델에 보여 주는 tool | 모델이 tool을 안 부를 때 코드가 실행하는 tool |
| --- | --- | --- | --- |
| `qa` 게시판 질문 답변 | 게시판 내용 찾기, 학습 주제 질문 | `rag_search`, `search_posts`, `get_post` | `rag_search(query=요청)` |
| `duplicate_check` 중복 글 확인 | 초안을 올려도 되는지, 비슷한 글이 있는지 | `detect_duplicate`, `get_post`, `suggest_tags` | `detect_duplicate(초안)` |
| `writing_help` 글쓰기 보조 | 제목·태그·본문 구성 추천 | `suggest_tags`, `create_post_draft`, `detect_duplicate` | `suggest_tags(초안)` |
| `comment_summary` 댓글 요약 | 특정 글의 댓글 흐름 요약 | `summarize_thread`, `get_post`, `search_posts`, `rag_search` | `summarize_thread(post_id)` (글 ID가 있을 때) |
| `moderation` 운영자 보조 | 공격적이거나 논쟁적인 댓글 확인 | `get_post`, `search_posts`, `rag_search` | `get_post(post_id)`, 글 ID가 없으면 이번 주 `search_posts` |
| `weekly_report` 주간 리포트 | 이번 주 동향, 많이 나온 주제 | `search_posts`, `get_post` | 이번 주(월요일~오늘) `search_posts(limit=20)` |

### 4.3 2단계: tool 반복 (`_loop`)

시스템 프롬프트에는 오늘 날짜와 요일, 유형 이름, 유형별 진행 방법을 넣는다. 그리고 "데이터를 확인하지 않고 답하지 말 것", "같은 인자로 다시 부르지 말 것"을 지시한다. 모델에는 그 유형에 허용된 tool의 정의만 넘긴다.

반복 한 번(최대 `AGENT_MAX_STEPS` = 6번)마다 다음을 한다.

1. `llm.chat(messages, tool 정의)`를 부른다.
2. **tool 호출이 없을 때**
   - 이미 실행한 tool이 있으면 끝낸다(`status: done`).
   - 처음이면 "아직 tool을 사용하지 않았습니다…"라고 한 번 더 요구한다(`nudge` 단계).
   - 그래도 안 부르면 위 표의 기본 tool을 코드가 직접 실행하고, 그 결과를 대화에 넣어 계속한다(`forced: true`).
3. **tool 호출이 있을 때**: 호출마다 아래 가드를 통과한 것만 `call_tool(caller="agent")`로 실행하고, 결과(6000자까지)를 `tool` 메시지로 대화에 넣는다.

| 가드 | 조건 | 결과 |
| --- | --- | --- |
| 허용 목록 | 그 유형에 허용되지 않은 tool | `NOT_ALLOWED` 오류를 모델에 돌려주고 실패로 기록 |
| 중복 호출 | 같은 tool, 같은 인자(키 정렬한 JSON으로 비교) | `BLOCKED`, "이전 결과를 사용하세요" |
| 호출 횟수 | 한 tool을 한 요청에서 3번 넘게 | `BLOCKED` |
| 막힌 라운드 | 한 라운드의 호출이 모두 `BLOCKED`인 일이 2라운드 연속 | 반복 종료 |
| 반복 한도 | 6번을 다 씀 | `status: max_steps`. 실행한 tool이 하나도 없으면 기본 tool을 실행 |

### 4.4 3단계: 최종 답변 (`_final_answer`)

반복이 끝나면 새 대화로 모델을 한 번 더 부른다. 주는 것은 사용자 요청과 tool 실행 기록이다. 기록은 호출마다 `번호. tool(인자) -> 성공: 결과(3500자까지)` 또는 `-> 실패: 코드 - 메시지` 형식이다. 주간 리포트는 코드가 계산한 집계도 함께 준다.

- 지시: 실행 기록에 없는 글이나 사실을 지어내지 말 것, 실패한 tool이 있으면 무엇을 확인하지 못했는지 알릴 것, 한국어 3~6문장, 글은 `[게시글 4]`처럼 쓸 것.
- 출력은 유형마다 정해진 JSON 스키마다(예: 중복 확인은 `duplicate_risk`, `recommendation`, `related_post_ids`, `improved_title`, `suggested_tags`).
- JSON을 못 받으면 한 번 더 시도하고, 그래도 안 되면 모델의 마지막 문장을 답변으로 쓴다.

### 4.5 4단계: 결과 조립 (`_build_result`)

모델이 준 JSON을 그대로 내보내지 않는다. 실행 기록으로 채울 수 있는 값은 실행 기록을 우선하고, 모델이 말한 게시글 ID는 tool 결과에 실제로 나온 글(`_seen_posts`)일 때만 인정한다.

| 유형 | `result` 항목 | 값을 정하는 규칙 |
| --- | --- | --- |
| `qa` | `related_posts` | 모델이 고른 ID 중 실제로 본 글만. 모델이 목록을 안 주면 유사도 검색에 나온 글을 점수순으로. 최대 5개 |
| `duplicate_check` | `duplicate_risk` | 모델 값이 high·medium·low가 아니면 `detect_duplicate`의 `level` |
| | `recommendation` | 모델 값이 없으면 high일 때 `comment_on_existing`(기존 글에 댓글), 아니면 `new_post` |
| | `related_posts`, `improved_title`, `suggested_tags` | 태그는 `suggest_tags` 결과 → `create_post_draft` 결과 → 모델 값 순서 |
| `writing_help` | `improved_title`, `suggested_tags`, `body_outline` | `create_post_draft` 결과가 있으면 그것을 우선 |
| `comment_summary` | `summary`, `key_points`, `comment_count` | `summarize_thread` 결과를 그대로. 없으면 모델 값(글 ID는 본 글일 때만) |
| `moderation` | `flagged`, `checked_post_ids` | 모델이 지목한 댓글 중 `get_post`로 실제로 읽은 댓글만. 작성자와 발췌 120자는 DB 값으로 |
| `weekly_report` | `period`, `post_count`, `top_tags`, `highlights` | 글 수와 태그 상위 5개는 `search_posts` 결과로 코드가 집계 |

### 4.6 응답과 기록

응답 형식은 아래와 같다.

```
{
  "run_id": 12,
  "intent": "duplicate_check",
  "status": "done" | "max_steps",
  "answer": "… 일부 tool 호출이 실패했습니다: get_post (NOT_FOUND: …)",
  "result": {...},            // 4.5의 유형별 결과
  "tools_used": ["detect_duplicate", "get_post"],   // 성공한 tool, 처음 쓴 순서
  "failures": [{"tool", "code", "message"}],
  "model": "…",
  "steps": [{"step": 1, "kind": "classify", …}, …]
}
```

- 실패한 tool이 있으면 `answer` 끝에 실패한 tool과 이유를 덧붙이고 `failures`에도 담는다.
- 단계(`kind`)는 `classify`, `tool_call`, `blocked`, `nudge`, `final`이다. 모두 `agent_steps`에 저장되고 결과는 8000자까지 남는다.
- 실행 전체는 `agent_runs`에 요청, context, 유형, 상태, 최종 응답, 모델 이름, 시작·종료 시각으로 남는다. 도중에 예외가 나면 `status: error`로 기록하고 예외를 다시 던진다.
- `GET /api/agent/runs/<run_id>`로 실행 기록과 단계를 다시 볼 수 있다.

### 4.7 화면에서 쓰이는 곳

- **AI 도우미 화면**의 Agent 모드: 요청과 선택한 게시글 ID를 보낸다. 답변, 참고 게시글, 사용한 tool, 실패, 단계, 실행 로그 링크를 보여 준다.
- **글쓰기 화면**의 "AI로 점검": 초안 제목과 본문을 `context`에 담아 보낸다. 중복 위험, 비슷한 글, 추천 제목과 태그를 보여 준다.

---

## 5. 게시글 요약 (상세 화면)

상세 화면의 "AI 요약" 버튼은 Agent를 거치지 않는다. `POST /api/posts/<id>/summary`가 `call_tool("summarize_thread", caller="api")`를 바로 부른다. 그래서 입력 검증, 오류 코드, `tool_logs` 기록은 Agent·MCP와 같다. tool 오류 코드는 HTTP 상태로 바뀐다(`INVALID_INPUT` 400, `NOT_FOUND` 404, `LLM_ERROR` 502, `INDEX_NOT_READY` 503, 그 밖 500).

---

## 6. MCP 서버 (`mcp_server.py`)

```bash
cd app && uv run python mcp_server.py
```

- MCP Python SDK의 저수준 `Server`를 stdio로 띄운다. 서버 이름은 `ai-board-helper`다.
- `list_tools`: `tool_definitions()`의 이름, 설명, JSON Schema를 그대로 MCP tool로 내보낸다.
- `call_tool`: 인자를 `call_tool(caller="mcp")`에 넘기고, 결과 JSON을 텍스트로 돌려준다. `ok`가 false면 `is_error`를 켠다.
- SQLite 연결은 만든 스레드에서만 쓸 수 있어서, 호출마다 작업 스레드에서 연결을 새로 열고 닫는다.
- 시작할 때 DB 테이블이 없으면 만든다.

tool 목록, 검증, 실행, 로그는 모두 `tools.py`가 맡으므로, MCP로 부르든 웹이나 Agent로 부르든 결과와 기록이 같다.

---

## 7. 실패했을 때의 동작

| 상황                | 어디서                            | 사용자에게 보이는 것                                              |
| ----------------- | ------------------------------ | -------------------------------------------------------- |
| API 키나 모델 이름이 없음  | `llm.chat_ready()`             | `LLM_ERROR`(502), `.env`를 확인하라는 메시지                      |
| 모델 API 호출 실패      | `llm` 어댑터                      | `LLM_ERROR`(502)                                         |
| 모델이 JSON 형식을 안 지킴 | `chat_json`, RAG, Agent        | 한 번 더 시도. RAG와 Agent는 응답 문장을 그대로 답변으로 쓴다                 |
| 색인이 비어 있음         | `rag.search_chunks`            | `INDEX_NOT_READY`(503). Agent 안에서는 그 tool만 실패로 기록되고 계속한다 |
| 글 작성 중 색인 실패      | `routes._index`                | 글은 저장, 응답 `indexed: false`                               |
| 임베딩 설정이 없음        | `routes._index`                | 색인을 건너뛰고 `indexed: false`                                |
| 근거가 될 글이 없음       | `rag.answer_question`          | "게시판에서 관련 내용을 충분히 찾지 못했습니다…", 출처 없음                      |
| tool 입력이 틀림       | `tools.call_tool`              | `INVALID_INPUT`과 필드별 이유. Agent에서는 모델이 인자를 고쳐 다시 부를 수 있다  |
| 없는 게시글            | `get_post`, `summarize_thread` | `NOT_FOUND`. Agent에서는 `failures`와 답변 끝에 반영               |

---

## 8. 테스트

`cd app && uv run pytest`로 127개가 API 키 없이 약 2초 안에 돈다. 모든 테스트가 `fake` 어댑터와 임시 DB·Chroma를 쓴다.

| 파일 | 테스트 수 | AI 기능에서 확인하는 것 |
| --- | ---: | --- |
| `test_agent_guards.py` | 28 | 허용 목록, 중복 호출 차단, 3회 제한, 막힌 라운드 종료, nudge와 기본 tool 강제, 지어낸 게시글 ID 거르기, 실패 반영, 실행 기록 |
| `test_tools.py` | 29 | tool 7개의 입력 검증, 오류 코드, 태그 정리, `tool_logs` 기록 |
| `test_posts_api.py` | 28 | 게시글·댓글 API, 검색, 정렬, 조회수 |
| `test_rag.py` | 16 | 색인과 재색인, 모델별 컬렉션, 근거 부족 처리, 출처 거르기, 색인 실패해도 글 저장 |
| `test_chunker.py` | 11 | chunk 길이, 겹침, 문단·문장 분할, 문서 변환 |
| `test_llm.py` | 13 | 메시지·tool 형식 변환, tool 인자 파싱, JSON 추출, 호환 서버 호출 |
| `test_mcp_server.py` | 2 | MCP tool 목록과 호출이 `call_tool`을 거치는지 |

합계 127개이며 `uv run pytest --collect-only`로 확인했다.

실제 모델(`gpt-5.4-mini`, `text-embedding-3-small`)로 돌린 질문 5개의 결과는 [test_results.md](test_results.md)에 있다.

---

## 9. 한계

- **임계값이 고정값이다.** 글이 늘거나 임베딩 모델을 바꾸면 0.37, 0.40, 0.55를 다시 맞춰야 한다. 재순위(reranker) 모델을 붙이면 나아질 수 있다.
- **Agent는 모델을 여러 번 부른다.** 분류 1번, 반복 최대 6번, 최종 답변 1~2번이다. 분류를 규칙으로 먼저 거르거나 결과를 캐시하면 비용과 시간을 줄일 수 있다.
- **의미 검색 경로(`search_posts`)에는 최소 점수 거르기가 없다.** `rag_search` 결과에는 관련이 약한 글도 나올 수 있고, 판단은 Agent의 최종 답변에 맡긴다.
- **RAG 답변은 한 번의 검색에 의존한다.** 질문을 다시 쓰거나 여러 번 검색하지 않는다.

---

## 부록. 핵심 코드

아래는 각 기능의 핵심 함수를 원본에서 그대로 옮긴 것이다. 전체 흐름과 이유는 앞 장을 참고한다. 파일이 바뀌면 이 부록도 같이 고쳐야 한다.

### A-1. LLM 호출 (`app/llm.py`)

```python
def chat(messages, tools=None, json_mode=False):
    problem = chat_ready()
    if problem:
        raise LLMError(problem)
    settings = Settings(
        api_key=config.LLM_API_KEY,
        base_url=config.LLM_BASE_URL,
        model=config.CHAT_MODEL,
        json_mode=config.LLM_JSON_MODE,
    )
    return _adapter(config.LLM_API_FORMAT).chat(settings, messages, tools or [], json_mode)


def chat_json(messages):
    """JSON 객체로 답하도록 요청한다. 파싱에 실패하면 한 번 더 시도한다."""
    for _ in range(2):
        reply = chat(messages, json_mode=True)
        data = parse_json(reply.text)
        if data is not None:
            return data
    raise LLMError("모델이 JSON 형식으로 응답하지 않았습니다.")
```

JSON 모드를 지원하지 않는 모델이면 `openai` 어댑터가 `response_format`을 빼고 한 번 더 요청한다.

```python
        try:
            response = client.chat.completions.create(**request)
        except openai.BadRequestError:
            # JSON 모드를 지원하지 않는 모델이면 프롬프트 지시만으로 다시 요청한다.
            if not use_json_mode:
                raise
            request.pop("response_format")
            response = client.chat.completions.create(**request)
```

### A-2. 색인 (`app/rag.py`)

```python
def split_text(text, size, overlap):
    """text를 size자 안팎의 chunk로 나눈다.

    두 번째 chunk부터는 앞 chunk의 마지막 overlap자를 앞에 붙인다.
    그래서 chunk 길이는 최대 size + overlap + 1자가 될 수 있다.
    """
    if size <= 0:
        raise ValueError("size는 1 이상이어야 합니다.")
    if overlap < 0 or overlap >= size:
        raise ValueError("overlap은 0 이상이고 size보다 작아야 합니다.")

    chunks = []
    current = ""
    fresh = 0  # current에서 overlap으로 가져온 부분을 뺀 새 내용의 길이
    for separator, unit in _units(text, size):
        if not current:
            current, fresh = unit, len(unit)
        elif fresh + len(separator) + len(unit) <= size:
            current += separator + unit
            fresh += len(separator) + len(unit)
        else:
            chunks.append(current)
            tail = current[-overlap:] if overlap else ""
            current = f"{tail} {unit}" if tail else unit
            fresh = len(unit)
    if current:
        chunks.append(current)
    return chunks


def index_post(conn, post_id):
    """게시글 하나의 chunk를 지우고 다시 만든다. 만든 chunk 수를 돌려준다."""
    post = db.get_post(conn, post_id)
    if post is None:
        store_delete(post_id)
        return 0
    chunks = build_chunks(post)
    vectors = embed_chunks(chunks)
    store_delete(post_id)
    store_add(chunks, vectors)
    return len(chunks)
```

### A-3. RAG 검색과 답변 (`app/rag.py`)

```python
def search_chunks(query, top_k=None):
    """질문과 가장 비슷한 chunk를 유사도 순으로 돌려준다."""
    if store_count() == 0:
        raise IndexNotReady(
            f"임베딩 모델 '{config.EMBEDDING_MODEL}'의 색인이 비어 있습니다. "
            "`uv run python rag.py`를 실행하거나 POST /api/rag/reindex를 호출하세요."
        )
    return store_query(embed_query(query), top_k or config.RAG_TOP_K)


def answer_question(question, top_k=None):
    """게시판 데이터를 검색해 출처가 있는 답변을 만든다."""
    hits = search_chunks(question, top_k)
    relevant = [hit for hit in hits if hit["score"] >= config.RAG_MIN_SCORE]
    if not relevant:
        return {"answer": INSUFFICIENT_ANSWER, "sources": [], "insufficient": True}

    posts = group_by_post(relevant)
    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": f"[게시글 자료]\n{build_context(posts)}\n\n[질문]\n{question}"},
    ]
    reply = llm.chat(messages, json_mode=True)
    data = llm.parse_json(reply.text)

    # 모델이 JSON을 지키지 않으면 응답 전체를 답변으로 쓰고, 검색된 게시글을 모두 출처로 둔다.
    if data is None or not isinstance(data.get("answer"), str) or not data["answer"].strip():
        return {"answer": reply.text.strip() or INSUFFICIENT_ANSWER, "sources": _sources(posts), "insufficient": False}

    if data.get("insufficient") is True:
        return {"answer": data["answer"].strip(), "sources": [], "insufficient": True}

    # 출처 목록은 모델 출력이 아니라 검색 결과에서 만든다. 모델이 고른 ID는 검색된 범위 안에서만 인정한다.
    used_ids = data.get("used_post_ids")
    used = [post for post in posts if isinstance(used_ids, list) and post["post_id"] in used_ids]
    return {"answer": data["answer"].strip(), "sources": _sources(used or posts), "insufficient": False}
```

### A-4. tool 실행 공통 관문 (`app/tools.py`)

```python
def call_tool(conn, name, args, caller, run_id=None):
    """tool을 실행하고 {"ok": True, "tool", "data"} 또는 {"ok": False, "tool", "error"}를 돌려준다."""
    started = time.perf_counter()
    data, error = None, None
    try:
        data = _execute(conn, name, args)
    except ToolError as tool_error:
        error = tool_error
    except Exception:
        logger.exception("tool 실행 중 예상하지 못한 오류: %s", name)
        error = ToolError(INTERNAL, "tool 실행 중 내부 오류가 발생했습니다.")
    duration_ms = int((time.perf_counter() - started) * 1000)

    _log(conn, run_id, caller, name, args, error, duration_ms)

    if error:
        return {"ok": False, "tool": name, "error": {"code": error.code, "message": error.message}}
    return {"ok": True, "tool": name, "data": data}
```

### A-5. 요청 유형 분류 (`app/agent.py`)

```python
def classify(message, context):
    """요청 유형을 분류한다. 모델 응답을 해석할 수 없으면 기본 유형(qa)으로 처리한다."""
    hints = [
        f"글 초안 첨부: {'있음' if context.get('draft_body') else '없음'}",
        f"대상 게시글 ID 지정: {context['post_id'] if context.get('post_id') else '없음'}",
    ]
    user = f"[요청]\n{message}\n\n[참고]\n" + "\n".join(hints)
    reply = llm.chat(
        [{"role": "system", "content": CLASSIFY_PROMPT}, {"role": "user", "content": user}],
        json_mode=True,
    )
    data = llm.parse_json(reply.text) or {}
    intent = data.get("intent")
    if intent not in INTENTS:
        return {"intent": DEFAULT_INTENT, "reason": "분류 결과를 해석하지 못해 기본 유형으로 처리했습니다.", "fallback": True}
    reason = data.get("reason")
    return {"intent": intent, "reason": reason if isinstance(reason, str) else "", "fallback": False}
```

### A-6. Agent 반복과 가드 (`app/agent.py`)

```python
    def execute(self, name, args, forced=False):
        """가드를 통과한 tool 호출을 실행하고 모델에 돌려줄 결과를 만든다."""
        key = _call_key(name, args)
        if name not in self.allowed:
            result = {
                "ok": False,
                "tool": name,
                "error": {
                    "code": "NOT_ALLOWED",
                    "message": f"이 요청 유형에서는 {name}을(를) 사용할 수 없습니다. 사용 가능: {', '.join(self.allowed)}",
                },
            }
            self.records.append({"tool": name, "args": args, **result})
            self.add_step("tool_call", name, args, result, False, error=result["error"])
            return result, False
        reason = (
            "같은 인자로 이미 호출했습니다. 이전 결과를 사용하세요." if key in self.seen_calls
            else f"{name}은(는) 한 요청에서 최대 {MAX_CALLS_PER_TOOL}번까지만 호출할 수 있습니다."
            if self.call_counts[name] >= MAX_CALLS_PER_TOOL
            else None
        )
        if reason:
            result = {"ok": False, "tool": name, "error": {"code": "BLOCKED", "message": reason}}
            self.add_step("blocked", name, args, result, False, reason=reason)
            return result, True

        self.seen_calls.add(key)
        self.call_counts[name] += 1
        result = call_tool(self.conn, name, args, caller="agent", run_id=self.run_id)
        self.records.append({"tool": name, "args": args, **result})
        extra = {"forced": True} if forced else {}
        if not result["ok"]:
            extra["error"] = result["error"]
        self.add_step("tool_call", name, args, result, result["ok"], **extra)
        return result, False
```

```python
def _loop(run):
    """모델이 tool을 고르고 실행하는 반복. 종료 상태와 모델의 마지막 문장을 돌려준다."""
    # ... (시스템 프롬프트 구성 생략)
    for _ in range(config.AGENT_MAX_STEPS):
        reply = llm.chat(messages, definitions)

        if not reply.tool_calls:
            if run.records:
                return "done", reply.text
            if not nudged:
                # tool 없이 답하려 하면 한 번 더 요구한다.
                nudged = True
                run.add_step("nudge")
                messages.append({"role": "assistant", "content": reply.text or "(tool 호출 없음)"})
                messages.append({"role": "user", "content": NUDGE_MESSAGE})
                continue
            # 그래도 호출하지 않으면 유형별 기본 tool을 코드에서 직접 실행한다.
            call, result = _force_default(run)
            messages.append({"role": "assistant", "content": "", "tool_calls": [call]})
            messages.append({"role": "tool", "tool_call_id": call.id, "content": _dump(result, TOOL_RESULT_LIMIT)})
            continue

        messages.append({"role": "assistant", "content": reply.text, "tool_calls": reply.tool_calls})
        all_blocked = True
        for call in reply.tool_calls:
            result, blocked = run.execute(call.name, call.args)
            all_blocked = all_blocked and blocked
            messages.append({"role": "tool", "tool_call_id": call.id, "content": _dump(result, TOOL_RESULT_LIMIT)})

        # 차단된 호출만 계속 반복하면 더 진행하지 않는다.
        blocked_rounds = blocked_rounds + 1 if all_blocked else 0
        if blocked_rounds >= MAX_BLOCKED_ROUNDS:
            return "done", ""

    # 반복 횟수를 다 쓰고도 tool을 한 번도 실행하지 못했으면 기본 tool을 실행한다.
    if not run.records:
        _force_default(run)
    return "max_steps", ""
```

### A-7. 결과의 게시글 ID 검증 (`app/agent.py`)

모델이 말한 글 ID는 tool 결과에 실제로 나온 글일 때만 인정한다.

```python
def _seen_posts(run):
    """tool 결과에 실제로 나온 게시글만 모은다. 모델이 말한 게시글 ID는 이 범위 안에서만 인정한다."""
    posts = {}
    def remember(post_id, title, score=None):
        entry = posts.setdefault(post_id, {"post_id": post_id, "title": title})
        if score is not None and score > entry.get("score", -1):
            entry["score"] = score
    for record in run.records:
        if not record["ok"]:
            continue
        data = record["data"]
        for item in data.get("candidates", []) + data.get("results", []):
            remember(item["post_id"], item["title"], item["score"])
        for item in data.get("posts", []):
            remember(item["post_id"], item["title"])
        if "post" in data:
            remember(data["post"]["id"], data["post"]["title"])
        if record["tool"] == "summarize_thread":
            remember(data["post_id"], data["title"])
    return posts
```

### A-8. tool 입력 검증 예시 (`app/tools.py`)

```python
class SearchPostsInput(ToolInput):
    keyword: str | None = Field(
        None, min_length=1, max_length=100, description="제목과 본문에서 찾을 검색어. 공백으로 나누면 모든 단어를 포함한 글만 찾는다."
    )
    tags: list[str] | None = Field(None, max_length=5, description="태그 목록. 하나라도 붙어 있는 글을 찾는다.")
    date_from: str | None = Field(None, description="작성일 시작 (YYYY-MM-DD, 포함)")
    date_to: str | None = Field(None, description="작성일 끝 (YYYY-MM-DD, 포함)")
    limit: int = Field(10, ge=1, le=20, description="최대 결과 수 (1~20)")

    @model_validator(mode="after")
    def _has_condition(self):
        if not (self.keyword or self.tags or self.date_from or self.date_to):
            raise ValueError("keyword, tags, date_from, date_to 중 하나 이상을 지정해야 합니다.")
        if self.date_from and self.date_to and self.date_from > self.date_to:
            raise ValueError("date_from은 date_to보다 늦을 수 없습니다.")
        return self
```

같은 Pydantic 모델에서 JSON Schema를 만들어 모델과 MCP에 tool 정의로 넘기므로, 검증 규칙과 모델이 보는 설명이 항상 같습니다.

### A-9. MCP 서버 (`app/mcp_server.py`)

```python
server = Server(
    "ai-board-helper",
    version="0.1.0",
)
```

tool 목록은 `tool_definitions()`에서, 실행은 `call_tool(caller="mcp")`에서 가져옵니다. 전체 핸들러 구현은 [app/mcp_server.py](app/mcp_server.py)를 참고하세요.
