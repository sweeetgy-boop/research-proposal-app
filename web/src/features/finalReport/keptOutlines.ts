/** 저장하지 않고 화면을 떠난 목차 — 이 창을 닫지 않는 동안 보관했다가 다시 열면 이어 고친다. 창의 기억에만 있으므로 남아 있으면 새로
 *  고침·창 닫기·로그아웃을 붙잡는다(로그아웃은 beforeunload 를 그대로 따른다 — ADR 0142). */
import type { Outline } from "./api";
import type { Draft } from "./model";

const warn = (e: BeforeUnloadEvent) => e.preventDefault();

class KeptOutlines extends Map<string, { base: Outline; edited: Draft }> {
  override set(id: string, mine: { base: Outline; edited: Draft }): this {
    super.set(id, mine);
    return this.watch();
  }
  override delete(id: string): boolean {
    const had = super.delete(id);
    this.watch();
    return had;
  }
  override clear(): void {
    super.clear();
    this.watch();
  }
  private watch(): this {
    if (this.size) window.addEventListener("beforeunload", warn);
    else window.removeEventListener("beforeunload", warn);
    return this;
  }
}
export const keptOutlines = new KeptOutlines();

/** 붙여 넣기 좋은 글로 — 절은 수준만큼 들여 쓴다 */
export const outlineText = ({ chapters, appendices }: Draft): string =>
  [
    ...chapters.flatMap((c) => [c.title, ...c.sections.map((s) => `${"  ".repeat(s.level)}${s.title}`)]),
    ...appendices.map((a) => `부록: ${a.title}`),
  ].join("\n");
