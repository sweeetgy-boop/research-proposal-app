/** 서버 모델 → 기능 폴더의 `schema.d.ts` (ADR 0140·0147). 저장소의 .venv 가 있어야 한다.
 *  `node scripts/gen-models.mjs <이름> <명세 스크립트> <기능 폴더>` */
import { execFileSync } from "node:child_process";
import { createHash } from "node:crypto";
import fs from "node:fs";
import path from "node:path";
import openapiTS, { astToString } from "openapi-typescript";

const [name, script, folder] = process.argv.slice(2);
const web = path.resolve(import.meta.dirname, "..");
const python = process.env.RRA_PYTHON ?? path.resolve(web, "../.venv/bin/python");
const text = execFileSync(python, [`scripts/${script}`], { cwd: web, encoding: "utf8" });
// 서버 모델이 바뀌었는데 다시 만들지 않으면 tests/test_web_model_types.py 가 이 지문으로 잡는다
const mark = createHash("sha256").update(text).digest("hex").slice(0, 16);
const ast = await openapiTS(JSON.parse(text), { defaultNonNullable: false });
const out = path.join(web, "src/features", folder, "schema.d.ts");
fs.mkdirSync(path.dirname(out), { recursive: true });
fs.writeFileSync(out, `/** 만든 파일 — 고치지 않는다. \`npm run gen:${name}\` (scripts/${script}) · 명세 ${mark} */\n${astToString(ast)}`);
