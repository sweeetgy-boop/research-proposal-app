"""문서 종류 이름은 한 곳(`domain/models/project.DOC_KIND_LABEL`)에서 — 과제 폴더·공유·
사용 실적·기능 화면이 같은 이름을 보인다. 웹 기능 등록(`features/*/feature.tsx` 의 docKinds)은
같은 시험 표 `tests/fixtures/doc_kind_labels.json` 을
`web/src/features/projects/docKindLabels.test.ts` 가 견준다."""

from __future__ import annotations

import json
from pathlib import Path

from rra.domain.models import patents
from rra.domain.models.project import DOC_KIND_LABEL, DocKind, kind_label

FIXTURE = Path(__file__).parents[1] / "fixtures" / "doc_kind_labels.json"


def test_fixture_is_the_server_table():
    """표를 바꾸면 시험 표도 함께 — 웹 시험이 같은 표를 본다."""
    labels = json.loads(FIXTURE.read_text(encoding="utf-8"))["labels"]
    assert labels == {str(k): v for k, v in DOC_KIND_LABEL.items()}
    assert list(labels) == [k.value for k in DocKind]


def test_feature_tables_read_the_shared_table():
    for kind in patents.DOC_KINDS:
        assert patents.KIND_NAMES[kind] == kind_label(kind)


def test_feature_screen_names():
    """기능 화면 쪽 이름으로 맞췄다(2026-12-21)."""
    assert kind_label("plan_self_eval") == "평가 기준 자가 점검"
    assert kind_label("invention_disclosure") == "직무발명 신고서 초안"
    assert kind_label("patent_spec") == "특허 명세서·청구항 초안"
    assert kind_label("slides") == "보고회 발표자료"
    assert kind_label("expected_outcomes") == "예상 성과(안)"
    assert len(set(DOC_KIND_LABEL.values())) == len(DOC_KIND_LABEL)  # 두 종류가 같은 이름이 아니다


def test_usage_feature_name_for_slides_matches_the_doc_kind():
    """사용 실적 탭 — 기능 이름 '보고회 발표자료'가 같은 탭의 문서 종류 이름과 같다
    (예상 성과는 기능 이름 그대로)."""
    from rra.domain.rules.usage_stats import FEATURE_LABEL

    assert FEATURE_LABEL["slides"] == kind_label("slides") == "보고회 발표자료"
    assert FEATURE_LABEL["outcomes"] == "예상 성과"
