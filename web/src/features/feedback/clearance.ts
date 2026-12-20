/** 떠 있는 단추를 화면 아래에 붙어 있는 막대(단계 이동 막대·저장 막대·유사과제 요약 막대 …) 위로 올리는 계산.
 *  막대 이름을 알지 않는다 — 단추 자리의 세로줄을 아래에서부터 짚어 보며 `position: fixed|sticky` 인 것이 덮고 있는
 *  동안 올라간다(앞으로 생길 막대도 피한다). 좁은 화면(360px)에서도 같은 방식이다. */

export const BASE_GAP = 16; // 막대가 없을 때 화면 아래에서 띄우는 거리(px)
export const BAR_GAP = 8; // 막대 위에 띄우는 거리
const STEP = 6; // 짚는 간격
const MAX_RATIO = 0.6; // 화면 높이의 이만큼 위로는 올리지 않는다(덮개가 화면 전체면 기본 자리)

type Probe = (x: number, y: number) => Element[];

function pinned(el: Element, own: Element | null, cache: Map<Element, boolean>): boolean {
  if (own && (el === own || own.contains(el))) return false;
  if (el === document.documentElement || el === document.body) return false;
  let hit = cache.get(el);
  if (hit === undefined) {
    const pos = window.getComputedStyle(el).position;
    hit = pos === "fixed" || pos === "sticky";
    cache.set(el, hit);
  }
  return hit;
}

/** 단추 아래쪽을 화면 아래에서 몇 px 띄울지. own = 단추 자신(짚을 때 빼낸다), x = 단추의 가로 가운데 */
export function clearBottom(own: Element | null, x: number, probe?: Probe): number {
  const find: Probe | null =
    probe ??
    (typeof document.elementsFromPoint === "function" && typeof document.elementFromPoint === "function"
      ? (px, py) => document.elementsFromPoint(px, py)
      : null);
  if (!find) return BASE_GAP;
  try {
    return scan(own, x, find);
  } catch {
    return BASE_GAP; // 짚을 수 없는 환경(시험용 DOM 등) — 기본 자리
  }
}

function scan(own: Element | null, x: number, find: Probe): number {
  const height = window.innerHeight;
  const cache = new Map<Element, boolean>();
  const covered = (y: number) => find(x, y).some((el) => pinned(el, own, cache));
  let y = height - 2;
  if (!covered(y)) return BASE_GAP;
  const limit = height * (1 - MAX_RATIO);
  while (y > limit && covered(y)) y -= STEP;
  if (y <= limit) return BASE_GAP; // 화면 전체를 덮는 것(대화상자·메뉴) — 그 아래에 있으니 기본 자리
  return Math.ceil(height - y) + BAR_GAP;
}
