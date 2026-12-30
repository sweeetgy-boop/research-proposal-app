/** 편집 도구 막대 — 위에 붙어 따라온다. 단추를 눌러도 글의 커서와 선택이 그대로 남게 `mousedown` 에서 포커스를 옮기지 않는다. */
import * as React from "react";
import { Bold, CloudOff, CloudUpload, Heading, History, List, Redo2, Save, Sparkles, Undo2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import type { Desk } from "./desk";
import { statusText } from "./model";

const keep = (e: React.MouseEvent) => e.preventDefault();
const apple = /Mac|iPhone|iPad/.test(navigator.userAgent);
const combo = (key: string) => (apple ? `⌘${key}` : `Ctrl+${key}`);

function Tool({ label, hint, pressed, disabled, onClick, children }: { label: string; hint?: string; pressed?: boolean; disabled?: boolean; onClick: () => void; children: React.ReactNode }) {
  return (
    <Button
      variant={pressed ? "secondary" : "ghost"}
      size="icon"
      aria-label={label}
      aria-pressed={pressed}
      title={hint ? `${label} (${hint})` : label}
      disabled={disabled}
      onMouseDown={keep}
      onClick={onClick}
    >
      {children}
    </Button>
  );
}

export function Toolbar({ desk, busy, readOnly, rewriting, onRewrite, onSave, onVersions }: { desk: Desk; busy: boolean; readOnly: boolean; /** AI 고치기를 펼쳤는가 */ rewriting: boolean; /** 없으면 AI 고치기를 쓰지 않는다 */ onRewrite?: () => void; onSave: () => void; onVersions: () => void }) {
  const { session, marks } = desk;
  const { status } = session;
  const locked = readOnly || status.kind === "locked" || status.kind === "gone";
  const bad = ["offline", "login", "conflict", "locked", "rejected", "gone"].includes(status.kind);
  const Icon = bad ? CloudOff : CloudUpload;
  return (
    <div className="flex flex-wrap items-center gap-1 rounded-lg border bg-card px-2 py-1 shadow-card" role="group" aria-label="편집 도구">
      <Tool label="실행 취소" hint={combo("Z")} disabled={!desk.canUndo || locked} onClick={() => desk.undo()}>
        <Undo2 aria-hidden="true" />
      </Tool>
      <Tool label="다시 실행" hint={combo("Shift+Z")} disabled={!desk.canRedo || locked} onClick={() => desk.redo()}>
        <Redo2 aria-hidden="true" />
      </Tool>
      <Tool label="굵게" hint={combo("B")} pressed={marks.bold} disabled={!marks.canBold || locked} onClick={() => desk.bold()}>
        <Bold aria-hidden="true" />
      </Tool>
      {marks.headings && (
        <Tool label="제목" disabled={locked} onClick={() => desk.block("heading")}>
          <Heading aria-hidden="true" />
        </Tool>
      )}
      {marks.lists && (
        <Tool label="목록" disabled={locked} onClick={() => desk.block("list")}>
          <List aria-hidden="true" />
        </Tool>
      )}
      {onRewrite && desk.rewritable !== false && (
        <Button variant={rewriting ? "secondary" : "ghost"} size="sm" aria-expanded={rewriting} disabled={locked || status.kind === "conflict" || desk.rewritable === null} title="고른 문단을 AI 로 다시 씁니다" onMouseDown={keep} onClick={onRewrite}>
          <Sparkles aria-hidden="true" />
          AI로 고치기
        </Button>
      )}
      <p className="order-last flex w-full items-center gap-1.5 px-1 text-xs text-muted-foreground sm:order-none sm:w-auto sm:flex-1" data-testid="editor-status" data-state={status.kind}>
        <Icon className="size-4 shrink-0" aria-hidden="true" />
        {readOnly ? "보기만" : statusText(status, session.working)}
      </p>
      <div className="ml-auto flex gap-1">
        <Button variant="outline" size="sm" onClick={onVersions}>
          <History aria-hidden="true" />
          이전 버전
        </Button>
        <Button size="sm" onMouseDown={keep} onClick={onSave} disabled={busy || readOnly || desk.shut || session.halted || !session.unversioned} title={combo("S")}>
          <Save aria-hidden="true" />
          {busy ? "저장하는 중" : "저장"}
        </Button>
      </div>
    </div>
  );
}
