/** ①·③ "현황 사진 (선택)" — 접힘 기본·올리기(몸통 = 파일 그대로)·오류 문구·8장 상한·유형 전환·390px 클래스 */
import { act, fireEvent, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expectNoA11yViolations, mockFetch, renderWithProviders } from "@/test/utils";
import { getIdea, resetIdea, updateIdea } from "@/features/idea/store";
import { emptyRequest } from "@/lib/validation";
import type { PhotoGroup, PhotoLimitsOut } from "@/api/types-photos";
import { PhotoSection, photoGateProblem } from "./PhotoSection";
import { currentPhotos, setPhotos } from "./usePhotoStaging";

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

const hex = (n: number) => n.toString(16).padStart(32, "0");
/** 시험용 그림 — 실제 사진이 아니라 PNG 머리 8바이트 + 0 */
const png = (name: string, size = 64) => {
  const bytes = new Uint8Array(size);
  bytes.set([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a]);
  return new File([bytes], name, { type: "image/png" });
};
const photo = (n: number, w = 2000, h = 1500) => ({ id: hex(n), label: "", note: "", focus_x: 0.5, focus_y: 0.5, width: w, height: h });

function uploadRoute(onPost?: (init?: RequestInit) => void) {
  let n = 100;
  return (init?: RequestInit) => {
    if ((init?.method ?? "GET") === "POST") {
      onPost?.(init);
      n += 1;
      return { photo: { id: hex(n), width: 2000, height: 1500, bytes: 64, format: "png", source_format: "png", url: `/v1/photos/${hex(n)}/image`, expires_at: null } };
    }
    return { photos: [], missing: [] };
  };
}

beforeEach(() => {
  resetIdea();
  updateIdea({ inputMode: "detail", request: emptyRequest() });
});

describe("현황 사진 칸", () => {
  it("기본은 접혀 있고, 접힌 채로는 요청이 없다", async () => {
    const { calls } = mockFetch({ "/v1/photos/config": CONFIG });
    renderWithProviders(<PhotoSection />);
    const section = screen.getByTestId("photo-section");
    expect(section).not.toHaveAttribute("open");
    expect(within(section).getByText("현황 사진 (선택)")).toBeInTheDocument();
    await new Promise((r) => setTimeout(r, 30));
    expect(calls).toHaveLength(0);
  });

  it("사진이 있으면 펼쳐 있다", async () => {
    mockFetch({ "/v1/photos/config": CONFIG, "/v1/photos": { photos: [], missing: [] } });
    setPhotos([{ id: "pgaaaa01", kind: "side", caption: "", section: null, after: null, photos: [photo(1)] }]);
    renderWithProviders(<PhotoSection />);
    expect(screen.getByTestId("photo-section")).toHaveAttribute("open");
    expect(await screen.findByTestId("photo-privacy")).toHaveTextContent("얼굴·차량번호·개인정보가 보이는 사진은 올리지 마세요.");
  });

  it("펼치면 안내·[사진 묶음 추가] → PC 는 끌어다 놓기 + 파일 선택, 두 장을 차례로 올려 묶음에 넣는다", async () => {
    const posts: RequestInit[] = [];
    const { calls } = mockFetch({ "/v1/photos/config": CONFIG, "/v1/photos": uploadRoute((i) => i && posts.push(i)) });
    const user = userEvent.setup();
    const { container } = renderWithProviders(<PhotoSection />);
    await user.click(screen.getByText("현황 사진 (선택)"));
    expect(await screen.findByTestId("photo-privacy")).toBeInTheDocument();
    expect(screen.getByText(/JPG·PNG·HEIC, 한 장 10MB 까지 · 제안서 전체 8장 · 올린 사진은 3일 안에/)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: /사진 묶음 추가/ }));
    expect(screen.getByTestId("photo-dropzone")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /파일 선택/ })).toBeInTheDocument();
    const input = screen.getByTestId("photo-file-input");
    expect(input).toHaveAttribute("accept", "image/jpeg,image/png,image/heic,image/heif");
    await user.upload(input, [png("a.png"), png("b.png")]);
    await waitFor(() => expect(currentPhotos()[0]?.photos).toHaveLength(2));
    // 몸통은 파일 그대로, application/octet-stream
    expect(posts).toHaveLength(2);
    expect((posts[0]!.headers as Record<string, string>)["content-type"]).toBe("application/octet-stream");
    expect(posts[0]!.body).toBeInstanceOf(File);
    expect(calls.filter((c) => c.url === "/v1/photos" && c.init?.method === "POST")).toHaveLength(2);
    // 요청에는 사진이 있는 묶음만 실린다
    expect(getIdea().request.photos).toHaveLength(1);
    expect(screen.getAllByTestId("photo-mark").map((x) => x.textContent)).toEqual(["(가)", "(나)"]);
    const preview = screen.getByTestId("photo-preview");
    expect(within(preview).getAllByRole("img")).toHaveLength(2);
    expect(within(preview).getByText("사진 1.", { exact: false })).toBeInTheDocument();
    await expectNoA11yViolations(container);
  });

  it("끌어다 놓아도 올린다", async () => {
    mockFetch({ "/v1/photos/config": CONFIG, "/v1/photos": uploadRoute() });
    setPhotos([{ id: "pgaaaa01", kind: "side", caption: "", section: null, after: null, photos: [] }]);
    renderWithProviders(<PhotoSection />);
    await act(async () => {
      fireEvent.click(screen.getByText("현황 사진 (선택)"));
    });
    const zone = await screen.findByTestId("photo-dropzone");
    await act(async () => {
      fireEvent.drop(zone, { dataTransfer: { files: [png("drop.png")] } });
    });
    await waitFor(() => expect(currentPhotos()[0]?.photos).toHaveLength(1));
  });

  it.each([
    [415, "photo_type", "JPG·PNG·HEIC"],
    [413, "photo_too_large", "너무 큽니다"],
    [429, "photo_rate", "잠시 뒤"],
    [507, "photo_disk", "저장 공간"],
    [409, "photo_staging_full", "지운 뒤"],
  ])("올리기 거절 %s %s → 사람 말로", async (status, code, part) => {
    mockFetch({
      "/v1/photos/config": CONFIG,
      "/v1/photos": (init?: RequestInit) =>
        init?.method === "POST"
          ? new Response(JSON.stringify({ type: "about:blank", title: "거절", status, detail: "", code }), { status, headers: { "content-type": "application/problem+json" } })
          : { photos: [], missing: [] },
    });
    const user = userEvent.setup();
    setPhotos([{ id: "pgaaaa01", kind: "side", caption: "", section: null, after: null, photos: [] }]);
    renderWithProviders(<PhotoSection />);
    await user.click(screen.getByText("현황 사진 (선택)"));
    await user.upload(await screen.findByTestId("photo-file-input"), png("x.png"));
    const result = await screen.findByRole("list", { name: "올리기 결과" });
    expect(result).toHaveTextContent(part);
    expect(result).not.toHaveTextContent(code);
    expect(currentPhotos()[0]!.photos).toHaveLength(0);
  });

  it("10MB 를 넘는 파일은 보내지 않는다", async () => {
    const { calls } = mockFetch({ "/v1/photos/config": CONFIG, "/v1/photos": uploadRoute() });
    const user = userEvent.setup();
    setPhotos([{ id: "pgaaaa01", kind: "side", caption: "", section: null, after: null, photos: [] }]);
    renderWithProviders(<PhotoSection />);
    await user.click(screen.getByText("현황 사진 (선택)"));
    const big = png("big.png");
    Object.defineProperty(big, "size", { value: 11 * 1024 * 1024 });
    await user.upload(await screen.findByTestId("photo-file-input"), big);
    expect(await screen.findByRole("list", { name: "올리기 결과" })).toHaveTextContent("10MB 까지");
    expect(calls.filter((c) => c.init?.method === "POST")).toHaveLength(0);
  });

  it("제안서 전체 8장 — 다 차면 묶음 추가·올리기를 막는다", async () => {
    mockFetch({ "/v1/photos/config": CONFIG, "/v1/photos": { photos: [], missing: [] } });
    const full: PhotoGroup[] = [
      { id: "pgaaaa01", kind: "sequence", caption: "a", section: null, after: null, photos: [1, 2, 3, 4, 5, 6].map((n) => photo(n)) },
      { id: "pgaaaa02", kind: "side", caption: "b", section: null, after: null, photos: [7, 8].map((n) => photo(n)) },
    ];
    setPhotos(full);
    renderWithProviders(<PhotoSection />);
    expect(await screen.findByRole("button", { name: /사진 묶음 추가/ })).toBeDisabled();
    expect(screen.getByText("사진은 제안서 전체에서 8장까지입니다.")).toBeInTheDocument();
    for (const b of screen.getAllByRole("button", { name: /파일 선택/ })) expect(b).toBeDisabled();
  });

  it("유형을 바꿔도 사진·이름표·덧붙임이 남고 머리 기호만 바뀐다", async () => {
    mockFetch({ "/v1/photos/config": CONFIG, "/v1/photos": { photos: [], missing: [] } });
    const user = userEvent.setup();
    setPhotos([{ id: "pgaaaa01", kind: "side", caption: "", section: null, after: null, photos: [{ ...photo(1), label: "점검" }, { ...photo(2), note: "2명" }] }]);
    renderWithProviders(<PhotoSection />);
    await screen.findByTestId("photo-privacy");
    await user.click(screen.getByRole("radio", { name: /순서/ }));
    expect(currentPhotos()[0]!.kind).toBe("sequence");
    expect(screen.getAllByTestId("photo-mark").map((x) => x.textContent)).toEqual(["①", "②"]);
    expect(screen.getByDisplayValue("2명")).toBeInTheDocument();
    expect(within(screen.getByTestId("photo-preview")).getByText("② · 2명")).toBeInTheDocument();
    await user.click(screen.getByRole("radio", { name: /나란히/ }));
    expect(currentPhotos()[0]!.photos.map((p) => [p.label, p.note])).toEqual([
      ["점검", ""],
      ["", "2명"],
    ]);
    expect(screen.getAllByTestId("photo-mark").map((x) => x.textContent)).toEqual(["(가)", "(나)"]);
  });

  it("순서 5장은 나란히로 못 바꾼다", async () => {
    mockFetch({ "/v1/photos/config": CONFIG, "/v1/photos": { photos: [], missing: [] } });
    setPhotos([{ id: "pgaaaa01", kind: "sequence", caption: "", section: null, after: null, photos: [1, 2, 3, 4, 5].map((n) => photo(n)) }]);
    renderWithProviders(<PhotoSection />);
    await screen.findByTestId("photo-privacy");
    expect(screen.getByRole("radio", { name: /나란히/ })).toBeDisabled();
    expect(screen.getByText(/'나란히' 묶음은 사진 4장까지입니다/)).toBeInTheDocument();
  });

  it("순서 바꾸기 — [뒤로] 누르면 번호가 다시 붙는다", async () => {
    mockFetch({ "/v1/photos/config": CONFIG, "/v1/photos": { photos: [], missing: [] } });
    const user = userEvent.setup();
    setPhotos([{ id: "pgaaaa01", kind: "sequence", caption: "", section: null, after: null, photos: [{ ...photo(1), label: "가" }, { ...photo(2), label: "나" }] }]);
    renderWithProviders(<PhotoSection />);
    await screen.findByTestId("photo-privacy");
    await user.click(screen.getByRole("button", { name: "① 뒤로" }));
    expect(currentPhotos()[0]!.photos.map((p) => p.label)).toEqual(["나", "가"]);
    expect(within(screen.getByTestId("photo-preview")).getByText("① 나")).toBeInTheDocument();
  });

  it("보관함에서 지워진 사진은 표시한다", async () => {
    mockFetch({ "/v1/photos/config": CONFIG, "/v1/photos": { photos: [], missing: [hex(1)] } });
    setPhotos([{ id: "pgaaaa01", kind: "side", caption: "", section: null, after: null, photos: [photo(1)] }]);
    renderWithProviders(<PhotoSection />);
    expect(await screen.findByText(/지워진 사진이 1장 있습니다/)).toBeInTheDocument();
    expect(photoGateProblem(currentPhotos(), new Set([hex(1)]))?.message).toContain("지워진 사진");
  });

  it("390px 용 — 사진은 한 줄에 2장(작은 화면), 터치 대상 44px", async () => {
    mockFetch({ "/v1/photos/config": CONFIG, "/v1/photos": { photos: [], missing: [] } });
    setPhotos([{ id: "pgaaaa01", kind: "side", caption: "", section: null, after: null, photos: [photo(1), photo(2), photo(3)] }]);
    renderWithProviders(<PhotoSection touch />);
    await screen.findByTestId("photo-privacy");
    expect(screen.getByRole("list", { name: "사진 1의 사진" })).toHaveClass("grid-cols-2");
    for (const b of screen.getAllByRole("button", { name: /앞으로|뒤로|자르기 위치|빼기/ })) expect(b).toHaveClass("size-11");
    // 터치 기기: 사진 찍기(카메라) + 앨범
    expect(screen.getByRole("button", { name: /사진 찍기/ })).toHaveClass("min-h-11");
    expect(screen.getByTestId("photo-camera-input")).toHaveAttribute("capture", "environment");
    expect(screen.getByRole("button", { name: /앨범에서 고르기/ })).toBeInTheDocument();
  });
});

describe("[초안 생성] 전 점검", () => {
  it("설명이 빈 묶음 → 번호와 함께 안내, 사진이 없는 새 묶음은 막지 않는다", () => {
    const groups: PhotoGroup[] = [
      { id: "pgaaaa01", kind: "side", caption: "", section: "method", after: null, photos: [photo(1)] },
      { id: "pgaaaa02", kind: "side", caption: "있음", section: null, after: null, photos: [photo(2)] },
      { id: "pgaaaa03", kind: "side", caption: "", section: null, after: null, photos: [] },
    ];
    expect(photoGateProblem(groups)).toEqual({ groupId: "pgaaaa01", message: "사진 설명을 적어 주세요 (사진 2)." });
    expect(photoGateProblem([groups[1]!, groups[2]!])).toBeNull();
  });
});
