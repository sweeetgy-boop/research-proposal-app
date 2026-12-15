/** 미리보기 격자 — HWPX 와 같은 칸(fr 비율)·1장 70% 가운데·순서형 화살표와 이어짐 화살표·이름표 줄·설명 줄 */
import { fireEvent, render, screen, within } from "@testing-library/react";
import type { PhotoGroup, PhotoGroupKind, PhotoGroupOut } from "@/api/types-photos";
import { PhotoGroupView, viewFromLocal, viewFromServer } from "./PhotoGroupView";
import { PhotoCropDialog } from "./PhotoCropDialog";

const hex = (n: number) => n.toString(16).padStart(32, "0");
const group = (kind: PhotoGroupKind, count: number, caption = "설명"): PhotoGroup => ({
  id: "pgview01",
  kind,
  caption,
  section: null,
  after: null,
  photos: Array.from({ length: count }, (_v, i) => ({ id: hex(i + 1), label: i === 0 ? "처음" : "", note: "", focus_x: 0.5, focus_y: 0.25, width: 2000, height: 1500 })),
});
const url = (id: string) => `/v1/photos/${id}/image`;

function renderLocal(kind: PhotoGroupKind, count: number, number: number | null = 1) {
  const view = viewFromLocal(group(kind, count), number, url)!;
  return render(<PhotoGroupView view={view} />);
}

describe("미리보기 격자", () => {
  it("나란히 1장 — 폭 70% 가운데, 이름이 없으면 이름표 줄 없음", () => {
    const view = viewFromLocal({ ...group("side", 1), photos: [{ ...group("side", 1).photos[0]!, label: "" }] }, 1, url)!;
    render(<PhotoGroupView view={view} />);
    const grid = screen.getByTestId("photo-grid");
    expect(grid).toHaveClass("mx-auto");
    expect(grid.style.width).toBe("70%");
    expect(grid.querySelector("[data-label-row]")).toBeNull();
    expect(screen.getByText("사진 1. 설명")).toBeInTheDocument();
  });

  it("나란히 2장 — 사진·빈칸·사진, 같은 칸 비율, 자르기 위치는 object-position", () => {
    renderLocal("side", 2);
    const row = screen.getByTestId("photo-grid").querySelector("[data-row='0']") as HTMLElement;
    expect(row.style.gridTemplateColumns).toBe("minmax(0, 0.49fr) minmax(0, 0.02fr) minmax(0, 0.49fr)");
    const imgs = screen.getAllByRole("img");
    expect(imgs).toHaveLength(2);
    expect(imgs[0]!.style.objectPosition).toBe("50% 25%");
    expect(imgs[0]!.className).toContain("object-cover");
    expect(screen.getByText("(가) 처음")).toBeInTheDocument();
    expect(screen.getByText("(나)")).toBeInTheDocument();
  });

  it("나란히 4장은 2×2, 3장은 한 줄", () => {
    const { unmount } = renderLocal("side", 4);
    expect(screen.getByTestId("photo-grid").querySelectorAll("[data-row]")).toHaveLength(2);
    unmount();
    renderLocal("side", 3);
    expect(screen.getByTestId("photo-grid").querySelectorAll("[data-row]")).toHaveLength(1);
  });

  it("순서 5장 — 한 줄 3장 + 화살표, 윗줄 끝 이어짐 화살표, 아랫줄 2장, 번호 이름표", () => {
    renderLocal("sequence", 5);
    const rows = screen.getByTestId("photo-grid").querySelectorAll("[data-row]");
    expect(rows).toHaveLength(2);
    expect(rows[0]!.querySelectorAll("[data-cell='arrow']")).toHaveLength(3); // 사이 2 + 이어짐 1
    expect(rows[1]!.querySelectorAll("[data-cell='arrow']")).toHaveLength(1);
    expect(rows[1]!.querySelectorAll("[data-cell='photo']")).toHaveLength(2);
    expect(screen.getByText("① 처음")).toBeInTheDocument();
    expect(screen.getByText("⑤")).toBeInTheDocument();
  });

  it("서버 응답 모양 그대로 그린다", () => {
    const out: PhotoGroupOut = {
      id: "pgk3x9a2",
      number: 2,
      kind: "side",
      kind_label: "나란히",
      caption: "배수로",
      caption_line: "사진 2. 배수로",
      section: "tech_importance",
      section_title: "2-가-(2) 기술적 중요도",
      after: null,
      referenced: true,
      grid: { rows: [[0, 1]], per_row: 2, columns: [["photo", 0.49], ["gap", 0.02], ["photo", 0.49]], cells: [[["photo", 0], ["gap", null], ["photo", 1]]], block_share: 1, photo_share: 0.49, aspect: 1.333333 },
      photos: [
        { id: hex(1), label: "앞", note: "", label_text: "(가) 앞", focus_x: 0.5, focus_y: 0.5, width: 2000, height: 1500, url: "/v1/runs/x/photos/a/image" },
        { id: hex(2), label: "", note: "", label_text: "(나)", focus_x: 0.5, focus_y: 0.5, width: 2000, height: 1500, url: "/v1/runs/x/photos/b/image" },
      ],
    };
    render(<PhotoGroupView view={viewFromServer(out)} />);
    expect(screen.getByText("사진 2. 배수로")).toBeInTheDocument();
    expect(within(screen.getByTestId("photo-group-view")).getAllByRole("img")).toHaveLength(2);
  });
});

describe("자르기 미리보기", () => {
  it("세로 사진을 4:3 칸에 — 위아래가 잘리고 화살표 키로 옮긴다, [가운데로]", () => {
    const onApply = vi.fn();
    render(<PhotoCropDialog open url="/x.png" width={1500} height={2000} aspect={4 / 3} focusX={0.5} focusY={0.5} onApply={onApply} onClose={() => undefined} />);
    const frame = screen.getByTestId("crop-frame");
    // cropBox(1500, 2000, 4/3) = (0, 438, 1500, 1125) → 위 21.9%, 높이 56.25%
    expect(frame.style.height).toBe("56.25%");
    expect(screen.getByText(/위아래가 잘립니다/)).toBeInTheDocument();
    fireEvent.keyDown(frame, { key: "ArrowDown" });
    fireEvent.keyDown(frame, { key: "ArrowLeft" }); // 좌우는 넘치지 않아 그대로
    fireEvent.click(screen.getByRole("button", { name: "적용" }));
    expect(onApply).toHaveBeenCalledWith(0.5, 0.55);
    fireEvent.click(screen.getByRole("button", { name: "가운데로" }));
    fireEvent.click(screen.getByRole("button", { name: "적용" }));
    expect(onApply).toHaveBeenLastCalledWith(0.5, 0.5);
  });

  it("칸과 비율이 같으면 '잘리는 곳이 없습니다'", () => {
    render(<PhotoCropDialog open url="/x.png" width={2000} height={1500} aspect={2000 / 1500} focusX={0.5} focusY={0.5} onApply={() => undefined} onClose={() => undefined} />);
    expect(screen.getByText("잘리는 곳이 없습니다.")).toBeInTheDocument();
  });

  it("작은 화면에서는 대화 상자가 화면 전체", () => {
    render(<PhotoCropDialog open url="/x.png" width={2000} height={1500} aspect={1} focusX={0.5} focusY={0.5} onApply={() => undefined} onClose={() => undefined} />);
    expect(document.querySelector("dialog")!.className).toContain("max-sm:w-screen");
  });
});
