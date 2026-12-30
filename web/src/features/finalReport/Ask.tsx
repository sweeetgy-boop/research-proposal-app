/** 한 번 더 묻기 — 열리면 [그대로 두기]에 초점이 가고, 그만두면 묻게 한 단추로 돌아간다. */
import * as React from "react";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";

interface Props {
  label: string;
  /** 하는 단추의 이름 */
  yes: string;
  onYes: () => void;
  onNo: () => void;
  disabled?: boolean;
  className?: string;
  children: React.ReactNode;
}

export function Ask({ label, yes, onYes, onNo, disabled, className, children }: Props) {
  const no = React.useRef<HTMLButtonElement>(null);
  React.useEffect(() => no.current?.focus({ preventScroll: true }), []);
  return (
    <div role="alertdialog" aria-label={label} className={cn("flex flex-wrap items-center gap-2 rounded-md border border-destructive/40 p-2 text-sm", className)}>
      <div className="min-w-0 break-words">{children}</div>
      <Button size="sm" variant="destructive" disabled={disabled} onClick={onYes}>
        {yes}
      </Button>
      <Button ref={no} size="sm" variant="outline" onClick={onNo}>
        그대로 두기
      </Button>
    </div>
  );
}
