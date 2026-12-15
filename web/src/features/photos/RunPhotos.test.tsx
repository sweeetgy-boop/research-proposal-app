/** ④ 제안서의 사진 묶음 — 제자리 표시·추가("본문에 표시를 넣을까요")·삭제 확인·위로/아래로·편집 중 잠금 */
import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { mockFetch, renderWithProviders } from "@/test/utils";
import type { PhotoChangeOut, PhotoGroupOut, PhotoLimitsOut } from "@/api/types-photos";
import { groupsAt, slotOf, useRunPhotos } from "./RunPhotos";

const hex = (n: number) => n.toString(16).padStart(32, "0");
const CONFIG: PhotoLimitsOut = {
  enabled: true,
  formats: ["JPG", "PNG", "HEIC"],
  accept: "image/jpeg,image/png,image/heic,image/heif",
  max_upload_mb: 10,
  max_side_px: 2000,
  max_total: 8,
  max_side: 4,
  max_sequence: 6,
  max_caption: 120,
  max_label: 20,
  max_note: 15,
  staging_hours: 72,
  sections: [
    { key: "tech_importance", title: "2-가-(2) 기술적 중요도" },
    { key: "method", title: "2-다 연구 방법 및 주요내용" },
  ],
  default_section: "tech_importance",
  privacy_notice: "얼굴·차량번호·개인정보가 보이는 사진은 올리지 마세요.",
};
const SECTIONS = [
  {
    key: "tech_importance",
    sentences: [
      { sentence_id: "s:tech_importance:0", text: "첫째 문장." },
      { sentence_id: "s:tech_importance:1", text: "둘째 문장." },
    ],
  },
  { key: "method", sentences: [{ sentence_id: "s:method:0", text: "방법 문장." }] },
];
const G1: PhotoGroupOut = {
  id: "pgk3x9a2",
  number: 1,
  kind: "side",
  kind_label: "나란히",
  caption: "배수로 현황",
  caption_line: "사진 1. 배수로 현황",
  section: "tech_importance",
  section_title: "2-가-(2) 기술적 중요도",
  after: 1,
  referenced: false,
  grid: { rows: [[0]], per_row: 1, columns: [["photo", 0.7]], cells: [[["photo", 0]]], block_share: 0.7, photo_share: 0.7, aspect: 1.333333 },
  photos: [{ id: hex(1), label: "", note: "", label_text: "", focus_x: 0.5, focus_y: 0.5, width: 2000, height: 1500, url: `/v1/runs/r1/photos/${hex(1)}/image` }],
};
const change = (version: number, created = true): PhotoChangeOut => ({ run_id: "r1", status: "editing", version, created, photos: { run_id: "r1", version, editable: true, total: 1, groups: [G1] } });

function Harness({ dirty = false, editable = true, groups = [G1] }: { dirty?: boolean; editable?: boolean; groups?: PhotoGroupOut[] }) {
  const p = useRunPhotos({ runId: "r1", version: 3, groups, sections: SECTIONS, editable, dirty });
  return (
    <div>
      {SECTIONS.map((s) => (
        <section key={s.key} aria-label={s.key}>
          {p.addButton(s.key)}
          {[0, 1, 2].map((pos) => (
            <div key={pos}>{p.block(s, pos)}</div>
          ))}
        </section>
      ))}
      {p.dialogs}
    </div>
  );
}

describe("자리", () => {
  it("after 를 문단 수로 자르고 null 은 끝", () => {
    expect(slotOf(null, 2)).toBe(2);
    expect(slotOf(5, 2)).toBe(2);
    expect(groupsAt([G1], "tech_importance", 1, 2)).toEqual([G1]);
    expect(groupsAt([{ ...G1, section: "" }], "tech_importance", 1, 2)).toHaveLength(1); // 빈 항목 = 기본 항목
  });
});

describe("④ 사진 묶음", () => {
  it("제자리에 묶음, 본문이 가리키지 않으면 알림 + [본문에 표시 넣기] → POST …/ref", async () => {
    const { calls } = mockFetch({ "/v1/photos/config": CONFIG, "/v1/runs/r1/photos/pgk3x9a2/ref": change(4) });
    const user = userEvent.setup();
    renderWithProviders(<Harness />);
    const slot = await screen.findByTestId("run-photo-slot");
    expect(slot).toHaveAttribute("data-position", "1");
    expect(within(slot).getByText("사진 1. 배수로 현황")).toBeInTheDocument();
    expect(within(slot).getByText("본문이 이 사진을 가리키지 않습니다.")).toBeInTheDocument();
    await user.click(within(slot).getByRole("button", { name: "본문에 표시 넣기" }));
    await waitFor(() => expect(calls.some((c) => c.url === "/v1/runs/r1/photos/pgk3x9a2/ref")).toBe(true));
    const body = JSON.parse(calls.find((c) => c.url.endsWith("/ref"))!.init!.body as string);
    expect(body).toEqual({ base_version: 3, action: "insert" });
  });

  it("[아래로] — 마지막 문단 뒤면 항목 끝(null)으로 PUT, 몸통에 픽셀 크기 없음", async () => {
    const { calls } = mockFetch({ "/v1/photos/config": CONFIG, "/v1/runs/r1/photos/pgk3x9a2": change(4) });
    const user = userEvent.setup();
    renderWithProviders(<Harness />);
    await user.click(await screen.findByRole("button", { name: /사진 1 아래로/ }));
    await waitFor(() => expect(calls.some((c) => c.init?.method === "PUT")).toBe(true));
    const body = JSON.parse(calls.find((c) => c.init?.method === "PUT")!.init!.body as string);
    expect(body.base_version).toBe(3);
    expect(body.group.after).toBeNull();
    expect(body.group.photos[0]).toEqual({ id: hex(1), label: "", note: "", focus_x: 0.5, focus_y: 0.5 });
  });

  it("삭제 — 확인 문구 뒤 DELETE ?base_version", async () => {
    const { calls } = mockFetch({ "/v1/photos/config": CONFIG, "/v1/runs/r1/photos/pgk3x9a2": change(4) });
    const user = userEvent.setup();
    renderWithProviders(<Harness />);
    await user.click(await screen.findByRole("button", { name: "사진 1 삭제" }));
    expect(screen.getByText("사진 1 를 지우면 본문의 '(사진 1)' 표시도 함께 지워지고 뒤 번호가 당겨집니다.")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "삭제" }));
    await waitFor(() => expect(calls.some((c) => c.init?.method === "DELETE")).toBe(true));
    expect(calls.find((c) => c.init?.method === "DELETE")!.url).toBe("/v1/runs/r1/photos/pgk3x9a2?base_version=3");
  });

  it("추가 — 올리고 설명을 적은 뒤 [적용] → '본문에 (사진 n) 표시를 넣을까요?' → [넣기] 는 묶음 앞 문장", async () => {
    const uploaded = { photo: { id: hex(9), width: 1500, height: 2000, bytes: 10, format: "jpeg", source_format: "heic", url: `/v1/photos/${hex(9)}/image`, expires_at: null } };
    const { calls } = mockFetch({
      "/v1/photos/config": CONFIG,
      "/v1/photos": (init?: RequestInit) => (init?.method === "POST" ? uploaded : { photos: [], missing: [] }),
      "/v1/runs/r1/photos": change(4),
    });
    const user = userEvent.setup();
    renderWithProviders(<Harness />);
    await user.click(await screen.findByRole("button", { name: "2-다 연구 방법 및 주요내용 사진 묶음 추가" }));
    const dialog = screen.getByRole("dialog", { name: "사진 묶음 추가" });
    // 설명 없이 [적용] → 안내
    const file = new File([new Uint8Array([0xff, 0xd8, 0xff, 0])], "c.jpg", { type: "image/jpeg" });
    await user.upload(within(dialog).getByTestId("photo-file-input"), file);
    await within(dialog).findByTestId("photo-preview");
    await user.click(within(dialog).getByRole("button", { name: "적용" }));
    expect(within(dialog).getByRole("alert")).toHaveTextContent("사진 설명을 적어 주세요 (사진 2).");
    await user.type(within(dialog).getByLabelText(/묶음 설명/), "작업 순서");
    await user.click(within(dialog).getByRole("button", { name: "적용" }));
    const ask = await screen.findByRole("dialog", { name: "본문에 '(사진 2)' 표시를 넣을까요?" });
    expect(within(ask).getByLabelText("표시를 붙일 문장")).toHaveValue("s:method:0");
    await user.click(within(ask).getByRole("button", { name: "넣기" }));
    await waitFor(() => expect(calls.some((c) => c.url === "/v1/runs/r1/photos" && c.init?.method === "POST")).toBe(true));
    const body = JSON.parse(calls.find((c) => c.url === "/v1/runs/r1/photos")!.init!.body as string);
    expect(body).toMatchObject({ base_version: 3, insert_ref: true, ref_sentence_id: "s:method:0" });
    expect(body.group).toMatchObject({ section: "method", after: null, caption: "작업 순서", kind: "side" });
    expect(body.group.photos).toEqual([{ id: hex(9), label: "", note: "", focus_x: 0.5, focus_y: 0.5 }]);
  });

  it("[넣지 않기] 는 insert_ref false", async () => {
    const uploaded = { photo: { id: hex(9), width: 2000, height: 1500, bytes: 10, format: "jpeg", source_format: "jpeg", url: `/v1/photos/${hex(9)}/image` } };
    const { calls } = mockFetch({
      "/v1/photos/config": CONFIG,
      "/v1/photos": (init?: RequestInit) => (init?.method === "POST" ? uploaded : { photos: [], missing: [] }),
      "/v1/runs/r1/photos": change(4),
    });
    const user = userEvent.setup();
    renderWithProviders(<Harness />);
    await user.click(await screen.findByRole("button", { name: "2-가-(2) 기술적 중요도 사진 묶음 추가" }));
    const dialog = screen.getByRole("dialog", { name: "사진 묶음 추가" });
    await user.upload(within(dialog).getByTestId("photo-file-input"), new File([new Uint8Array([0xff, 0xd8, 0xff])], "d.jpg", { type: "image/jpeg" }));
    await within(dialog).findByTestId("photo-preview");
    await user.type(within(dialog).getByLabelText(/묶음 설명/), "현황");
    await user.click(within(dialog).getByRole("button", { name: "적용" }));
    await user.click(await screen.findByRole("button", { name: "넣지 않기" }));
    await waitFor(() => expect(calls.some((c) => c.url === "/v1/runs/r1/photos")).toBe(true));
    expect(JSON.parse(calls.find((c) => c.url === "/v1/runs/r1/photos")!.init!.body as string)).toMatchObject({ insert_ref: false, ref_sentence_id: null });
  });

  it("저장하지 않은 편집이 있으면 사진 버튼을 잠그고 이유를 보인다", async () => {
    mockFetch({ "/v1/photos/config": CONFIG });
    renderWithProviders(<Harness dirty />);
    await screen.findByTestId("run-photo-slot");
    expect(screen.getByRole("button", { name: "사진 고치기" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "사진 1 삭제" })).toBeDisabled();
    for (const b of screen.getAllByRole("button", { name: /사진 묶음 추가/ })) expect(b).toBeDisabled();
    expect(screen.getByText("사진은 편집을 저장한 뒤 바꿀 수 있습니다.")).toBeInTheDocument();
  });

  it("[사진 고치기] — 대화 상자에서 고친 뒤 [적용] 한 번에 PUT", async () => {
    const { calls } = mockFetch({ "/v1/photos/config": CONFIG, "/v1/runs/r1/photos/pgk3x9a2": change(4), "/v1/photos": { photos: [], missing: [] } });
    const user = userEvent.setup();
    renderWithProviders(<Harness />);
    await user.click(await screen.findByRole("button", { name: "사진 고치기" }));
    const dialog = screen.getByRole("dialog", { name: "사진 1 고치기" });
    await user.click(within(dialog).getByRole("radio", { name: /순서/ }));
    await user.type(within(dialog).getByLabelText(/단계 이름/), "점검");
    expect(calls.filter((c) => c.init?.method === "PUT")).toHaveLength(0); // 고치는 동안은 요청 없음
    await user.click(within(dialog).getByRole("button", { name: "적용" }));
    await waitFor(() => expect(calls.filter((c) => c.init?.method === "PUT")).toHaveLength(1));
    const body = JSON.parse(calls.find((c) => c.init?.method === "PUT")!.init!.body as string);
    expect(body.group).toMatchObject({ id: "pgk3x9a2", kind: "sequence", after: 1 });
    expect(body.group.photos[0].label).toBe("점검");
  });
});
