/** 편집 화면·연구보고서 e2e 의 서버 — **설정 사본**으로 띄운다: `node editor-server.mjs <포트> [off|new-shape]`. 저장소에서 꺼 둔 스위치(편집 화면의
 *  AI 고치기·연구보고서, ADR 0134·0140)도 사본에서는 켠다. off 면 편집 화면 스위치를 끈다. 정기 보고서의 새 호는 종전 모양이고,
 *  new-shape 면 저장소 설정 그대로 연구 칸·시사점이 있는 모양이다(ADR 0152). 연구보고서의 가짜 AI 는 부를 때마다 잠깐
 *  쉬게 한다(`slow-report-api.py`).
 *  양식 원본은 저장소에 없으므로 모양이 비슷한 시험용 양식을 사본에만 넣는다 — 편집→저장→내려받기가 실제 채움 경로를 지난다. */
import { spawn } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";

const root = path.resolve(import.meta.dirname, "../..");
const dir = fs.mkdtempSync(path.join(os.tmpdir(), "rra-editor-e2e-"));
const config = path.join(dir, "config");
fs.cpSync(path.join(root, "config"), config, { recursive: true });
const rewrite = (name, pattern, to) => {
  const file = path.join(config, name);
  fs.writeFileSync(file, fs.readFileSync(file, "utf8").replace(pattern, to));
};
rewrite("editor.yaml", /^enabled: *\S+/m, `enabled: ${process.argv[3] !== "off"}`);
rewrite("editor.yaml", /^(ai:\n {2}enabled:) *\S+/m, "$1 true");
rewrite("final_report.yaml", /^enabled: *\S+/m, "enabled: true");
rewrite("periodicals.yaml", /^enabled: *\S+/m, "enabled: true");
rewrite("periodicals.yaml", /^(monthly:\n {2}enabled:) *\S+/m, "$1 true");
rewrite("periodicals.yaml", /^(compare:\n {2}enabled:) *\S+/m, "$1 true");
rewrite("periodicals.yaml", /^(field_pages:\n {2}enabled:) *\S+/m, "$1 true");
if (process.argv[3] !== "new-shape") rewrite("periodicals.yaml", /^( {2}research:) *\w+/m, "$1 false"); // 새 호는 종전 모양, 초안을 바꿀 수만 있다
for (const kind of ["weekly", "monthly"]) rewrite("periodicals.yaml", new RegExp(`^( {2}${kind}: \\{enabled:) *\\w+`, "m"), "$1 true"); // 다음 예정 시각만 보인다. 예약을 돌리는 것은 launchd 다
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
