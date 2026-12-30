/** 단추와 그것이 막힌 까닭 — 까닭은 단추 옆에 말로 적는다 */
import * as React from "react";
import { Button, type ButtonProps } from "@/components/ui/button";
import { cn } from "@/lib/utils";

export const BUSY = "하는 일이 끝나면 누를 수 있습니다.";
export const SLOW = "저장하고 있습니다. 서버의 답이 늦어 기다리는 중입니다.";
const SLOW_MS = 3_000;

/** `on` 이 3초 넘게 이어졌는가 */
function useSlow(on: boolean): boolean {
  const [slow, setSlow] = React.useState(false);
  React.useEffect(() => {
    if (!on) return;
    const timer = setTimeout(() => setSlow(true), SLOW_MS);
    return () => {
      clearTimeout(timer);
      setSlow(false);
    };
  }, [on]);
  return on && slow;
}

type Props = ButtonProps & {
  /** 막힌 까닭 — 없으면 누를 수 있다 */
  why?: string | false | null;
  /** 저장하는 중 — 두 번 눌리지 않게 하되, 초점을 잃지 않도록 disabled 로 만들지 않는다 */
  pending?: boolean;
};
export function Act({ why, pending = false, children, className, onClick, ...props }: Props) {
  const id = React.useId();
  const slow = useSlow(pending);
  const said = slow ? SLOW : why;
  return (
    <span className="inline-flex flex-wrap items-center gap-2">
      <Button
        {...props}
        className={cn(pending && "cursor-default opacity-50", className)}
        disabled={!pending && (props.disabled || !!why)}
        aria-disabled={pending || undefined}
        aria-describedby={said ? id : undefined}
        onClick={pending ? (e) => e.preventDefault() : onClick}
      >
        {children}
      </Button>
      {said && (
        <span id={id} role={slow ? "status" : undefined} className="text-sm text-muted-foreground">
          {said}
        </span>
      )}
    </span>
  );
}
