/** 편집기 꾸러미 — MIT 이고 공식 저장소의 고정 버전만, 유료·클라우드 꾸러미는 들어올 수 없다. 목록은 docs/third-party-licenses.md. */
import { readdirSync, readFileSync } from "node:fs";
import { join, resolve } from "node:path";

interface Locked { version: string; resolved?: string; integrity?: string; license?: string }
const root = resolve(import.meta.dirname, "../../..");
const read = (path: string) => readFileSync(resolve(root, path), "utf8");
const lock = (JSON.parse(read("package-lock.json")) as { packages: Record<string, Locked> }).packages;
const direct = (JSON.parse(read("package.json")) as { dependencies: Record<string, string> }).dependencies;
const names = Object.keys(lock).map((p) => p.slice(p.lastIndexOf("node_modules/") + 13));
const EDITOR = /^(@tiptap\/|prosemirror-|orderedmap$|rope-sequence$|w3c-keyname$)/;
const ours = Object.entries(lock).filter(([p]) => EDITOR.test(p.slice(p.lastIndexOf("node_modules/") + 13)));

it("직접 쓰는 것은 둘뿐이고 버전이 고정돼 있다", () => {
  const mine = Object.entries(direct).filter(([name]) => EDITOR.test(name));
  expect(mine.map(([name]) => name).sort()).toEqual(["@tiptap/core", "@tiptap/pm"]);
  for (const [, version] of mine) expect(version).toMatch(/^\d+\.\d+\.\d+$/);
});

it("모두 MIT, 공식 저장소, 검사값이 있고 문서에 버전까지 적혀 있다", () => {
  expect(ours.length).toBeGreaterThan(10);
  const page = read("../docs/third-party-licenses.md");
  for (const [path, p] of ours) {
    const name = path.slice(path.lastIndexOf("node_modules/") + 13);
    expect([name, p.license]).toEqual([name, "MIT"]);
    expect(p.resolved).toMatch(/^https:\/\/registry\.npmjs\.org\//);
    expect(p.integrity).toMatch(/^sha512-/);
    expect(page).toContain(`| ${name} | ${p.version} |`);
  }
});

it("유료·클라우드·함께 고치기 꾸러미가 없다", () => {
  const banned = /^(@tiptap-(pro|cloud)\/|@tiptap\/(extension-(ai|collaboration|comments|snapshot)|provider)|@hocuspocus\/|@tiptap\/.*-pro$|yjs$|y-prosemirror$)/;
  expect(names.filter((n) => banned.test(n))).toEqual([]);
});

it("편집기 라이브러리는 이 폴더에서만 부르고, 기능 등록 파일은 부르지 않는다", () => {
  const files = readdirSync(resolve(root, "src"), { recursive: true, encoding: "utf8" }).filter((f) => /\.tsx?$/.test(f));
  const users = files.filter((f) => /from "(@tiptap|prosemirror)/.test(readFileSync(join(root, "src", f), "utf8")));
  expect(users.length).toBeGreaterThan(0);
  expect(users.filter((f) => !f.startsWith("features/editor/"))).toEqual([]);
  expect(users.filter((f) => /EditorLink|feature\.tsx/.test(f))).toEqual([]);
});
