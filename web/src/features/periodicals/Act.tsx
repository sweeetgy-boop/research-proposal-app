/** 단추와 그것이 막힌 까닭 — 까닭은 단추 옆에 말로 적는다 */
import * as React from "react";
import { Button, type ButtonProps } from "@/components/ui/button";

export const BUSY = "하는 일이 끝나면 누를 수 있습니다.";

export function Act({ why, children, ...props }: ButtonProps & { /** 막힌 까닭 — 없으면 누를 수 있다 */ why?: string | false | null }) {
  const id = React.useId();
  return (
    <span className="inline-flex flex-wrap items-center gap-2">
      <Button {...props} disabled={props.disabled || !!why} aria-describedby={why ? id : undefined}>
        {children}
      </Button>
      {why && (
        <span id={id} className="text-sm text-muted-foreground">
          {why}
        </span>
      )}
    </span>
  );
}
