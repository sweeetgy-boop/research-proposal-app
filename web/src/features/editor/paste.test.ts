import type { Allow } from "./api";
import { idMaker } from "./ids";
import { readPasted } from "./paste";
import { textOf } from "./model";

const plainOnly: Pick<Allow, "blocks" | "bold"> = { blocks: ["paragraph"], bold: false };
const withBold = { ...plainOnly, bold: true };
const paste = (html: string, text = "", allow: Pick<Allow, "blocks" | "bold"> = withBold, line = false) => readPasted(html, text, allow, line, idMaker("p"));
const bolds = (html: string, allow = withBold) => paste(html, "", allow).blocks.flatMap((b) => (b.kind === "paragraph" ? b.runs.filter((r) => r.bold).map((r) => r.text) : []));

describe("붙여넣기", () => {
  it("글자만 — 줄마다 문단, 빈 줄은 뺀다", () => {
    expect(textOf(paste("", "하나\r\n\r\n둘\n셋").blocks)).toBe("하나\n둘\n셋");
    expect(paste("", "  \n ").blocks).toEqual([]);
  });
  it("문서 편집기의 글 — 굵게만 남기고 색·글꼴·기울임·밑줄·링크를 알린다", () => {
    const html = `<p class=MsoNormal style='font-family:바탕;color:navy'><span style='font-weight:bold'>굵은</span> 말과 <em>기울임</em>, <u>밑줄</u>, <a href="https://example.com">링크</a></p>`;
    const { blocks, removed } = paste(html);
    expect(textOf(blocks)).toBe("굵은 말과 기울임, 밑줄, 링크");
    expect(bolds(html)).toEqual(["굵은"]);
    expect(new Set(removed)).toEqual(new Set(["글꼴·글자 색", "기울임", "밑줄", "링크"]));
  });
  it("굵게 안의 보통 글(font-weight: normal)은 굵지 않다", () => {
    expect(bolds(`<b style="font-weight:normal"><p>보통 <strong>굵게</strong></p></b>`)).toEqual(["굵게"]);
  });
  it("스크립트·그림·숨은 머리 글은 들어오지 않는다", () => {
    const { blocks, removed } = paste(`<head><title>제목글</title></head><style>x{}</style><script>alert(1)</script><p>본문<img src=x onerror=alert(1)></p>`);
    expect(textOf(blocks)).toBe("본문");
    expect(removed).toContain("그림");
  });
  it("표는 줄마다 한 문단, 목록·제목은 문단으로 — 허용한 칸이면 그대로", () => {
    const html = "<h1>큰 제목</h1><ul><li>하나</li><li><b>둘</b></li></ul><table><tr><th>가</th><td>나</td></tr></table>";
    const flat = paste(html);
    expect(flat.blocks.map((b) => b.kind)).toEqual(["paragraph", "paragraph", "paragraph", "paragraph"]);
    expect(textOf(flat.blocks)).toBe("큰 제목\n하나\n둘\n가 나");
    expect(new Set(flat.removed)).toEqual(new Set(["제목", "목록", "표"]));
    const rich = paste(html, "", { blocks: ["paragraph", "heading", "list"], bold: true });
    expect(rich.blocks.map((b) => b.kind)).toEqual(["heading", "list", "paragraph"]);
    expect(rich.removed).toEqual(["표"]);
  });
  it("한 줄 칸은 한 문단으로 잇고, 굵게가 없는 칸은 굵게를 뺀다", () => {
    const { blocks, removed } = paste("<p>첫 줄</p><p><b>둘째</b></p>", "", plainOnly, true);
    expect(blocks).toHaveLength(1);
    expect(textOf(blocks)).toBe("첫 줄 둘째");
    expect(blocks[0]).toMatchObject({ runs: [{ text: "첫 줄 둘째", bold: false }] });
    expect(removed).toEqual(["굵은 글씨"]);
  });
});
