import js from "@eslint/js";
import globals from "globals";
import reactHooks from "eslint-plugin-react-hooks";
import reactRefresh from "eslint-plugin-react-refresh";
import tseslint from "typescript-eslint";

export default tseslint.config(
  { ignores: ["dist", "node_modules", "src/api/schema.d.ts", "playwright-report", "test-results"] },
  {
    extends: [js.configs.recommended, ...tseslint.configs.recommended],
    files: ["**/*.{ts,tsx}"],
    languageOptions: { ecmaVersion: 2022, globals: { ...globals.browser, ...globals.node } },
    plugins: { "react-hooks": reactHooks, "react-refresh": reactRefresh },
    rules: {
      ...reactHooks.configs.recommended.rules,
      "react-refresh/only-export-components": ["warn", { allowConstantExport: true }],
      // 보안: 비신뢰 텍스트(초안·검토 의견·청크)를 HTML 로 넣지 않는다
      "no-restricted-syntax": [
        "error",
        {
          selector: "JSXAttribute[name.name='dangerouslySetInnerHTML']",
          message: "dangerouslySetInnerHTML 금지 — 비신뢰 텍스트는 UntrustedText 로만 표시한다.",
        },
      ],
    },
  },
  {
    // 편집기 라이브러리는 편집 화면 폴더에서만 (ADR 0133) — 다른 화면은 features/editor 의 링크만 쓴다.
    // 편집기를 바꿔도 이 폴더만 고치면 되게, 첫 화면 묶음에 섞이지 않게.
    files: ["**/*.{ts,tsx}"],
    ignores: ["src/features/editor/**"],
    rules: {
      "no-restricted-imports": [
        "error",
        {
          patterns: [
            { group: ["@tiptap/*", "prosemirror-*"], message: "편집기 라이브러리는 src/features/editor 안에서만 쓴다 (ADR 0133)." },
            {
              group: ["@/features/editor/*", "!@/features/editor/EditorLink"],
              message: "편집 화면 밖에서는 EditorLink 만 쓴다 — 나머지는 편집기를 함께 끌고 들어온다 (ADR 0133).",
            },
          ],
        },
      ],
    },
  },
  {
    // shadcn 식 variant 상수를 같은 파일에서 내보낸다 (fast refresh 경고 제외)
    files: ["src/components/ui/*.tsx", "src/features/versions/DiffView.tsx"],
    rules: { "react-refresh/only-export-components": "off" },
  },
);
