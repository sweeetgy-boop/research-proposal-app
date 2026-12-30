/** 편집 화면·연구보고서 e2e 의 서버 — 스위치를 켠 **설정 사본**으로 띄운다(저장소의 `config/editor.yaml`·`final_report.yaml` 은
 *  꺼진 채다, ADR 0133·0140). 연구보고서의 가짜 AI 는 부를 때마다 잠깐 쉬게 한다(`slow-report-api.py`).
 *  양식 원본은 저장소에 없으므로 모양이 비슷한 시험용 양식을 사본에만 넣는다 — 편집→저장→내려받기가 실제 채움 경로를 지난다. */
import { spawn } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";

const root = path.resolve(import.meta.dirname, "../..");
const dir = fs.mkdtempSync(path.join(os.tmpdir(), "rra-editor-e2e-"));
const config = path.join(dir, "config");
fs.cpSync(path.join(root, "config"), config, { recursive: true });
for (const name of ["editor.yaml", "final_report.yaml"]) {
  const file = path.join(config, name);
  fs.writeFileSync(file, fs.readFileSync(file, "utf8").replace(/^enabled: *\S+/m, "enabled: true"));
}
fs.copyFileSync(path.join(root, "tests/fixtures/hwpx/proposal_form_like.hwpx"), path.join(config, "templates/proposal_korail.hwpx"));

const bin = path.resolve(root, process.env.RRA_BIN ?? ".venv/bin/rra");
const python = path.join(path.dirname(bin), "python");
const child = spawn(python, [path.join(import.meta.dirname, "slow-report-api.py"), "api", "--port", process.argv[2]], { cwd: root, stdio: "inherit", env: { ...process.env, RRA_CONFIG_DIR: config } });
const stop = () => child.kill("SIGTERM");
process.on("SIGTERM", stop);
process.on("SIGINT", stop);
child.on("exit", (code) => {
  fs.rmSync(dir, { recursive: true, force: true });
  process.exit(code ?? 0);
});
