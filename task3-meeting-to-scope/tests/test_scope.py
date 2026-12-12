import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
os.environ.pop("ANTHROPIC_API_KEY", None)
from evals.run_eval import CASES


def test_all_eval_cases():
    failed = []
    for cid, desc, fn in CASES:
        ok, detail = fn()
        if not ok:
            failed.append(f"{cid} {desc}: {detail}")
    assert not failed, "\n".join(failed)
