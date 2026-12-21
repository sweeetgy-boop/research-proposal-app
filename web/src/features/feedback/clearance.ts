/** 떠 있는 단추를 화면 아래에 붙어 있는 막대(단계 이동 막대·저장 막대·유사과제 요약 막대 …) 위로 올리는 계산.
 *  막대 이름을 알지 않는다 — 단추 자리의 세로줄을 아래에서부터 짚어 보며 `position: fixed|sticky` 인 것이 덮고 있는
 *  동안 올라간다(앞으로 생길 막대도 피한다). 좁은 화면(360px)에서도 같은 방식이다.
 *
 *  스크롤이 멈춘 뒤(`restBottom`)에는 본문의 조작 요소(입력 칸·글 칸 크기 조절 모서리·단추·링크·고르기 칸)도 피한
 *  빈자리를 찾는다 — 단추 폭 전체(왼쪽·가운데·오른쪽 세로줄)를 짚되, 기본 자리(막대 위)에서 위로 `REST_RANGE` 안에서만.
 *  거기에 빈자리가 없으면 기본 자리에 그대로 둔다(숨기지 않는다 — 조작 요소의 오른쪽 끝 몇 px 를 가릴 수 있고, 같은 일은
 *  메뉴의 "오류·건의"로도 된다). 스크롤하는 동안은 이 계산을 하지 않는다(단추가 따라 뛰지 않게). */

export const BASE_GAP = 16; // 막대가 없을 때 화면 아래에서 띄우는 거리(px)
export const BAR_GAP = 8; // 막대 위에 띄우는 거리
const STEP = 6; // 짚는 간격
const MAX_RATIO = 0.6; // 화면 높이의 이만큼 위로는 올리지 않는다(덮개가 화면 전체면 기본 자리)
/** 본문 조작 요소를 피해 기본 자리에서 위로 옮기는 한도(px) — 멀리 뛰어다니지 않게 */
export const REST_RANGE = 160;
/** 본문의 조작 요소 — 단추가 덮으면 누르거나 쓸 수 없다 */
export const CONTROL_SELECTOR =
  "button, a[href], input:not([type=hidden]), textarea, select, summary, [role=button], [role=link], [role=tab], [role=checkbox], [role=radio], [role=switch], [role=combobox], [contenteditable=true]";

type Probe = (x: number, y: number) => Element[];

/** 그 요소나 조상 가운데 `fixed|sticky` 가 있는가 — 알림 쪽지처럼 고정된 틀 안의 것도 덮개로 본다 */
function pinned(el: Element | null, own: Element | null, cache: Map<Element, boolean>): boolean {
  if (!el || el === document.documentElement || el === document.body) return false;
  if (own && (el === own || own.contains(el))) return false;
  let hit = cache.get(el);
  if (hit === undefined) {
    const pos = window.getComputedStyle(el).position;
    hit = pos === "fixed" || pos === "sticky" || pinned(el.parentElement, own, cache);
    cache.set(el, hit);
  }
  return hit;
}

/** 본문 조작 요소인가 — 단추 자신(과 그 안)은 아니다 */
function control(el: Element, own: Element | null): boolean {
  if (own && (el === own || own.contains(el))) return false;
  return typeof el.matches === "function" && el.matches(CONTROL_SELECTOR);
}

/** 모달 대화상자가 열려 있는가 — 그동안은 뒤 화면을 짚을 수 없으니 자리를 바꾸지 않는다 */
export function modalOpen(): boolean {
  return typeof document.querySelector === "function" && document.querySelector("dialog[open]") !== null;
}

function finder(probe?: Probe): Probe | null {
  if (probe) return probe;
  return typeof document.elementsFromPoint === "function" && typeof document.elementFromPoint === "function"
    ? (px, py) => document.elementsFromPoint(px, py)
    : null;
}

/** 단추 아래쪽을 화면 아래에서 몇 px 띄울지(막대만 피한다). own = 단추 자신(짚을 때 빼낸다), x = 단추의 가로 가운데 */
export function clearBottom(own: Element | null, x: number, probe?: Probe): number {
  const find = finder(probe);
  if (!find) return BASE_GAP;
  try {
    return scan(own, x, find, null) ?? BASE_GAP;
  } catch {
    return BASE_GAP; // 짚을 수 없는 환경(시험용 DOM 등) — 기본 자리
  }
}

/** 스크롤이 멈춘 뒤의 자리 — 막대와 본문 조작 요소를 함께 피한 아래 여백. `columns` = 단추 폭의 세로줄(왼쪽·가운데·
 *  오른쪽). 기본 자리(막대만 피한 자리)에서 위로 `REST_RANGE` 안에 빈자리가 없으면 기본 자리. */
export function restBottom(own: Element | null, x: number, columns: readonly number[], probe?: Probe): number {
  const find = finder(probe);
  if (!find) return BASE_GAP;
  try {
    const bars = scan(own, x, find, null) ?? BASE_GAP;
    const top = window.innerHeight - (bars + REST_RANGE - BAR_GAP); // 빈자리의 아래 끝이 이보다 아래여야 한다
    return scan(own, x, find, columns.length ? columns : [x], top) ?? bars;
  } catch {
    return BASE_GAP;
  }
}

/** 아래에서부터 짚어 단추가 들어갈 첫 빈자리. `columns` 를 주면 그 세로줄의 조작 요소도 덮개로 보고, `highest`(빈자리 아래
 *  끝이 올라갈 수 있는 화면 y) 안에 빈자리가 없으면 null */
function scan(
  own: Element | null,
  x: number,
  find: Probe,
  columns: readonly number[] | null,
  highest = -Infinity,
): number | null {
  const height = window.innerHeight;
  const cache = new Map<Element, boolean>();
  const bar = (y: number) => find(x, y).some((el) => pinned(el, own, cache));
  const covered = columns
    ? (y: number) => bar(y) || columns.some((cx) => find(cx, y).some((el) => control(el, own)))
    : bar;
  const box = own?.getBoundingClientRect();
  const need = (box && box.height > 0 ? box.height : 40) + BASE_GAP; // 단추 높이 + 위아래 여유
  const limit = Math.max(height * (1 - MAX_RATIO), highest);
  // 아래에서부터 — 덮인 곳은 건너뛰고, 단추가 들어갈 만큼 비어 있는 첫 자리를 찾는다
  // (막대와 그 위 알림 쪽지 사이의 좁은 틈에는 들어가지 않는다)
  let y = height - 2;
  while (y > limit) {
    if (covered(y)) {
      y -= STEP;
      continue;
    }
    let blocked = -1;
    for (let t = y - STEP; t > y - need; t -= STEP) {
      if (covered(t)) {
        blocked = t;
        break;
      }
    }
    if (blocked < 0) break;
    y = blocked - STEP;
  }
  // 막대만 볼 때: 화면 전체를 덮는 것(대화상자·메뉴) — 그 아래에 있으니 기본 자리. 조작 요소까지 볼 때: 빈자리 없음
  if (y <= limit) return columns ? null : BASE_GAP;
  if (y >= height - 2) return BASE_GAP; // 아래가 비어 있다
  return Math.ceil(height - y) + BAR_GAP;
}
