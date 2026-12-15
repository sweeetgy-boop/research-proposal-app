/** 화면 격자 계산이 도메인 규칙(src/rra/domain/rules/photos.py)과 같은지 — 공용 시험 표 tests/fixtures/photos/layout_cases.json
 *  (규칙의 출력, 파이썬 시험 tests/domain/test_photos_layout_fixture.py 와 같은 파일)를 읽어 본다. 읽기만 한다. */
import cases from "../../../../tests/fixtures/photos/layout_cases.json";
import { ApiError } from "@/api/client";
import type { PhotoGroup, PhotoGroupKind } from "@/api/types-photos";
import {
  ARROW,
  ARROW_SHARE,
  GAP_SHARE,
  SINGLE_SHARE,
  cellAspect,
  cropBox,
  emptyGroup,
  fileRefusal,
  labelText,
  layout,
  measure,
  missingCaptions,
  movePhoto,
  newGroupId,
  numbering,
  photoErrorMessage,
  pyRound,
  resolve,
  slotsLeft,
  stepAfter,
  switchBlocked,
  switchKind,
  toGroupIn,
  withoutPhotos,
} from "./model";

// 표를 만든 도구(tests/tools/photo_layout_cases.py)와 같은 사진 — 숫자뿐
const SIZES = [
  [2000, 1500],
  [1500, 2000],
  [2000, 1125],
  [2000, 2000],
  [2000, 500],
  [600, 2000],
];
const LABELS = ["현재 상태", "", "점검 뒤", "작업 전", "작업 중", "작업 후"];
const NOTES = ["", "2명", "", "30분", "", ""];
const pid = (i: number) => i.toString(16).padStart(32, "0");
function photo(i: number) {
  const [w, h] = SIZES[i % SIZES.length]!;
  return {
    id: pid(i),
    label: LABELS[i % LABELS.length]!,
    note: NOTES[i % NOTES.length]!,
    focus_x: 0.5,
    focus_y: 0.5,
    width: w!,
    height: h!,
  };
}
function group(kind: PhotoGroupKind, count: number): PhotoGroup {
  return {
    id: "pgcase01",
    kind,
    caption: "",
    section: null,
    after: null,
    photos: Array.from({ length: count }, (_v, i) => photo(i)),
  };
}

describe("공용 시험 표 — 격자·이름표·칸 비율·크기", () => {
  it("나눔 값이 같다", () => {
    expect(cases.shares).toEqual({
      single: SINGLE_SHARE,
      gap: GAP_SHARE,
      arrow: ARROW_SHARE,
      arrow_text: ARROW,
    });
  });

  it.each(cases.grids.map((g) => [`${g.kind} ${g.count}장`, g] as const))(
    "%s",
    (_name, c) => {
      const kind = c.kind as PhotoGroupKind;
      const grid = layout(kind, c.count);
      expect(grid.rows).toEqual(c.rows);
      expect(grid.perRow).toBe(c.per_row);
      expect(grid.columns.map(([k]) => k)).toEqual(c.columns.map(([k]) => k));
      grid.columns.forEach(([, share], i) =>
        expect(share).toBeCloseTo(c.columns[i]![1] as number, 6),
      );
      expect(grid.blockShare).toBeCloseTo(c.block_share, 6);
      expect(grid.photoShare).toBeCloseTo(c.photo_share, 6);
      expect(grid.cells).toEqual(c.cells);
      const g = group(kind, c.count);
      expect(g.photos.map((_p, i) => labelText(g, i))).toEqual(c.labels);
      const aspect = cellAspect(g.photos);
      expect(aspect).toBeCloseTo(c.aspect, 6);
      const size = measure(grid, aspect, c.size.body_width);
      expect({
        width: size.width,
        height: size.height,
        photo_width: size.photoWidth,
        photo_height: size.photoHeight,
        column_widths: size.columnWidths,
      }).toEqual({
        width: c.size.width,
        height: c.size.height,
        photo_width: c.size.photo_width,
        photo_height: c.size.photo_height,
        column_widths: c.size.column_widths,
      });
    },
  );

  it.each(cases.aspects.map((a) => [JSON.stringify(a.sizes), a] as const))(
    "칸 비율 %s",
    (_n, c) => {
      const photos = c.sizes.map(([width, height]) => ({
        width: width!,
        height: height!,
      }));
      expect(cellAspect(photos)).toBeCloseTo(c.aspect, 6);
    },
  );

  it.each(
    cases.crops.map(
      (c) => [`${c.width}x${c.height} @${c.focus_x},${c.focus_y}`, c] as const,
    ),
  )("자르기 %s", (_n, c) => {
    // 표의 비율은 6자리로 자른 값이라 원래 분수로 되돌린다
    const exact =
      [16 / 9, 4 / 3, 1].find((a) => Math.abs(a - c.aspect) < 1e-5) ?? c.aspect;
    expect(cropBox(c.width, c.height, exact, c.focus_x, c.focus_y)).toEqual(
      c.box,
    );
  });

  it("번호 — 항목 순서 → 항목 안 위치(끝이 뒤) → 넣은 순서, 항목을 비우면 기본 항목", () => {
    const n = cases.numbering;
    const groups = resolve(
      n.groups.map((g) => ({ ...g })),
      undefined,
      n.default_section,
    );
    expect(numbering(groups, n.section_order, n.default_section)).toEqual(
      n.numbers,
    );
  });
});

describe("규칙", () => {
  it("파이썬 반올림 — .5 는 짝수 쪽", () => {
    expect([
      pyRound(0.5),
      pyRound(1.5),
      pyRound(2.5),
      pyRound(262.5),
      pyRound(2.4),
      pyRound(2.6),
    ]).toEqual([0, 2, 2, 262, 2, 3]);
  });

  it("이름표 — 나란히 1장·이름 없음은 줄이 없고, 덧붙임은 순서형에서만", () => {
    const one = { kind: "side" as const, photos: [{ label: "", note: "2명" }] };
    expect(labelText(one, 0)).toBe("");
    expect(labelText({ ...one, kind: "sequence" }, 0)).toBe("① · 2명");
    expect(
      labelText(
        {
          kind: "side",
          photos: [
            { label: "앞", note: "2명" },
            { label: "", note: "" },
          ],
        },
        0,
      ),
    ).toBe("(가) 앞");
  });

  it("순서를 바꾸면 머리 기호가 다시 붙는다(글은 사진을 따라간다)", () => {
    const g = { ...group("sequence", 3) };
    const moved = movePhoto(g, 0, 1);
    expect(moved.photos.map((p) => p.id)).toEqual([pid(1), pid(0), pid(2)]);
    expect(labelText(moved, 0)).toBe("① · 2명");
    expect(labelText(moved, 1)).toBe("② 현재 상태");
    expect(movePhoto(g, 0, -1)).toBe(g); // 맨 앞에서 앞으로는 그대로
  });

  it("유형을 바꿔도 사진·이름표·덧붙임이 남는다", () => {
    const g = group("side", 3);
    const seq = switchKind(g, "sequence");
    expect(seq.photos).toEqual(g.photos);
    expect(labelText(seq, 1)).toBe("② · 2명");
    const back = switchKind(seq, "side");
    expect(back.photos).toEqual(g.photos);
    expect(labelText(back, 1)).toBe("(나)");
  });

  it("순서 5장은 나란히로 못 바꾼다 — 사유", () => {
    const g = group("sequence", 5);
    expect(switchBlocked(g, "side")).toContain("4장까지");
    expect(() => switchKind(g, "side")).toThrow("4장 이하로");
    expect(switchBlocked(g, "sequence")).toBeNull();
  });

  it("제안서 전체 8장 상한 — 남은 자리", () => {
    const a = group("sequence", 6);
    const b = { ...group("side", 1), id: "pgbbbb01" };
    expect(slotsLeft(b, [a])).toBe(1); // 6 + 1 = 7 → 1장 더
    expect(slotsLeft({ ...b, photos: [] }, [a, group("side", 2)])).toBe(0);
    expect(slotsLeft(group("side", 3), [])).toBe(1); // 나란히 상한 4
  });

  it("설명이 빈 묶음 번호", () => {
    const groups: PhotoGroup[] = [
      { ...group("side", 1), id: "pgaaaa01", section: "method", caption: "" },
      {
        ...group("side", 1),
        id: "pgaaaa02",
        section: "tech_importance",
        caption: "있음",
      },
    ];
    expect(missingCaptions(groups)).toEqual([2]);
  });

  it("위치 한 칸씩 — 끝(null)·맨 앞(0)", () => {
    expect(stepAfter(null, 3, -1)).toBe(2);
    expect(stepAfter(2, 3, 1)).toBeNull();
    expect(stepAfter(0, 3, -1)).toBe(0);
    expect(stepAfter(1, 3, -1)).toBe(0);
    expect(stepAfter(null, 0, -1)).toBeNull(); // 빈 항목은 맨 앞 = 끝
  });

  it("요청 몸통 — 사진은 id·이름표·자르기만(픽셀 크기 없음)", () => {
    const body = toGroupIn(group("side", 2), false);
    expect(body.id).toBeUndefined();
    expect(Object.keys(body.photos[0]!).sort()).toEqual([
      "focus_x",
      "focus_y",
      "id",
      "label",
      "note",
    ]);
  });

  it("묶음 id 꼴", () => {
    expect(newGroupId()).toMatch(/^pg[0-9a-z]{4,16}$/);
    expect(emptyGroup().kind).toBe("side");
  });

  it("캐시 키용 — 사진을 뗀 입력", () => {
    expect(withoutPhotos({ goal: "x", photos: [] })).toEqual({ goal: "x" });
  });
});

describe("오류 문구", () => {
  const err = (status: number, detail: string, code?: string) =>
    new ApiError({
      type: "about:blank",
      title: "오류",
      status,
      detail,
      ...(code ? { code } : {}),
    });
  it("서버 문구가 있으면 그대로", () => {
    expect(
      photoErrorMessage(
        err(413, "사진 한 장은 10MB 까지입니다.", "photo_too_large"),
      ),
    ).toBe("사진 한 장은 10MB 까지입니다.");
  });
  it.each([
    [413, "photo_too_large", "너무 큽니다"],
    [415, "photo_type", "JPG·PNG·HEIC"],
    [415, "photo_heic_unavailable", "HEIC"],
    [429, "photo_rate", "잠시 뒤"],
    [507, "photo_disk", "저장 공간"],
    [409, "photo_staging_full", "지운 뒤"],
    [409, "photos_off", "꺼져"],
  ])("%s %s → 사람 말", (status, code, part) => {
    const m = photoErrorMessage(
      err(status, "요청을 처리하지 못했습니다.", code),
    );
    expect(m).toContain(part);
    expect(m).not.toContain(code);
  });
  it("코드 없이 상태 번호만", () => {
    expect(photoErrorMessage(err(507, ""))).toContain("저장 공간");
  });
  it("올리기 전 크기 검사", () => {
    expect(fileRefusal({ size: 11 * 1024 * 1024 }, 10)).toContain("10MB");
    expect(fileRefusal({ size: 1000 }, 10)).toBeNull();
  });
});
