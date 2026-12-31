"""인쇄 자식 프로세스 (ADR 0147) — 표준 입력의 HTML 을 크로미움으로 찍어 표준 출력에 낸다.

    출력 = JSON 한 줄 {"ok": true, "overflows": [[칸, 넘친 길이, 가장 긴 칸], …],
            "lead_lines": 본문의 줄 수} + PDF 바이트
           또는 {"ok": false, "error": "<까닭>"}

부모(`chromium.py`)가 최소 환경 변수만 주고 띄운다. 문서 하나 말고는 어떤 요청도 보내지 않으며,
하나라도 나가려 하거나 다른 주소로 옮겨 가면 찍지 않는다. 쪽의 스크립트는 돌지 않는다.
"""

from __future__ import annotations

import json
import os
import sys
from typing import Any

URL = "https://periodical.invalid/"
WIDTH, HEIGHT = 1240, 1754  # 쪽 틀의 자 — 폭 1240 = 210mm
SCALE = 210 / 25.4 * 96 / WIDTH
ARGS = [
    "--host-resolver-rules=MAP * ~NOTFOUND",
    "--disable-background-networking",
    "--disable-component-update",
    "--disable-sync",
    "--no-first-run",
]
# 넘친 칸 — 본문의 아래끝(바닥글 위 24·쪽 아래 출처 위 12), 오른쪽 여백(90), 한 줄이어야 하는
# 글, 칸보다 넓은 큰 글,
# 도해 밖으로 나간 글. 1px 까지는 봐준다
MEASURE = """() => {
  const over = new Map(), longest = new Map(), BOX = '.card,.sources,.box';
  const add = (slot, by) => { if (by > 1) over.set(slot, Math.max(over.get(slot) || 0, by)); };
  const boxes = (el) => {
    const out = [], walk = document.createTreeWalker(el, NodeFilter.SHOW_TEXT);
    for (let n = walk.nextNode(); n; n = walk.nextNode()) {
      if (!n.data.trim()) continue;
      const r = document.createRange(); r.selectNodeContents(n);
      out.push(...r.getClientRects());
    }
    return out;
  };
  const bottom = (el) => Math.max(0, ...boxes(el).map((b) => b.bottom),
    ...[...el.querySelectorAll(BOX)].map((c) => c.getBoundingClientRect().bottom),
    el.matches(BOX) ? el.getBoundingClientRect().bottom : 0);
  for (const page of document.querySelectorAll('.p')) {
    const p = page.getBoundingClientRect(), foot = page.querySelector('.pf');
    for (const el of page.querySelectorAll('[data-slot]')) {
      const slot = el.dataset.slot, right = Math.max(0, ...boxes(el).map((b) => b.right));
      add(slot, right - (p.right - 90));
      for (const svg of el.querySelectorAll('svg')) {
        const view = svg.viewBox.baseVal;
        for (const t of svg.querySelectorAll('text')) {
          const b = t.getBBox();
          add(slot, Math.max(-b.x, b.x + b.width - view.width, b.y + b.height - view.height - 6));
        }
      }
    }
    for (const el of page.querySelectorAll('[data-line]')) {
      const tops = boxes(el).map((b) => b.top);
      if (tops.length) add(el.dataset.slot, Math.max(...tops) - Math.min(...tops));
    }
    for (const el of page.querySelectorAll('[data-fit]')) {
      const b = el.getBoundingClientRect();
      add(el.closest('[data-slot]').dataset.slot,
          Math.max(0, ...boxes(el).map((x) => x.right)) - b.right);
    }
    const body = page.querySelector('[data-end]');
    if (!body || !foot) continue;
    const feet = page.querySelector('.feet');  // 쪽 아래 출처가 있으면 그 줄이 끝이다
    const limit = (feet || foot).getBoundingClientRect().top - (feet ? 12 : 24);
    // 줄일 수 있는 글 칸 가운데 가장 긴 것 — 도해·출처·안내와 다른 칸을 품은 칸은 뺀다
    let tall = 0, most = '';
    for (const el of body.querySelectorAll('[data-slot]')) {
      if (el.querySelector('svg,[data-slot]')) continue;
      if (['sources', 'notes'].includes(el.dataset.slot)) continue;
      const high = el.getBoundingClientRect().height;
      if (high > tall) { tall = high; most = el.dataset.slot; }
    }
    const past = (slot, el) => {
      const by = bottom(el) - limit;
      add(slot, by);
      if (by > 1) longest.set(slot, most);
    };
    past('page.' + page.dataset.page, body);
    for (const el of body.querySelectorAll('[data-slot]')) past(el.dataset.slot, el);
  }
  return [...over].map(([slot, by]) => [slot, Math.round(by * 10) / 10,
    longest.get(slot) || '']);
}"""
# 핵심 기사 본문의 줄 수 — 작은 출처 번호는 조금 올라가 있어 반 줄까지는 같은 줄로 본다
LINES = """() => {
  const el = document.querySelector('[data-slot="lead.body"]');
  if (!el) return 0;
  const r = document.createRange(); r.selectNodeContents(el);
  const half = parseFloat(getComputedStyle(el).lineHeight) / 2;
  let lines = 0, last = -Infinity;
  for (const y of [...r.getClientRects()].map((b) => b.bottom).sort((a, b) => a - b)) {
    if (y - last > half) { lines += 1; last = y; }
  }
  return lines;
}"""


class Refused(Exception):
    """찍지 않는다. 글은 까닭의 이름."""


def run(html: str, *, sandbox: bool = True) -> tuple[list[Any], int, bytes]:
    from playwright.sync_api import Error, Route, sync_playwright

    blocked = 0

    def serve(route: Route) -> None:
        nonlocal blocked
        first = route.request.is_navigation_request() and route.request.url == URL
        if first and not served:
            served.append(True)
            route.fulfill(status=200, content_type="text/html; charset=utf-8", body=html)
        else:
            blocked += 1
            route.abort()

    served: list[bool] = []
    with sync_playwright() as p:
        try:
            browser = p.chromium.launch(chromium_sandbox=sandbox, args=ARGS)
        except Exception as exc:  # noqa: BLE001 — 없는 것과 뜨지 못한 것을 나눈다
            missing = "Executable doesn't exist" in str(exc)
            raise Refused("no_browser" if missing else "browser_failed") from None
        context = browser.new_context(
            java_script_enabled=False, service_workers="block", accept_downloads=False,
            viewport={"width": WIDTH, "height": HEIGHT},
        )  # fmt: skip
        context.route("**/*", serve)
        page = context.new_page()
        page.emulate_media(media="print")
        try:
            page.goto(URL)
            page.evaluate("() => document.fonts.ready.then(() => 1)")
            overflows, lines = page.evaluate(MEASURE), page.evaluate(LINES)
            # A4: 쪽 크기는 CSS(mm), 1240 자는 배율로 — format="A4" 는 가장자리에 흰 줄이 생긴다
            pdf = page.pdf(prefer_css_page_size=True, print_background=True, scale=SCALE)
        except Error:  # 재는 동안 다른 주소로 옮겨 가면 재던 쪽이 사라진다
            if blocked:
                raise Refused("request_blocked") from None
            raise
        moved = page.url != URL or len(page.frames) != 1 or len(context.pages) != 1
        browser.close()
    if blocked or moved:
        raise Refused("request_blocked")
    return overflows, lines, pdf


def main() -> int:
    options = json.loads(sys.argv[1]) if len(sys.argv) > 1 else {}
    try:
        os.nice(int(options.get("nice", 5)))
    except OSError:  # 차례를 양보하지 못해도 찍는다
        pass
    out = sys.stdout.buffer
    try:
        html = sys.stdin.buffer.read().decode("utf-8")
        overflows, lines, pdf = run(html, sandbox=bool(options.get("sandbox", True)))
    except Refused as exc:
        out.write(json.dumps({"ok": False, "error": str(exc)}).encode() + b"\n")
        return 0
    except ModuleNotFoundError:
        out.write(json.dumps({"ok": False, "error": "no_browser"}).encode() + b"\n")
        return 0
    told = {"ok": True, "overflows": overflows, "lead_lines": lines}
    out.write(json.dumps(told).encode() + b"\n" + pdf)
    return 0


if __name__ == "__main__":
    sys.exit(main())
