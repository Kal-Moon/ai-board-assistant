"""docs/request_flow.html의 단계 데이터(FLOWS)를 app/ 소스에서 다시 만든다.

코드는 손으로 옮기지 않고 app/ 파일에서 함수·클래스·상수 전체를 그대로 뽑아 넣는다.
코드가 바뀌면 다시 실행하면 된다. 설명이 가리키는 줄을 찾지 못하면 오류로 멈춘다.

실행 (저장소 루트에서):
    python3 docs/build_request_flow.py
"""

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
APP = ROOT / "app"
HTML = ROOT / "docs" / "request_flow.html"
MARK = re.compile(r"/\*FLOWS\*/.*?/\*END\*/", re.DOTALL)

_cache = {}


def lines_of(file):
    if file not in _cache:
        _cache[file] = (APP / file).read_text(encoding="utf-8").split("\n")
    return _cache[file]


def indent(line):
    return len(line) - len(line.lstrip())


def find_block(file, start):
    """start로 시작하는 줄부터 그 정의가 끝나는 줄까지(1부터 센 줄 번호)를 돌려준다."""
    lines = lines_of(file)
    idx = next((i for i, line in enumerate(lines) if line.strip().startswith(start)), None)
    if idx is None:
        raise SystemExit(f"{file}: '{start}'로 시작하는 줄이 없습니다.")
    first = idx
    while first > 0 and lines[first - 1].strip().startswith("@"):
        first -= 1
    end = idx
    if file.endswith(".js"):
        depth = 0
        for j in range(idx, len(lines)):
            depth += lines[j].count("{") - lines[j].count("}")
            end = j
            if depth <= 0 and (j > idx or lines[j].rstrip().endswith((";", "}"))):
                break
    else:
        base = indent(lines[idx])
        in_str = lines[idx].count('"""') % 2 == 1
        for j in range(idx + 1, len(lines)):
            line = lines[j]
            if in_str:
                end = j
                in_str = line.count('"""') % 2 == 0
                continue
            if not line.strip():
                continue
            if indent(line) <= base:
                if line.strip()[0] in ")]}":
                    end = j
                    continue
                break
            end = j
            in_str = line.count('"""') % 2 == 1
    return first + 1, end + 1


def F(file, start):
    return ("block", file, start)


def R(file, a, b):
    return ("range", file, a, b)


def I(title, code):
    return ("inline", title, code)


def build_step(step):
    segs = []
    for src in step.pop("src"):
        if src[0] == "inline":
            segs.append({"file": src[1], "start": 1, "lines": src[2].strip("\n").split("\n"), "inline": True})
            continue
        if src[0] == "block":
            a, b = find_block(src[1], src[2])
        else:
            a, b = src[2], src[3]
        segs.append({"file": src[1], "start": a, "lines": lines_of(src[1])[a - 1 : b]})

    def where(seg, k):
        return f"{seg['file']}:{seg['start'] + k}"

    focus = []
    for file, frm, to in step.pop("focus", []):
        seg = next((s for s in segs if s["file"] == file and any(frm in line for line in s["lines"])), None)
        if seg is None:
            raise SystemExit(f"[{step['t']}] focus 파일 {file}이 코드 목록에 없습니다.")
        a = next((k for k, line in enumerate(seg["lines"]) if frm in line), None)
        b = next((k for k, line in enumerate(seg["lines"]) if k >= (a or 0) and to in line), None)
        if a is None or b is None:
            raise SystemExit(f"[{step['t']}] focus '{frm}' ~ '{to}'를 {file}에서 찾지 못했습니다.")
        focus += [where(seg, k) for k in range(a, b + 1)]

    ann = {}
    for pattern, text in step.pop("ann", []):
        hits = [(seg, k) for seg in segs for k, line in enumerate(seg["lines"]) if pattern in line]
        inside = [hit for hit in hits if where(*hit) in focus]
        pick = (inside or hits or [None])[0]
        if pick is None:
            raise SystemExit(f"[{step['t']}] 설명 대상 '{pattern}'을(를) 코드에서 찾지 못했습니다.")
        key = where(*pick)
        if key in ann:
            raise SystemExit(f"[{step['t']}] '{pattern}' 설명이 {key}의 다른 설명과 겹칩니다.")
        ann[key] = text
    step.update(segs=segs, focus=focus, ann=ann)
    return step


# ---------------------------------------------------------------- 공통 단계

def submit_step(mode, question, shots):
    return dict(shots=shots,
        layer="client", t="질문 입력·제출",
        note=f"AI 도우미 화면(/assistant)에서 '{mode}' 모드를 고르고 질문을 쓴 뒤 '질문하기'를 누릅니다. submit 이벤트가 페이지 이동을 막고 ask()를 부릅니다.",
        why="응답이 올 때까지 버튼을 잠가 같은 요청이 두 번 가지 않게 하고, 어떤 오류든 화면의 오류 줄에 보여 줍니다.",
        src=[R("templates/assistant.html", 11, 30), F("static/assistant.js", "form.addEventListener(\"submit\""),
             F("static/assistant.js", "function currentMode"), F("static/api.js", "function setLabel"),
             F("static/api.js", "function showMessage")],
        ann=[("name=\"mode\" value=\"rag\"", "모드 라디오 버튼. 기본은 RAG 질문입니다."),
             ("<textarea name=\"question\"", "질문 입력 칸. required라서 비어 있으면 브라우저가 제출을 막습니다."),
             ("name=\"post_id\"", "Agent 모드에서만 보이는 대상 글 번호 칸입니다."),
             ("event.preventDefault()", "폼의 기본 동작(페이지 새로고침)을 막고 JS로 요청합니다."),
             ("button.disabled = true", "응답이 올 때까지 버튼을 잠급니다."),
             ("await ask(currentMode()", "모드, 앞뒤 공백을 지운 질문, 글 번호를 ask()로 넘깁니다."),
             ("showMessage(errorLine, error.message)", "api()가 던진 오류의 message(서버가 보낸 오류 문장)를 화면에 보여 줍니다."),
             ("} finally {", "성공하든 실패하든 버튼을 원래대로 돌립니다.")],
        fmt="JS 값",
        **{"in": f"모드: {mode}\n질문: \"{question}\"", "out": f"ask(\"{'rag' if mode == 'RAG 질문' else 'agent'}\", \"{question}\", \"\")"},
    )


def api_step(path, body):
    return dict(
        layer="client", t="fetch 요청",
        note="공통 api() 함수가 본문을 JSON 문자열로 바꿔 POST로 보내고, 응답 JSON을 읽습니다. 응답 상태가 실패면 서버의 오류 메시지로 Error를 던집니다.",
        fail="네트워크가 끊기면 '서버에 연결할 수 없습니다.', 서버 오류면 {error: {message}}의 문장이 화면에 나옵니다.",
        src=[F("static/api.js", "async function api")],
        ann=[("init.headers[\"Content-Type\"]", "서버의 json_body()가 JSON만 받으므로 Content-Type을 붙입니다."),
             ("init.body = JSON.stringify", "JS 객체를 JSON 문자열로 바꿉니다."),
             ("response = await fetch(path, init)", "실제 네트워크 요청이 나가는 줄입니다."),
             ("data = await response.json()", "응답 본문을 JSON으로 읽습니다. JSON이 아니면 null로 둡니다."),
             ("if (!response.ok)", "HTTP 상태가 200번대가 아니면 실패로 봅니다."),
             ("error.code = data?.error?.code", "INVALID_INPUT, LLM_ERROR 같은 서버 오류 코드를 붙여 던집니다.")],
        fmt="HTTP JSON",
        **{"in": body, "out": f"POST {path}\nContent-Type: application/json\n\n{body}"},
    )


def json_body_step(route_start, route_file="routes.py"):
    return dict(
        layer="entry", t="Flask 요청 받기·본문 읽기",
        note="Flask가 주소에 맞는 블루프린트 함수를 찾아 부릅니다. 함수는 먼저 json_body()로 본문이 JSON 객체인지 확인합니다.",
        fail="JSON이 아니거나 객체가 아니면 ApiError → 400 {\"error\": {\"code\": \"INVALID_INPUT\", ...}}.",
        src=[F(route_file, route_start), F("routes.py", "def json_body"), F("routes.py", "def invalid"), F("routes.py", "class ApiError")],
        ann=[("data = json_body()", "모든 POST API가 처음에 부르는 공통 함수입니다."),
             ("request.get_json(silent=True)", "silent=True라서 JSON이 깨져도 예외 대신 None을 받습니다."),
             ("if not isinstance(data, dict)", "배열이나 문자열 JSON도 막습니다."),
             ("return ApiError(\"INVALID_INPUT\"", "400 오류 객체를 만듭니다. app.py의 오류 처리기가 JSON 응답으로 바꿉니다.")],
        focus=[(route_file, route_start, "data = json_body()")],
        fmt="Python dict",
    )


def embed_steps(question):
    return [
        dict(
            layer="llm", t="질문 임베딩 준비",
            note="질문 문장 하나를 목록에 넣어 llm.embed()로 보냅니다. embed()는 키와 모델 이름이 설정됐는지 먼저 확인하고, 설정값으로 Settings를 만든 뒤 API 형식에 맞는 어댑터를 고릅니다.",
            why="글 조각을 색인할 때와 같은 임베딩 모델을 써야 질문 벡터와 조각 벡터의 거리를 비교할 수 있습니다.",
            fail="키가 없으면 'LLM_API_KEY(또는 EMBEDDING_API_KEY)가 설정되지 않았습니다' LLMError입니다.",
            src=[F("rag.py", "def embed_query"), F("llm.py", "def embed("), F("llm.py", "def embedding_ready"),
                 F("llm.py", "class Settings"), F("llm.py", "def _adapter"), F("llm.py", "ADAPTERS = {"),
                 R("config.py", 48, 52)],
            ann=[("return llm.embed([text])[0]", "문장 1개를 목록으로 보내고 결과 벡터 목록의 첫 번째를 씁니다."),
                 ("problem = embedding_ready()", "API를 부르기 전에 설정 문제를 잡습니다."),
                 ("if not config.EMBEDDING_API_KEY", "Claude Desktop에서 401·키 없음 오류가 났던 곳입니다."),
                 ("api_key=config.EMBEDDING_API_KEY", "EMBEDDING_API_KEY를 따로 안 주면 LLM_API_KEY를 씁니다(config.py:50)."),
                 ("vectors = _adapter(config.EMBEDDING_API_FORMAT)", "openai 어댑터의 embed = _openai_embed입니다. 테스트에서는 fake 어댑터를 씁니다."),
                 ("if len(vectors) != len(texts)", "보낸 문장 수와 받은 벡터 수가 다르면 오류로 봅니다."),
                 ("\"openai\": SimpleNamespace", "API 형식 이름 → chat, embed 함수 묶음입니다.")],
            fmt="Python 호출",
            **{"in": f"\"{question}\"", "out": "Settings(api_key=\"****\", base_url=\"https://api.baze.co/v1/gateway\",\n         model=\"text-embedding-3-small\")\n→ _openai_embed(settings, [\"" + question + "\"])"},
        ),
        dict(
            layer="llm", t="임베딩 API 호출",
            note="openai SDK 클라이언트를 만들고 64개씩 나눠 /embeddings에 보냅니다. 질문은 1개라 한 번만 요청합니다. 응답은 index 순으로 정렬해 벡터 목록으로 바꿉니다.",
            fail="네트워크·인증 오류는 SDK가 2번까지 재시도한 뒤 LLMError('임베딩 API 호출에 실패했습니다: ...')가 됩니다.",
            src=[F("llm.py", "def _openai_embed"), F("llm.py", "def _openai_client"), R("llm.py", 56, 58)],
            ann=[("for start in range(0, len(texts), EMBED_BATCH_SIZE)", "EMBED_BATCH_SIZE = 64. 색인할 때는 수만 개를 64개씩 나눠 보냅니다."),
                 ("response = client.embeddings.create", "실제 HTTP 요청이 나가는 줄입니다."),
                 ("ordered = sorted(response.data", "응답 순서가 바뀌어 와도 입력 순서와 맞추려고 index로 정렬합니다."),
                 ("except openai.OpenAIError", "SDK 오류를 프로젝트 공통 LLMError로 바꿉니다."),
                 ("base_url=settings.base_url", "base_url을 바꾸면 OpenAI 호환 게이트웨이(baze)도 그대로 씁니다."),
                 ("timeout=TIMEOUT_SECONDS", "60초 안에 응답이 없으면 실패로 봅니다."),
                 ("max_retries=MAX_RETRIES", "일시 오류는 SDK가 2번까지 다시 보냅니다.")],
            fmt="HTTPS · OpenAI 형식",
            **{"in": "POST https://api.baze.co/v1/gateway/embeddings\nAuthorization: Bearer ****\n{\"model\": \"text-embedding-3-small\",\n \"input\": [\"" + question + "\"]}",
               "out": "{\"data\": [{\"index\": 0, \"embedding\": [0.0213, -0.0458, ...]}]}\n→ [[0.0213, -0.0458, 0.0071, ...]]   // 1536개 숫자"},
        ),
    ]


def chroma_steps(n):
    return [
        dict(
            layer="store", t="Chroma 질의",
            note=f"질문 벡터와 가장 가까운 조각 {n}개를 Chroma에서 찾습니다. 본문, 메타데이터, 거리를 함께 받습니다.",
            why="컬렉션은 cosine 공간으로 만들어져 있어서 거리 = 1 − 코사인 유사도입니다. 임베딩 모델마다 컬렉션 이름이 달라 모델을 바꿔도 섞이지 않습니다.",
            src=[F("rag.py", "def store_query"), F("rag.py", "def _collection"), F("rag.py", "def collection_name"), F("rag.py", "def _client")],
            focus=[("rag.py", "def store_query", "include=[\"documents\"")],
            ann=[("collection = _collection()", "컬렉션 이름은 posts-text-embedding-3-small입니다."),
                 ("n_results=min(top_k, total)", "조각 수보다 많이 달라고 하면 오류라서 전체 수를 넘지 않게 합니다."),
                 ("include=[\"documents\"", "documents는 조각 본문, metadatas는 글 번호·제목, distances는 거리입니다."),
                 ("configuration={\"hnsw\": {\"space\": \"cosine\"}}", "거리 계산 방식을 코사인으로 정합니다."),
                 ("embedding_function=None", "Chroma가 임베딩을 직접 만들지 않고, 우리가 만든 벡터만 받게 합니다."),
                 ("re.sub(r\"[^a-zA-Z0-9]+\"", "모델 이름을 컬렉션 이름에 쓸 수 있는 글자로 바꿉니다."),
                 ("chromadb.PersistentClient", "app/chroma_data 폴더에 저장된 색인을 엽니다. 경로마다 한 번만 열어 재사용합니다.")],
            fmt="Chroma 조회",
            **{"in": f"collection: \"posts-text-embedding-3-small\"  (조각 89,612개)\nquery_embeddings: [[0.0213, -0.0458, ...]]\nn_results: {n}",
               "out": "{\"ids\": [[\"post-28205-body-0\", ...]],\n \"documents\": [[\"[제목] [회고] 데드락... [태그] OS, deadlock [본문]\\n운영체제에서...\", ...]],\n \"metadatas\": [[{\"post_id\": 28205, \"title\": \"...\", \"chunk_type\": \"body\", \"chunk_index\": 0}, ...]],\n \"distances\": [[0.4109, 0.4112, ...]]}"},
        ),
        dict(
            layer="rag", t="거리를 점수로 바꾸기",
            note="Chroma 결과를 조각 목록으로 펴고, 거리를 점수(1 − 거리)로 바꿉니다.",
            why="점수가 클수록 비슷하다는 뜻이 되어 읽기 쉽고, 기준 점수(RAG_MIN_SCORE 0.37)와 바로 비교할 수 있습니다.",
            src=[F("rag.py", "def store_query")],
            focus=[("rag.py", "hits = []", "return hits")],
            ann=[("for text, metadata, distance in zip", "질문을 하나만 보냈으므로 결과도 [0]번 하나만 씁니다."),
                 ("\"post_id\": metadata[\"post_id\"]", "이 글 번호로 나중에 글 단위로 묶습니다."),
                 ("\"chunk_type\": metadata", "body(본문) 또는 comments(댓글 묶음)입니다."),
                 ("\"score\": round(1 - distance, 4)", "코사인 거리를 유사도로 바꾸고 소수 넷째 자리까지 남깁니다.")],
            fmt="조각 목록",
            **{"in": "distances: [[0.4109, 0.4112, ...]]",
               "out": "[{\"post_id\": 28205, \"title\": \"[회고] 데드락(Deadlock) 발생 ...\",\n  \"chunk_type\": \"body\", \"chunk_index\": 0,\n  \"text\": \"[제목] ... [본문]\\n운영체제에서 ...\", \"score\": 0.5891},\n ...]"},
        ),
    ]


def openai_chat_step(t, note, payload, out, tools=False):
    ann = [("\"messages\": [_to_api_message", "내부 메시지 형식을 API 형식으로 바꿉니다."),
           ("request[\"tools\"] = [_to_api_tool", "도구 정의가 있으면 function 형식으로 감싸 붙입니다."),
           ("request[\"response_format\"] = {\"type\": \"json_object\"}", "JSON 모드. 모델이 JSON 객체만 출력하게 합니다."),
           ("response = client.chat.completions.create(**request)", "실제 HTTP 요청이 나가는 줄입니다."),
           ("except openai.BadRequestError", "JSON 모드를 지원하지 않는 모델이면 response_format을 빼고 한 번 더 보냅니다."),
           ("raise LLMError(f\"채팅 API 호출에 실패했습니다", "SDK 오류를 LLMError로 바꿉니다. 웹에서는 502 LLM_ERROR가 됩니다."),
           ("problem = chat_ready()", "키와 모델 이름이 있는지 먼저 확인합니다."),
           ("json_mode=config.LLM_JSON_MODE", ".env의 LLM_JSON_MODE=off로 JSON 모드를 끌 수 있습니다.")]
    src = [F("llm.py", "def chat("), F("llm.py", "def chat_ready"), F("llm.py", "def _openai_chat"), F("llm.py", "def _to_api_message")]
    if tools:
        src.append(F("llm.py", "def _to_api_tool"))
        ann += [("if message[\"role\"] == \"assistant\" and message.get(\"tool_calls\")", "도구를 부른 assistant 메시지는 tool_calls 배열로 바꿉니다."),
                ("if message[\"role\"] == \"tool\"", "도구 결과 메시지는 tool_call_id로 어느 호출의 결과인지 표시합니다."),
                ("\"parameters\": tool[\"parameters\"]", "tools.py의 json_schema()가 만든 입력 형식이 그대로 들어갑니다.")]
    return dict(layer="llm", t=t, note=note, src=src, focus=[("llm.py", "def _openai_chat", "raise LLMError(f\"채팅 API")],
                ann=ann, fmt="Chat Completions", **{"in": payload, "out": out})


def error_step(ok_text):
    return dict(
        layer="entry", t="JSON 응답·오류 변환·DB 연결 닫기",
        note="라우트가 돌려준 dict는 jsonify로 JSON 응답이 됩니다. 중간에 예외가 나면 app.py에 등록한 오류 처리기가 상태 코드가 있는 JSON 오류로 바꿉니다. 요청이 끝나면 teardown이 DB 연결을 닫습니다.",
        src=[F("app.py", "def create_app"), F("app.py", "def _error"), F("routes.py", "def get_db")],
        focus=[("app.py", "@app.teardown_appcontext", "return _error(\"INTERNAL\"")],
        ann=[("app.json.ensure_ascii = False", "한글이 \\uXXXX로 바뀌지 않고 그대로 응답에 들어갑니다."),
             ("conn = g.pop(\"db\", None)", "get_db()가 요청마다 만든 연결을 요청 끝에 닫습니다."),
             ("return _error(error.code, error.message, error.status)", "라우트가 직접 만든 오류(400 입력 오류, 404 등)입니다."),
             ("return _error(\"LLM_ERROR\", str(error), 502)", "임베딩·채팅 API 실패는 502입니다."),
             ("return _error(\"INDEX_NOT_READY\", str(error), 503)", "색인이 비어 있으면 503입니다."),
             ("return _error(\"INTERNAL\", \"서버 내부 오류", "예상하지 못한 오류는 내용을 숨기고 500으로 보냅니다. 자세한 내용은 서버 로그에만 남습니다."),
             ("return jsonify({\"error\": {\"code\": code", "모든 오류 응답의 공통 모양입니다."),
             ("g.db = db.connect(current_app.config[\"DATABASE_PATH\"])", "요청마다 연결을 하나만 만들어 g에 둡니다.")],
        fmt="HTTP JSON",
        **{"in": "라우트의 반환 dict 또는 예외", "out": ok_text + "\n\n// 오류 예\n502 {\"error\": {\"code\": \"LLM_ERROR\", \"message\": \"임베딩 API 호출에 실패했습니다: ...\"}}"},
    )


def show_step(fn, extra, note, outtext, intext, shots):
    return dict(shots=shots,
        layer="client", t="화면에 그리기",
        note=note,
        src=[F("static/assistant.js", fn)] + extra + [F("static/assistant.js", "function showAnswer"),
             F("static/assistant.js", "function showSources"), F("static/api.js", "function postLink"),
             R("templates/assistant.html", 32, 57)],
        fmt="DOM", **{"in": intext, "out": outtext},
    )


# ---------------------------------------------------------------- ① MCP

Q_MCP = "데드락 발생 조건"

MCP = [
    dict(phase="연결 준비", layer="client", t="사용자가 Claude에 질문",
         note="사용자가 Claude Desktop 채팅에 질문합니다. Claude는 질문을 보고, 연결된 MCP 서버의 도구가 필요하다고 판단하면 도구를 부릅니다. 그러려면 먼저 서버가 떠 있어야 합니다.",
         src=[I("Claude Desktop 채팅 (사용자 입력)", "사용자: 게시판에서 데드락 발생 조건 관련 글 찾아줘")],
         ann=[("사용자:", "이 문장은 이 프로젝트가 아니라 Claude(클라이언트 쪽 모델)가 먼저 읽습니다.")],
         fmt="자연어", **{"in": "키보드 입력", "out": "\"게시판에서 데드락 발생 조건 관련 글 찾아줘\""}),
    dict(layer="client", t="MCP 설정 읽기",
         note="Claude Desktop은 시작할 때 설정 파일의 mcpServers 항목을 읽어, 어떤 명령으로 서버를 띄울지 압니다.",
         why="stdio 방식은 주소가 없습니다. 대신 '이 명령을 실행하면 서버가 뜬다'를 클라이언트가 알아야 합니다.",
         src=[I("~/Library/Application Support/Claude/claude_desktop_config.json (저장소 밖)",
                '{\n  "mcpServers": {\n    "ai-board-helper": {\n      "command": "/opt/homebrew/bin/uv",\n      "args": ["run", "--directory",\n               "/Users/.../ai-board-assistant/app",\n               "python", "mcp_server.py"],\n      "env": {"LLM_API_KEY": "****"}\n    }\n  }\n}')],
         ann=[("\"ai-board-helper\"", "서버 이름. Claude 안에서 도구는 mcp__ai-board-helper__rag_search처럼 보입니다."),
              ("\"command\"", "uv 전체 경로. 데스크톱 앱은 터미널 PATH를 물려받지 않아서 전체 경로가 안전합니다."),
              ("\"--directory\"", "app 폴더에서 실행해야 config.py가 DB·색인 경로를 맞게 잡습니다."),
              ("\"env\"", "데스크톱 앱은 셸 환경 변수(BAZE_API_KEY)를 못 받아서 서버가 쓸 키를 여기서 넘깁니다.")],
         fmt="실행 명령", **{"in": "Claude Desktop 시작", "out": "command + args + env"}),
    dict(layer="entry", t="서버 프로세스 시작·모듈 로드",
         note="Claude Desktop이 위 명령으로 python mcp_server.py를 자식 프로세스로 띄웁니다. 파이썬이 파일을 읽으며 import를 실행하고, 맨 아래 if 블록에서 main()을 비동기로 돌립니다.",
         why="서버의 stdin/stdout이 곧 통신 통로입니다. 그래서 서버 코드에서 print()를 쓰면 메시지가 깨집니다.",
         fail="명령 경로가 틀리면 서버가 안 뜨고, 로그는 ~/Library/Logs/Claude/mcp-server-ai-board-helper.log에 남습니다.",
         src=[R("mcp_server.py", 1, 17), F("mcp_server.py", "if __name__")],
         ann=[("from mcp.server.lowlevel import Server", "공식 MCP 파이썬 SDK의 저수준 서버입니다."),
              ("from mcp.server.stdio import stdio_server", "stdin/stdout을 MCP 스트림으로 바꿔 주는 함수입니다."),
              ("import db", "db를 import하면 config도 import되어 .env가 이 시점에 읽힙니다(다음 단계)."),
              ("from tools import call_tool, tool_definitions", "도구 정의와 실행은 모두 tools.py에 있습니다. 이 파일은 전달만 합니다."),
              ("anyio.run(main)", "main()을 비동기 이벤트 루프에서 실행합니다.")],
         fmt="프로세스", **{"in": "uv run --directory .../app python mcp_server.py", "out": "실행 중인 파이썬 프로세스 1개 (stdin/stdout이 Claude Desktop과 연결됨)"}),
    dict(layer="entry", t="설정 읽기 (.env + 환경 변수)",
         note="config.py가 저장소 루트의 .env를 읽고, 환경 변수에서 키·모델·경로·조정값을 가져옵니다. 이미 있는 환경 변수(Desktop의 env)가 .env보다 먼저입니다.",
         why="load_dotenv는 기본적으로 이미 설정된 환경 변수를 덮어쓰지 않습니다. 그래서 Desktop 설정의 LLM_API_KEY가 .env의 ${BAZE_API_KEY}보다 우선합니다.",
         src=[R("config.py", 1, 61)],
         ann=[("load_dotenv(BASE_DIR.parent / \".env\")", "저장소 루트의 .env를 읽습니다."),
              ("return (os.environ.get(name) or default).strip()", "값이 없거나 빈 문자열이면 기본값을 씁니다."),
              ("return value if value.is_absolute() else BASE_DIR / value", "상대 경로는 app 폴더 기준입니다."),
              ("LLM_API_KEY = _str(\"LLM_API_KEY\")", "채팅·임베딩 API 키입니다."),
              ("EMBEDDING_API_KEY = _str(\"EMBEDDING_API_KEY\", LLM_API_KEY)", "임베딩 키를 따로 안 주면 채팅 키를 씁니다."),
              ("RAG_MIN_SCORE = _float", "웹 RAG 답변에서 근거로 인정하는 최소 점수입니다."),
              ("AGENT_MAX_STEPS = _int", "Agent 도구 루프의 최대 반복 횟수입니다.")],
         fmt="모듈 상수", **{"in": "환경 변수 LLM_API_KEY=**** (Desktop env)\n.env: LLM_BASE_URL, CHAT_MODEL, EMBEDDING_MODEL ...",
                          "out": "config.LLM_BASE_URL = \"https://api.baze.co/v1/gateway\"\nconfig.EMBEDDING_MODEL = \"text-embedding-3-small\"\nconfig.CHROMA_PATH = .../app/chroma_data"}),
    dict(layer="store", t="DB 준비",
         note="main()이 DB에 연결해 schema.sql을 실행합니다. 테이블이 없으면 만들고, 있으면 그대로 둡니다.",
         why="처음 실행하는 PC에서도 도구가 바로 동작하게 하려는 것입니다.",
         src=[F("mcp_server.py", "async def main"), F("db.py", "def connect"), F("db.py", "def init_db"), R("schema.sql", 29, 40)],
         focus=[("mcp_server.py", "conn = db.connect()", "conn.close()")],
         ann=[("conn = sqlite3.connect(path or config.DATABASE_PATH)", "app/board.db에 연결합니다."),
              ("conn.row_factory = sqlite3.Row", "결과 행을 row[\"title\"]처럼 이름으로 읽게 합니다."),
              ("PRAGMA foreign_keys = ON", "SQLite는 기본으로 외래 키 검사가 꺼져 있어서 연결마다 켭니다."),
              ("conn.executescript(config.SCHEMA_PATH", "CREATE TABLE IF NOT EXISTS 문들을 실행합니다."),
              ("CREATE TABLE IF NOT EXISTS tool_logs", "도구 호출 기록 테이블. 나중에 이 호출도 여기 남습니다.")],
         fmt="SQLite", **{"in": "app/board.db", "out": "테이블 준비 완료 (posts, comments, tags, post_tags, tool_logs, agent_runs, agent_steps)"}),
    dict(layer="entry", t="서버 정의와 stdio 연결",
         note="모듈이 로드될 때 Server 객체가 만들어지고, main()이 stdio 스트림을 열어 server.run()으로 메시지를 기다립니다.",
         src=[F("mcp_server.py", "server = Server("), F("mcp_server.py", "async def main")],
         focus=[("mcp_server.py", "async with stdio_server()", "server.create_initialization_options()")],
         ann=[("\"ai-board-helper\",", "initialize 응답의 serverInfo.name이 됩니다."),
              ("instructions=", "Claude에게 이 서버를 언제 쓰면 좋은지 알려 주는 문장입니다."),
              ("on_list_tools=list_tools", "tools/list 요청을 list_tools가 처리합니다."),
              ("on_call_tool=handle_call_tool", "tools/call 요청을 handle_call_tool이 처리합니다."),
              ("async with stdio_server()", "stdin을 읽는 스트림과 stdout에 쓰는 스트림을 만듭니다."),
              ("await server.run(", "메시지를 하나씩 읽어 메서드에 맞는 함수로 보냅니다. 연결이 끊길 때까지 계속 돕니다.")],
         fmt="JSON-RPC 스트림", **{"in": "stdin (아직 메시지 없음)", "out": "대기 상태: 한 줄에 JSON-RPC 메시지 하나씩 처리"}),
    dict(phase="초기화와 도구 목록", layer="entry", t="initialize 응답",
         note="Claude Desktop이 처음 보내는 initialize에 SDK가 Server 설정으로 답합니다. 이 프로젝트 코드에는 initialize 처리 함수가 없고, Server(...)에 넣은 값이 쓰입니다.",
         src=[F("mcp_server.py", "server = Server(")],
         ann=[("version=\"0.1.0\"", "serverInfo.version이 됩니다."),
              ("on_list_tools=list_tools", "이 값이 있어서 capabilities에 tools가 들어갑니다.")],
         fmt="JSON-RPC 2.0",
         **{"in": "{\"jsonrpc\": \"2.0\", \"id\": 0, \"method\": \"initialize\",\n \"params\": {\"protocolVersion\": \"...\", \"clientInfo\": {\"name\": \"claude-ai\", ...}}}",
            "out": "{\"jsonrpc\": \"2.0\", \"id\": 0, \"result\": {\n  \"serverInfo\": {\"name\": \"ai-board-helper\", \"version\": \"0.1.0\"},\n  \"capabilities\": {\"tools\": {...}},\n  \"instructions\": \"학습 게시판의 게시글을 검색, 조회, ...\"}}"}),
    dict(layer="entry", t="tools/list 받기",
         note="Claude가 쓸 수 있는 도구 목록을 묻습니다. list_tools가 tools.py의 정의를 MCP Tool 객체로 바꿔 돌려줍니다.",
         src=[F("mcp_server.py", "async def list_tools")],
         ann=[("return types.ListToolsResult(", "SDK 결과 타입입니다. SDK가 JSON-RPC 응답으로 바꿔 보냅니다."),
              ("types.Tool(name=tool[\"name\"]", "이름·설명·입력 형식 세 가지를 넘깁니다. Claude는 설명을 읽고 도구를 고릅니다."),
              ("for tool in tool_definitions()", "tools.py의 정의 7개 전부를 씁니다.")],
         fmt="JSON-RPC 2.0", **{"in": "{\"jsonrpc\": \"2.0\", \"id\": 1, \"method\": \"tools/list\"}", "out": "types.ListToolsResult(tools=[Tool(...) × 7])"}),
    dict(layer="tools", t="도구 등록부",
         note="도구 7개가 TOOLS 사전에 이름 → Tool(이름, 설명, 입력 모델, 실행 함수)로 등록돼 있습니다. tool_definitions()는 여기서 이름·설명·입력 스키마를 꺼냅니다.",
         why="웹 Agent, MCP, 웹 API가 모두 같은 등록부를 씁니다. 도구를 하나 추가하면 세 곳에 함께 생깁니다.",
         src=[F("tools.py", "class Tool:"), F("tools.py", "TOOLS = {"), F("tools.py", "def tool_definitions")],
         ann=[("@dataclass(frozen=True)", "등록 후 바뀌지 않는 값 묶음입니다."),
              ("input_model: type[BaseModel]", "입력 검증에 쓰는 Pydantic 모델입니다."),
              ("run: Callable", "실제로 일하는 함수입니다."),
              ("tool.name: tool", "이름으로 바로 찾을 수 있게 사전으로 만듭니다."),
              ("\"rag_search\",", "이번 흐름에서 Claude가 부를 도구입니다."),
              ("selected = TOOLS.values() if names is None", "MCP는 전부, Agent는 의도별 허용 목록만 고릅니다."),
              ("\"parameters\": json_schema(tool.input_model)", "Pydantic 모델을 JSON Schema로 바꿉니다(다음 단계).")],
         fmt="Python dict 목록", **{"in": "tool_definitions()   # names = None", "out": "[{\"name\": \"search_posts\", ...}, ..., {\"name\": \"rag_search\", \"description\": \"...\", \"parameters\": {...}}]"}),
    dict(layer="tools", t="입력 스키마 만들기",
         note="Pydantic 모델(RagSearchInput)의 스키마에서 title·default·null 허용 표시를 걷어 내 단순한 JSON Schema로 만듭니다.",
         why="LLM API와 MCP 클라이언트마다 받는 스키마 문법이 조금씩 다릅니다. 가장 단순한 형태로 맞추면 어디서든 통합니다.",
         src=[F("tools.py", "def json_schema"), F("tools.py", "class RagSearchInput"), F("tools.py", "class ToolInput")],
         ann=[("schema = model.model_json_schema()", "Pydantic이 만든 원래 스키마입니다."),
              ("prop.pop(\"title\", None)", "사람용 제목은 모델에 필요 없어 뺍니다."),
              ("options = [option for option in prop.pop(\"anyOf\"", "선택 필드의 anyOf [X, null]을 X 하나로 폅니다."),
              ("\"additionalProperties\": False", "정의 안 된 필드는 받지 않는다는 표시입니다. extra=\"forbid\"와 짝입니다."),
              ("query: str = Field(min_length=2", "질문은 2~1000자. 이 제약이 minLength/maxLength로 스키마에 들어갑니다."),
              ("top_k: int = Field(5, ge=1, le=10", "돌려줄 글 수. 기본 5, 1~10."),
              ("model_config = ConfigDict(extra=\"forbid\"", "모든 도구 입력의 공통 규칙: 모르는 필드 거부, 문자열 앞뒤 공백 제거.")],
         fmt="JSON Schema",
         **{"in": "RagSearchInput", "out": "{\"type\": \"object\",\n \"properties\": {\n   \"query\": {\"type\": \"string\", \"minLength\": 2, \"maxLength\": 1000, \"description\": \"...\"},\n   \"top_k\": {\"type\": \"integer\", \"minimum\": 1, \"maximum\": 10, \"description\": \"...\"}},\n \"required\": [\"query\"],\n \"additionalProperties\": false}"}),
    dict(layer="client", t="Claude가 도구와 인자 고르기",
         note="Claude가 사용자 질문과 도구 설명·스키마를 보고 rag_search를 고르고, 스키마에 맞춰 인자를 만듭니다. 이 판단은 이 프로젝트 코드 밖(Claude 쪽 모델)에서 일어납니다.",
         src=[I("Claude Desktop → MCP 서버 (stdin으로 보내는 메시지)",
                '{"jsonrpc": "2.0", "id": 2, "method": "tools/call",\n "params": {"name": "rag_search",\n            "arguments": {"query": "데드락 발생 조건", "top_k": 3}}}')],
         ann=[("\"name\": \"rag_search\"", "tools/list에서 받은 이름 중 하나입니다."),
              ("\"arguments\"", "inputSchema에 맞춘 인자입니다. 틀리면 서버 검증에서 INVALID_INPUT이 됩니다.")],
         fmt="JSON-RPC 2.0", **{"in": "질문 + 도구 7개 설명", "out": "tools/call 메시지"}),
    dict(phase="도구 호출", layer="entry", t="tools/call 받기",
         note="SDK가 메시지를 풀어 handle_call_tool(params)를 부릅니다. 인자가 없으면 {}로 바꾸고, 실제 실행은 작업 스레드로 넘깁니다.",
         why="SQLite·임베딩 API 호출은 오래 걸리는 동기 작업입니다. 스레드로 넘겨야 서버의 비동기 루프가 멈추지 않습니다.",
         src=[F("mcp_server.py", "async def handle_call_tool")],
         focus=[("mcp_server.py", "arguments = params.arguments", "await anyio.to_thread.run_sync")],
         ann=[("arguments = params.arguments if", "인자 없이 부르는 경우를 대비해 None을 {}로 바꿉니다."),
              ("await anyio.to_thread.run_sync(_call", "_call(name, arguments)를 작업 스레드에서 실행하고 끝날 때까지 기다립니다.")],
         fmt="Python 호출", **{"in": "params.name = \"rag_search\"\nparams.arguments = {\"query\": \"데드락 발생 조건\", \"top_k\": 3}", "out": "_call(\"rag_search\", {\"query\": \"데드락 발생 조건\", \"top_k\": 3})"}),
    dict(layer="entry", t="스레드에서 DB 연결",
         note="작업 스레드 안에서 DB 연결을 새로 열고 공통 실행 함수 call_tool을 부릅니다. 끝나면 반드시 닫습니다.",
         why="sqlite3 연결은 만든 스레드에서만 쓸 수 있어서 호출마다 엽니다.",
         src=[F("mcp_server.py", "def _call"), F("db.py", "def connect")],
         ann=[("conn = db.connect()", "app/board.db에 새 연결을 엽니다."),
              ("caller=\"mcp\"", "tool_logs에 이 호출이 MCP에서 왔다고 남기는 표시입니다. Agent는 \"agent\"를 넘깁니다."),
              ("finally:", "도구가 실패해도 연결은 닫습니다.")],
         fmt="Python 호출", **{"in": "(\"rag_search\", {...})", "out": "call_tool(conn, \"rag_search\", {...}, caller=\"mcp\")"}),
    dict(layer="tools", t="실행 감싸기 시작",
         note="모든 도구가 지나가는 공통 입구입니다. 시간을 재기 시작하고 _execute를 부릅니다.",
         why="어떤 도구가 어떤 예외를 던지든 호출한 쪽은 항상 같은 모양({ok, tool, data|error})을 받게 합니다.",
         src=[F("tools.py", "def call_tool")],
         focus=[("tools.py", "started = time.perf_counter()", "data = _execute(conn, name, args)")],
         ann=[("def call_tool(conn, name, args, caller, run_id=None)", "run_id는 Agent 실행 번호입니다. MCP 호출은 None입니다."),
              ("started = time.perf_counter()", "로그에 남길 실행 시간을 재기 시작합니다."),
              ("data = _execute(conn, name, args)", "찾기·검증·실행은 _execute가 합니다.")],
         fmt="Python 호출", **{"in": "conn, \"rag_search\", {...}, \"mcp\"", "out": "_execute(conn, \"rag_search\", {...})"}),
    dict(layer="tools", t="도구 찾기",
         note="이름으로 등록된 도구를 찾고, 인자가 JSON 객체인지 확인합니다.",
         fail="없는 이름이면 UNKNOWN_TOOL, 인자가 객체가 아니면 INVALID_INPUT입니다.",
         src=[F("tools.py", "def _execute"), F("tools.py", "class ToolError"), R("tools.py", 24, 31)],
         focus=[("tools.py", "tool = TOOLS.get(name)", "raise ToolError(INVALID_INPUT, \"tool 인자는")],
         ann=[("tool = TOOLS.get(name)", "등록부에서 이름으로 찾습니다."),
              ("raise ToolError(UNKNOWN_TOOL", "모델이 이름을 잘못 쓰면 여기서 걸립니다."),
              ("if not isinstance(args, dict)", "인자가 문자열·목록이면 막습니다."),
              ("class ToolError(Exception)", "도구의 '예상한 실패'를 나타내는 예외. code와 message를 가집니다."),
              ("INDEX_NOT_READY = \"INDEX_NOT_READY\"", "도구 오류 코드 6가지가 여기 모여 있습니다.")],
         fmt="Tool 객체", **{"in": "name = \"rag_search\"", "out": "Tool(name=\"rag_search\", input_model=RagSearchInput, run=_rag_search)"}),
    dict(layer="tools", t="입력 검증",
         note="Pydantic 모델로 인자를 검증합니다. 검증 전에 빈 선택 값(\"\", [], null)은 없는 값으로 정리합니다.",
         why="LLM은 쓰지 않는 선택 인자를 빈 문자열로 채워 보내는 경우가 있습니다. 오류로 보지 않고 기본값을 쓰게 합니다.",
         fail="형식·범위가 틀리면 INVALID_INPUT과 필드별 이유가 돌아갑니다.",
         src=[F("tools.py", "def _execute"), F("tools.py", "class ToolInput"), F("tools.py", "class RagSearchInput"), F("tools.py", "def _validation_message")],
         focus=[("tools.py", "params = tool.input_model.model_validate(args)", "raise ToolError(INVALID_INPUT, _validation_message")],
         ann=[("params = tool.input_model.model_validate(args)", "dict를 RagSearchInput 객체로 바꾸며 모든 제약을 검사합니다."),
              ("raise ToolError(INVALID_INPUT, _validation_message(error))", "Pydantic 오류를 읽을 수 있는 문장으로 바꿔 던집니다."),
              ("@model_validator(mode=\"before\")", "검증 전에 먼저 실행되는 정리 함수입니다."),
              ("is_blank = value is None", "None, 빈 목록, 공백 문자열을 '빈 값'으로 봅니다."),
              ("if field is not None and not field.is_required() and is_blank", "선택 필드의 빈 값만 빼서 기본값이 쓰이게 합니다. 필수 필드는 그대로 둬서 오류가 나게 합니다."),
              ("location = \".\".join", "오류 위치(필드 이름)를 'query: ...'처럼 붙입니다.")],
         fmt="RagSearchInput",
         **{"in": "{\"query\": \"데드락 발생 조건\", \"top_k\": 3}", "out": "RagSearchInput(query=\"데드락 발생 조건\", top_k=3)\n\n// 실패 예\nToolError(\"INVALID_INPUT\", \"query: String should have at least 2 characters\")"}),
    dict(layer="tools", t="도구 함수 실행",
         note="검증된 입력으로 도구의 실제 함수(_rag_search)를 부릅니다. 아래 계층 예외는 도구 오류 코드로 바꿉니다.",
         fail="임베딩 키·모델 문제는 LLM_ERROR, 색인이 비어 있으면 INDEX_NOT_READY입니다.",
         src=[F("tools.py", "def _execute"), F("tools.py", "def _rag_search")],
         focus=[("tools.py", "return tool.run(conn, params)", "raise ToolError(INDEX_NOT_READY")],
         ann=[("return tool.run(conn, params)", "등록할 때 넣은 함수, 여기서는 _rag_search입니다."),
              ("except LLMError as error", "llm.py의 예외. Desktop에서 본 401 오류가 여기서 LLM_ERROR가 됐습니다."),
              ("except IndexNotReady as error", "rag.py의 예외. 색인을 안 만들었을 때 납니다."),
              ("posts = rag.search_posts(params.query, params.top_k)", "실제 검색은 RAG 계층에 맡깁니다.")],
         fmt="Python 호출", **{"in": "RagSearchInput(query=\"데드락 발생 조건\", top_k=3)", "out": "rag.search_posts(\"데드락 발생 조건\", 3)"}),
    dict(phase="RAG 검색", layer="rag", t="후보 수 정하기·색인 확인",
         note="글 3개를 고르려고 조각을 9개(3 × CHUNKS_PER_POST) 찾습니다. 그 전에 현재 임베딩 모델의 색인이 비어 있지 않은지 확인합니다.",
         why="한 글에 조각이 여러 개라 조각 3개만 찾으면 글 1~2개로 겹칠 수 있습니다. 넉넉히 찾고 글 단위로 묶습니다.",
         fail="색인이 비어 있으면 IndexNotReady → INDEX_NOT_READY. 'uv run python rag.py'로 색인을 만들어야 합니다.",
         src=[F("rag.py", "def search_posts"), R("rag.py", 256, 256), F("rag.py", "def search_chunks"), F("rag.py", "def store_count"), F("rag.py", "class IndexNotReady")],
         ann=[("hits = search_chunks(query, top_k * CHUNKS_PER_POST)", "글 3개 → 조각 9개."),
              ("return group_by_post(hits)[:top_k]", "조각을 글로 묶은 뒤 앞에서 3개만 남깁니다."),
              ("if store_count() == 0", "현재 모델의 컬렉션에 조각이 하나도 없으면 멈춥니다."),
              ("return store_query(embed_query(query)", "질문을 벡터로 바꾸고(embed_query) 그 벡터로 검색합니다(store_query).")],
         fmt="Python 호출", **{"in": "search_posts(\"데드락 발생 조건\", 3)", "out": "store_count() = 89612\nembed_query(\"데드락 발생 조건\") → store_query(vector, 9)"}),
    *embed_steps(Q_MCP),
    *chroma_steps(9),
    dict(layer="rag", t="글 단위로 묶기",
         note="같은 글의 조각을 하나로 묶습니다. 글 점수는 그 글 조각 중 가장 높은 점수이고, 목록은 점수 순입니다. search_posts가 앞에서 3개만 남깁니다.",
         src=[F("rag.py", "def group_by_post"), F("rag.py", "def search_posts")],
         ann=[("for hit in sorted(hits", "점수 높은 조각부터 처리합니다."),
              ("post = posts.setdefault(", "처음 보는 글이면 새로 만들고, 있으면 그 글을 가져옵니다."),
              ("\"score\": hit[\"score\"], \"chunks\": []", "처음 만들 때의 점수, 즉 그 글의 최고 점수가 글 점수입니다."),
              ("post[\"chunks\"].append(hit)", "조각은 점수 순으로 쌓여 chunks[0]이 가장 비슷한 조각입니다."),
              ("return list(posts.values())", "dict는 넣은 순서를 지켜서 결과도 점수 순입니다."),
              ("return group_by_post(hits)[:top_k]", "앞에서 top_k(3)개만 남깁니다.")],
         fmt="글 목록", **{"in": "조각 9개", "out": "[{\"post_id\": 28205, \"title\": \"...\", \"score\": 0.5891, \"chunks\": [{...}, {...}]},\n {\"post_id\": 22045, ...}, {\"post_id\": 18545, ...}]"}),
    dict(phase="응답", layer="tools", t="결과 다듬기",
         note="글마다 번호, 제목, 점수, 가장 비슷한 조각의 앞부분 200자를 발췌로 만듭니다.",
         why="조각 첫 줄의 '[제목] … [태그] …' 머리말은 검색 정확도를 높이려고 붙인 것이라, 사람에게 보여 줄 때는 떼어 냅니다.",
         src=[F("tools.py", "def _rag_search"), R("tools.py", 319, 319), F("rag.py", "def strip_prefix"), F("rag.py", "def chunk_prefix")],
         ann=[("\"excerpt\": rag.strip_prefix", "chunks[0](가장 비슷한 조각)에서 머리말을 떼고 200자만 남깁니다."),
              ("return {\"results\": results}", "rag_search의 data 모양입니다."),
              ("return chunk_text.split(\"\\n\", 1)[1]", "첫 줄바꿈 앞(머리말)을 버립니다."),
              ("return f\"[제목] {post['title']}", "색인할 때 조각 앞에 붙인 머리말 형식입니다.")],
         fmt="Python dict", **{"in": "글 3개 (chunks 포함)", "out": "{\"results\": [\n  {\"post_id\": 28205, \"title\": \"[회고] 데드락(Deadlock) 발생 ...\",\n   \"score\": 0.5891, \"excerpt\": \"운영체제에서 교착 상태(Deadlock)가 ...\"},\n  ... 2개 더]}"}),
    dict(layer="tools", t="예외 정리·시간 계산",
         note="_execute가 끝나면 call_tool로 돌아옵니다. 예상한 실패(ToolError)는 그대로 두고, 예상 못 한 예외는 INTERNAL로 바꿉니다. 실행 시간을 밀리초로 계산합니다.",
         src=[F("tools.py", "def call_tool")],
         focus=[("tools.py", "except ToolError as tool_error", "duration_ms = int(")],
         ann=[("except ToolError as tool_error", "입력 오류, 글 없음, LLM 오류 등 예상한 실패입니다."),
              ("logger.exception(\"tool 실행 중 예상하지 못한", "내부 오류 내용은 서버 로그에만 남기고"),
              ("error = ToolError(INTERNAL", "호출한 쪽에는 내용을 숨긴 INTERNAL을 돌려줍니다."),
              ("duration_ms = int(", "밀리초 단위 실행 시간입니다.")],
         fmt="Python 값", **{"in": "data = {\"results\": [...]}", "out": "data = {...}, error = None, duration_ms = 812"}),
    dict(layer="store", t="호출 로그 저장",
         note="성공이든 실패든 호출 1건을 tool_logs에 남깁니다. 인자는 4000자까지만 저장합니다.",
         why="어느 쪽(mcp/agent/web)에서 어떤 도구를 얼마나 썼는지, 왜 실패했는지 나중에 확인하려는 것입니다.",
         fail="로그 저장이 실패해도 도구 응답은 막지 않고 서버 로그에만 남깁니다.",
         src=[F("tools.py", "def call_tool"), F("tools.py", "def _log"), R("tools.py", 340, 340), R("schema.sql", 29, 40), F("db.py", "def now_iso")],
         focus=[("tools.py", "_log(conn, run_id, caller", "_log(conn, run_id, caller")],
         ann=[("_log(conn, run_id, caller, name, args, error, duration_ms)\n", "x"),
              ("args_json = json.dumps(args", "ARGS_LOG_LIMIT = 4000. 긴 초안이 들어와도 로그가 너무 커지지 않게 자릅니다."),
              ("with conn:", "블록이 끝나면 커밋됩니다."),
              ("0 if error else 1", "ok 열: 성공 1, 실패 0."),
              ("error.code if error else None", "실패면 오류 코드와 메시지도 남깁니다."),
              ("except Exception:\n", "x"),
              ("logger.exception(\"tool 호출 로그를", "로그 때문에 사용자 요청이 실패하지 않게 예외를 삼킵니다."),
              ("return datetime.now().isoformat(timespec=\"seconds\")", "기록 시각은 초 단위 ISO 문자열입니다.")],
         fmt="SQLite 행",
         **{"in": "run_id=None, caller=\"mcp\", name=\"rag_search\", error=None, duration_ms=812",
            "out": "tool_logs 1행\n(run_id=NULL, caller=\"mcp\", tool=\"rag_search\",\n args_json='{\"query\": \"데드락 발생 조건\", \"top_k\": 3}',\n ok=1, error_code=NULL, duration_ms=812, created_at=\"2026-12-15T10:20:31\")"}),
    dict(layer="tools", t="표준 응답 만들기",
         note="결과를 표준 봉투로 감쌉니다. 성공이면 data, 실패면 error를 넣습니다.",
         why="MCP, Agent, 웹 라우트가 모두 이 한 가지 모양만 알면 됩니다.",
         src=[F("tools.py", "def call_tool")],
         focus=[("tools.py", "if error:", "return {\"ok\": True")],
         ann=[("return {\"ok\": False, \"tool\": name, \"error\"", "실패 모양. code는 UNKNOWN_TOOL·INVALID_INPUT·NOT_FOUND·LLM_ERROR·INDEX_NOT_READY·INTERNAL 중 하나."),
              ("return {\"ok\": True, \"tool\": name, \"data\": data}", "성공 모양.")],
         fmt="도구 표준 응답", **{"in": "data, error=None", "out": "{\"ok\": true, \"tool\": \"rag_search\",\n \"data\": {\"results\": [{\"post_id\": 28205, \"title\": \"...\", \"score\": 0.5891, \"excerpt\": \"...\"}, ...]}}"}),
    dict(layer="entry", t="MCP 응답으로 감싸기",
         note="도구 응답 전체를 JSON 문자열로 바꿔 text 내용 하나에 넣습니다. 실패면 isError를 true로 표시합니다. SDK가 이것을 JSON-RPC 응답으로 stdout에 씁니다.",
         src=[F("mcp_server.py", "async def handle_call_tool")],
         focus=[("mcp_server.py", "text = json.dumps", "return types.CallToolResult")],
         ann=[("text = json.dumps(result, ensure_ascii=False)", "한글을 \\uXXXX로 바꾸지 않고 그대로 보냅니다."),
              ("return types.CallToolResult(", "결과가 텍스트 하나인 내용 목록. is_error는 도구 실패 여부입니다.")],
         fmt="JSON-RPC 2.0",
         **{"in": "{\"ok\": true, \"tool\": \"rag_search\", \"data\": {...}}",
            "out": "{\"jsonrpc\": \"2.0\", \"id\": 2, \"result\": {\n  \"content\": [{\"type\": \"text\",\n    \"text\": \"{\\\"ok\\\": true, \\\"tool\\\": \\\"rag_search\\\", \\\"data\\\": {...}}\"}],\n  \"isError\": false}}"}),
    dict(layer="client", t="Claude가 답하기",
         note="Claude가 text를 읽고 그 내용을 근거로 사용자에게 답합니다. 더 필요하면 get_post 같은 다른 도구를 이어서 부릅니다(다시 '도구 호출' 구간부터 반복).",
         src=[I("Claude Desktop 채팅 (사용자에게 보이는 출력)",
                "Claude: 게시판에서 데드락 관련 글을 찾았습니다.\n- [게시글 28205] [회고] 데드락(Deadlock) 발생 4가지 필요조건 ...\n- [게시글 22045] ...\n데드락은 상호 배제, 점유와 대기, 비선점, 순환 대기가 모두 성립할 때 생깁니다.")],
         ann=[("Claude:", "도구 결과를 어떻게 문장으로 만들지는 Claude가 정합니다. 웹에서는 Agent가 이 역할을 합니다.")],
         fmt="자연어", **{"in": "{\"content\": [{\"type\": \"text\", \"text\": \"{...}\"}], \"isError\": false}", "out": "채팅 답변"}),
]

# ---------------------------------------------------------------- ② Agent

Q_AG = "데드락 관련 글 찾아줘"

AGENT = [
    dict(phase="화면과 요청", layer="entry", t="도우미 화면 열기",
         shots=[["agent_open", "GET /assistant로 받은 화면에서 Agent 요청 모드를 고른 상태. 답변·참고 게시글 칸은 아직 비어 있습니다."]],
         note="브라우저가 /assistant를 열면 Flask가 assistant.html을 그려 보냅니다. 화면이 로드되면 assistant.js가 모드에 맞는 안내 문구를 붙입니다.",
         src=[F("routes.py", "def assistant("), F("static/assistant.js", "function updateMode"),
              F("static/assistant.js", "for (const radio of form.elements.mode)"), R("static/assistant.js", 3, 7), R("static/assistant.js", 19, 26)],
         ann=[("return render_template(\"assistant.html\")", "서버는 빈 화면 틀만 보냅니다. 데이터는 JS가 API로 받습니다."),
              ("document.getElementById(\"post-id-field\").hidden = mode !== \"agent\"", "Agent 모드에서만 글 번호 칸을 보여 줍니다."),
              ("radio.addEventListener(\"change\", updateMode)", "모드를 바꾸면 안내와 칸이 바로 바뀝니다."),
              ("const form = document.getElementById(\"assistant-form\")", "자주 쓰는 화면 요소를 미리 찾아 둡니다.")],
         fmt="HTML", **{"in": "GET /assistant", "out": "assistant.html (폼, 답변 칸, 참고 게시글 칸, tool 칸)"}),
    {**submit_step("Agent 요청", Q_AG, [["agent_filled", "Agent 요청을 고르면 안내 문구가 바뀌고 '대상 게시글 ID' 칸이 나타납니다."], ["agent_loading", "제출 직후: 버튼이 잠기고 '답변을 만드는 중...'으로 바뀝니다(button.disabled, setLabel)."]]), "phase": None},
    dict(layer="client", t="Agent 요청 만들기",
         note="Agent 모드면 context를 만들고, 글 번호 칸에 값이 있으면 숫자인지 검사해 넣습니다. 그리고 /api/agent/run으로 보냅니다.",
         src=[F("static/assistant.js", "async function ask")],
         focus=[("static/assistant.js", "const context = {}", "renderAgent(await api(")],
         ann=[("if (mode === \"rag\")", "RAG 모드는 여기서 갈라져 ③ 흐름으로 갑니다."),
              ("const context = {}", "Agent에 주는 추가 정보. 대상 글 번호가 들어갑니다."),
              ("if (!/^[1-9]\\d*$/.test(postIdText))", "브라우저에서 먼저 검사합니다. 서버도 다시 검사합니다."),
              ("renderAgent(await api(\"/api/agent/run\"", "응답이 오면 renderAgent로 그립니다.")],
         fmt="JS 객체", **{"in": "ask(\"agent\", \"" + Q_AG + "\", \"\")", "out": "api(\"/api/agent/run\", {method: \"POST\", body: {message: \"" + Q_AG + "\", context: {}}})"}),
    api_step("/api/agent/run", "{\"message\": \"" + Q_AG + "\", \"context\": {}}"),
    {**json_body_step("def run("), "in": "{\"message\": \"" + Q_AG + "\", \"context\": {}}", "out": "data = {\"message\": \"" + Q_AG + "\", \"context\": {}}"},
    dict(layer="entry", t="Agent 실행 부르기",
         note="요청마다 DB 연결을 하나 만들어 run_agent에 넘깁니다. Agent의 입력 오류는 400으로 바꿉니다.",
         src=[F("routes.py", "def run("), F("routes.py", "def get_db")],
         focus=[("routes.py", "try:", "raise invalid(str(error))")],
         ann=[("agent.run_agent(get_db()", "message와 context를 그대로 넘깁니다. 검사는 Agent가 합니다."),
              ("except agent.AgentInputError", "Agent가 입력이 잘못됐다고 하면 400 INVALID_INPUT으로 바꿉니다."),
              ("if \"db\" not in g", "같은 요청 안에서는 연결을 다시 만들지 않습니다.")],
         fmt="Python 호출", **{"in": "data", "out": "run_agent(conn, \"" + Q_AG + "\", {})"}),
    dict(phase="시작", layer="agent", t="입력 정리",
         note="메시지는 앞뒤 공백을 지우고 2000자 이하인지 봅니다. context에서는 초안 제목·본문·글 번호만 골라 검사하고 나머지 키는 버립니다.",
         fail="규칙을 어기면 AgentInputError → 400 INVALID_INPUT.",
         src=[F("agent.py", "def run_agent"), F("agent.py", "def _clean_message"), F("agent.py", "def _clean_context"), R("agent.py", 263, 272), F("agent.py", "class AgentInputError")],
         focus=[("agent.py", "message = _clean_message(message)", "context = _clean_context(context)")],
         ann=[("if not isinstance(message, str) or not message.strip()", "문자열이 아니거나 공백뿐이면 거절합니다."),
              ("if len(message.strip()) > MESSAGE_MAX_LENGTH", "MESSAGE_MAX_LENGTH = 2000자."),
              ("if context is None:", "context를 안 보내면 빈 dict로 봅니다."),
              ("for key, limit in ((\"draft_title\"", "초안 제목 200자, 본문 5000자까지. 다른 키는 버립니다."),
              ("if isinstance(post_id, bool)", "파이썬에서 True도 정수라서 bool을 따로 막습니다.")],
         fmt="Python 값", **{"in": "\"" + Q_AG + "\", {}", "out": "message = \"" + Q_AG + "\"\ncontext = {}"}),
    dict(layer="store", t="실행 기록 시작",
         note="agent_runs에 status='running'인 실행 1건을 만들고 번호(run_id)를 받습니다.",
         why="도중에 실패해도 어떤 요청이 언제 들어왔는지 남게 하려고 실행 전에 먼저 기록합니다.",
         src=[F("agent.py", "def run_agent"), F("agent.py", "def start_run"), F("agent.py", "def _log_dump"), R("schema.sql", 42, 53)],
         focus=[("agent.py", "run_id = start_run(", "run_id = start_run(")],
         ann=[("VALUES (?, ?, 'running', ?, ?, ?)", "처음 상태는 running. 끝날 때 done, max_steps, error 중 하나가 됩니다."),
              ("(request, _log_dump(context), chat_model", "어떤 모델로 실행했는지도 남깁니다."),
              ("return cursor.lastrowid", "방금 넣은 행의 id가 run_id입니다."),
              ("text = json.dumps(value, ensure_ascii=False, default=str)", "dict를 JSON 문자열로 저장합니다. limit이 있으면 자릅니다.")],
         fmt="SQLite 행", **{"in": "request=\"" + Q_AG + "\", context={}, chat_model=\"gpt-6-luna\"", "out": "agent_runs 1행 (id=42, status=\"running\")\nrun_id = 42"}),
    dict(phase="의도 분류", layer="agent", t="분류 프롬프트 만들기",
         note="요청과 힌트(초안 첨부 여부, 대상 글 번호)로 분류용 메시지를 만들고 JSON 모드로 LLM을 부릅니다.",
         why="유형마다 쓸 수 있는 도구와 최종 답 형식이 다릅니다. 먼저 유형을 정해야 다음 단계를 좁힐 수 있습니다.",
         src=[F("agent.py", "def run_agent"), F("agent.py", "def classify"), F("agent.py", "CLASSIFY_PROMPT =")],
         focus=[("agent.py", "hints = [", "json_mode=True,")],
         ann=[("classified = classify(message, context)", "실행 기록을 만든 직후 분류합니다."),
              ("f\"글 초안 첨부:", "초안이 있으면 중복 확인이나 글쓰기 도움일 가능성이 큽니다."),
              ("f\"대상 게시글 ID 지정:", "글 번호가 있으면 댓글 요약·운영 검토일 가능성이 큽니다."),
              ("[{\"role\": \"system\", \"content\": CLASSIFY_PROMPT}", "6가지 유형 설명과 출력 JSON 형식이 들어 있는 시스템 프롬프트입니다."),
              ("{\"intent\": \"유형 이름\"", "모델이 내야 하는 JSON 형식입니다.")],
         fmt="messages",
         **{"in": "message, context",
            "out": "[{\"role\": \"system\", \"content\": \"사용자의 요청을 아래 유형 중 하나로 분류하세요...\"},\n {\"role\": \"user\", \"content\": \"[요청]\\n" + Q_AG + "\\n\\n[참고]\\n글 초안 첨부: 없음\\n대상 게시글 ID 지정: 없음\"}]"}),
    openai_chat_step("분류 요청 보내기",
                     "llm.chat()이 설정을 확인하고 _openai_chat()이 Chat Completions 요청을 만듭니다. 도구 없이 JSON 모드로 보냅니다.",
                     "messages (2개), tools 없음, json_mode=True",
                     "POST https://api.baze.co/v1/gateway/chat/completions\n{\"model\": \"gpt-6-luna\", \"messages\": [...],\n \"response_format\": {\"type\": \"json_object\"}}\n→ LLMReply(text='{\"intent\": \"qa\", \"reason\": \"게시판 글을 찾는 질문\"}')"),
    dict(layer="agent", t="분류 결과 해석",
         note="응답에서 JSON을 꺼내고, 알 수 없는 유형이면 기본 유형 qa로 처리합니다.",
         why="분류가 틀려도 Agent가 멈추지 않게 합니다. fallback 표시로 기본값을 썼다는 사실은 남깁니다.",
         src=[F("agent.py", "def classify"), F("llm.py", "def parse_json"), R("agent.py", 18, 18), F("agent.py", "INTENTS = {")],
         focus=[("agent.py", "data = llm.parse_json(reply.text) or {}", "return {\"intent\": intent")],
         ann=[("data = llm.parse_json(reply.text) or {}", "JSON을 못 꺼내면 빈 dict로 둡니다."),
              ("if intent not in INTENTS", "6가지 중 하나가 아니면 qa로 처리합니다."),
              ("candidates = [text.strip()]", "1순위: 응답 전체를 JSON으로 읽어 봅니다."),
              ("fenced = re.search", "2순위: ```json 코드 블록 안을 읽어 봅니다."),
              ("start, end = text.find(\"{\"), text.rfind(\"}\")", "3순위: 처음 { 부터 마지막 } 까지를 읽어 봅니다."),
              ("\"tools\": [\"rag_search\", \"search_posts\", \"get_post\"]", "qa 유형에서 쓸 수 있는 도구 3개입니다."),
              ("\"final\": '{\"answer\": \"답변\"", "qa 유형의 최종 답 JSON 형식입니다.")],
         fmt="Python dict", **{"in": "'{\"intent\": \"qa\", \"reason\": \"게시판 글을 찾는 질문\"}'", "out": "{\"intent\": \"qa\", \"reason\": \"게시판 글을 찾는 질문\", \"fallback\": false}"}),
    dict(layer="store", t="실행 상태 만들기·분류 기록",
         note="이번 실행의 상태 객체(_Run)를 만들고, 분류 결과를 agent_steps 1번 단계로 남깁니다.",
         why="_Run은 허용 도구, 호출 횟수, 이미 한 호출, 실행 기록을 한곳에 모아 둡니다.",
         src=[F("agent.py", "def run_agent"), F("agent.py", "class _Run"), F("agent.py", "def add_step(conn"), R("schema.sql", 55, 65)],
         focus=[("agent.py", "intent = classified[\"intent\"]", "run.add_step(\"classify\"")],
         ann=[("run.add_step(\"classify\"", "분류 결과를 1번 단계로 남깁니다."),
              ("self.allowed = INTENTS[intent][\"tools\"]", "qa면 rag_search, search_posts, get_post만 허용됩니다."),
              ("self.records = []", "실제로 실행한 도구 호출 기록. 최종 답과 관련 글의 근거가 됩니다."),
              ("self.seen_calls = set()", "같은 도구를 같은 인자로 다시 부르는 것을 막는 데 씁니다."),
              ("self.call_counts = Counter()", "도구별 호출 횟수입니다."),
              ("step_no = len(self.steps) + 1", "단계 번호를 1, 2, 3… 매깁니다."),
              ("_log_dump(result, RESULT_LOG_LIMIT)", "결과는 8000자까지만 저장합니다.")],
         fmt="SQLite 행", **{"in": "classified = {\"intent\": \"qa\", ...}", "out": "agent_steps 1행 (run_id=42, step_no=1, kind=\"classify\")"}),
    dict(phase="도구 루프", layer="agent", t="루프 프롬프트 만들기",
         note="오늘 날짜, 유형 이름, 유형별 안내를 넣은 시스템 프롬프트와 요청 텍스트, 허용된 도구 3개의 정의를 준비합니다.",
         why="모델이 오늘 날짜를 알아야 '이번 주' 같은 표현을 기간으로 바꿀 수 있습니다. 도구를 3개로 좁히면 엉뚱한 도구를 덜 고릅니다.",
         src=[F("agent.py", "def run_agent"), F("agent.py", "def _loop"), F("agent.py", "LOOP_PROMPT ="), F("agent.py", "def _this_week"), F("agent.py", "def _request_text"), R("agent.py", 143, 143)],
         focus=[("agent.py", "monday, today = _this_week()", "blocked_rounds = 0")],
         ann=[("status, last_text = _loop(run)", "루프가 끝나면 종료 상태와 모델의 마지막 문장을 돌려받습니다."),
              ("system = LOOP_PROMPT.format(", "날짜·유형·안내를 채운 시스템 프롬프트입니다."),
              ("definitions = tool_definitions(run.allowed)", "MCP와 같은 등록부에서 허용된 도구만 고릅니다."),
              ("nudged = False", "도구를 안 부를 때 한 번만 다시 요구하기 위한 표시입니다."),
              ("parts = [f\"[사용자 요청]\\n{message}\"]", "요청을 '[사용자 요청]' 블록으로 정리합니다."),
              ("제공된 tool로 게시판 데이터를 확인한 뒤에", "데이터를 보지 않고 답하지 말라는 규칙입니다.")],
         fmt="messages + tools",
         **{"in": "intent = \"qa\", allowed = [\"rag_search\", \"search_posts\", \"get_post\"]",
            "out": "messages = [\n {\"role\": \"system\", \"content\": \"당신은 학습 게시판의 AI 도우미 Agent입니다. 오늘은 2026-12-15(화)...\"},\n {\"role\": \"user\", \"content\": \"[사용자 요청]\\n" + Q_AG + "\"}]\ndefinitions = [search_posts, get_post, rag_search 정의]"}),
    {**openai_chat_step("도구 선택 요청",
                        "루프 1회차. 대화와 도구 정의를 Chat Completions 형식으로 보냅니다. tools가 있으면 모델은 문장 대신 '이 도구를 이 인자로 불러 달라'는 tool_calls를 돌려줄 수 있습니다.",
                        "messages (2개) + definitions (3개)",
                        "POST .../chat/completions\n{\"model\": \"gpt-6-luna\",\n \"messages\": [{\"role\": \"system\", ...}, {\"role\": \"user\", ...}],\n \"tools\": [{\"type\": \"function\", \"function\": {\"name\": \"rag_search\", \"description\": \"...\", \"parameters\": {...}}}, ...]}",
                        tools=True)},
    dict(layer="llm", t="도구 호출 응답 해석",
         note="API 응답의 tool_calls를 ToolCall(id, name, args)로 바꿉니다. 인자는 JSON 문자열이라 파싱합니다.",
         src=[F("llm.py", "def _openai_chat"), F("llm.py", "def _parse_args"), F("llm.py", "class ToolCall"), F("llm.py", "class LLMReply")],
         focus=[("llm.py", "if not response.choices", "return LLMReply(")],
         ann=[("raise LLMError(\"채팅 API가 빈 응답", "choices가 비면 실패로 봅니다."),
              ("ToolCall(id=call.id, name=call.function.name", "id는 나중에 결과를 돌려줄 때 짝을 맞추는 데 씁니다."),
              ("return LLMReply(text=message.content or \"\"", "도구를 안 부르면 tool_calls가 빈 목록이고 text에 답이 들어 있습니다."),
              ("value = json.loads(raw or \"{}\")", "인자가 깨진 JSON이면 None이 되고, 도구 검증에서 INVALID_INPUT이 됩니다."),
              ("args: dict | None", "객체가 아닌 인자는 None으로 표시합니다.")],
         fmt="LLMReply",
         **{"in": "{\"choices\": [{\"message\": {\"content\": null,\n  \"tool_calls\": [{\"id\": \"call_1\", \"type\": \"function\",\n    \"function\": {\"name\": \"rag_search\", \"arguments\": \"{\\\"query\\\": \\\"데드락\\\"}\"}}]}}]}",
            "out": "LLMReply(text=\"\",\n  tool_calls=[ToolCall(id=\"call_1\", name=\"rag_search\", args={\"query\": \"데드락\"})])"}),
    dict(layer="agent", t="도구를 안 부를 때", branch=True,
         note="모델이 도구 없이 답하려 하면 한 번 '먼저 도구를 쓰라'고 다시 요구합니다. 그래도 안 부르면 유형별 기본 도구를 코드가 직접 실행합니다. 이미 도구를 한 번 이상 썼다면 루프를 끝냅니다.",
         why="게시판 데이터를 보지 않고 일반 지식으로 답하는 것을 막습니다. qa의 기본 도구는 rag_search(질문 그대로)입니다.",
         src=[F("agent.py", "def _loop"), R("agent.py", 130, 130), F("agent.py", "def _force_default"), F("agent.py", "def _default_call")],
         focus=[("agent.py", "if not reply.tool_calls:", "\"tool_call_id\": call.id, \"content\": _dump(result")],
         ann=[("if run.records:", "도구를 이미 썼다면 도구 없는 답은 '충분하다'는 뜻이라 루프를 끝냅니다."),
              ("run.add_step(\"nudge\")", "다시 요구했다는 사실을 단계로 남깁니다."),
              ("messages.append({\"role\": \"user\", \"content\": NUDGE_MESSAGE})", "모델에게 먼저 도구를 쓰라고 다시 말합니다."),
              ("call, result = _force_default(run)", "두 번째도 안 부르면 코드가 기본 도구를 실행합니다."),
              ("result, _ = run.execute(name, args, forced=True)", "강제 실행도 같은 가드와 기록을 거칩니다. forced 표시가 붙습니다."),
              ("return \"rag_search\", {\"query\": message}", "qa(그리고 그 밖의 경우)의 기본 도구입니다.")],
         fmt="messages",
         **{"in": "LLMReply(text=\"데드락은 ...\", tool_calls=[])", "out": "1회차: messages += [assistant, user(NUDGE_MESSAGE)] → 다시 요청\n2회차: rag_search({\"query\": \"" + Q_AG + "\"})를 코드가 실행"}),
    dict(layer="agent", t="호출 가드",
         note="도구 호출마다 실행 전에 세 가지를 확인합니다. 허용된 도구인지, 같은 인자로 이미 불렀는지, 같은 도구를 3번 넘게 불렀는지.",
         why="허용되지 않은 도구나 같은 검색을 반복하는 것을 막아 비용과 시간을 아낍니다.",
         fail="허용 안 됨은 NOT_ALLOWED(실패로 기록), 반복은 BLOCKED 결과를 모델에 돌려줍니다. 막힌 호출만 2번 연속이면 루프를 끝냅니다.",
         src=[F("agent.py", "def _loop"), F("agent.py", "def execute"), F("agent.py", "def _call_key")],
         focus=[("agent.py", "key = _call_key(name, args)", "return result, True")],
         ann=[("result, blocked = run.execute(call.name, call.args)", "모델이 부른 도구 하나하나를 execute로 넘깁니다."),
              ("key = _call_key(name, args)", "도구 이름 + 정렬된 인자 JSON을 '같은 호출'의 열쇠로 씁니다."),
              ("if name not in self.allowed", "qa에서 summarize_thread를 부르면 여기서 막힙니다."),
              ("\"code\": \"NOT_ALLOWED\"", "실패로 기록되어 failures에 들어갑니다."),
              ("\"같은 인자로 이미 호출했습니다", "같은 인자 재호출은 '막힘'(BLOCKED)으로 다룹니다."),
              ("if self.call_counts[name] >= MAX_CALLS_PER_TOOL", "MAX_CALLS_PER_TOOL = 3."),
              ("return result, True", "True는 '막혔다'는 표시. _loop가 연속 막힘을 셉니다."),
              ("sort_keys=True", "인자 순서가 달라도 같은 호출로 봅니다.")],
         fmt="가드 판단", **{"in": "name = \"rag_search\", args = {\"query\": \"데드락\"}", "out": "통과 → 실제 실행"}),
    dict(layer="tools", t="도구 실행",
         note="가드를 통과하면 MCP와 같은 call_tool을 부릅니다. 안의 경로(찾기 → 검증 → _rag_search → 임베딩 → Chroma → 글 묶기 → 로그 → 표준 응답)는 ① MCP 흐름 13~29단계와 같습니다.",
         why="검증·오류 코드·로그가 한곳에 있어서 웹 Agent와 MCP가 같은 규칙으로 동작합니다. 차이는 caller=\"agent\"와 run_id뿐입니다.",
         src=[F("agent.py", "def execute"), F("tools.py", "def call_tool")],
         focus=[("agent.py", "self.seen_calls.add(key)", "self.records.append({\"tool\": name, \"args\": args, **result})")],
         ann=[("self.seen_calls.add(key)", "이제부터 같은 호출은 막힙니다."),
              ("self.call_counts[name] += 1", "도구별 호출 수를 늘립니다."),
              ("result = call_tool(self.conn, name, args, caller=\"agent\"", "tool_logs에 caller=\"agent\", run_id=42로 남습니다."),
              ("data = _execute(conn, name, args)", "MCP 흐름과 완전히 같은 경로입니다.")],
         fmt="도구 표준 응답",
         **{"in": "call_tool(conn, \"rag_search\", {\"query\": \"데드락\"}, caller=\"agent\", run_id=42)",
            "out": "{\"ok\": true, \"tool\": \"rag_search\",\n \"data\": {\"results\": [{\"post_id\": 18545, \"title\": \"...\", \"score\": 0.62, \"excerpt\": \"...\"}, ...]}}\n\ntool_logs 1행 (run_id=42, caller=\"agent\", tool=\"rag_search\", ok=1)"}),
    dict(layer="store", t="도구 단계 기록",
         note="도구 호출 1건을 실행 기록(records)과 agent_steps에 남깁니다.",
         src=[F("agent.py", "def execute"), F("agent.py", "def add_step(self")],
         focus=[("agent.py", "extra = {\"forced\": True}", "return result, False")],
         ann=[("extra = {\"forced\": True} if forced else {}", "코드가 강제로 실행한 기본 도구면 forced 표시가 붙습니다."),
              ("self.add_step(\"tool_call\", name, args, result, result[\"ok\"], **extra)", "kind=\"tool_call\"로 저장합니다."),
              ("self.steps.append(", "응답의 steps 목록에도 같은 내용을 쌓습니다.")],
         fmt="SQLite 행", **{"in": "result = {\"ok\": true, ...}", "out": "agent_steps 1행 (run_id=42, step_no=2, kind=\"tool_call\", tool=\"rag_search\", ok=1)"}),
    dict(layer="agent", t="결과를 대화에 붙이고 반복",
         note="모델의 도구 호출과 그 결과를 대화에 붙이고 다시 LLM에 묻습니다. 다음 회차에 모델이 더 이상 도구를 부르지 않으면 루프가 끝납니다. 6번을 다 쓰면 max_steps로 끝납니다.",
         why="도구 결과가 대화에 있어야 모델이 다음 행동을 정할 수 있습니다. 결과는 6000자까지만 넣어 토큰을 아낍니다.",
         src=[F("agent.py", "def _loop"), F("agent.py", "def _dump")],
         focus=[("agent.py", "messages.append({\"role\": \"assistant\", \"content\": reply.text, \"tool_calls\"", "return \"max_steps\", \"\"")],
         ann=[("messages.append({\"role\": \"assistant\", \"content\": reply.text, \"tool_calls\"", "API 규칙상 도구 결과 앞에는 그 도구를 부른 assistant 메시지가 있어야 합니다."),
              ("for call in reply.tool_calls:", "한 번에 여러 도구를 부를 수 있어 하나씩 실행합니다."),
              ("messages.append({\"role\": \"tool\", \"tool_call_id\": call.id, \"content\": _dump(result", "tool_call_id로 어느 호출의 결과인지 짝을 맞춥니다."),
              ("blocked_rounds = blocked_rounds + 1 if all_blocked else 0", "이번 회차가 전부 막혔으면 카운트를 올립니다. 2회 연속이면 끝냅니다."),
              ("if not run.records:\n", "x"),
              ("return \"max_steps\", \"\"", "6번을 다 쓰고도 안 끝났을 때의 상태입니다."),
              ("text[:limit] + \" ...(생략)\"", "TOOL_RESULT_LIMIT = 6000자를 넘으면 자릅니다.")],
         fmt="messages",
         **{"in": "{\"ok\": true, \"tool\": \"rag_search\", \"data\": {...}}",
            "out": "messages += [\n {\"role\": \"assistant\", \"content\": \"\", \"tool_calls\": [ToolCall(id=\"call_1\", ...)]},\n {\"role\": \"tool\", \"tool_call_id\": \"call_1\", \"content\": \"{\\\"ok\\\": true, ...}\"}]\n→ 2회차: tool_calls 없음 + records 있음 → (\"done\", \"데드락 관련 글은 ...\")"}),
    dict(phase="최종 답", layer="llm", t="최종 답 요청",
         note="도구 실행 기록을 줄 단위로 정리해 보내고, 유형별 JSON 형식으로 최종 답을 받습니다. JSON이 깨지면 한 번 더 요청하고, 그래도 안 되면 루프의 마지막 문장을 답으로 씁니다.",
         why="루프 중 모델의 마지막 문장은 형식이 일정하지 않습니다. 화면에 그릴 구조화된 답을 얻으려고 한 번 더 요청합니다.",
         src=[F("agent.py", "def run_agent"), F("agent.py", "def _final_answer"), F("agent.py", "FINAL_PROMPT =")],
         focus=[("agent.py", "final = _final_answer(run, last_text)", "final = _final_answer(run, last_text)")],
         ann=[("final = _final_answer(run, last_text)", "루프가 끝난 뒤 최종 답을 따로 만듭니다."),
              ("lines.append(f\"{call} -> 성공: {_dump(record['data'], RECORD_RESULT_LIMIT)}\")", "기록마다 결과를 3500자까지만 넣습니다."),
              ("lines.append(f\"{call} -> 실패:", "실패한 호출도 알려 모델이 '일부 확인 못 함'을 답에 반영하게 합니다."),
              ("system = FINAL_PROMPT.format(schema=INTENTS[run.intent][\"final\"])", "qa의 형식은 {\"answer\", \"related_post_ids\"}입니다."),
              ("for _ in range(2):", "JSON을 못 받으면 한 번 더 시도합니다."),
              ("return {\"answer\": last_text}", "두 번 다 실패하면 모델 문장을 그대로 답으로 씁니다."),
              ("tool 실행 기록에 없는 게시글이나 사실을 지어내지 않습니다", "근거 밖 내용을 막는 규칙입니다.")],
         fmt="Chat · JSON 모드",
         **{"in": "[사용자 요청]\n" + Q_AG + "\n\n[tool 실행 기록]\n1. rag_search({\"query\": \"데드락\"}) -> 성공: {\"results\": [...]}",
            "out": "{\"answer\": \"데드락 4가지 필요조건을 다룬 글이 있습니다 [게시글 18545] ...\",\n \"related_post_ids\": [18545, 15045]}"}),
    dict(layer="agent", t="관련 글 확정",
         note="모델이 고른 글 번호 중 도구 결과에 실제로 나온 글만 인정합니다. 모델이 목록을 안 주면 점수 순으로 고릅니다.",
         why="모델이 검색되지 않은 글 번호를 지어내도 화면에 나오지 않게 합니다.",
         src=[F("agent.py", "def _build_result"), F("agent.py", "def _seen_posts"), F("agent.py", "def _as_id"), F("agent.py", "def _related_posts")],
         focus=[("agent.py", "intent = run.intent", "return {\"related_posts\": _related_posts(run, final, seen)}")],
         ann=[("seen = _seen_posts(run)", "성공한 도구 결과에 나온 글만 모읍니다."),
              ("return {\"related_posts\": _related_posts(run, final, seen)}", "qa 유형의 result입니다. 다른 유형은 아래 분기에서 만듭니다."),
              ("for item in data.get(\"candidates\", []) + data.get(\"results\", [])", "rag_search·detect_duplicate 결과의 글을 점수와 함께 기억합니다."),
              ("int(value.strip()) if isinstance(value, str)", "\"18545\" 같은 문자열 번호도 정수로 바꿉니다."),
              ("chosen = [seen[post_id] for post_id in map(_as_id, ids) if post_id in seen]", "seen에 없는 번호는 버립니다."),
              ("chosen = sorted((post for post in seen.values() if \"score\" in post)", "목록이 없으면 검색 점수 순으로 씁니다."),
              ("unique = list({post[\"post_id\"]: post for post in chosen}.values())", "같은 글이 두 번 들어가지 않게 합니다.")],
         fmt="Python dict", **{"in": "final.related_post_ids = [18545, 15045]\nseen = {18545: {...}, 15045: {...}, 28205: {...}}", "out": "{\"related_posts\": [\n  {\"post_id\": 18545, \"title\": \"...\", \"score\": 0.62},\n  {\"post_id\": 15045, \"title\": \"...\", \"score\": 0.6}]}"}),
    dict(layer="agent", t="응답 조립",
         note="답 문장, 유형별 결과, 쓴 도구, 실패 목록, 모델 이름을 하나의 응답으로 묶고, final 단계를 기록한 뒤 단계 목록을 붙입니다.",
         why="실패한 도구가 있으면 답 끝에 그 사실을 덧붙여 사용자가 결과를 그대로 믿지 않게 합니다.",
         src=[F("agent.py", "def run_agent"), F("agent.py", "def _answer_text"), F("agent.py", "def _text("), F("agent.py", "def tools_used"), F("agent.py", "def failures")],
         focus=[("agent.py", "response = {", "response[\"steps\"] = run.steps")],
         ann=[("\"status\": status,", "done(정상 종료) 또는 max_steps(6번을 다 씀)."),
              ("\"answer\": _answer_text(final, run.failures)", "실패가 있으면 '일부 tool 호출이 실패했습니다: …'를 붙입니다."),
              ("\"result\": _build_result(run, final)", "직전 단계의 유형별 결과입니다."),
              ("run.add_step(\"final\", result=response)", "최종 응답도 agent_steps에 남깁니다."),
              ("response[\"steps\"] = run.steps", "화면에 단계 목록을 그리려고 붙입니다."),
              ("return list(dict.fromkeys(record[\"tool\"]", "성공한 도구 이름을 중복 없이 쓴 순서대로 담습니다."),
              ("if failures:", "실패가 있을 때만 덧붙입니다.")],
         fmt="Python dict",
         **{"in": "final, run.records, run.steps",
            "out": "{\"run_id\": 42, \"intent\": \"qa\", \"status\": \"done\",\n \"answer\": \"데드락 4가지 필요조건을 다룬 글이 있습니다 ...\",\n \"result\": {\"related_posts\": [...]},\n \"tools_used\": [\"rag_search\"], \"failures\": [],\n \"model\": \"gpt-6-luna\",\n \"steps\": [{\"step\": 1, \"kind\": \"classify\", ...},\n           {\"step\": 2, \"kind\": \"tool_call\", \"tool\": \"rag_search\", ...},\n           {\"step\": 3, \"kind\": \"final\", ...}]}"}),
    dict(layer="store", t="실행 종료 기록",
         shots=[["agent_run_json", "화면의 '전체 실행 로그(JSON)' 링크(/api/agent/runs/3)를 연 모습. agent_runs 1행과 agent_steps 4행(classify → tool_call 2번 → final)이 그대로 보입니다."]],
         note="agent_runs의 상태·유형·최종 응답·종료 시각을 갱신합니다. 도중에 예외가 나면 status='error'로 남기고 예외를 다시 던집니다.",
         src=[F("agent.py", "def run_agent"), F("agent.py", "def finish_run")],
         focus=[("agent.py", "except Exception as error:", "return response")],
         ann=[("finish_run(conn, run_id, \"error\"", "LLM 오류 등으로 실패해도 기록은 error로 남습니다."),
              ("raise\n", "x"),
              ("finish_run(conn, run_id, status, intent, response)", "정상 종료면 done/max_steps와 응답 전체를 저장합니다."),
              ("UPDATE agent_runs SET status = ?", "시작할 때 만든 running 행을 최종 상태로 바꿉니다.")],
         fmt="SQLite 행", **{"in": "run_id=42, status=\"done\", intent=\"qa\", final=response", "out": "agent_runs (id=42) status=\"done\", finished_at=\"2026-12-15T10:20:35\"\n→ GET /api/agent/runs/42 로 다시 볼 수 있음"}),
    {**error_step("200 {\"run_id\": 42, \"intent\": \"qa\", \"status\": \"done\", \"answer\": \"...\", ...}"), "phase": "응답"},
    {**show_step("function renderAgent", [F("static/assistant.js", "function agentPosts"), F("static/assistant.js", "function stepText"), F("static/assistant.js", "function renderDetails")],
                 "응답을 받은 api()가 값을 돌려주면 renderAgent가 답 문장과 유형 표시, 관련 글, 쓴 도구, 실패 목록, 단계 목록, 실행 기록 링크를 그립니다. 마지막으로 submit의 finally가 버튼을 원래대로 돌립니다.",
                 "답변 문장 + '게시판 질문 답변' 표시 · 참고 게시글 링크 · 사용한 tool · 실행 과정 · 실행 로그 링크",
                 "{\"run_id\": 42, \"answer\": \"...\", \"result\": {...}, \"tools_used\": [...], \"steps\": [...]}",
                 [["agent_result", "실제 실행 결과. rag_search가 관련 없는 글을 돌려주자 Agent가 search_posts로 다시 찾았고, 이 과정이 '사용한 tool'과 '실행 과정'에 그대로 나옵니다."]]),
     "ann": [("showAnswer(response.answer", "max_steps로 끝났으면 '최대 반복 횟수 도달' 표시가 붙습니다."),
             ("renderDetails(response.result || {})", "유형별 결과(추천 제목, 태그, 요약 등)를 그립니다. qa는 그릴 것이 없습니다."),
             ("showSources(agentPosts(", "관련 글 목록을 링크로 그립니다."),
             ("response.tools_used.join(\" → \")", "예: rag_search → get_post"),
             ("document.getElementById(\"run-link\").href", "agent_runs·agent_steps에 저장된 전체 기록(JSON) 링크입니다."),
             ("if (result.related_posts) return result.related_posts", "qa·중복 확인은 related_posts를 씁니다."),
             ("if (step.kind === \"classify\")", "단계 종류마다 한 줄 문장으로 바꿉니다."),
             ("answer.textContent = text", "textContent로 넣어 모델 출력에 HTML이 섞여도 실행되지 않습니다."),
             ("sources.replaceChildren(...posts.map", "이전 결과를 지우고 새 목록으로 바꿉니다."),
             ("const link = el(\"a\", { href: `/posts/${post.post_id}`", "글 상세 페이지 링크입니다."),
             ("<section class=\"card\" id=\"agent-box\" hidden>", "Agent 결과일 때만 보이는 tool·실행 과정 칸입니다.")]},
]

# ---------------------------------------------------------------- ③ RAG

Q_RAG = "데드락 4가지 필요조건이 뭐야?"

RAG = [
    {**submit_step("RAG 질문", Q_RAG, [["rag_filled", "RAG 질문 모드(기본값). 글 번호 칸은 숨겨져 있습니다."], ["rag_loading", "제출 직후: 버튼이 잠기고 '답변을 만드는 중...'으로 바뀝니다."]]), "phase": "화면과 요청"},
    dict(layer="client", t="RAG 요청 만들기",
         note="RAG 모드면 질문 문장만 담아 /api/rag/ask를 부릅니다. 글 번호나 context는 보내지 않습니다.",
         src=[F("static/assistant.js", "async function ask")],
         focus=[("static/assistant.js", "if (mode === \"rag\")", "return;")],
         ann=[("renderRag(await api(\"/api/rag/ask\"", "응답이 오면 renderRag로 그립니다."),
              ("return;", "Agent 쪽 코드는 실행하지 않습니다.")],
         fmt="JS 객체", **{"in": "ask(\"rag\", \"" + Q_RAG + "\", \"\")", "out": "api(\"/api/rag/ask\", {method: \"POST\", body: {question: \"" + Q_RAG + "\"}})"}),
    api_step("/api/rag/ask", "{\"question\": \"" + Q_RAG + "\"}"),
    {**json_body_step("def ask("), "in": "{\"question\": \"" + Q_RAG + "\"}", "out": "data = {\"question\": \"" + Q_RAG + "\"}"},
    dict(layer="entry", t="질문 검증",
         note="질문은 비어 있지 않고 1000자 이하, top_k는 있으면 1~10 정수여야 합니다. 통과하면 Agent·Tools를 거치지 않고 rag.answer_question을 직접 부릅니다.",
         fail="규칙을 어기면 400 INVALID_INPUT.",
         src=[F("routes.py", "def ask("), R("routes.py", 217, 218)],
         focus=[("routes.py", "question = data.get(\"question\")", "return jsonify(")],
         ann=[("if not isinstance(question, str) or not question.strip()", "문자열이 아니거나 공백뿐이면 거절합니다."),
              ("if len(question.strip()) > QUESTION_MAX", "QUESTION_MAX = 1000자."),
              ("isinstance(top_k, bool)", "True/False가 정수로 통과하지 않게 막습니다. TOP_K_MAX = 10."),
              ("return jsonify(rag.answer_question(question.strip(), top_k))", "도구 계층을 거치지 않아 이 요청은 tool_logs에 남지 않습니다.")],
         fmt="Python 호출", **{"in": "{\"question\": \"" + Q_RAG + "\"}", "out": "answer_question(\"" + Q_RAG + "\", None)"}),
    dict(phase="검색", layer="rag", t="조각 검색 시작",
         note="answer_question이 search_chunks로 조각을 찾습니다. top_k를 안 주면 RAG_TOP_K(5)개입니다. 색인이 비어 있는지 먼저 확인합니다.",
         why="MCP의 rag_search와 달리 글 단위로 3배 찾지 않고, '조각' 5개를 근거 후보로 씁니다.",
         fail="색인이 비어 있으면 IndexNotReady → 503 INDEX_NOT_READY.",
         src=[F("rag.py", "def answer_question"), F("rag.py", "def search_chunks"), F("rag.py", "def store_count")],
         focus=[("rag.py", "hits = search_chunks(question, top_k)", "hits = search_chunks(question, top_k)")],
         ann=[("hits = search_chunks(question, top_k)", "결과는 글이 아니라 조각 목록입니다."),
              ("if store_count() == 0", "현재 모델의 색인이 비어 있으면 멈춥니다."),
              ("top_k or config.RAG_TOP_K", "RAG_TOP_K = 5(.env로 바꿀 수 있음).")],
         fmt="Python 호출", **{"in": "\"" + Q_RAG + "\"", "out": "embed_query(...) → store_query(vector, 5)"}),
    *embed_steps(Q_RAG),
    *chroma_steps(5),
    dict(phase="근거 고르기", layer="rag", t="점수 거르기", branch=True,
         shots=[["rag_insufficient", "게시판과 관계없는 질문('오늘 점심 메뉴 추천해줘')을 했을 때. 0.37 이상인 조각이 없어 LLM을 부르지 않고 바로 '근거 부족'으로 답합니다."]],
         note="점수 0.37 미만 조각은 버립니다. 하나도 안 남으면 LLM을 부르지 않고 바로 '찾지 못했다'를 돌려줍니다.",
         why="관련 없는 글을 근거로 주면 모델이 억지로 답을 지어냅니다. 근거가 약하면 아예 답하지 않는 편이 안전하고, LLM 비용도 들지 않습니다.",
         src=[F("rag.py", "def answer_question"), R("rag.py", 289, 289), R("config.py", 56, 56)],
         focus=[("rag.py", "relevant = [hit for hit in hits", "return {\"answer\": INSUFFICIENT_ANSWER")],
         ann=[("relevant = [hit for hit in hits", "기준 점수 이상인 조각만 남깁니다."),
              ("return {\"answer\": INSUFFICIENT_ANSWER, \"sources\": [], \"insufficient\": True}", "근거가 없을 때의 응답. 여기서 함수가 끝납니다."),
              ("RAG_MIN_SCORE = _float(\"RAG_MIN_SCORE\", 0.37)", ".env로 바꿀 수 있는 기준 점수입니다.")],
         fmt="조각 목록", **{"in": "조각 5개 (점수 0.589 ~ 0.41)", "out": "relevant = 조각 5개\n\n// 근거가 없을 때\n{\"answer\": \"게시판에서 관련 내용을 충분히 찾지 못했습니다...\", \"sources\": [], \"insufficient\": true}"}),
    dict(layer="rag", t="글 단위로 묶기",
         note="남은 조각을 글 단위로 묶습니다. 글 점수는 그 글 조각 중 최고 점수이고, 목록은 점수 순입니다.",
         src=[F("rag.py", "def answer_question"), F("rag.py", "def group_by_post")],
         focus=[("rag.py", "posts = group_by_post(relevant)", "posts = group_by_post(relevant)")],
         ann=[("posts = group_by_post(relevant)", "MCP 흐름과 같은 함수입니다."),
              ("for hit in sorted(hits", "점수 높은 조각부터 처리합니다."),
              ("post[\"chunks\"].append(hit)", "같은 글의 조각이 한 글 아래 모입니다.")],
         fmt="글 목록", **{"in": "조각 5개", "out": "[{\"post_id\": 28205, \"score\": 0.5891, \"chunks\": [...]},\n {\"post_id\": 22045, \"score\": 0.5888, \"chunks\": [...]}, ...]"}),
    dict(layer="rag", t="근거 자료 만들기",
         note="글마다 '[게시글 번호] 제목'과 조각 본문을 이어 붙여 LLM에 줄 자료 텍스트를 만듭니다.",
         why="글 번호를 자료에 넣어야 모델이 답에 [게시글 28205]처럼 출처를 표시할 수 있습니다.",
         src=[F("rag.py", "def build_context"), F("rag.py", "def strip_prefix"), R("rag.py", 84, 84)],
         ann=[("lines = [f\"[게시글 {post['post_id']}] 제목", "글 머리줄. 모델이 이 번호를 출처로 씁니다."),
              ("for chunk in sorted(post[\"chunks\"]", "본문 조각이 댓글 조각보다 먼저, 원래 순서대로 오게 정렬합니다."),
              ("lines.append(f\"({CHUNK_TYPE_LABELS", "(본문)/(댓글)을 붙이고 검색용 머리말은 뗍니다."),
              ("return \"\\n\\n\".join(blocks)", "글 사이에 빈 줄을 둡니다.")],
         fmt="프롬프트 텍스트", **{"in": "posts (글 목록)", "out": "[게시글 28205] 제목: [회고] 데드락(Deadlock) 발생 4가지 필요조건...\n(본문) 운영체제에서 교착 상태(Deadlock)가 발생하기 위해 ...\n\n[게시글 22045] 제목: ...\n(본문) ..."}),
    dict(phase="답변", layer="rag", t="답변 프롬프트 만들기",
         note="규칙(자료에 있는 내용만, 출처 표시, 부족하면 insufficient)을 담은 시스템 프롬프트와 '자료 + 질문'을 메시지로 만듭니다.",
         src=[F("rag.py", "def answer_question"), F("rag.py", "SYSTEM_PROMPT =")],
         focus=[("rag.py", "messages = [", "reply = llm.chat(messages, json_mode=True)")],
         ann=[("{\"role\": \"system\", \"content\": SYSTEM_PROMPT}", "답변 규칙이 담긴 시스템 프롬프트입니다."),
              ("f\"[게시글 자료]\\n{build_context(posts)}", "자료와 질문을 구분된 블록으로 넣습니다."),
              ("reply = llm.chat(messages, json_mode=True)", "Agent와 달리 도구 없이 답만 JSON으로 받습니다."),
              ("자료에 없는 내용은 추측하거나", "일반 지식으로 보충하지 말라는 규칙입니다."),
              ("{\"answer\": \"답변 문장\", \"used_post_ids\"", "모델이 내야 하는 JSON 형식입니다.")],
         fmt="messages", **{"in": "posts, question", "out": "[{\"role\": \"system\", \"content\": \"당신은 학습 게시판의 질문 답변 도우미입니다...\"},\n {\"role\": \"user\", \"content\": \"[게시글 자료]\\n[게시글 28205] ...\\n\\n[질문]\\n" + Q_RAG + "\"}]"}),
    openai_chat_step("답변 요청 보내기", "llm.chat()이 설정을 확인하고 _openai_chat()이 JSON 모드로 Chat Completions 요청을 보냅니다.",
                     "messages (2개), json_mode=True",
                     "POST .../chat/completions → LLMReply(text='{\"answer\": \"상호 배제, 점유와 대기, 비선점, 순환 대기입니다 [게시글 28205]\", \"used_post_ids\": [28205], \"insufficient\": false}')"),
    dict(layer="rag", t="JSON 해석·대체", branch=True,
         note="응답에서 JSON을 꺼냅니다. 깨졌으면 응답 문장을 그대로 답으로 쓰고 검색된 글 전체를 출처로 둡니다. 모델이 근거 부족이라고 하면 출처를 비웁니다.",
         why="모델이 형식을 어겨도 사용자에게 빈 화면 대신 답을 보여 줍니다.",
         src=[F("rag.py", "def answer_question"), F("llm.py", "def parse_json")],
         focus=[("rag.py", "data = llm.parse_json(reply.text)", "return {\"answer\": data[\"answer\"].strip(), \"sources\": [], \"insufficient\": True}")],
         ann=[("data = llm.parse_json(reply.text)", "코드 블록이나 앞뒤 설명이 섞여도 { } 부분을 찾아 읽습니다."),
              ("if data is None or not isinstance(data.get(\"answer\"), str)", "JSON이 아니거나 answer가 없거나 비어 있는 경우입니다."),
              ("\"sources\": _sources(posts), \"insufficient\": False}", "근거 글을 알 수 없으니 검색된 글 전체를 출처로 둡니다."),
              ("if data.get(\"insufficient\") is True", "자료는 있었지만 모델이 답하기 부족하다고 판단한 경우입니다."),
              ("fenced = re.search", "```json 코드 블록 안도 읽어 봅니다.")],
         fmt="Python dict", **{"in": "reply.text", "out": "data = {\"answer\": \"...\", \"used_post_ids\": [28205], \"insufficient\": false}"}),
    dict(layer="rag", t="출처 확정",
         note="출처는 모델이 쓴 번호가 아니라 검색 결과에서 만듭니다. 모델이 고른 번호는 검색된 범위 안에서만 인정합니다.",
         why="모델이 지어낸 글 번호가 출처로 나가는 것을 막습니다.",
         src=[F("rag.py", "def answer_question"), F("rag.py", "def _sources")],
         focus=[("rag.py", "used_ids = data.get(\"used_post_ids\")", "return {\"answer\": data[\"answer\"].strip(), \"sources\": _sources(used or posts)")],
         ann=[("used = [post for post in posts if isinstance(used_ids, list)", "검색된 글 중 모델이 쓴 번호와 겹치는 것만 남깁니다."),
              ("_sources(used or posts)", "겹치는 게 없으면 검색된 글 전체를 씁니다."),
              ("return [{\"post_id\": post[\"post_id\"], \"title\": post[\"title\"], \"score\"", "화면에 필요한 번호·제목·점수만 남깁니다.")],
         fmt="Python dict", **{"in": "used_post_ids: [28205]\nposts: [28205, 22045, ...]", "out": "{\"answer\": \"상호 배제, 점유와 대기, 비선점, 순환 대기입니다 [게시글 28205]\",\n \"sources\": [{\"post_id\": 28205, \"title\": \"...\", \"score\": 0.5891}],\n \"insufficient\": false}"}),
    {**error_step("200 {\"answer\": \"...\", \"sources\": [...], \"insufficient\": false}"), "phase": "응답"},
    {**show_step("function renderRag", [], "renderRag가 답과 출처 글을 그립니다. 근거가 부족하면 '근거 부족' 표시를 붙이고 출처 대신 안내 문구를 보여 줍니다. 마지막으로 submit의 finally가 버튼을 원래대로 돌립니다.",
                 "답변 문장 (+ '근거 부족' 표시) · 참고 게시글 링크와 유사도",
                 "{\"answer\": \"...\", \"sources\": [...], \"insufficient\": false}",
                 [["rag_result", "실제 실행 결과. 답 끝의 [게시글 15045]가 출처이고, 참고 게시글에 유사도 0.54가 붙습니다."]]),
     "ann": [("showAnswer(response.answer, response.insufficient", "insufficient가 true면 답 옆에 '근거 부족' 표시가 붙습니다."),
             ("details.hidden = true", "RAG 모드에는 유형별 결과가 없어 상세 칸을 숨깁니다."),
             ("showSources(response.sources", "출처 글을 링크로 그립니다."),
             ("agentBox.hidden = true", "Agent용 tool 칸을 숨깁니다."),
             ("answer.textContent = text", "textContent로 넣어 모델 출력의 HTML이 실행되지 않습니다."),
             ("textContent: ` 유사도 ${post.score.toFixed(2)}`", "점수가 있으면 '유사도 0.59'처럼 붙입니다."),
             ("<ul id=\"sources\" class=\"links\"></ul>", "출처 목록이 들어가는 자리입니다.")]},
]


def clean(steps):
    out = []
    for step in steps:
        step = dict(step)
        if step.get("phase") is None:
            step.pop("phase", None)
        step["ann"] = [a for a in step.get("ann", []) if a[1] != "x"]
        out.append(build_step(step))
    return out


FLOWS = [
    {"id": "mcp", "name": "① MCP", "tag": "Claude Desktop → rag_search",
     "sub": "사용자가 Claude Desktop에 질문하면, Claude가 stdio로 띄운 MCP 서버의 rag_search 도구를 불러 의미 검색 결과를 받고 답하는 흐름입니다.",
     "steps": clean(MCP)},
    {"id": "agent", "name": "② Agent", "tag": "웹 도우미 → /api/agent/run",
     "sub": "브라우저의 AI 도우미(Agent 모드)에서 질문하면, Agent가 의도를 분류하고 도구를 골라 반복 실행한 뒤 최종 답을 만들어 화면에 그리는 흐름입니다.",
     "steps": clean(AGENT)},
    {"id": "rag", "name": "③ RAG 질문", "tag": "웹 도우미 → /api/rag/ask",
     "sub": "AI 도우미의 RAG 모드는 Agent와 Tools를 거치지 않고 rag.py를 직접 부릅니다. 근거가 부족하면 LLM을 부르지 않고 바로 '찾지 못했다'고 답합니다.",
     "steps": clean(RAG)},
]


def main():
    html = HTML.read_text(encoding="utf-8")
    if not MARK.search(html):
        raise SystemExit("request_flow.html에서 /*FLOWS*/ ... /*END*/ 자리를 찾지 못했습니다.")
    data = json.dumps(FLOWS, ensure_ascii=False).replace("</", "<\\/")
    HTML.write_text(MARK.sub(lambda _: f"/*FLOWS*/{data}/*END*/", html), encoding="utf-8")
    for flow in FLOWS:
        lines = sum(len(seg["lines"]) for step in flow["steps"] for seg in step["segs"])
        notes = sum(len(step["ann"]) for step in flow["steps"])
        print(f"{flow['id']}: {len(flow['steps'])}단계, 코드 {lines}줄, 줄 설명 {notes}개")


if __name__ == "__main__":
    main()
