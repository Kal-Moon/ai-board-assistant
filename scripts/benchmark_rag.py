"""
Reproducible comparison benchmark: Vector-only RAG vs Hybrid RAG (Vector + SQLite FTS5 + RRF).
Compares retrieval quality on:
  1) Small board: 32 seed posts (data/seed_posts.json)
  2) Medium board: 300 posts (32 seed posts + 268 topic-dense study posts)

Usage:
    python scripts/benchmark_rag.py
"""

import json
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app.database import create_comment, create_post, init_db
from app.rag import embed_texts, reindex_all, search_chunks
from app.seed import DEFAULT_SEED_FILE

BENCHMARK_QUERIES: list[dict[str, Any]] = [
    # 1. 일반 자연어 질문 (8개)
    {
        "category": "natural",
        "query": "프로세스와 스레드가 메모리 영역을 어떻게 다르게 쓰나요?",
        "expected_id": 1,
    },
    {
        "category": "natural",
        "query": "TCP 연결을 끊을 때 왜 3단계가 아니라 4단계인가요?",
        "expected_id": 6,
    },
    {
        "category": "natural",
        "query": "HTTPS가 대칭키와 비대칭키를 섞어 쓰는 이유가 뭔가요?",
        "expected_id": 7,
    },
    {
        "category": "natural",
        "query": "음수 가중치가 있는 그래프에서 다익스트라가 깨지는 이유",
        "expected_id": 10,
    },
    {
        "category": "natural",
        "query": "이분 탐색에서 무한 루프에 안 빠지려면 경계를 어떻게 잡나요?",
        "expected_id": 12,
    },
    {
        "category": "natural",
        "query": "레드블랙 트리 삭제할 때 Double Black 해결 원리",
        "expected_id": 13,
    },
    {
        "category": "natural",
        "query": "게시판에 없는 질문을 했을 때 억지 답변을 막는 방법",
        "expected_id": 22,
    },
    {
        "category": "natural",
        "query": "Agent가 같은 Tool을 계속 호출하는 무한 루프를 막는 안전장치",
        "expected_id": 26,
    },
    # 2. 짧은 키워드 · 약어 · 코드/옵션 질문 (10개)
    {"category": "keyword", "query": "CR3 TLB", "expected_id": 2},
    {"category": "keyword", "query": "Circular Wait 오름차순", "expected_id": 5},
    {"category": "keyword", "query": "listen backlog 1024", "expected_id": 8},
    {"category": "keyword", "query": "Kahn indegree 사이클", "expected_id": 14},
    {"category": "keyword", "query": "pred succ 8바이트", "expected_id": 16},
    {"category": "keyword", "query": "wait_on_lock donations", "expected_id": 17},
    {"category": "keyword", "query": "gdb -g bt frame", "expected_id": 18},
    {"category": "keyword", "query": "docker -p -v 순서", "expected_id": 19},
    {"category": "keyword", "query": "SQLite WAL database is locked", "expected_id": 28},
    {"category": "keyword", "query": "422 상태 코드", "expected_id": 31},
    # 3. 게시판 외 무관한 질문 — 거절 테스트 (4개)
    {"category": "offtopic", "query": "안녕하세요", "expected_id": None},
    {"category": "offtopic", "query": "오늘 점심 메뉴 추천해줘", "expected_id": None},
    {"category": "offtopic", "query": "내일 서울 날씨 어때?", "expected_id": None},
    {"category": "offtopic", "query": "주식 투자 종목 추천해줘", "expected_id": None},
]

# Topic-dense adjacent study posts to simulate a realistic 300-post CS/AI board
# without duplicating the exact ground-truth target answers of the 32 seed posts.
_DISTRACTOR_SEEDS: list[tuple[str, list[str], str, str]] = [
    (
        "운영체제 CPU 스케줄링(Round Robin vs MLFQ) 비교",
        ["OS", "스케줄링", "프로세스"],
        "타임 슬라이스 크기에 따라 응답 시간과 처리량이 어떻게 변하는지 정리했습니다. 대화형 작업이 많을 때는 다단계 피드백 큐가 유리합니다.",
        "타임 퀀텀이 너무 짧으면 오버헤드가 커지고, 너무 길면 FCFS와 비슷해집니다.",
    ),
    (
        "IPC 방식 비교: 파이프(Pipe), 메시지 큐, 공유 메모리",
        ["OS", "프로세스", "IPC"],
        "서로 다른 프로세스끼리 데이터를 주고받을 때 파이프와 공유 메모리의 속도 차이와 동기화 고려사항을 정리했습니다.",
        "공유 메모리는 커널 복사가 적어 빠르지만 별도 세마포어 동기화가 필요합니다.",
    ),
    (
        "커널 모드와 유저 모드 전환(System Call) 흐름 정리",
        ["OS", "시스템콜", "CS"],
        "응용 프로그램이 파일 I/O를 요청할 때 트랩 인터럽트를 통해 커널 모드로 진입하고 복귀하는 과정을 복습했습니다.",
        "POSIX read/write 호출 시 모드 전환 비용이 발생하므로 버퍼링이 중요합니다.",
    ),
    (
        "캐시 지역성(시간 지역성 vs 공간 지역성)과 배열 순회 속도",
        ["OS", "CS", "메모리"],
        "2차원 배열을 행 우선(row-major)으로 순회할 때와 열 우선으로 순회할 때 L1/L2 캐시 히트율 차이를 측정해 봤습니다.",
        "인접 메모리를 연속으로 읽으면 캐시 라인을 효율적으로 활용할 수 있습니다.",
    ),
    (
        "스핀락(Spinlock)과 슬립 락(Blocking Lock) 선택 기준",
        ["OS", "스레드", "동기화"],
        "임계영역이 아주 짧을 때는 스레드를 재우지 않고 바쁜 대기를 하는 스핀락이 유리할 수 있다고 합니다.",
        "단일 코어 환경에서는 스핀락이 CPU만 낭비하므로 멀티코어에서만 주의해서 써야 합니다.",
    ),
    (
        "UDP와 TCP 헤더 구조 및 실시간 스트리밍 선택 기준",
        ["네트워크", "TCP", "UDP"],
        "게임 서버나 화상 통화에서 재전송 지연보다 빠른 전달이 중요할 때 UDP를 쓰는 이유와 헤더 오버헤드를 비교했습니다.",
        "QUIC(HTTP/3)은 UDP 위에서 신뢰성과 혼잡 제어를 직접 구현한 사례입니다.",
    ),
    (
        "DNS 조회 과정(Recursive vs Iterative Query)과 캐시 TTL",
        ["네트워크", "DNS", "CS"],
        "브라우저에 도메인을 입력했을 때 로컬 캐시 → 루트 → TLD → 권한 네임서버를 거쳐 IP를 얻는 과정을 정리했습니다.",
        "TTL이 길면 조회 속도는 빠르지만 서버 IP 변경 시 전파가 늦어집니다.",
    ),
    (
        "CORS 에러 발생 원인과 Preflight(OPTIONS) 요청 이해",
        ["네트워크", "HTTP", "백엔드"],
        "프론트엔드와 백엔드 포트가 다를 때 브라우저가 Same-Origin Policy로 차단하는 이유와 Access-Control-Allow-Origin 설정법입니다.",
        "FastAPI에서는 CORSMiddleware로 허용 도메인을 명시적으로 관리하면 깔끔합니다.",
    ),
    (
        "TCP 혼잡 제어(Slow Start, Congestion Avoidance) 요약",
        ["네트워크", "TCP", "CS"],
        "네트워크 대역폭을 초과하지 않기 위해 cwnd 크기를 지수적으로 늘리다가 패킷 손실 시 줄이는 원리를 정리했습니다.",
        "흐름 제어(rwnd)는 수신자 버퍼 보호, 혼잡 제어(cwnd)는 네트워크 전체 보호가 목적입니다.",
    ),
    (
        "소켓 논블로킹 I/O와 select / poll / epoll 차이",
        ["네트워크", "소켓", "OS"],
        "동시 접속이 늘어날 때 스레드-퍼-커넥션 대신 이벤트 기반 I/O 멀티플렉싱(epoll)이 유리한 이유를 공부했습니다.",
        "epoll은 상태가 바뀐 파일 디스크립터만 알려주므로 O(1)에 가깝게 동작합니다.",
    ),
    (
        "최소 신장 트리(MST): 크루스칼 vs 프림 알고리즘 선택",
        ["알고리즘", "그래프", "MST"],
        "간선 수가 적은 희소 그래프에서는 Union-Find를 쓰는 크루스칼이 편하고, 밀집 그래프에서는 프림이 유리합니다.",
        "Union-Find에 경로 압축(Path Compression)을 넣으면 거의 상수 시간에 합칩니다.",
    ),
    (
        "플로이드-워셜(Floyd-Warshall) 모든 쌍 최단 경로 정리",
        ["알고리즘", "그래프", "DP"],
        "노드 개수가 500 이하일 때 3중 반복문으로 모든 정점 쌍의 최단 거리를 구하는 점화식을 정리했습니다.",
        "경유 노드 k 반복문이 반드시 가장 바깥쪽 루프에 와야 올바르게 갱신됩니다.",
    ),
    (
        "트라이(Trie) 자료구조로 문자열 자동완성 구현하기",
        ["알고리즘", "자료구조", "문자열"],
        "접두사 검색을 O(L) 시간에 처리하기 위해 딕셔너리 기반 트라이 노드를 파이썬으로 구현해 봤습니다.",
        "메모리 사용량이 큰 편이라 문자열 길이가 길면 압축 트라이(Radix Tree)를 고려합니다.",
    ),
    (
        "슬라이딩 윈도우와 투 포인터 문제 유형 구분하기",
        ["알고리즘", "투포인터", "파이썬"],
        "연속 부분 배열의 합이나 최장 부분 문자열 문제에서 O(N^2)을 O(N)으로 줄이는 포인터 이동 패턴을 정리했습니다.",
        "양수 배열 조건이 있는지 먼저 확인해야 투 포인터 적용 가능 여부를 판단할 수 있습니다.",
    ),
    (
        "세그먼트 트리(Segment Tree) 구간 합과 지연 전파 기초",
        ["알고리즘", "자료구조", "트리"],
        "배열 값 갱신과 구간 합 쿼리가 반복될 때 누적합 대신 세그먼트 트리로 O(log N)에 처리하는 구조입니다.",
        "구간 업데이트가 잦다면 Lazy Propagation을 붙여야 시간 초과를 피할 수 있습니다.",
    ),
    (
        "힙 정렬(Heap Sort)과 퀵 정렬(Quick Sort) 실전 성능 비교",
        ["알고리즘", "정렬", "자료구조"],
        "이론상 최악 시간복잡도는 힙 정렬이 O(N log N)으로 안정적이지만, 실제로는 캐시 지역성 덕분에 퀵 정렬이 더 빠른 경우가 많습니다.",
        "파이썬 내장 sort()는 Timsort를 사용해 부분 정렬된 데이터에서 매우 빠릅니다.",
    ),
    (
        "C언어 구조체 패딩(Struct Padding)과 메모리 정렬 원리",
        ["C언어", "메모리", "CS"],
        "멤버 변수 선언 순서만 바꿨는데 sizeof(struct) 크기가 줄어드는 이유와 CPU 워드 정렬 규칙을 확인했습니다.",
        "큰 타입(double, 포인터)부터 작은 타입(char) 순으로 배치하면 패딩 낭비가 줄어듭니다.",
    ),
    (
        "Valgrind로 C언어 메모리 누수(Memory Leak) 탐지하기",
        ["C언어", "디버깅", "메모리"],
        "malloc 이후 free를 빠뜨리거나 해제된 메모리에 접근하는 Use-After-Free 버그를 Valgrind 리포트로 찾는 방법입니다.",
        "AddressSanitizer(-fsanitize=address)를 컴파일 옵션으로 넣으면 더 빠르게 잡힙니다.",
    ),
    (
        "Malloc Lab 단편화(내부 단편화 vs 외부 단편화)와 Coalescing",
        ["C언어", "MallocLab", "메모리"],
        "free 시 인접 가용 블록을 병합(Coalescing)하지 않으면 외부 단편화가 심해져 큰 블록 할당이 실패하는 현상을 정리했습니다.",
        "Boundary Tag(Footer)가 있으면 이전 블록의 할당 여부를 O(1)에 확인해 병합할 수 있습니다.",
    ),
    (
        "PintOS Alarm Clock에서 Busy Waiting 제거 구현 회고",
        ["OS", "PintOS", "스케줄링"],
        "timer_sleep()에서 thread_yield()를 반복하는 대신 sleep_list에 깨어날 tick을 저장하고 차단하는 방식으로 바꿨습니다.",
        "인터럽트 핸들러 안에서 깨어날 스레드를 검사할 때 오름차순 정렬해 두면 탐색이 빠릅니다.",
    ),
    (
        "PintOS Virtual Memory에서 Supplemental Page Table 설계",
        ["OS", "PintOS", "가상메모리"],
        "Lazy Loading과 스왑 영역 정보를 관리하기 위해 해시 테이블 기반 보조 페이지 테이블을 구성한 경험을 공유합니다.",
        "해시 충돌 처리와 프로세스 종료 시 리소스 해제 순서를 꼼꼼히 체크해야 합니다.",
    ),
    (
        "Dockerfile 멀티 스테이지 빌드로 이미지 용량 줄이기",
        ["Docker", "인프라", "배포"],
        "빌드 도구와 런타임 이미지를 분리하는 멀티 스테이지 빌드를 적용하니 이미지 크기가 900MB에서 150MB로 줄었습니다.",
        ".dockerignore에 .git, .venv, __pycache__를 꼭 넣어 빌드 컨텍스트를 줄이세요.",
    ),
    (
        "Docker Compose로 백엔드와 DB 컨테이너 함께 띄우기",
        ["Docker", "인프라", "백엔드"],
        "compose.yaml에 depends_on과 healthcheck를 설정해 DB가 준비된 뒤 앱이 시작되도록 구성했습니다.",
        "컨테이너 간 통신은 localhost가 아니라 compose 서비스 이름으로 접근해야 합니다.",
    ),
    (
        "SQLite 인덱스(B-Tree Index)와 EXPLAIN QUERY PLAN 분석",
        ["DB", "SQLite", "성능"],
        "조회 조건에 자주 쓰이는 컬럼에 인덱스를 추가한 뒤 SCAN TABLE이 SEARCH TABLE USING INDEX로 바뀌는 걸 확인했습니다.",
        "쓰기가 아주 많은 테이블에 인덱스를 과도하게 걸면 INSERT 비용이 증가합니다.",
    ),
    (
        "SQL 트랜잭션 ACID 속성과 격리 수준(Isolation Level)",
        ["DB", "SQL", "트랜잭션"],
        "Dirty Read, Non-Repeatable Read, Phantom Read 현상과 격리 수준별 트레이드오프를 표로 정리했습니다.",
        "대부분의 RDBMS는 READ COMMITTED 또는 REPEATABLE READ를 기본값으로 사용합니다.",
    ),
    (
        "FastAPI 의존성 주입(Depends)과 Lifespan 이벤트 활용",
        ["백엔드", "FastAPI", "파이썬"],
        "요청마다 DB 세션을 열고 닫거나 서버 시작 시 초기화를 수행할 때 lifespan 컨텍스트 매니저를 쓰는 패턴입니다.",
        "on_event('startup') 대신 최신 FastAPI에서는 asynccontextmanager lifespan이 권장됩니다.",
    ),
    (
        "Pydantic v2 field_validator로 요청값 전처리하기",
        ["백엔드", "FastAPI", "파이썬"],
        "공백 문자열만 들어온 제목이나 중복 태그를 Pydantic 모델 검증 단계에서 깔끔하게 걸러내는 예시입니다.",
        "검증 실패 시 FastAPI가 필드별 오류 원인을 구조화된 JSON으로 내려줍니다.",
    ),
    (
        "Git rebase와 merge 차이 및 충돌 해결 체크리스트",
        ["Git", "협업", "트러블슈팅"],
        "개인 피처 브랜치를 최신 main에 맞출 때 커밋 히스토리를 깔끔하게 유지하는 rebase 사용 시 주의점을 정리했습니다.",
        "이미 원격에 공유된 공용 브랜치에는 force push를 피하는 것이 안전합니다.",
    ),
    (
        "RAG 임베딩 모델 차원(768 vs 1536 vs 3072)과 MRL 트레이드오프",
        ["AI", "RAG", "임베딩"],
        "Matryoshka Representation Learning 기반 임베딩에서 차원을 768로 줄였을 때 저장 공간 절감과 검색 품질 변화를 비교했습니다.",
        "소규모 게시판에서는 768차원만으로도 속도와 저장 공간 대비 품질 균형이 좋습니다.",
    ),
    (
        "RAG 프롬프트 엔지니어링: 출처 강제와 근거 외 추측 금지",
        ["AI", "RAG", "프롬프트"],
        "시스템 프롬프트에 출력 형식과 거절 규칙을 구체적으로 명시할수록 할루시네이션 빈도가 크게 줄어듭니다.",
        "temperature를 0.0~0.2로 낮추면 근거 문서에 충실한 일관된 답변을 얻기 쉽습니다.",
    ),
    (
        "RAG 파이프라인에서 Reranker(Cross-Encoder) 역할 정리",
        ["AI", "RAG", "검색"],
        "1차 검색으로 후보 20개를 뽑은 뒤 Cross-Encoder로 질문-문서 쌍을 정밀 재정렬하면 Top-3 정밀도가 높아집니다.",
        "다만 지연 시간이 늘어나므로 1차 검색 후보 수를 적절히 제한하는 것이 중요합니다.",
    ),
    (
        "Agentic RAG와 일반 고정 파이프라인 RAG의 차이점",
        ["AI", "RAG", "Agent"],
        "고정 RAG는 항상 1회 검색 후 답하지만, Agentic RAG는 검색 결과가 부족하면 쿼리를 고쳐 재검색하거나 다른 Tool을 호출합니다.",
        "대신 호출 횟수가 늘어날 수 있어 최대 반복 제한(max_iterations)이 필수입니다.",
    ),
    (
        "MCP Server와 Client 구조 및 JSON-RPC 통신 흐름",
        ["AI", "MCP", "프로토콜"],
        "MCP 호스트가 도구 목록(tools/list)을 조회하고 실행(tools/call)을 요청하는 표준 인터페이스를 정리했습니다.",
        "도구 스키마 설명(description)이 명확할수록 LLM이 파라미터를 정확히 채워 넣습니다.",
    ),
    (
        "LLM API 무료 티어 Rate Limit(429) 대응과 배치 처리",
        ["AI", "API", "트러블슈팅"],
        "게시글을 1건씩 임베딩하면 RPM 한도에 금방 걸리지만, 100건씩 배치 요청으로 묶으면 호출 횟수를 크게 줄일 수 있습니다.",
        "429 응답 시 지수 백오프(exponential backoff)로 재시도하면 안정적입니다.",
    ),
]

_AUTHORS = ["민수", "지연", "현우", "서연", "태훈", "다은", "준호", "재민", "유진", "성훈", "지혜"]
_VARIATION_ANGLES = [
    ("기초 개념 정리", "핵심 동작 원리와 자주 나오는 면접 질문을 중심으로 정리해 보았습니다."),
    ("실습 트러블슈팅", "과제 구현 도중 겪었던 실수와 디버깅하면서 확인한 체크포인트 기록입니다."),
    ("성능 비교 메모", "실제 측정 환경에서 옵션을 바꿔가며 지연 시간과 메모리 사용량을 비교했습니다."),
    ("심화 학습 노트", "교재와 공식 문서를 다시 읽으며 헷갈렸던 경계 조건을 보완 정리했습니다."),
    ("스터디 Q&A 요약", "팀 스터디 시간에 나온 질문과 서로 공유한 답변을 한 글로 묶어 두었습니다."),
    ("코드 리뷰 회고", "피어 리뷰에서 받은 피드백을 반영하면서 개선한 설계 포인트를 남깁니다."),
    ("시험/발표 대비 요약", "4분 발표에서 핵심만 설명할 수 있도록 장단점과 트레이드오프를 요약했습니다."),
    ("실무 적용 관점", "로컬 토이 프로젝트와 실제 트래픽이 있는 서비스에서 고려할 차이를 정리했습니다."),
]


def build_distractor_posts(count: int) -> list[dict[str, Any]]:
    posts: list[dict[str, Any]] = []
    for i in range(count):
        base_title, tags, base_body, base_comment = _DISTRACTOR_SEEDS[i % len(_DISTRACTOR_SEEDS)]
        angle_label, angle_note = _VARIATION_ANGLES[(i // len(_DISTRACTOR_SEEDS)) % len(_VARIATION_ANGLES)]
        author = _AUTHORS[i % len(_AUTHORS)]
        commenter = _AUTHORS[(i + 3) % len(_AUTHORS)]
        posts.append(
            {
                "title": f"{base_title} ({angle_label} #{i + 1})",
                "body": f"{base_body} {angle_note} (정글 학습 아카이브 노트 {i + 1}편)",
                "author": author,
                "tags": tags,
                "created_at": f"2026-10-{(i % 28) + 1:02d}T{(9 + (i % 12)):02d}:{(i % 6) * 10:02d}:00",
                "comments": [
                    {
                        "author": commenter,
                        "body": f"{base_comment} (관련 노트 #{i + 1} 참고)",
                        "created_at": f"2026-10-{(i % 28) + 1:02d}T{(9 + (i % 12)):02d}:{(i % 6) * 10 + 5:02d}:00",
                    }
                ],
            }
        )
    return posts


def populate_db(db_path: Path, total_posts: int) -> int:
    init_db(db_path=db_path)
    seed_items = json.loads(DEFAULT_SEED_FILE.read_text(encoding="utf-8"))
    all_items = list(seed_items)
    if total_posts > len(seed_items):
        all_items.extend(build_distractor_posts(total_posts - len(seed_items)))

    for item in all_items[:total_posts]:
        post = create_post(
            title=item["title"],
            body=item["body"],
            author=item["author"],
            tags=item.get("tags", []),
            created_at=item.get("created_at"),
            db_path=db_path,
        )
        for comment in item.get("comments", []):
            create_comment(
                post_id=post["id"],
                author=comment["author"],
                body=comment["body"],
                created_at=comment.get("created_at"),
                db_path=db_path,
            )
    return min(total_posts, len(all_items))


def evaluate_mode(
    db_path: Path,
    mode: str,
    query_embeddings: dict[str, list[float]],
    top_k: int = 3,
) -> dict[str, Any]:
    in_domain = [q for q in BENCHMARK_QUERIES if q["expected_id"] is not None]
    offtopic = [q for q in BENCHMARK_QUERIES if q["expected_id"] is None]

    details: list[dict[str, Any]] = []
    total_ms = 0.0

    for item in BENCHMARK_QUERIES:
        q = item["query"]
        start = time.perf_counter()
        hits = search_chunks(
            query=q,
            top_k=top_k,
            db_path=db_path,
            mode=mode,  # type: ignore[arg-type]
            query_embedding=query_embeddings[q],
        )
        elapsed_ms = (time.perf_counter() - start) * 1000.0
        total_ms += elapsed_ms

        hit_ids = [h["post_id"] for h in hits]
        expected = item["expected_id"]
        rank = hit_ids.index(expected) + 1 if (expected is not None and expected in hit_ids) else None
        details.append(
            {
                "category": item["category"],
                "query": q,
                "expected_id": expected,
                "hit_ids": hit_ids,
                "top_score": hits[0]["score"] if hits else 0.0,
                "top_vector_score": hits[0]["vector_score"] if hits else 0.0,
                "rank": rank,
                "latency_ms": elapsed_ms,
            }
        )

    def _stats(subset: list[dict[str, Any]]) -> dict[str, float]:
        n = len(subset)
        hit1 = sum(1 for d in subset if d["rank"] == 1) / n * 100.0
        hit3 = sum(1 for d in subset if d["rank"] is not None) / n * 100.0
        mrr = sum((1.0 / d["rank"]) if d["rank"] is not None else 0.0 for d in subset) / n
        return {"hit1": hit1, "hit3": hit3, "mrr": mrr}

    in_details = [d for d in details if d["expected_id"] is not None]
    nat_details = [d for d in details if d["category"] == "natural"]
    kw_details = [d for d in details if d["category"] == "keyword"]
    off_details = [d for d in details if d["category"] == "offtopic"]

    refusal_rate = sum(1 for d in off_details if len(d["hit_ids"]) == 0) / len(offtopic) * 100.0

    return {
        "mode": mode,
        "overall": _stats(in_details),
        "natural": _stats(nat_details),
        "keyword": _stats(kw_details),
        "refusal_rate": refusal_rate,
        "avg_latency_ms": total_ms / len(BENCHMARK_QUERIES),
        "details": details,
    }


def populate_and_index_300_from_32(
    db_32_path: Path,
    db_300_path: Path,
    total_posts: int = 300,
) -> dict[str, int]:
    """Build 300-post DB reusing embeddings of the first 32 seed posts to minimize Free Tier calls."""
    from app.database import list_all_chunks, replace_post_chunks
    from app.rag import index_posts

    populate_db(db_300_path, total_posts=total_posts)

    # Copy embeddings for posts 1..32 directly from db_32_path
    seed_chunks = list_all_chunks(db_path=db_32_path)
    by_post: dict[int, list[dict[str, Any]]] = {}
    for ch in seed_chunks:
        by_post.setdefault(int(ch["post_id"]), []).append(ch)
    copied_chunks = 0
    for pid, items in by_post.items():
        copied_chunks += replace_post_chunks(
            post_id=pid,
            post_title=items[0]["post_title"],
            chunks=[i["content"] for i in items],
            embeddings=[i["embedding"] for i in items],
            db_path=db_300_path,
        )

    new_ids = list(range(len(by_post) + 1, total_posts + 1))
    print(f"[benchmark] 32개 시드 임베딩 재사용 완료. 추가 게시글 {len(new_ids)}개 임베딩 진행 중...")
    added = index_posts(new_ids, db_path=db_300_path)
    return {
        "indexed_posts": len(by_post) + added["indexed_posts"],
        "indexed_chunks": copied_chunks + added["indexed_chunks"],
    }


def run_benchmark(large_size: int = 300) -> dict[str, Any]:
    print("[benchmark] 질문 22개 임베딩 생성 중 (1회 배치 호출)...")
    query_texts = [item["query"] for item in BENCHMARK_QUERIES]
    q_vecs = embed_texts(query_texts, task_type="RETRIEVAL_QUERY")
    query_embeddings = dict(zip(query_texts, q_vecs))

    results: dict[int, dict[str, Any]] = {}
    with tempfile.TemporaryDirectory() as tmpdir:
        tmp = Path(tmpdir)

        # 1) 32개 시드 DB
        db_32 = tmp / "bench_32.db"
        populate_db(db_32, total_posts=32)
        t0 = time.perf_counter()
        idx_32 = reindex_all(db_path=db_32)
        sec_32 = time.perf_counter() - t0
        print(f"[benchmark] 32개 DB 인덱싱 완료 (chunks={idx_32['indexed_chunks']}, {sec_32:.2f}s)")
        results[32] = {
            "posts": 32,
            "chunks": idx_32["indexed_chunks"],
            "index_seconds": round(sec_32, 2),
            "vector": evaluate_mode(db_32, mode="vector", query_embeddings=query_embeddings),
            "hybrid": evaluate_mode(db_32, mode="hybrid", query_embeddings=query_embeddings),
        }

        # 2) 대규모(300개) DB
        db_large = tmp / f"bench_{large_size}.db"
        t0 = time.perf_counter()
        idx_large = populate_and_index_300_from_32(db_32, db_large, total_posts=large_size)
        sec_large = time.perf_counter() - t0
        print(
            f"[benchmark] {large_size}개 DB 인덱싱 완료 "
            f"(chunks={idx_large['indexed_chunks']}, {sec_large:.2f}s)"
        )
        results[large_size] = {
            "posts": large_size,
            "chunks": idx_large["indexed_chunks"],
            "index_seconds": round(sec_large, 2),
            "vector": evaluate_mode(db_large, mode="vector", query_embeddings=query_embeddings),
            "hybrid": evaluate_mode(db_large, mode="hybrid", query_embeddings=query_embeddings),
        }

    print("\n================ 비교 결과 요약 표 ================\n")
    print(
        "| 데이터 규모 | 검색 방식 | 전체 Hit@1 | 전체 Hit@3 | MRR | 일반 질문 Hit@1 | 약어·코드 Hit@1 | 약어·코드 Hit@3 | 무관 질문 1차 거절률 | 평균 검색 시간 |"
    )
    print("|---|---|---:|---:|---:|---:|---:|---:|---:|---:|")
    for size in (32, large_size):
        for mode_key, label in (("vector", "기존 Vector 단독"), ("hybrid", "하이브리드 (Vector+FTS5+RRF)")):
            r = results[size][mode_key]
            print(
                f"| {size}개 | {label} | "
                f"{r['overall']['hit1']:.1f}% | {r['overall']['hit3']:.1f}% | {r['overall']['mrr']:.3f} | "
                f"{r['natural']['hit1']:.1f}% | {r['keyword']['hit1']:.1f}% | {r['keyword']['hit3']:.1f}% | "
                f"{r['refusal_rate']:.1f}% | {r['avg_latency_ms']:.2f}ms |"
            )

    print("\n================ 차이가 발생한 질문 상세 ================\n")
    for size in (32, large_size):
        print(f"--- [{size}개 게시글] ---")
        v_map = {d["query"]: d for d in results[size]["vector"]["details"]}
        h_map = {d["query"]: d for d in results[size]["hybrid"]["details"]}
        diff_count = 0
        for item in BENCHMARK_QUERIES:
            q = item["query"]
            vd, hd = v_map[q], h_map[q]
            if vd["rank"] != hd["rank"] or vd["hit_ids"] != hd["hit_ids"]:
                diff_count += 1
                print(
                    f"  [{item['category']}] \"{q}\" (정답=#{item['expected_id']})\n"
                    f"    Vector: rank={vd['rank']} hits={vd['hit_ids']} (top_v={vd['top_vector_score']})\n"
                    f"    Hybrid: rank={hd['rank']} hits={hd['hit_ids']} (top_v={hd['top_vector_score']}, rrf={hd['top_score']})"
                )
        if diff_count == 0:
            print("  (차이 없음)")

    return results


if __name__ == "__main__":
    run_benchmark()
