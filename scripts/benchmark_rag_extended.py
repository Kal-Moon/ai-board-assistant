"""
Extended RAG benchmark suite:
  - Experiment A (Accuracy under Hard Negatives):
      32 seed posts vs 132 topic-dense Hard Negative posts using REAL Gemini embeddings
      (`gemini-embedding-001`, 768-dim). Measures Hit@1, Hit@3, MRR, and off-topic refusal.
  - Experiment B (Scale & Latency at 32 / 300 / 1,000 / 3,000 / 5,000 posts):
      Measures real SQLite retrieval latency (FTS5 inverted index vs Pure Python Vector
      linear scan vs Hybrid RRF) and SQLite DB file size without burning API quota.

Usage:
    python scripts/benchmark_rag_extended.py
"""

import json
import math
import random
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app.database import (
    create_comment,
    create_post,
    ensure_fts_synced,
    init_db,
    list_all_chunks,
    replace_post_chunks,
    search_fts_trigram,
)
from app.rag import embed_texts, extract_query_terms, index_posts, reindex_all, search_chunks
from app.seed import DEFAULT_SEED_FILE
from scripts.benchmark_rag import BENCHMARK_QUERIES, build_distractor_posts, populate_db

# 100 realistic Hard Negative posts that share the EXACT same domain, vocabulary, and style
# as the 32 seed posts, differing only in the specific register / status code / flag / PRAGMA / command.
HARD_NEGATIVE_POSTS: list[dict[str, Any]] = [
    # --- OS / Registers / Context Switch / Scheduling / Deadlock (near #1, #2, #3, #4, #5, #17) ---
    {
        "title": "멀티프로세스 vs 멀티스레드 컨텍스트 스위칭 시 PCB와 TCB 저장 항목 비교",
        "body": "운영체제가 컨텍스트 스위칭할 때 PCB와 TCB에 저장하는 레지스터(EIP, ESP, EFLAGS)와 스케줄링 상태 정보를 비교해 봤습니다.",
        "author": "민수",
        "tags": ["OS", "프로세스", "스레드", "컨텍스트스위칭"],
        "comments": [{"author": "현우", "body": "TCB는 스레드별 스택 포인터(ESP)와 프로그램 카운터(EIP), 범용 레지스터만 따로 보관합니다."}],
    },
    {
        "title": "x86 보호 모드 전환 시 CR0 레지스터와 세그먼테이션 설정 정리",
        "body": "부트로더에서 리얼 모드에서 32비트 보호 모드로 전환할 때 CR0 레지스터의 PE 비트를 켜고 GDT를 로드하는 과정을 정리했습니다.",
        "author": "태훈",
        "tags": ["OS", "레지스터", "CS"],
        "comments": [{"author": "준호", "body": "CR0의 PG 비트를 활성화해야 페이징 기능이 켜집니다."}],
    },
    {
        "title": "가상 메모리 페이징에서 MMU와 다단계 페이지 테이블 주소 변환 과정",
        "body": "가상 주소가 페이지 디렉터리와 페이지 테이블을 거쳐 물리 프레임 번호로 변환되는 비트 분할 구조를 정리했습니다.",
        "author": "다은",
        "tags": ["OS", "가상메모리", "페이징"],
        "comments": [{"author": "서연", "body": "2단계 페이지 테이블을 쓰면 사용하지 않는 영역의 테이블 메모리를 아낄 수 있습니다."}],
    },
    {
        "title": "스래싱(Thrashing) 발생 원인과 Working Set 모델 해결 전략",
        "body": "멀티프로그래밍 정도가 과도해지면 페이지 폴트가 폭증하면서 CPU 이용률이 급감하는 스래싱 현상을 정리했습니다.",
        "author": "지연",
        "tags": ["OS", "가상메모리", "페이징"],
        "comments": [{"author": "민수", "body": "프로세스가 자주 접근하는 페이지 집합(Working Set)만큼 물리 프레임을 보장해 주어야 합니다."}],
    },
    {
        "title": "교착 상태(Deadlock) 회피 알고리즘: 은행원 알고리즘(Banker's Algorithm)",
        "body": "교착 상태 예방 대신 자원 할당 전 안전 상태(Safe State)를 검사하는 은행원 알고리즘의 Need 행렬 계산을 정리했습니다.",
        "author": "재민",
        "tags": ["OS", "데드락", "동기화"],
        "comments": [{"author": "태훈", "body": "매 자원 요청마다 안전 시퀀스를 탐색해야 해서 실무 OS에서는 오버헤드가 큽니다."}],
    },
    {
        "title": "교착 상태(Deadlock) 예방 중 점유와 대기(Hold and Wait) 조건 깨기",
        "body": "프로세스가 실행 전에 필요한 모든 자원을 한꺼번에 요청하도록 강제해 점유와 대기 조건을 없애는 방식의 장단점입니다.",
        "author": "유진",
        "tags": ["OS", "데드락", "동기화"],
        "comments": [{"author": "현우", "body": "자원 활용률이 떨어지고 기아(Starvation) 현상이 발생할 수 있는 단점이 있습니다."}],
    },
    {
        "title": "교착 상태(Deadlock) 탐지와 복구: 자원 할당 그래프(RAG) 사이클 검사",
        "body": "단일 인스턴스 자원에서 자원 할당 그래프에 사이클이 생기면 데드락으로 탐지하고 프로세스 종료나 선점으로 복구합니다.",
        "author": "성훈",
        "tags": ["OS", "데드락", "그래프"],
        "comments": [{"author": "지혜", "body": "복구 시 희생자(Victim) 프로세스를 고를 때 우선순위와 진행률을 고려합니다."}],
    },
    {
        "title": "PintOS MLFQS 스케줄러에서 nice, recent_cpu, load_avg 고정소수점 계산",
        "body": "PintOS Advanced Scheduler 구현 시 커널에서 부동소수점을 쓸 수 없어 17.14 고정소수점 연산 매크로를 구현했습니다.",
        "author": "지연",
        "tags": ["OS", "PintOS", "스케줄링"],
        "comments": [{"author": "준호", "body": "매 4틱마다 priority를 재계산하고 매 1초마다 load_avg와 recent_cpu를 갱신해야 합니다."}],
    },
    {
        "title": "PintOS 세마포어(sema_down, sema_up)와 조건 변수(cond_wait) 구현 정리",
        "body": "PintOS에서 락과 조건 변수 대기 리스트(waiters)를 우선순위 순으로 정렬해 높은 스레드가 먼저 깨어나도록 수정했습니다.",
        "author": "현우",
        "tags": ["OS", "PintOS", "동기화"],
        "comments": [{"author": "다은", "body": "cond_signal 호출 시 waiters 안의 세마포어 대기 스레드 우선순위를 비교해야 합니다."}],
    },
    {
        "title": "PintOS 스레드 전환 시 thread_yield와 ready_list 정렬 순서 주의점",
        "body": "현재 실행 중인 스레드보다 높은 우선순위 스레드가 ready_list에 들어오면 즉시 선점(preemption)하도록 구현했습니다.",
        "author": "민수",
        "tags": ["OS", "PintOS", "스레드"],
        "comments": [{"author": "서연", "body": "인터럽트 컨텍스트 안에서는 thread_yield 대신 intr_yield_on_return을 써야 합니다."}],
    },
    # --- Network / HTTP Status Codes / Sockets (near #6, #7, #8, #31) ---
    {
        "title": "REST API 상태 코드 400 Bad Request vs 401 Unauthorized vs 403 Forbidden",
        "body": "API 응답 설계에서 잘못된 요청 문법은 400, 인증 누락은 401, 인증은 되었으나 권한 부족은 403으로 구분하는 기준입니다.",
        "author": "지연",
        "tags": ["백엔드", "REST", "API"],
        "comments": [{"author": "재민", "body": "토큰이 만료되었을 때는 403이 아니라 401을 내려줘야 클라이언트가 재발급 흐름을 탑니다."}],
    },
    {
        "title": "REST API 상태 코드 409 Conflict와 415 Unsupported Media Type 활용",
        "body": "이메일 중복 가입처럼 리소스 상태 충돌에는 409, Content-Type 헤더가 application/json이 아닐 때는 415를 반환합니다.",
        "author": "서연",
        "tags": ["백엔드", "REST", "API"],
        "comments": [{"author": "민수", "body": "낙관적 락 버전 충돌 처리에도 409 Conflict가 표준적으로 쓰입니다."}],
    },
    {
        "title": "REST API 상태 코드 429 Too Many Requests와 503 Service Unavailable",
        "body": "외부 API 호출 한도를 초과했을 때 429와 Retry-After 헤더를 처리하고, 업스트림 장애 시 502/503을 구분해 반환합니다.",
        "author": "태훈",
        "tags": ["백엔드", "REST", "API"],
        "comments": [{"author": "유진", "body": "클라이언트는 429와 503에 대해 지수 백오프로 재시도하도록 설계하면 안정적입니다."}],
    },
    {
        "title": "REST API 상태 코드 200 OK vs 201 Created vs 204 No Content 선택 기준",
        "body": "조회와 수정은 200, 신규 리소스 생성은 201, 삭제 성공 후 응답 바디가 없을 때는 204를 내려주는 규칙을 정리했습니다.",
        "author": "다은",
        "tags": ["백엔드", "REST", "API"],
        "comments": [{"author": "성훈", "body": "204 응답에는 본문을 넣지 않아야 fetch().json() 파싱 에러를 피할 수 있습니다."}],
    },
    {
        "title": "REST API 상태 코드 301 Moved Permanently vs 302 Found 리다이렉션",
        "body": "영구 이동(301)은 브라우저가 캐시하고, 임시 이동(302)과 메서드 유지(307/308)의 차이를 정리했습니다.",
        "author": "준호",
        "tags": ["네트워크", "HTTP", "REST"],
        "comments": [{"author": "지혜", "body": "POST 요청을 그대로 유지하며 리다이렉트하려면 307 또는 308을 써야 합니다."}],
    },
    {
        "title": "C언어 소켓 프로그래밍에서 bind와 setsockopt SO_REUSEADDR 옵션 정리",
        "body": "Tiny 웹 서버를 재시작할 때 Address already in use 에러를 막기 위해 SO_REUSEADDR 소켓 옵션을 설정하는 이유입니다.",
        "author": "성훈",
        "tags": ["네트워크", "소켓", "C언어"],
        "comments": [{"author": "현우", "body": "이전 연결이 TIME_WAIT 상태에 남아 있어도 같은 포트를 즉시 재바인딩할 수 있게 해줍니다."}],
    },
    {
        "title": "C언어 소켓 프로그래밍에서 socket, bind, accept, recv/send 전체 흐름",
        "body": "TCP 에코 서버를 구현할 때 서버 소켓 파일 디스크립터와 클라이언트 연결 소켓(connfd)을 분리해 관리하는 구조입니다.",
        "author": "유진",
        "tags": ["네트워크", "소켓", "C언어"],
        "comments": [{"author": "민수", "body": "accept()는 새 연결마다 별도의 connfd를 반환하므로 작업 후 반드시 close(connfd) 해야 합니다."}],
    },
    {
        "title": "TCP Keep-Alive와 Nagle 알고리즘(TCP_NODELAY) 소켓 성능 튜닝",
        "body": "작은 패킷을 묶어 보내는 Nagle 알고리즘 때문에 실시간 요청 지연이 생길 때 TCP_NODELAY를 켜는 사례를 정리했습니다.",
        "author": "재민",
        "tags": ["네트워크", "TCP", "소켓"],
        "comments": [{"author": "태훈", "body": "Delayed ACK와 Nagle이 겹치면 40ms 이상 지연이 발생할 수 있습니다."}],
    },
    {
        "title": "TLS 1.3 핸드셰이크가 TLS 1.2보다 1-RTT 빠른 이유",
        "body": "TLS 1.3에서는 키 교환 파라미터를 첫 ClientHello에 함께 실어 보내 왕복 횟수를 줄이고 취약한 암호 스위트를 제거했습니다.",
        "author": "준호",
        "tags": ["네트워크", "HTTPS", "보안"],
        "comments": [{"author": "다은", "body": "세션 재개 시에는 0-RTT도 지원하지만 리플레이 공격 주의가 필요합니다."}],
    },
    # --- Algorithms / Graph / Topological Sort / RB-Tree / Binary Search (near #9~#14) ---
    {
        "title": "DFS 기반 위상 정렬과 후위 순회(Post-order) 역순 출력 비교",
        "body": "재귀 DFS에서 자식 노드 방문을 모두 마친 뒤 스택에 넣고 마지막에 뒤집으면 위상 정렬 순서를 얻을 수 있습니다.",
        "author": "지혜",
        "tags": ["알고리즘", "위상정렬", "그래프"],
        "comments": [{"author": "재민", "body": "DFS 방식에서는 방문 중(visiting) 상태 노드를 다시 만나면 사이클이 존재합니다."}],
    },
    {
        "title": "방향 그래프 사이클 판별: 3-Color DFS(White, Gray, Black) 구현",
        "body": "유향 그래프에서 Back Edge를 탐지하기 위해 미방문(0), 탐색중(1), 완료(2) 3가지 상태로 사이클을 찾는 코드입니다.",
        "author": "민수",
        "tags": ["알고리즘", "그래프", "DFS"],
        "comments": [{"author": "유진", "body": "무향 그래프에서는 부모 노드 예외 처리만 해주면 단순 visited 배열로도 사이클을 찾을 수 있습니다."}],
    },
    {
        "title": "강한 연결 요소(SCC): 코사라주(Kosaraju)와 타잔(Tarjan) 알고리즘",
        "body": "방향 그래프를 사이클 단위로 묶어 DAG로 압축하는 SCC 알고리즘과 위상 정렬 연계 활용법을 정리했습니다.",
        "author": "태훈",
        "tags": ["알고리즘", "그래프", "위상정렬"],
        "comments": [{"author": "성훈", "body": "타잔 알고리즘은 DFS 한 번으로 끝나고 스택과 low-link 값을 활용합니다."}],
    },
    {
        "title": "레드블랙 트리(RB-Tree) 삽입 연산 시 Recoloring과 Rotation 3가지 케이스",
        "body": "RB-Tree 삽입 후 부모와 삼촌 노드가 모두 RED면 Recoloring, 삼촌이 BLACK이면 회전으로 Double Red를 해소합니다.",
        "author": "다은",
        "tags": ["알고리즘", "자료구조", "RB트리"],
        "comments": [{"author": "준호", "body": "루트 노드는 항상 BLACK으로 유지해야 2번 속성이 깨지지 않습니다."}],
    },
    {
        "title": "AVL 트리 vs 레드블랙 트리(RB-Tree) 회전 횟수와 검색 성능 비교",
        "body": "AVL 트리는 높이 균형이 더 엄격해 조회가 빠르고, RB-Tree는 삽입/삭제 시 회전 횟수가 적어 C++ map 등에 쓰입니다.",
        "author": "서연",
        "tags": ["알고리즘", "자료구조", "RB트리"],
        "comments": [{"author": "지연", "body": "삽입·삭제가 잦은 환경에서는 RB-Tree가 평균적으로 유리합니다."}],
    },
    {
        "title": "파이썬 bisect_left와 bisect_right로 lower_bound / upper_bound 구현",
        "body": "정렬된 리스트에서 특정 값의 개수나 삽입 위치를 O(log N)에 찾을 때 표준 라이브러리 bisect 모듈을 쓰는 법입니다.",
        "author": "유진",
        "tags": ["알고리즘", "이분탐색", "파이썬"],
        "comments": [{"author": "지혜", "body": "bisect_right(arr, x) - bisect_left(arr, x)로 값 x의 등장 횟수를 바로 구할 수 있습니다."}],
    },
    {
        "title": "0-1 BFS(덱 활용)로 가중치가 0과 1뿐인 최단 경로 O(V+E)에 풀기",
        "body": "가중치 0 간선은 deque 앞쪽(appendleft), 가중치 1 간선은 뒤쪽(append)에 넣으면 다익스트라보다 빠르게 풀립니다.",
        "author": "재민",
        "tags": ["알고리즘", "BFS", "그래프"],
        "comments": [{"author": "민수", "body": "우선순위 큐의 log V 오버헤드를 없앨 수 있어 미로 벽 부수기 문제에 유용합니다."}],
    },
    # --- C / Malloc Lab / GDB (near #15, #16, #18) ---
    {
        "title": "Malloc Lab에서 Segregated Free List(분리 가용 리스트) 크기 클래스 설계",
        "body": "블록 크기를 2의 거듭제곱 구간으로 나눠 여러 가용 리스트 배열을 두면 First Fit 탐색 속도와 공간 활용도가 모두 올라갑니다.",
        "author": "성훈",
        "tags": ["C언어", "MallocLab", "메모리"],
        "comments": [{"author": "태훈", "body": "정글 Malloc Lab에서 95점 이상 노릴 때 Segregated List + Best Fit 조합이 효과적이었습니다."}],
    },
    {
        "title": "Malloc Lab 배치 정책 비교: First Fit vs Next Fit vs Best Fit",
        "body": "Implicit Free List에서 Next Fit으로 rover 포인터만 바꿔도 throughput 점수가 크게 개선되는 원리를 실험했습니다.",
        "author": "다은",
        "tags": ["C언어", "MallocLab", "메모리"],
        "comments": [{"author": "현우", "body": "Coalescing 시 rover가 병합된 블록 내부를 가리키지 않도록 갱신하는 버그를 조심해야 합니다."}],
    },
    {
        "title": "Malloc Lab realloc 최적화: 제자리 확장(in-place)과 다음 가용 블록 병합",
        "body": "realloc 호출 시 무조건 새 malloc과 memcpy를 하지 않고 인접 가용 블록을 흡수하면 메모리 효율이 높아집니다.",
        "author": "준호",
        "tags": ["C언어", "MallocLab", "메모리"],
        "comments": [{"author": "성훈", "body": "에필로그 바로 앞 블록이라면 mem_sbrk로 힙만 살짝 늘려 복사를 완전히 피할 수 있습니다."}],
    },
    {
        "title": "GDB 브레이크포인트(break), 조건부 중단점, watchpoint 활용법",
        "body": "특정 변수 값이 바뀔 때 자동으로 멈추는 watch 명령어와 반복문 i==100 조건부 브레이크포인트 설정 방법입니다.",
        "author": "지혜",
        "tags": ["디버깅", "GDB", "C언어"],
        "comments": [{"author": "민수", "body": "info breakpoints로 번호를 확인하고 delete N으로 불필요한 중단점을 지울 수 있습니다."}],
    },
    {
        "title": "GDB 단계별 실행 명령어: step(s), next(n), finish, continue(c) 차이",
        "body": "함수 내부로 진입하는 step과 함수를 한 번에 건너뛰는 next, 현재 함수를 빠져나오는 finish 명령어 비교 정리입니다.",
        "author": "현우",
        "tags": ["디버깅", "GDB", "C언어"],
        "comments": [{"author": "유진", "body": "엔터만 누르면 직전 명령어(next 등)를 반복 실행해 줘서 편합니다."}],
    },
    {
        "title": "GDB 메모리 덤프(x 명령어)와 레지스터 확인(info registers) 팁",
        "body": "포인터가 가리키는 실제 메모리 바이트를 x/16xb addr 형식으로 확인하고, info locals로 지역 변수를 한눈에 봅니다.",
        "author": "태훈",
        "tags": ["디버깅", "GDB", "C언어"],
        "comments": [{"author": "성훈", "body": "tui enable을 입력하면 소스 코드와 명령어 창을 분할해서 볼 수 있습니다."}],
    },
    {
        "title": "C언어 포인터와 배열의 차이: sizeof 연산자와 배열 붕괴(Decay)",
        "body": "함수 매개변수로 배열을 넘기면 첫 원소 포인터로 붕괴되어 sizeof가 8바이트로 나오는 이유를 정리했습니다.",
        "author": "유진",
        "tags": ["C언어", "포인터", "메모리"],
        "comments": [{"author": "지연", "body": "그래서 C 함수에 배열을 넘길 때는 항상 배열 길이(size_t len)를 함께 전달해야 합니다."}],
    },
    # --- Docker CLI Flags (near #19) ---
    {
        "title": "Docker 컨테이너 실행 시 환경 변수(-e, --env-file)와 백그라운드(-d, --rm)",
        "body": "docker run -d --rm --env-file .env 옵션으로 컨테이너를 백그라운드 실행하고 종료 시 자동 삭제하는 방법입니다.",
        "author": "현우",
        "tags": ["Docker", "인프라"],
        "comments": [{"author": "재민", "body": "로그를 실시간으로 보려면 docker logs -f 컨테이너이름을 사용합니다."}],
    },
    {
        "title": "Docker 네트워크(--network) 브리지 vs 호스트 모드 통신 방식 비교",
        "body": "사용자 정의 bridge 네트워크에 두 컨테이너를 연결하면 컨테이너 이름으로 DNS 조회가 자동으로 동작합니다.",
        "author": "성훈",
        "tags": ["Docker", "인프라", "네트워크"],
        "comments": [{"author": "민수", "body": "기본 bridge 네트워크에서는 --link 없이 컨테이너 이름 해석이 안 됩니다."}],
    },
    {
        "title": "Docker 컨테이너 리소스 제한(--cpus, --memory)과 OOMKilled 원인 분석",
        "body": "컨테이너가 호스트 메모리를 전부 점유하지 않도록 --memory 512m 옵션을 걸고 docker stats로 모니터링하는 법입니다.",
        "author": "다은",
        "tags": ["Docker", "인프라", "트러블슈팅"],
        "comments": [{"author": "서연", "body": "Exit Code 137이 뜨면 대부분 OOM(Out Of Memory)으로 강제 종료된 것입니다."}],
    },
    {
        "title": "Docker 볼륨 종류 비교: Named Volume vs Bind Mount vs tmpfs",
        "body": "개발 중 코드 실시간 반영에는 Bind Mount가 편하고, DB 영속 데이터 관리에는 Docker가 관리하는 Named Volume이 안전합니다.",
        "author": "준호",
        "tags": ["Docker", "인프라", "DB"],
        "comments": [{"author": "태훈", "body": "docker volume ls와 docker volume prune으로 미사용 볼륨을 정리할 수 있습니다."}],
    },
    {
        "title": "Docker exec -it으로 실행 중인 컨테이너 셸 접속 및 디버깅",
        "body": "실행 중인 컨테이너 내부 파일이나 프로세스를 확인할 때 docker exec -it container_name /bin/bash를 사용합니다.",
        "author": "지혜",
        "tags": ["Docker", "인프라", "디버깅"],
        "comments": [{"author": "유진", "body": "alpine 이미지에는 bash가 없어서 /bin/sh로 접속해야 합니다."}],
    },
    # --- SQLite PRAGMAs / Locking / Performance (near #28) ---
    {
        "title": "SQLite PRAGMA busy_timeout과 트랜잭션 BEGIN IMMEDIATE 동시성 제어",
        "body": "여러 스레드가 동시에 SQLite에 쓰기를 시도할 때 busy_timeout=5000과 BEGIN IMMEDIATE로 락 충돌을 줄이는 방법입니다.",
        "author": "성훈",
        "tags": ["DB", "SQLite", "트러블슈팅"],
        "comments": [{"author": "유진", "body": "쓰기 트랜잭션은 최대한 짧게 유지하고 커넥션을 바로 닫는 것이 중요합니다."}],
    },
    {
        "title": "SQLite PRAGMA synchronous(OFF, NORMAL, FULL) 내구성과 쓰기 속도 비교",
        "body": "fsync 호출 빈도를 결정하는 synchronous 옵션에 따라 대량 INSERT 성능과 정전 시 데이터 안전성이 어떻게 달라지는지 정리했습니다.",
        "author": "재민",
        "tags": ["DB", "SQLite", "성능"],
        "comments": [{"author": "지연", "body": "일반적으로 NORMAL 설정이 속도와 안전성의 균형이 가장 좋습니다."}],
    },
    {
        "title": "SQLite PRAGMA cache_size와 temp_store 메모리 튜닝 기록",
        "body": "읽기 조회가 많은 로컬 SQLite DB에서 페이지 캐시 크기를 늘리고 임시 테이블을 메모리에 두어 조회 속도를 개선했습니다.",
        "author": "민수",
        "tags": ["DB", "SQLite", "성능"],
        "comments": [{"author": "현우", "body": "음수 값(예: -64000)으로 지정하면 64MB 단위로 캐시 크기를 설정할 수 있습니다."}],
    },
    {
        "title": "SQLite VACUUM과 ANALYZE로 DB 파일 단편화 정리 및 쿼리 플래너 최적화",
        "body": "대량 삭제 후에도 줄어들지 않는 SQLite 파일 크기를 VACUUM으로 회수하고 ANALYZE로 통계 정보를 갱신했습니다.",
        "author": "다은",
        "tags": ["DB", "SQLite", "DB"],
        "comments": [{"author": "태훈", "body": "VACUUM 실행 중에는 DB 전체가 잠기므로 점검 시간에 수행해야 합니다."}],
    },
    {
        "title": "SQLite row_factory = sqlite3.Row로 컬럼명 기반 딕셔너리 조회하기",
        "body": "튜플 인덱스(row[0]) 대신 row['title']처럼 가독성 있게 SQLite 쿼리 결과를 다루는 파이썬 패턴입니다.",
        "author": "서연",
        "tags": ["DB", "SQLite", "파이썬"],
        "comments": [{"author": "지혜", "body": "dict(row)로 바로 변환할 수 있어 FastAPI Pydantic 응답 모델과 궁합이 좋습니다."}],
    },
    {
        "title": "SQLite FTS5 전문 검색 가상 테이블과 BM25 랭킹 점수 이해",
        "body": "SQLite에 기본 내장된 FTS5 확장으로 LIKE '%keyword%' 풀스캔 대신 역색인 기반 BM25 검색을 구현하는 방법입니다.",
        "author": "태훈",
        "tags": ["DB", "SQLite", "검색"],
        "comments": [{"author": "서연", "body": "SQLite FTS5의 bm25() 값은 더 관련 있을수록 더 작은 음수 값을 반환하므로 ASC 정렬해야 합니다."}],
    },
    # --- RAG / MCP / Agent / FastAPI (near #20~#27, #32) ---
    {
        "title": "RAG 검색 품질 평가 지표: Hit@K, Recall@K, MRR, NDCG 정리",
        "body": "검색기 개선 전후를 감으로 평가하지 않고 정답 문서 순위 기반의 Hit@1, Hit@3, MRR 지표로 정량 비교하는 방법입니다.",
        "author": "서연",
        "tags": ["AI", "RAG", "실험"],
        "comments": [{"author": "민수", "body": "MRR은 정답이 1위면 1.0, 2위면 0.5, 3위면 0.333으로 가중치를 줘서 순위 개선을 민감하게 보여줍니다."}],
    },
    {
        "title": "RAG에서 Query Rewriting(질문 재작성)으로 멀티턴 대명사 해결하기",
        "body": "사용자가 '그거 비용이 왜 커?'처럼 이전 맥락에 의존해 질문할 때 독립적인 검색 쿼리로 재작성하는 기법입니다.",
        "author": "지연",
        "tags": ["AI", "RAG", "프롬프트"],
        "comments": [{"author": "준호", "body": "재작성 단계가 LLM 호출을 1회 추가하므로 지연 시간 트레이드오프를 고려해야 합니다."}],
    },
    {
        "title": "RAG에서 Context Window 크기와 Top-k 증가 시 Lost in the Middle 현상",
        "body": "Top-k를 무조건 10~20으로 늘리면 관련 없는 문서가 중간에 섞여 오히려 LLM 답변 정확도가 떨어지고 토큰 비용만 증가합니다.",
        "author": "태훈",
        "tags": ["AI", "RAG", "실험"],
        "comments": [{"author": "다은", "body": "소규모 게시판에서는 Top-k 3~5개가 정확도와 비용 면에서 가장 균형이 좋았습니다."}],
    },
    {
        "title": "Agent의 ReAct(Reasoning + Acting) 패턴과 Tool Calling 루프 설계",
        "body": "Thought → Action(Tool 호출) → Observation(결과 확인) 사이클을 반복하며 단계적으로 문제를 해결하는 Agent 구조입니다.",
        "author": "지혜",
        "tags": ["AI", "Agent", "MCP"],
        "comments": [{"author": "현우", "body": "각 스텝의 사고 과정과 Tool 입출력을 JSON 로그로 남겨두면 디버깅이 훨씬 수월합니다."}],
    },
    {
        "title": "MCP Tool 스키마 설계 시 파라미터 타입 검증과 필수/선택 필드 구분",
        "body": "LLM이 Tool을 잘못 호출하지 않도록 JSON Schema에 description, enum, 최소/최대 길이 제약을 명확히 작성하는 팁입니다.",
        "author": "현우",
        "tags": ["AI", "MCP", "Tool"],
        "comments": [{"author": "지연", "body": "Pydantic 모델에서 model_json_schema()를 뽑아 쓰면 검증과 스키마 정의를 한곳에서 관리할 수 있습니다."}],
    },
    {
        "title": "FastAPI CORS, 예외 핸들러, HTTPException 상태 코드 분기 패턴",
        "body": "외부 LLM API 설정 누락은 503, 업스트림 호출 실패는 502, 없는 리소스는 404로 일관되게 내려주는 FastAPI 에러 처리 패턴입니다.",
        "author": "재민",
        "tags": ["백엔드", "FastAPI", "API"],
        "comments": [{"author": "성훈", "body": "프론트엔드에서 detail 메시지를 그대로 사용자에게 보여주면 디버깅과 UX가 모두 좋아집니다."}],
    },
]


def _make_dense_corpus(extra_count: int = 100) -> list[dict[str, Any]]:
    """Build hard-negative dense posts (50 unique hard negatives + 50 dense variations)."""
    items: list[dict[str, Any]] = []
    for i in range(extra_count):
        base = HARD_NEGATIVE_POSTS[i % len(HARD_NEGATIVE_POSTS)]
        round_idx = i // len(HARD_NEGATIVE_POSTS)
        suffix = "" if round_idx == 0 else f" (심화 정리 #{round_idx + 1})"
        items.append(
            {
                "title": f"{base['title']}{suffix}",
                "body": base["body"] + ("" if round_idx == 0 else " 추가 실습 중 확인한 비교 사례와 주의사항을 함께 기록했습니다."),
                "author": base["author"],
                "tags": list(base["tags"]),
                "created_at": f"2026-10-{(i % 28) + 1:02d}T{(9 + (i % 12)):02d}:00:00",
                "comments": [
                    {
                        "author": c["author"],
                        "body": c["body"],
                        "created_at": f"2026-10-{(i % 28) + 1:02d}T{(9 + (i % 12)):02d}:20:00",
                    }
                    for c in base["comments"]
                ],
            }
        )
    return items


def populate_hard_negative_db(db_32_path: Path, db_dense_path: Path, extra_count: int = 100) -> int:
    """Create 32 seed posts + extra_count hard negatives, reusing the 32 seed embeddings."""
    init_db(db_path=db_dense_path)
    seed_items = json.loads(DEFAULT_SEED_FILE.read_text(encoding="utf-8"))
    dense_items = _make_dense_corpus(extra_count=extra_count)

    for item in seed_items + dense_items:
        post = create_post(
            title=item["title"],
            body=item["body"],
            author=item["author"],
            tags=item.get("tags", []),
            created_at=item.get("created_at"),
            db_path=db_dense_path,
        )
        for comment in item.get("comments", []):
            create_comment(
                post_id=post["id"],
                author=comment["author"],
                body=comment["body"],
                created_at=comment.get("created_at"),
                db_path=db_dense_path,
            )

    # Reuse embeddings for posts 1..32
    seed_chunks = list_all_chunks(db_path=db_32_path)
    by_post: dict[int, list[dict[str, Any]]] = {}
    for ch in seed_chunks:
        by_post.setdefault(int(ch["post_id"]), []).append(ch)
    for pid, items in by_post.items():
        replace_post_chunks(
            post_id=pid,
            post_title=items[0]["post_title"],
            chunks=[i["content"] for i in items],
            embeddings=[i["embedding"] for i in items],
            db_path=db_dense_path,
        )

    total = len(seed_items) + len(dense_items)
    new_ids = list(range(len(seed_items) + 1, total + 1))
    print(f"[Exp A] Hard Negative {len(new_ids)}개 실제 Gemini 임베딩 생성 중...")
    index_posts(new_ids, db_path=db_dense_path)
    return total


def evaluate_accuracy(
    db_path: Path,
    mode: str,
    query_embeddings: dict[str, list[float]],
    top_k: int = 3,
) -> dict[str, Any]:
    details: list[dict[str, Any]] = []
    total_ms = 0.0

    for item in BENCHMARK_QUERIES:
        q = item["query"]
        t0 = time.perf_counter()
        hits = search_chunks(
            query=q,
            top_k=top_k,
            db_path=db_path,
            mode=mode,  # type: ignore[arg-type]
            query_embedding=query_embeddings[q],
        )
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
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
                "rank": rank,
                "top_score": hits[0]["score"] if hits else 0.0,
                "top_v": hits[0]["vector_score"] if hits else 0.0,
            }
        )

    def _stats(subset: list[dict[str, Any]]) -> dict[str, float]:
        n = len(subset)
        return {
            "hit1": sum(1 for d in subset if d["rank"] == 1) / n * 100.0,
            "hit3": sum(1 for d in subset if d["rank"] is not None) / n * 100.0,
            "mrr": sum((1.0 / d["rank"]) if d["rank"] is not None else 0.0 for d in subset) / n,
        }

    in_d = [d for d in details if d["expected_id"] is not None]
    nat_d = [d for d in details if d["category"] == "natural"]
    kw_d = [d for d in details if d["category"] == "keyword"]
    off_d = [d for d in details if d["category"] == "offtopic"]
    refusal = sum(1 for d in off_d if len(d["hit_ids"]) == 0) / len(off_d) * 100.0

    return {
        "overall": _stats(in_d),
        "natural": _stats(nat_d),
        "keyword": _stats(kw_d),
        "refusal": refusal,
        "avg_ms": total_ms / len(BENCHMARK_QUERIES),
        "details": details,
    }


def _perturb_vector(base: list[float], rng: random.Random, noise_scale: float = 0.04) -> list[float]:
    vec = [v + rng.uniform(-noise_scale, noise_scale) for v in base]
    norm = math.sqrt(sum(x * x for x in vec)) or 1.0
    return [x / norm for x in vec]


def run_scale_latency_experiment(
    db_32_path: Path,
    query_embeddings: dict[str, list[float]],
    sizes: tuple[int, ...] = (32, 300, 1000, 3000, 5000),
) -> list[dict[str, Any]]:
    """
    Experiment B: Build real SQLite DBs (post_chunks + post_chunks_fts) at 32..5,000 posts
    using real 768-dim normalized vectors and measure pure local retrieval latency & DB size.
    """
    seed_chunks = list_all_chunks(db_path=db_32_path)
    seed_vectors = [c["embedding"] for c in seed_chunks]
    seed_items = json.loads(DEFAULT_SEED_FILE.read_text(encoding="utf-8"))
    rng = random.Random(42)

    test_queries = [q["query"] for q in BENCHMARK_QUERIES if q["expected_id"] is not None]
    rows: list[dict[str, Any]] = []

    with tempfile.TemporaryDirectory() as tmpdir:
        tmp = Path(tmpdir)
        for size in sizes:
            db_path = tmp / f"scale_{size}.db"
            init_db(db_path=db_path)

            # Fast bulk insert posts + chunks + FTS5 using a single transaction per DB
            extra_needed = max(0, size - len(seed_items))
            extra_posts = build_distractor_posts(extra_needed) if extra_needed else []
            all_posts = (seed_items + extra_posts)[:size]

            from app.database import get_connection

            with get_connection(db_path) as conn:
                for idx, item in enumerate(all_posts, start=1):
                    conn.execute(
                        "INSERT INTO posts (id, title, body, author, created_at) VALUES (?, ?, ?, ?, ?)",
                        (idx, item["title"], item["body"], item["author"], item.get("created_at", "2026-12-01T00:00:00")),
                    )
                    content = f"제목: {item['title']}\n태그: {', '.join(item.get('tags', []))}\n본문:\n{item['body']}"
                    if item.get("comments"):
                        content += "\n댓글:\n" + "\n".join(f"- {c['author']}: {c['body']}" for c in item["comments"])
                    vec = seed_vectors[idx - 1] if idx <= len(seed_vectors) else _perturb_vector(seed_vectors[idx % len(seed_vectors)], rng)
                    cur = conn.execute(
                        """
                        INSERT INTO post_chunks (post_id, post_title, chunk_index, content, embedding, updated_at)
                        VALUES (?, ?, 0, ?, ?, '2026-12-12T00:00:00')
                        """,
                        (idx, item["title"], content, json.dumps(vec)),
                    )
                    cid = int(cur.lastrowid)
                    conn.execute(
                        "INSERT INTO post_chunks_fts (chunk_id, post_id, post_title, content) VALUES (?, ?, ?, ?)",
                        (cid, idx, item["title"], content),
                    )
            ensure_fts_synced(db_path=db_path)
            db_mb = db_path.stat().st_size / (1024 * 1024)

            # Warmup 1 call
            search_chunks(test_queries[0], top_k=3, db_path=db_path, mode="vector", query_embedding=query_embeddings[test_queries[0]])

            # Measure FTS5-only latency
            t0 = time.perf_counter()
            for q in test_queries:
                terms = extract_query_terms(q)
                search_fts_trigram(terms, limit=20, db_path=db_path)
            fts_ms = (time.perf_counter() - t0) * 1000.0 / len(test_queries)

            # Measure Vector-only latency
            t0 = time.perf_counter()
            for q in test_queries:
                search_chunks(q, top_k=3, db_path=db_path, mode="vector", query_embedding=query_embeddings[q])
            vec_ms = (time.perf_counter() - t0) * 1000.0 / len(test_queries)

            # Measure Hybrid latency
            t0 = time.perf_counter()
            for q in test_queries:
                search_chunks(q, top_k=3, db_path=db_path, mode="hybrid", query_embedding=query_embeddings[q])
            hyb_ms = (time.perf_counter() - t0) * 1000.0 / len(test_queries)

            rows.append(
                {
                    "size": size,
                    "db_mb": round(db_mb, 2),
                    "fts_ms": round(fts_ms, 2),
                    "vector_ms": round(vec_ms, 2),
                    "hybrid_ms": round(hyb_ms, 2),
                    "overhead_ms": round(hyb_ms - vec_ms, 2),
                }
            )
            print(
                f"[Exp B] {size:>5}개 | DB={db_mb:5.2f}MB | "
                f"FTS5={fts_ms:6.2f}ms | Vector={vec_ms:7.2f}ms | Hybrid={hyb_ms:7.2f}ms"
            )

    return rows


def main() -> None:
    print("[Init] 질문 22개 실제 Gemini 임베딩 생성 중...")
    q_texts = [item["query"] for item in BENCHMARK_QUERIES]
    q_vecs = embed_texts(q_texts, task_type="RETRIEVAL_QUERY")
    query_embeddings = dict(zip(q_texts, q_vecs))

    with tempfile.TemporaryDirectory() as tmpdir:
        tmp = Path(tmpdir)
        db_32 = tmp / "bench_32.db"
        populate_db(db_32, total_posts=32)
        reindex_all(db_path=db_32)
        print("[Exp A] 32개 시드 DB 인덱싱 완료.")

        # Experiment B first (fast, 0 API calls)
        print("\n=== 실험 B: 대규모(32 ~ 5,000개) 검색 속도 및 SQLite DB 용량 실측 ===")
        scale_rows = run_scale_latency_experiment(db_32, query_embeddings)

        # Experiment A: 32 vs 132 Hard Negative dense DB (real Gemini embeddings)
        print("\n=== 실험 A: Hard Negative 밀집 환경(32개 vs 132개) 실제 Gemini 정확도 비교 ===")
        db_dense = tmp / "bench_dense_132.db"
        dense_total = populate_hard_negative_db(db_32, db_dense, extra_count=100)

        exp_a = {
            32: {
                "vector": evaluate_accuracy(db_32, "vector", query_embeddings),
                "hybrid": evaluate_accuracy(db_32, "hybrid", query_embeddings),
            },
            dense_total: {
                "vector": evaluate_accuracy(db_dense, "vector", query_embeddings),
                "hybrid": evaluate_accuracy(db_dense, "hybrid", query_embeddings),
            },
        }

    print("\n================ [실험 A] Hard Negative 정확도 비교표 ================\n")
    print("| 데이터 구성 | 검색 방식 | 전체 Hit@1 | 전체 Hit@3 | MRR | 일반 Hit@1 | 약어·코드 Hit@1 | 약어·코드 Hit@3 | 무관 질문 1차 거절률 |")
    print("|---|---|---:|---:|---:|---:|---:|---:|---:|")
    for label, key in (("32개 (기본 시드)", 32), ("132개 (Hard Negative +100)", dense_total)):
        for mode_key, m_label in (("vector", "기존 Vector 단독"), ("hybrid", "하이브리드 (Vector+FTS5+RRF)")):
            r = exp_a[key][mode_key]
            print(
                f"| {label} | {m_label} | "
                f"{r['overall']['hit1']:.1f}% | {r['overall']['hit3']:.1f}% | {r['overall']['mrr']:.3f} | "
                f"{r['natural']['hit1']:.1f}% | {r['keyword']['hit1']:.1f}% | {r['keyword']['hit3']:.1f}% | "
                f"{r['refusal']:.1f}% |"
            )

    print("\n--- [실험 A] 132개 Hard Negative 환경에서 순위/적중 차이가 난 질문 ---")
    v_map = {d["query"]: d for d in exp_a[dense_total]["vector"]["details"]}
    h_map = {d["query"]: d for d in exp_a[dense_total]["hybrid"]["details"]}
    for item in BENCHMARK_QUERIES:
        q = item["query"]
        vd, hd = v_map[q], h_map[q]
        if vd["rank"] != hd["rank"]:
            print(
                f"  [{item['category']}] \"{q}\" (정답=#{item['expected_id']})\n"
                f"    Vector: rank={vd['rank']} hits={vd['hit_ids']} (top_v={vd['top_v']})\n"
                f"    Hybrid: rank={hd['rank']} hits={hd['hit_ids']} (top_v={hd['top_v']}, rrf={hd['top_score']})"
            )

    print("\n================ [실험 B] 32 ~ 5,000개 규모별 검색 속도 · DB 용량 실측 ================\n")
    print("| 게시글 수 | SQLite DB 크기 | FTS5 역색인 단독 | 기존 Vector 선형 스캔 | 하이브리드 (Vector+FTS5+RRF) | FTS5+RRF 추가 지연 |")
    print("|---:|---:|---:|---:|---:|---:|")
    for row in scale_rows:
        print(
            f"| {row['size']:,}개 | {row['db_mb']:.2f} MB | {row['fts_ms']:.2f}ms | "
            f"{row['vector_ms']:.2f}ms | {row['hybrid_ms']:.2f}ms | +{max(0.0, row['overhead_ms']):.2f}ms |"
        )


if __name__ == "__main__":
    main()
