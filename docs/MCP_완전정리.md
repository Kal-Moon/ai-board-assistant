# MCP 완전 정리 (`ai-board-assistant` · `feat/board-agent-jh`)

> 정글 WEEK 16 **AI 응용 게시판 도우미** 과제에서 **MCP(Model Context Protocol)** 이론부터 `feat/board-agent-jh` 브랜치의 실제 구현, 팀원 비교, 설계 근거, 발표 Q&A까지 한 번에 정리한 통합 문서입니다.  
> 기존 5개 문서(`README`, `1_이론`, `2_내_구현`, `3_차이점`, `4_이유`)를 통합하면서, 실제 코드(`ai/mcp_tools.py`, `ai/mcp_server.py`, `ai/agent.py`, `app.py`, `scripts/mcp_client_demo.py`, `tests/test_mcp_tools.py`) 대조를 통해 **누락된 이론·보안·구현 세부·설계 근거**를 보강했습니다.

---

## 한눈에 보기

```text
[jh MCP 구현 핵심]
1. 표준 MCP stdio 서버: 과제 후보 6종 전체 + 운영자 보조(analyze_moderation) = MCP 공개 tool 7개
   (+ 내부 전용 rag_search 1개는 mcp=False로 노출 경계 분리, 워크벤치 호출 시 TOOL_NOT_ALLOWED 차단)
2. 단일 진실 원천(TOOL_SPECS): JSON Schema · 입력 검증 · MCP 설명문 · 웹 카탈로그가 한 곳에서 파생
3. 단일 실행 관문(run_tool): Agent(Function Calling) / MCP stdio 서버 / 웹 워크벤치 3개 진입점이
   모두 run_tool() 하나를 경유 → 입력 검증 · 출력 검증 · 오류 규격 · DB 로그가 100% 일관
4. 이중 안전장치: 입력 검증(bool 함정·미등록 인자 차단) + LLM 출력 규칙 검사(output_check, 재호출 없이 비용 상한 고정)
5. 실전 검증 3종: 실제 MCP Client 데모 스크립트 + 웹 MCP 워크벤치(/monitor) + 스키마 일치 자동 단위 테스트
```

---

## 1. 이론: MCP (Model Context Protocol)

> 개념 설명 아래 `→ jh:` 로 내 코드에서 실제 적용한 위치를 함께 표시했습니다.

### 1-1. MCP란 무엇이고 왜 필요한가?

- **정의**: AI 앱(호스트)이 외부 기능(**Tool**)이나 데이터(**Resource**)를 **표준화된 한 가지 규격**으로 탐색하고 호출할 수 있게 만드는 개방형 프로토콜입니다. 통신 메시지는 **JSON-RPC 2.0** 형식을 사용합니다.
- **등장 배경 ($N \times M \rightarrow N + M$ 문제 해결)**:
  - MCP 이전에는 AI 클라이언트 $N$개(Claude, IDE, 사내 챗봇 등)와 외부 도구/DB $M$개(게시판, GitHub, Slack, DB 등)를 연결할 때 조합마다 개별 어댑터($N \times M$)를 만들어야 했습니다.
  - MCP를 도입하면 클라이언트는 MCP Client 규격만, 도구는 MCP Server 규격만 한 번 구현($N + M$)하면 서로 자유롭게 연결됩니다. 흔히 **"AI계의 USB-C 포트"**로 비유합니다.

### 1-2. 아키텍처 구성 요소

| 역할 | 하는 일 | 이 과제(`jh`)에서 |
|---|---|---|
| **Host** | 사용자가 직접 쓰는 AI 애플리케이션 (LLM 실행·승인 관리) | Claude Desktop, IDE 에이전트 등 |
| **Client** | Host 내부에서 특정 MCP Server와 1:1 연결·프로토콜 통신 유지 | `scripts/mcp_client_demo.py` |
| **Server** | 도메인 기능(Tool 등)을 표준 스키마로 공개하고 실제 실행 | `ai/mcp_server.py` |

### 1-3. MCP의 3대 기능(Primitives)과 본 과제의 범위

MCP 서버가 클라이언트에게 제공할 수 있는 표준 기능은 3가지입니다.

| Primitive | 주도권 | 역할 | 본 과제 적용 |
|---|---|---|---|
| **Tools** | 모델 제어 (Model-controlled) | 검색·조회·요약·분석 등 **실행 가능한 함수** | **핵심 구현 (7종 공개)** |
| **Resources** | 앱 제어 (App-controlled) | URI 기반 읽기 전용 데이터/파일 컨텍스트 제공 | 미사용 (`get_post` / `search_posts` Tool로 통합) |
| **Prompts** | 사용자 제어 (User-controlled) | 재사용 가능한 프롬프트 템플릿 | 미사용 (`create_post_draft`의 `style` 인자로 처리) |

- **Tool의 구성 요소**: `이름(name)` + `설명(description)` + `입력 JSON Schema(inputSchema)` + `실행 함수(handler)`.
- LLM은 내부 소스 코드를 보지 않고 **오직 `description`과 `inputSchema`만 보고** 어떤 Tool을 어떤 인자로 부를지 판단합니다. 따라서 설명문과 제약 조건(최소/최대, 필수 여부, 허용 값)을 정확히 적는 것이 호출 정확도에 직결됩니다.

### 1-4. JSON-RPC 2.0 통신 수명주기(Lifecycle)와 핵심 메시지

MCP 연결은 다음 순서로 동작합니다.

```text
Client ── 1. initialize (프로토콜 버전·지원 기능 협상) ──▶ Server
Client ◀──    initialize result (서버 정보·capabilities) ── Server
Client ── 2. notifications/initialized (준비 완료 알림) ──▶ Server
Client ── 3. tools/list (도구 목록 + 입력 JSON Schema 요청) ──▶ Server
Client ◀──    tools 목록 반환 ──────────────────────────── Server
Client ── 4. tools/call (도구 이름 + arguments 전달) ─────▶ Server
Client ◀──    실행 결과(content) 반환 ───────────────────── Server
```

| 핵심 메서드 | 하는 일 |
|---|---|
| `tools/list` | 서버가 공개한 tool 목록(이름, 설명, 입력 JSON Schema)을 조회 |
| `tools/call` | 특정 tool 이름과 JSON 인자를 전달해 실행하고 결과를 수신 |

**예시 (`tools/call` 요청과 응답 구조)**:
```json
// 요청 (Client → Server)
{"jsonrpc": "2.0", "id": 2, "method": "tools/call",
 "params": {"name": "get_post", "arguments": {"post_id": 1}}}

// 응답 (Server → Client, tool 실행 실패 시에도 통신 자체는 정상 응답으로 감싸 반환)
{"jsonrpc": "2.0", "id": 2,
 "result": {"content": [{"type": "text",
   "text": "{\"ok\": false, \"error_code\": \"VALIDATION_ERROR\", \"field\": \"post_id\", \"message\": \"post_id는 1 이상의 정수여야 합니다\"}"}]}}
```

> **프로토콜 오류 vs 도구 실행 오류 구분**:  
> JSON-RPC 문법 깨짐이나 연결 단절은 **프로토콜 레벨 오류**이지만, 없는 글 번호 조회(`NOT_FOUND`)나 잘못된 인자(`VALIDATION_ERROR`)는 **통신은 성공하고 도구 로직만 실패한 것**입니다. 이를 구조화된 JSON(`{"ok": false, ...}`)으로 반환해야 LLM이 오류 메시지를 읽고 인자를 고쳐 재시도하거나 사용자에게 정확히 안내할 수 있습니다.

### 1-5. 전송 방식 (Transport)

| 방식 | 특징 | 적합한 환경 |
|---|---|---|
| **stdio** | 클라이언트가 서버를 하위 프로세스(subprocess)로 실행. **`stdin`/`stdout`이 JSON-RPC 전용 통로** | 로컬 도구, CLI, Claude Desktop, 과제 데모 |
| **Streamable HTTP** | 서버를 별도 프로세스/원격 호스트로 띄우고 HTTP(+SSE)로 연결 | 다중 사용자, 원격 배포, 클라우드 서비스 |

- **stdio 구현 시 절대 규칙**: 서버 코드나 import된 모듈 어디서든 `print()`로 `stdout`에 일반 문자열을 찍으면 JSON-RPC 스트림이 오염되어 연결이 즉시 끊깁니다. **모든 로그는 반드시 `stderr`로 보내야 합니다.**
- → `jh`: **stdio** 방식 채택. `ai/mcp_server.py` 최상단에서 다른 내부 모듈을 import하기 전에 `logging.basicConfig(level=logging.INFO, stream=sys.stderr)`를 먼저 실행하고, `mcp_tools.py`·`agent.py` 전체에서 `print()`를 금지했습니다.

### 1-6. Function Calling과 MCP의 차이

| 구분 | Function Calling | MCP |
|---|---|---|
| **정체** | LLM API의 기능 (모델이 "이 함수를 이 인자로 불러줘"라고 JSON 출력) | 외부 도구를 **탐색·호출·응답하는 표준 프로토콜** |
| **실행 주체** | 내 애플리케이션 코드가 모델 응답을 파싱해 직접 실행 | 표준 규격을 따르는 MCP Server가 실행 |
| **재사용 범위** | 내 앱 내부에 종속 | 규격만 맞으면 어떤 MCP Host/Client와도 즉시 연결 |

- **둘은 경쟁 관계가 아니라 상호 보완 관계**입니다. LLM이 도구를 고르는 두뇌 역할은 Function Calling이, 그 도구를 외부 표준 인터페이스로 제공하는 연결 규격은 MCP가 맡습니다.
- → `jh`: 내부 **Agent는 Function Calling + `run_tool()` 직접 호출**, 외부 연동은 **`mcp_server.py` (stdio) → `run_tool()`**, 웹 테스트 UI는 **`POST /api/mcp/call` → `run_tool()`**로 연결해 세 경로가 **동일한 검증·오류·로그 규칙**을 공유합니다.

### 1-7. Tool 공통 처리 및 보안 원칙

```text
[프로덕션 수준 Tool 관문이 갖춰야 할 4가지]
1. 입력 검증: 필수값 누락, 타입(Python bool/int 함정 포함), 숫자 범위, 문자열 길이(공백 제거), 미등록 인자 거부
2. 접근 경계: 공개용 Tool과 내부 전용 Tool 분리(최소 권한), 위험한 파괴적 작업(삭제/임의 SQL 등) 미노출
3. 일관된 오류 응답: {"ok": false, "error_code": "...", "field": "...", "message": "..."} 단일 규격
4. 관측 가능성(로그): trace_id, 시각, tool 이름, 인자(길이 제한), 상태/오류코드, 결과 요약, 소요 시간(ms)
```

---

## 2. 내 구현 (`feat/board-agent-jh`)

### 2-1. 파일 맵

| 파일 | 맡은 일 |
|---|---|
| `config.py` | `MAX_STEPS`, `MAX_CALLS_PER_TOOL`, `PROMPT_CHAR_LIMIT`, `LOG_ARG_CHARS` 등 상수 |
| `ai/llm_client.py` | 외부 SDK 없이 `urllib`로 Gemini / OpenAI 호환 API 호출, Function Calling(`tool_choice`), 모델 자동 폴백 |
| `ai/mcp_tools.py` | tool 8개 본체 + `TOOL_SPECS` + `to_json_schema()` + `validate()` + `output_check` + `run_tool()` + `log_call()` |
| `ai/mcp_server.py` | `TOOL_SPECS` 중 `mcp=True`인 7개를 MCP stdio 서버로 노출 (`WRAPPERS`, `_call`) |
| `ai/agent.py` | 6유형 분류 → 가드 기반 tool 반복 호출 → 필수 tool 보충 → 인용 대조 → `agent_logs` 저장 |
| `app.py` | 웹 MCP 워크벤치 API (`GET /api/mcp/tools`, `POST /api/mcp/call` + 비공개 tool 차단) 및 `/monitor` 화면 |
| `db/schema.sql` | `tool_logs`, `agent_logs` 테이블 정의 |
| `scripts/mcp_client_demo.py` | 실제 MCP `Client`로 서버를 하위 프로세스로 띄워 `tools/list`·정상·오류·10회 연속 호출 검증 |
| `tests/test_mcp_tools.py` | 입력 검증, 오류 코드, `inspect.signature` 스키마 일치, 출력 검사, 로그 절단 오프라인 테스트 |

### 2-2. 전체 호출 아키텍처 (3개 진입점 → 1개 관문)

```text
[1] Agent (내부)   ──(Function Calling)────▶ run_tool(trace_id=<uuid>) ──┐
[2] MCP Client     ──(stdio JSON-RPC)──▶ mcp_server._call() ──▶ run_tool("standalone") ──┼─▶ validate()
[3] 웹 워크벤치    ──(POST /api/mcp/call)─▶ mcp=False 차단검사 ─▶ run_tool("workbench") ──┘     │
                                                                                                ▼
                                                                             handler() → output_check() → log_call()
```

- 진입 경로가 3개여도 **실행 관문은 `run_tool()` 하나**로 통일되어 있어, 어디서 호출하든 검증·오류 형식·DB 로그 규칙이 달라지지 않습니다.
- 특히 웹 워크벤치(`app.py`의 `handle_mcp_call`)에서는 `spec.get("mcp")`가 `False`인 내부 전용 도구(`rag_search`) 호출을 먼저 차단해 `TOOL_NOT_ALLOWED`를 반환하고 로그에 남깁니다.

### 2-3. Tool 8종 상세 명세

| Tool 이름 | 하는 일 | LLM 사용 | MCP 노출 | 출력 검사 (`output_check`) |
|---|---|:---:|:---:|---|
| `search_posts` | 키워드·태그·최근 N일 검색 + 결과 글의 태그 빈도 집계 (`tag_counts`) | X | O | — |
| `get_post` | 게시글 1건의 본문 + 댓글 전체 조회 | X | O | — |
| `summarize_thread` | 게시글과 댓글 흐름을 `{core_question, flow, conclusion}` JSON으로 요약 | O | O | `check_summary` (필수 항목·비어있지 않은 흐름 목록) |
| `suggest_tags` | 제목 후보 1~3개 + 태그 2~5개 추천 (기존 태그 우선, 신규 태그는 `new_tags`로 분리) | O | O | `check_suggest` (제목 1개+, 태그 2~5개) |
| `detect_duplicate` | 초안과 유사한 기존 글 검색 + 임계값 기반 `high` / `medium` / `low` 중복 판정 | 임베딩만 | O | — |
| `create_post_draft` | 주제·메모·형식(`question`/`discussion`/`retrospective`) → 제목·구조화 본문·태그·체크리스트 생성 | O | O | `check_draft` (제목, 본문 10자+, 태그 2~5개, 체크리스트) |
| `analyze_moderation` | 공격적 어조·감정 격화·단정 정규식 3종 + 2인 교차 설전 횟수로 `heat_score` 및 `high`/`medium`/`low` 판정 | **X (규칙 기반)** | O | — |
| `rag_search` | 하이브리드(벡터+BM25+RRF) 검색 + 스니펫 + `sufficient_evidence` 판정 | 임베딩만 | **X (Agent 전용)** | — |

> **보안 관점(읽기·분석 전용 설계)**: MCP로 공개된 7개 도구는 모두 조회·검색·요약·분석·초안 생성용이며, DB를 직접 수정하거나 삭제하는 쓰기 도구는 MCP에 노출하지 않아 프롬프트 인젝션으로 인한 데이터 훼손 위험을 원천 차단했습니다.

### 2-4. 단일 진실 원천 (`TOOL_SPECS`)과 자동 동기화

```python
# ai/mcp_tools.py
POST_ID = {"type": "integer", "required": True, "min": 1, "desc": "게시글 번호"}
TOOL_SPECS = {
    "get_post": {
        "description": "게시글 하나의 본문과 댓글 전부를 가져온다.",
        "params": {"post_id": POST_ID},
        "handler": get_post, "uses_llm": False, "mcp": True,
    },
    ...
}
```

이 `TOOL_SPECS` 딕셔너리 하나에서 아래 4가지가 모두 파생됩니다.
1. `to_json_schema()` → LLM Function Calling 파라미터 스키마 (`additionalProperties: False` 포함)
2. `validate()` → 런타임 입력 검증 규칙
3. `mcp_server.py` → 각 래퍼 함수의 `__doc__` 설명문 자동 주입
4. `mcp_catalog()` → 웹 MCP 워크벤치(`/monitor`)의 도구 목록 및 입력 폼 메타데이터

여기에 더해 `tests/test_mcp_tools.py`의 `test_schema_required_matches_validation_and_mcp_wrappers()`가 **`inspect.signature()`로 `mcp_server.WRAPPERS`의 파라미터 이름·필수 여부·docstring이 `TOOL_SPECS`와 100% 일치하는지 자동 검증**하므로, 코드를 수정하다 스키마와 서버 래퍼가 어긋나는 사고를 테스트 단계에서 즉시 잡습니다.

### 2-5. `run_tool()` 실행 파이프라인과 세부 방어 로직

```python
# ai/mcp_tools.py
data = spec["handler"](**validate(spec, args))
problem = spec.get("output_check") and spec["output_check"](data)
# 규칙을 어겨도 LLM을 다시 부르지 않는다: 다시 부르면 tool 하나의 비용 상한이 사라진다
result = error("EXECUTION_ERROR", f"LLM 출력 규칙 위반: {problem}") if problem else {"ok": True, "data": data}
```

#### ① 입력 검증 (`validate`) 세부 방어
- **비객체·깨진 JSON 차단**: `args`가 `dict`가 아니거나, `llm_client`가 파싱 실패 시 감싸 보낸 `{"_raw": 원문}`이면 즉시 `VALIDATION_ERROR`.
- **미등록 인자 차단**: `params`에 없는 키(예: `postId` 오타)가 들어오면 허용된 키 목록과 함께 `VALIDATION_ERROR`.
- **Python `bool` 함정 방어**: 파이썬에서 `isinstance(True, int)`는 `True`이므로, **`isinstance(value, bool)`을 먼저 걸러내지 않으면 `post_id=True`가 `1`로 통과해 1번 글을 조회**해 버립니다. 이를 최우선으로 차단합니다.
- **공백 정규화 및 길이·범위 검증**: 문자열은 `.strip()` 후 `min_len`~`max_len` 검사, 정수는 `min`~`max` 검사.
- **기본값 주입**: 누락된 선택 인자(`None`)에는 `TOOL_SPECS`의 `default`를 자동 주입.

#### ② 컨텍스트 예산 및 LLM 출력 방어
- **긴 스레드 예산 제어 (`thread_text`)**: `summarize_thread`는 본문과 댓글을 `config.PROMPT_CHAR_LIMIT` 안으로 자르며, 넘칠 때는 뒤쪽 댓글부터 제외하고 `(뒤쪽 댓글 N개 생략)`을 명시해 토큰 초과와 침묵 절단을 방지합니다.
- **강건한 JSON 추출 (`parse_json_object`)**: LLM이 ` ```json ` 코드블록이나 앞뒤 설명을 붙여 응답해도 첫 `{`부터 마지막 `}`까지 안전하게 추출합니다.
- **출력 규칙 검사 (`output_check`)**:
  - 태그 추천 시 개수를 임의로 잘라 숨기지 않고(`suggest_tags`), `check_suggest`가 `2~5개` 위반을 잡아 `EXECUTION_ERROR`로 드러냅니다.
  - 규칙 위반 시 **재호출하지 않고 즉시 실패 반환**해 단일 tool의 LLM 호출 상한을 항상 1회로 고정합니다.

#### ③ 오류 코드 및 로그 상태 매핑 (총 6종)

| `error_code` | `tool_logs.status` | 발생 상황 |
|---|---|---|
| `VALIDATION_ERROR` | `validation_error` | 필수값 누락, 타입/범위/길이 위반, `bool` 입력, 모르는 인자, 깨진 JSON(`_raw`) |
| `UNKNOWN_TOOL` | `validation_error` | `TOOL_SPECS`에 등록되지 않은 tool 이름 |
| `TOOL_NOT_ALLOWED` | `validation_error` | 웹 MCP 워크벤치(`/api/mcp/call`)에서 비공개 내부 tool(`rag_search`) 호출 시도 |
| `NOT_FOUND` | `not_found` | 존재하지 않는 `post_id` 조회/요약/점검 |
| `EXECUTION_ERROR` | `execution_error` | 핸들러 예외, LLM API 오류, `output_check` 형식 위반 |
| `BLOCKED` | `blocked_repeat` | Agent 루프 내 중복 호출 또는 도구당 횟수 초과 차단 |

- 오류 응답에는 가능하면 `field`를 함께 실어 어느 인자가 잘못됐는지 즉시 알 수 있게 했습니다.

### 2-6. MCP stdio 서버 (`ai/mcp_server.py`) 핵심 디테일

```python
logging.basicConfig(level=logging.INFO, stream=sys.stderr)  # 1) 모든 import보다 먼저 stderr 고정
ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:                                # 2) 스크립트 경로로 실행해도 패키지 인식
    sys.path.insert(0, str(ROOT))

def _call(name, **args):
    # 3) None을 걷어내야 run_tool/validate의 default 주입과 필수 검사가 그대로 동작
    result = mcp_tools.run_tool(name, {k: v for k, v in args.items() if v is not None}, "standalone")
    return json.dumps(result, ensure_ascii=False)            # 4) ok:false도 정상 응답 JSON으로 반환

def main():
    from mcp.server import MCPServer                       # 5) 지연 import: mcp 패키지 없이도 래퍼 테스트 가능
    server = MCPServer("ai-board-assistant")
    for fn in WRAPPERS:
        server.tool()(fn)
    server.run()                                             # stdio
```

- **Windows UTF-8 보호**: `scripts/mcp_client_demo.py`에서 서버 프로세스를 띄울 때 `env={"PYTHONUTF8": "1"}`을 전달해 Windows 기본 코드페이지(cp949)로 인한 한글 JSON-RPC 깨짐을 방지합니다.
- **실전 프로토콜 검증 (`scripts/mcp_client_demo.py` → `docs/mcp_demo_output.txt`)**:
  1. `tools/list`로 7개 도구와 각 JSON Schema 수신 확인
  2. 정상 호출 (`get_post {post_id: 1}`) 성공 확인
  3. 오류 호출 (`get_post {post_id: 0}`) → `VALIDATION_ERROR` 정상 반환 확인
  4. 운영자 도구 (`analyze_moderation {days: 30}`) 과열 스레드 탐지 확인
  5. `search_posts {days: 7}` **10회 연속 호출 (`10/10 ok`)** → `stdout` JSON-RPC 오염 없음 실증

### 2-7. 호출 로그 (`tool_logs`)

| 컬럼 | 저장 내용 |
|---|---|
| `trace_id` | 호출 출처/묶음 식별자 (`standalone`=MCP 서버, `workbench`=웹 UI, 12자 UUID=Agent 실행 단위) |
| `tool_name`, `arguments_json` | 호출한 tool 이름과 입력 인자 (최대 500자 절단 저장) |
| `status`, `error_code` | `success` / `validation_error` / `not_found` / `execution_error` / `blocked_repeat` |
| `result_summary` | 반환 결과 앞부분 요약 (최대 200자) |
| `duration_ms` | 실행 소요 시간 (ms) |

- **장애 격리**: `log_call()` 내부에서 DB 기록이 실패하더라도 `try/except`로 예외를 격리해 본래 tool 실행 결과 반환을 방해하지 않습니다.

### 2-8. Agent가 Tool을 안전하게 쓰는 방식 (`ai/agent.py`)

```text
[판단은 LLM, 안전은 코드]
1. 요청 6유형 분류: UI mode → LLM JSON → 키워드 규칙 폴백 (post_id는 정규식으로 직접 추출해 숫자 환각 차단)
2. 유형별 최소 도구 노출: 해당 유형에 필요한 tool 목록만 LLM에 제공
3. Step 1 도구 강제: tool_choice="required"로 근거 없이 바로 답 지어내기 차단
4. 실행 상한 & 반복 차단: MAX_STEPS=5, MAX_CALLS_PER_TOOL=2, normalize(args)로 공백·대소문자만 다른 동일 호출 차단
5. 인자 고정(PINNED): duplicate_check에서 LLM이 사용자 초안을 임의로 축약/변조하지 못하게 코드가 초안 인자를 고정
6. 필수 tool 자동 보충: 루프 종료 전 필수 tool을 누락했으면 코드가 대신 실행
7. 사후 검증 & 트레이스: 답변 속 #번호가 실제 tool 결과에 없으면 citation_mismatch 경고, 전 과정 agent_logs 저장
```

---

## 3. 차이점: 과제 기본값 vs 내 구현 vs 팀원 비교

### 3-1. 이슈 #5(MCP) 기본 요구사항 vs `jh`가 확장한 부분

| 이슈 기본 요구사항 | `jh` 구현에서 확장·보강한 것 |
|---|---|
| 후보 6종 중 **3개 이상** 구현 | **과제 후보 6종 전부** + 운영자 보조 `analyze_moderation` = **MCP 7개** (+ 내부 `rag_search`) |
| 기본 입력 검증 | `TOOL_SPECS` 단일 정의에서 스키마·검증·MCP 등록·워크벤치 파생, `bool` 함정 차단, 미등록 인자 거부, `inspect.signature` 일치 테스트 |
| — | **비공개 Tool 접근 제어**: `mcp=False`인 `rag_search`를 워크벤치에서 `TOOL_NOT_ALLOWED`로 차단 |
| — | **LLM 출력 검증(`output_check`)**: JSON 형식·개수 규칙 위반 시 재호출 없이 오류 처리 |
| 일관된 오류 응답 | 오류 코드 6종 체계 + 문제 인자명(`field`) 명시 |
| 호출 로그 기록 | `trace_id`(Agent/MCP/웹 구분) + `duration_ms` + 로그 실패 격리 + `/monitor` 실시간 대시보드 |
| 스크립트/테스트 검증 | 실제 MCP Client 데모(`10/10` 연속 호출 포함) + **웹 MCP 워크벤치(`/monitor`)** + 오프라인 단위 테스트 |

### 3-2. 팀원 브랜치 비교 (`feat/board-agent-*`)

> 기준: `kh`, `kjw`, `sik`, `sk` 브랜치의 코드 및 README 비교 (2026-12-13 기준)

| 비교 항목 | **jh (내 구현)** | kh | kjw | sik | sk |
|---|---|---|---|---|---|
| **구현 상태** | 완료 | 미구현 (뼈대 주석) | 완료 | 완료 | 미구현 (예정) |
| **MCP 공개 tool 수** | **7개** | — | 7개 | 5개 | — |
| **MCP 서버 방식** | `MCPServer` (stdio) | (계획: HTTP) | 저수준 `Server` (stdio) | `MCPServer` (stdio) | — |
| **입력 검증** | `TOOL_SPECS` 기반 직접 `validate()` | — | Pydantic | 직접 검증 | — |
| **공통 관문** | `run_tool()` (3개 경로 통합) | — | `call_tool()` | `call_tool()` | — |
| **고유 tool / 경계** | `analyze_moderation` (규칙 기반) · `rag_search` 내부 분리 | — | `rag_search`를 MCP에도 노출 | — | — |
| **LLM 출력 검사** | **O (`output_check`, 재호출 X)** | — | 태그 정리(`clean_tags`) | — | — |
| **웹 테스트 UI** | **O (`/monitor` MCP 워크벤치)** | — | — | — | — |

- **공통점**: 완료된 3개 브랜치(`jh`, `kjw`, `sik`) 모두 `run_tool` / `call_tool` **단일 공통 관문 패턴**을 채택했습니다.
- **핵심 차별점**: `jh`는 (1) 과제 후보 6종 전체 + 운영자 도구까지 7종 완비, (2) `TOOL_SPECS` 기반 단일 진실 원천 + `inspect.signature` 일치 테스트, (3) 입력+출력 이중 검증(재호출 금지로 비용 상한 보장), (4) `rag_search` 노출 경계 분리(`TOOL_NOT_ALLOWED`), (5) 브라우저에서 즉시 시연·검증할 수 있는 웹 MCP 워크벤치(`/monitor`)를 갖춘 점이 두드러집니다.

---

## 4. 설계 근거: 왜 그렇게 결정했는가?

> 코드 주석·docstring에 명시된 근거(**[코드 근거]**)와 아키텍처 판단 근거(**[설계 판단]**)를 함께 정리했습니다. 발표·질의응답에서 바로 답변 근거로 쓰기 좋은 형태로 정리했습니다.

### 4-1. 왜 3개 경로를 모두 `run_tool()` 하나로 모았는가?
- **[코드 근거]** `mcp_tools.py` docstring: Agent, MCP 서버, 웹 워크벤치가 모두 같은 래퍼를 지나야 검증·오류 규격·`tool_logs` 기록이 한 벌로 유지됩니다.
- **[코드 근거]** `summarize_thread` 안에서 `get_post` tool을 부르지 않고 `database.get_post()`를 직접 호출합니다. tool 안에서 다른 tool을 부르면 `tool_logs`가 2줄 찍혀 호출 수 통계와 디버깅 추적이 흐려지기 때문입니다.

### 4-2. 왜 Pydantic 대신 `TOOL_SPECS` + 직접 `validate()`를 썼는가?
- **[설계 판단]**
  1. **단일 진실 원천(SSOT)**: 파라미터 스펙을 한 곳에 두면 LLM용 `to_json_schema()`, 런타임 `validate()`, MCP docstring, 웹 워크벤치 UI가 절대 어긋나지 않습니다.
  2. **의존성 최소화 및 완전한 에러 제어**: 외부 라이브러리 버전 차이 없이 `bool`/`int` 함정 차단, 공백 제거, 한국어 안내 메시지, `field` 포맷을 일관되게 통제할 수 있습니다. (여기에 `test_schema_required_matches_validation_and_mcp_wrappers`로 래퍼 시그니처 동기화까지 자동 보장합니다.)

### 4-3. 왜 과제 후보 6종 전부 + `analyze_moderation` 7개로 구성했는가?
- **[설계 판단]**
  - **6종 전체 구현**: 과제에서 제시한 Agent 요청 유형 6가지(질문 답변, 중복 확인, 글쓰기 보조, 댓글 요약, 운영자 보조, 주간 리포트)를 흉내만 내지 않고 전부 실제 도구로 뒷받침하려면 후보 6종이 모두 필요했습니다.
  - **`analyze_moderation`을 LLM 없는 규칙 기반으로 만든 이유**: 운영자 스캔은 최근 14~30일 글 수십 건을 훑어야 합니다. 매번 LLM에 전체 댓글을 보내면 무료 티어 쿼터와 응답 시간이 폭발하므로, 정규식 신호 3종 + 2인 교차 설전 횟수로 1차 후보를 0비용·수 ms 내에 걸러내고, 최종 중재 제안 문장만 Agent가 작성하도록 역할을 나눴습니다.

### 4-4. 왜 `rag_search`만 `mcp: False`(Agent 전용)로 숨겼는가?
- **[설계 판단]** `rag_search`는 내부 청크 스니펫과 보정된 임계값(`EVIDENCE_THRESHOLD=0.55`)에 강하게 결합된 내부 검색 프리미티브입니다. 외부 MCP 클라이언트에게는 목적이 명확한 도메인 도구(`search_posts`, `detect_duplicate`, `get_post`)만 노출하고 내부 구현 세부는 숨겨 **인터페이스 경계(Encapsulation)**를 지켰습니다. 웹 워크벤치에서도 `TOOL_NOT_ALLOWED`로 이를 강제합니다.

### 4-5. 왜 LLM 출력 규칙 위반 시 재호출하지 않고 오류를 내는가?
- **[코드 근거]** `run_tool()` 주석: 실패할 때마다 tool 내부에서 LLM을 다시 부르면 **tool 1회당 비용·지연 시간 상한이 무너집니다**.
- **[코드 근거]** `suggest_tags`: 태그가 6개 나왔다고 앞 5개만 조용히 자르면 프롬프트/모델 이상이 숨겨집니다. 오류를 그대로 드러내고(`EXECUTION_ERROR`), 필요하다면 상위 Agent가 대체 tool을 선택하거나 사용자에게 안내하도록 책임을 분리했습니다.

### 4-6. 왜 stdio + stderr 고정 + 지연 import를 선택했는가?
- **[코드 근거]** stdio는 `stdout`이 곧 JSON-RPC 통신선이므로 `logging.basicConfig(stream=sys.stderr)`를 최상단에 배치해 오염을 원천 차단했습니다.
- **[코드 근거]** `from mcp.server import MCPServer`를 `main()` 안에서 지연 import해, `mcp` SDK가 없는 환경에서도 래퍼 함수와 검증 로직을 오프라인 `pytest`로 빠르게 검증할 수 있게 했습니다.
- **[설계 판단]** 로컬 시연·Claude Desktop 연동에서는 별도 포트 충돌이나 인증 설정이 없는 `stdio`가 가장 단순하고 안정적입니다. (원격 다중 사용자 서비스로 확장할 때는 `mcp_server.py`의 실행 진입점만 Streamable HTTP로 바꾸면 `mcp_tools.py`는 한 줄도 고치지 않고 재사용할 수 있습니다.)

### 4-7. 왜 Agent 상한을 `MAX_STEPS=5`, `MAX_CALLS_PER_TOOL=2`로 잡았는가?
- **[설계 판단]**
  - **`MAX_STEPS = 5`**: 가장 복잡한 요청(예: 중복 확인 + 기존 글 본문 조회 + 태그 추천)도 정상 흐름이면 2~3단계에 끝나며, 오류 발생 시 대체 도구(예: `summarize_thread` 타임아웃 → `get_post` 폴백)를 호출할 여유 2단계를 더해 5단계로 상한을 고정했습니다.
  - **`MAX_CALLS_PER_TOOL = 2`**: 정상 호출 1회 + 인자 보정 재시도 1회(예: 검색 키워드 변경)는 허용하되, 같은 도구를 3번 이상 반복 호출하는 무한 루프와 무료 티어 API 할당량 소모를 막기 위한 기준입니다.
  - **`tool_choice="required"` (Step 1)**: 첫 단계에서 모델이 도구 없이 기억으로 지어내는 환각을 막고, 반드시 게시판 데이터를 최소 1회 조회한 뒤 답하게 강제합니다.

---

## 5. 발표·질의응답 치트시트 (예상 질문 5선)

| 예상 질문 | 핵심 답변 포인트 (30초 요약) |
|---|---|
| **Q1. Function Calling만 쓰면 되지, MCP를 따로 구현한 이유가 뭔가요?** | Function Calling은 내 앱 안의 LLM 호출 기능이고, MCP는 외부 AI 앱(Claude Desktop 등)이 우리 게시판 기능을 표준 규격으로 가져다 쓰게 해 주는 프로토콜입니다. `run_tool()` 하나를 공유해 내부 Agent와 외부 MCP 서버가 같은 검증·로그 규칙으로 돌게 만들었습니다. |
| **Q2. stdio 방식에서 가장 신경 쓴 부분은 무엇인가요?** | `stdout`이 JSON-RPC 통로라 `print()` 한 줄만 섞여도 연결이 깨집니다. 로깅을 import 최상단에서 `stderr`로 고정했고, Windows 한글 깨짐 방지를 위해 `PYTHONUTF8=1`을 적용했으며, 데모 스크립트에서 10회 연속 호출(`10/10 ok`)로 오염 없음을 검증했습니다. |
| **Q3. LLM이 이상한 인자나 형식을 뱉으면 어떻게 막나요?** | 입력·출력 이중 검증입니다. 입력은 `validate()`가 `bool` 함정·범위·미등록 인자를 막아 `VALIDATION_ERROR`를 주고, 출력은 `output_check`가 JSON 구조와 태그 개수(2~5개)를 검사합니다. 실패해도 tool 안에서 LLM을 재호출하지 않아 비용 상한이 깨지지 않습니다. |
| **Q4. `analyze_moderation`에 왜 LLM을 안 썼나요?** | 여러 게시글의 댓글을 스캔하는 운영자 도구는 속도와 비용이 중요합니다. 공격 표현 정규식 3종과 2인 교차 설전 횟수로 1차 과열 스레드를 0비용으로 추려낸 뒤, Agent가 그 결과를 바탕으로 중재안만 생성하게 역할을 나눴습니다. |
| **Q5. 만약 원격 서버로 배포한다면 MCP 구조를 많이 고쳐야 하나요?** | 아닙니다. 비즈니스 로직과 검증은 전부 `ai/mcp_tools.py`에 분리되어 있고 `ai/mcp_server.py`는 얇은 전송 래퍼일 뿐입니다. `server.run()`의 transport만 Streamable HTTP로 바꾸고 인증 레이어를 붙이면 도구 코드는 그대로 재사용할 수 있습니다. |
