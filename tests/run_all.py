"""pytest 없이 tests/test_*.py의 test_ 함수를 모두 돈다. 실행: python tests/run_all.py

flask, mcp, pytest가 없어 import에서 멈추는 테스트는 실패가 아니라 "미확인"으로 따로 센다 (통과로 세지 않는다).
pytest가 있으면 pytest -q를 쓴다. 이 파일은 test_로 시작하지 않아 pytest가 모으지 않는다.
"""
import importlib
import sys
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
OPTIONAL = {"flask", "mcp", "pytest"}
PYTEST_ONLY = {"test_scenarios"}  # pytest fixture와 모듈 단위 skip을 쓴다. 여기서 import하면 skip 예외로 멈춘다


def main():
    passed, failed, unverified = [], [], []
    for path in sorted((ROOT / "tests").glob("test_*.py")):
        if path.stem in PYTEST_ONLY:
            unverified.append(f"{path.stem} (모듈 전체, pytest 전용: pytest -q {path.relative_to(ROOT).as_posix()})")
            continue
        try:
            module = importlib.import_module(f"tests.{path.stem}")
        except ModuleNotFoundError as e:
            if e.name in OPTIONAL:
                unverified.append(f"{path.stem} (모듈 전체, {e.name} 없음)")
                continue
            raise
        for name, fn in vars(module).items():
            if not name.startswith("test_") or not callable(fn):
                continue
            label = f"{path.stem}::{name}"
            try:
                fn()
                passed.append(label)
            except ModuleNotFoundError as e:
                if e.name not in OPTIONAL:
                    raise
                unverified.append(f"{label} ({e.name} 없음)")
            except BaseException as e:  # AssertionError와 FakeLLM의 ScriptExhausted까지 실패로 센다
                if isinstance(e, KeyboardInterrupt):
                    raise
                failed.append(label)
                print(f"FAIL {label}\n{traceback.format_exc()}", file=sys.stderr)
    print(f"통과 {len(passed)}, 실패 {len(failed)}, 미확인 {len(unverified)}")
    for label in failed:
        print(f"  실패: {label}")
    for label in unverified:
        print(f"  미확인: {label}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
