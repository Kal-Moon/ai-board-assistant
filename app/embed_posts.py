"""아직 임베딩하지 않은 글을 조금씩 임베딩해 저장한다. 끊겨도 다시 실행하면 남은 것부터 이어서 한다.

실행: python app/embed_posts.py   (글을 한꺼번에 많이 넣은 뒤 한 번. 글 몇 개는 검색할 때 저절로 된다)
무료 등급은 분당 100개, 하루 1000개(한국 시간 오후 4~5시에 초기화)라 1만 개면 매일 실행해도 12일쯤 걸린다.
그동안 앱을 써도 되고, 끝난 글부터 검색에 나온다.
"""
import sys
import time

import db
import llm
import rag

WAIT = llm.BLOCK_SECONDS + 3  # 분당 한도를 넘지 않게 쉬는 시간
MAX_FAILS = 3  # 연속으로 이만큼 실패하면 연결 문제로 보고 멈춘다
MAX_PER_RUN = 800  # 검색도 질문마다 하루 한도를 1개씩 쓰므로 200개는 남긴다. 유료 키면 늘린다


def missing():
    """(아직 벡터가 없는 chunk들, 전체 chunk 수). 도는 동안 새로 쓴 글도 들어가게 매번 다시 읽는다."""
    chunks, saved = [c for p in db.all_posts_full() for c in rag.post_to_chunks(p)], db.embedding_keys()
    return [c for c in chunks if rag.chunk_key(c) not in saved], len(chunks)


def main():
    db.init()
    fails = done = 0
    while True:
        todo, total = missing()
        print(f"{total - len(todo)} / {total}", flush=True)
        if not todo:
            return print("모두 끝났습니다.")
        if done >= MAX_PER_RUN:
            return print(f"오늘 몫 {done}개를 마쳤습니다. 남은 {len(todo)}개는 내일 다시 실행하세요.")
        try:
            done += len(rag.embed_new(todo[-rag.EMBED_NOW:]))  # 새 글부터
            fails = 0
        except llm.LLMError as e:
            fails += 1
            print(f"실패 {fails}/{MAX_FAILS}: {e}", flush=True)
            if fails == MAX_FAILS or "PerDay" in str(e.__cause__):  # 하루 한도는 기다려도 풀리지 않는다
                sys.exit(f"{len(todo)}개가 남았습니다. 나중에 다시 실행하면 이어서 합니다.")
        if len(todo) > rag.EMBED_NOW or fails:
            time.sleep(WAIT)


if __name__ == "__main__":
    main()
