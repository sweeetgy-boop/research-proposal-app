/** 오류·건의 대화상자를 여는 신호 — 메뉴의 "오류·건의"(onSelect)와 떠 있는 단추가 같은 대화상자를 쓴다.
 *  단추가 아직 그려지지 않았을 때(나눠 받는 중) 온 신호는 하나 남겨 두었다가 단추가 듣기 시작할 때 넘긴다. */
type Listener = () => void;

const listeners = new Set<Listener>();
let pending = false;

export function openFeedback(): void {
  if (listeners.size === 0) {
    pending = true;
    return;
  }
  listeners.forEach((l) => l());
}

export function onOpenFeedback(listener: Listener): () => void {
  listeners.add(listener);
  if (pending) {
    pending = false;
    listener();
  }
  return () => {
    listeners.delete(listener);
  };
}
