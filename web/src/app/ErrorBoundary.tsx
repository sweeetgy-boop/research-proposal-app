/** 화면 조각 하나의 오류를 그 자리에 가둔다 — 나눠 받는 코드(`lazy`)를 받지 못했거나 그리다가 오류가 나도
 *  화면 전체가 사라지지 않고 그 자리에 짧은 안내만 보인다. 과제 폴더의 패널(기능마다 하나)과 등록된 화면이 쓴다.
 *  `resetKey` 가 바뀌면(다른 과제·다른 주소로 옮기면) 다시 그려 본다. 오류 내용은 화면에 내보내지 않는다. */
import * as React from "react";

interface Props {
  /** 오류가 났을 때 그 자리에 보일 것 */
  fallback: React.ReactNode;
  /** 이 값이 바뀌면 오류 상태를 풀고 다시 그린다 */
  resetKey?: string;
  children: React.ReactNode;
}

interface State {
  failed: boolean;
  key: string | undefined;
}

export class ErrorBoundary extends React.Component<Props, State> {
  state: State = { failed: false, key: this.props.resetKey };

  static getDerivedStateFromError(): Partial<State> {
    return { failed: true };
  }

  static getDerivedStateFromProps(props: Props, state: State): Partial<State> | null {
    return props.resetKey !== state.key ? { failed: false, key: props.resetKey } : null;
  }

  componentDidCatch(error: unknown) {
    // 오류 종류만 남긴다(문구에 사용자 글이 섞일 수 있다)
    console.error("화면 조각을 그리지 못했습니다:", error instanceof Error ? error.name : "오류");
  }

  render() {
    return this.state.failed ? this.props.fallback : this.props.children;
  }
}
