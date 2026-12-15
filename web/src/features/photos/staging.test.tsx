/** ① 상태 — 사진은 idea.request.photos 에 남고, ② 에서 과제안을 골라 입력이 바뀌어도(cardFields) 그대로다.
 *  사진이 없는 새 묶음은 요청에 싣지 않는다. ④ 본문 문단 사이 자리(DraftEditor between). */
import { render, screen } from "@testing-library/react";
import { getIdea, resetIdea, updateIdea } from "@/features/idea/store";
import { cardFields, addVersion } from "@/features/precheck/model";
import type { PlanRecommendation } from "@/api/types";
import { emptyRequest } from "@/lib/validation";
import { DraftEditor } from "@/features/draft/DraftEditor";
import { emptyEditState } from "@/features/draft/editModel";
import type { VersionSection } from "@/api/types";
import { currentPhotos, photoGroupsOf, setPhotos } from "./usePhotoStaging";
import { emptyGroup } from "./model";

const hex = (n: number) => n.toString(16).padStart(32, "0");
const photo = (n: number) => ({ id: hex(n), label: "", note: "", focus_x: 0.5, focus_y: 0.5, width: 2000, height: 1500 });

beforeEach(() => resetIdea());

describe("① 사진 상태", () => {
  it("사진이 없는 새 묶음은 화면 목록에만, 요청에는 사진이 있는 묶음만", () => {
    const empty = emptyGroup();
    setPhotos([{ id: "pgaaaa01", kind: "side", caption: "", section: null, after: null, photos: [photo(1)] }, empty]);
    expect(currentPhotos().map((g) => g.id)).toEqual(["pgaaaa01", empty.id]);
    expect(getIdea().request.photos!.map((g) => g.id)).toEqual(["pgaaaa01"]);
  });

  it("② 에서 과제안을 골라 입력이 바뀌어도 사진은 남는다", () => {
    updateIdea({ request: { ...emptyRequest(), goal: "원래 목표" } });
    setPhotos([{ id: "pgaaaa01", kind: "sequence", caption: "작업 흐름", section: "method", after: 0, photos: [photo(1), photo(2)] }]);
    const card = { title: "새 과제명", goal: "새 목표", method: "방법", scope: "범위", differentiation: "차별" } as PlanRecommendation;
    const idea = getIdea();
    const fields = cardFields(card, idea.request);
    // routes/Precheck.tsx 가 과제안을 고를 때와 같은 갱신
    updateIdea({ request: { ...idea.request, ...fields, idea_versions: addVersion(idea.request.idea_versions, "card", fields, 0) } });
    expect(getIdea().request.goal).toBe("새 목표");
    expect(getIdea().request.photos).toEqual([{ id: "pgaaaa01", kind: "sequence", caption: "작업 흐름", section: "method", after: 0, photos: [photo(1), photo(2)] }]);
    expect(photoGroupsOf(getIdea())).toHaveLength(1);
  });

  it("다른 곳에서 요청만 바꿨으면 요청 쪽을 믿는다", () => {
    setPhotos([{ id: "pgaaaa01", kind: "side", caption: "", section: null, after: null, photos: [photo(1)] }]);
    updateIdea({ request: { ...getIdea().request, photos: [] } });
    expect(currentPhotos()).toEqual([]);
  });
});

describe("④ 본문 문단 사이 자리", () => {
  it("between(항목, 자리) 가 첫 문장 앞(0)·문장 사이·끝(n)에 들어간다", () => {
    const sec: VersionSection = {
      key: "tech_importance",
      choices: [],
      sentences: [
        { sentence_id: "s:tech_importance:0", text: "가 문장.", evidence: [], origin: "llm", source: "" },
        { sentence_id: "s:tech_importance:1", text: "나 문장.", evidence: [], origin: "llm", source: "" },
      ],
    } as unknown as VersionSection;
    render(
      <DraftEditor
        sections={[sec]}
        annotations={[]}
        revisions={new Map()}
        state={emptyEditState()}
        onChange={() => undefined}
        between={(_s, pos) => (pos === 1 ? <p>자리1</p> : pos === 2 ? <p>자리끝</p> : null)}
      />,
    );
    const text = document.body.textContent ?? "";
    expect(text.indexOf("가 문장.")).toBeLessThan(text.indexOf("자리1"));
    expect(text.indexOf("자리1")).toBeLessThan(text.indexOf("나 문장."));
    expect(text.indexOf("나 문장.")).toBeLessThan(text.indexOf("자리끝"));
    expect(screen.queryByText("자리0")).toBeNull();
  });
});
