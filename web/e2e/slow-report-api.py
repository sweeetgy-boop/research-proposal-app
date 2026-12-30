"""연구보고서·로그아웃 e2e 의 서버 — `rra api` 그대로이고 세 가지만 다르다. 서버 코드에는 손대지 않는다.

- 가짜 AI 는 보고서를 0.2초에 다 써서 "쓰는 동안 닫았다가 다시 열기"를 시험할 수 없다 → 부를 때마다 잠깐 쉰다.
- 사번이 하나 더 있다(`E2E-0003`) — A 에게 문서를 공유해 주는 셋째 사람.
- `POST /e2e/seed?project_id=…` — 그 과제에 문서 종류마다 하나씩, 모든 칸에 표식을 넣은 문서를 만든다
  (공유 노출 시험의 자료 `tests/shared_samples`). 화면을 빠짐없이 도는 시험(ADR 0142)이 쓴다.
"""

import os
import sys
from pathlib import Path

import uvicorn

sys.path.insert(0, str(Path(__file__).parents[2]))

from rra.adapters.fake import auth as fake_auth  # noqa: E402
from rra.adapters.fake.final_report import FakeReportLLM  # noqa: E402
from rra.entrypoints.cli import _entrypoint  # noqa: E402
from tests.shared_samples import SAMPLES, marked  # noqa: E402

fake_auth.FAKE_STAFF += ("E2E-0003",)
FakeReportLLM.__init__.__defaults__ = (float(os.environ.get("RRA_E2E_REPORT_DELAY", "0.3")),)


def with_seed(app):
    async def seed(project_id: str) -> dict[str, str]:
        ctx = app.state.api_context
        owner = ctx.projects.find_project_owner(project_id)
        out = {}
        for kind, sample in SAMPLES.items():
            if kind == "proposal":  # 제안서는 문서가 아니라 run 이다
                continue
            m = marked(kind, ctx.forms)
            doc = ctx.projects.create_doc(
                owner,
                kind=kind,
                title=f"ZQTITLE{kind}",
                project_id=project_id,
                form_id=sample.form_id,
                content=m.content,
                meta=m.meta,
            )
            out[kind] = doc.id
        return out

    app.add_api_route("/e2e/seed", seed, methods=["POST"])
    app.router.routes.insert(0, app.router.routes.pop())  # 화면 파일(모든 주소)보다 먼저
    return app


serve = uvicorn.run
uvicorn.run = lambda app, **kw: serve(with_seed(app), **kw)
sys.exit(_entrypoint())
