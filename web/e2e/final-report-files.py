"""연구보고서 e2e 의 자료 — 지어낸 보고서 둘(HWPX·DOCX)과 그림뿐인 파일을 그때 만든다. 저장소에는 두지 않는다.

    .venv/bin/python web/e2e/final-report-files.py <폴더>
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from tests.tools import sample_reports as samples  # noqa: E402
from tests.tools.sample_reports import content  # noqa: E402

folder = Path(sys.argv[1])
folder.mkdir(parents=True, exist_ok=True)
(folder / "sample-a.hwpx").write_bytes(samples.write("hwpx", samples.long("a")))
(folder / "sample-b.docx").write_bytes(samples.write("docx", samples.long("b")))
pictures = tuple(content.F("", seed=n) for n in range(4))
scan = content.Report(title="", header="", items=pictures, toc=False)
(folder / "scan.docx").write_bytes(samples.write("docx", scan))
