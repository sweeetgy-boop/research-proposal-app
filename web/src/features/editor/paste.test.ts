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
  it("보이지 않던 글은 들어오지 않고 알린다 — 크기 0 안에서 크기를 다시 준 글은 보이는 글이다", () => {
    const hidden = `<p>보임<span style="display:none">하나</span><span style="mso-hide:all">둘</span><span hidden>셋</span><span style="font-size:0;color:white">넷<i style="font-size:11pt">보임</i></span></p>`;
    const { blocks, removed } = paste(hidden);
    expect(textOf(blocks)).toBe("보임보임");
    expect(removed).toContain("숨은 글");
  });
  it("워드 목록 — 글자로 그린 머리표는 옮기지 않는다", () => {
    const html = `<p style='text-indent:-20pt;mso-list:l0 level1 lfo1'><![if !supportLists]><span style='font-family:Wingdings;mso-list:Ignore'>l<span style='font:7.0pt "Times New Roman"'>&nbsp;&nbsp;</span></span><![endif]><span>항목 하나</span></p><p style='mso-list:l0 level1 lfo1'><span style='mso-list:Ignore'>l</span>항목 둘</p>`;
    const { blocks, removed } = paste(html);
    expect(textOf(blocks)).toBe("항목 하나\n항목 둘");
    expect(removed).toContain("목록");
    expect(paste(html, "", { blocks: ["paragraph", "list"], bold: true }).blocks).toMatchObject([{ kind: "list", items: [{ length: 1 }, { length: 1 }] }]);
  });
  it("표 안에서도 스크립트·숨은 글은 빼고, 뺀 그림과 링크를 알리고, 굵게는 남긴다", () => {
    const html = `<table><tr><td><style>.a{color:red}</style>가<script>alert(1)</script><img src=x></td><td><a href="https://example.com">나</a><br>다</td><td></td><td><p>라</p><p><b>마</b></p></td></tr></table>`;
    const { blocks, removed } = paste(html);
    expect(textOf(blocks)).toBe("가 나 다 라 마");
    expect(bolds(html)).toEqual(["마"]);
    expect(new Set(removed)).toEqual(new Set(["표", "그림", "링크"]));
  });
  it("한 줄 칸은 한 문단으로 잇고, 굵게가 없는 칸은 굵게를 뺀다", () => {
    const { blocks, removed } = paste("<p>첫 줄</p><p><b>둘째</b></p>", "", plainOnly, true);
    expect(blocks).toHaveLength(1);
    expect(textOf(blocks)).toBe("첫 줄 둘째");
    expect(blocks[0]).toMatchObject({ runs: [{ text: "첫 줄 둘째", bold: false }] });
    expect(removed).toEqual(["굵은 글씨"]);
  });
});
