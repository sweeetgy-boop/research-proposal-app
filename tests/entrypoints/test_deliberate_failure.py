"""모음 job 이 정말 막는지 보려고 일부러 실패시킨다 — 다음 커밋에서 되돌린다."""


def test_deliberate_failure():
    raise AssertionError("일부러 실패")
