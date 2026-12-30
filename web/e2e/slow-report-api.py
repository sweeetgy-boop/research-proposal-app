"""연구보고서 e2e 의 서버 — `rra api` 그대로이고 가짜 AI 만 부를 때마다 잠깐 쉰다.

가짜 AI 는 보고서를 0.2초에 다 써서 "쓰는 동안 닫았다가 다시 열기"를 시험할 수 없다.
서버 코드에는 손대지 않는다.
"""

import os
import sys

from rra.adapters.fake.final_report import FakeReportLLM
from rra.entrypoints.cli import _entrypoint

FakeReportLLM.__init__.__defaults__ = (float(os.environ.get("RRA_E2E_REPORT_DELAY", "0.3")),)
sys.exit(_entrypoint())
