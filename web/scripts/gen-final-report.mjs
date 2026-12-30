/** 서버 모델 → `src/features/finalReport/schema.d.ts` (ADR 0140). 저장소의 .venv 가 있어야 한다. */
import { execFileSync } from "node:child_process";
import fs from "node:fs";
import path from "node:path";
import openapiTS, { astToString } from "openapi-typescript";

const web = path.resolve(import.meta.dirname, "..");
const python = process.env.RRA_PYTHON ?? path.resolve(web, "../.venv/bin/python");
const text = execFileSync(python, ["scripts/final_report_schema.py"], { cwd: web, encoding: "utf8" });
const ast = await openapiTS(JSON.parse(text), { defaultNonNullable: false });
const out = path.join(web, "src/features/finalReport/schema.d.ts");
fs.mkdirSync(path.dirname(out), { recursive: true });
fs.writeFileSync(out, `/** 만든 파일 — 고치지 않는다. \`npm run gen:final-report\` (scripts/final_report_schema.py) */\n${astToString(ast)}`);
