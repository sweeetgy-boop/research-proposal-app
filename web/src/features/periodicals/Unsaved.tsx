/** 저장이 매끄럽지 않을 때의 말 — 함께 고친 자리 정하기, 저장이 거절된 까닭 */
import { ProblemBanner } from "@/components/ProblemBanner";
import { UntrustedText } from "@/components/UntrustedText";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { codeOf, NoAnswer } from "./api";
import { getAt, valueOf } from "./model";
import type { Draft } from "./useDraft";

/** `place` 는 자리의 이름, `names` 는 자료·주제의 제목 */
export function Clashes<T>({ draft, place, names = () => undefined, why = "그사이 다른 화면에서 같은 칸을 고쳤습니다. 하나씩 정하면 저장할 수 있습니다." }: { draft: Draft<T>; place: (path: string[]) => string; names?: (id: string) => string | undefined; why?: string }) {
  if (!draft.clashes.length) return null;
  return (
    <Alert variant="warning" role="alert">
      <AlertDescription className="min-w-0 flex-1 space-y-2">
        <p className="font-semibold">{why}</p>
        <ul className="space-y-2" aria-label="겹친 칸">
          {draft.clashes.map((c) => (
            <li key={c.path.join(".")} className="space-y-1 border-t pt-2">
              <UntrustedText as="p" className="font-semibold" text={place(c.path)} />
              <p className="break-words">
                저장된 내용: <UntrustedText text={valueOf(c.theirs, c.path, names)} />
              </p>
              <p className="break-words">
                내 내용: <UntrustedText text={valueOf(getAt(draft.value, c.path), c.path, names)} />
              </p>
              <div className="flex flex-wrap gap-2">
                <Button size="sm" variant="outline" onClick={() => draft.settle(c, false)}>
                  내 것으로 두기
                </Button>
                <Button size="sm" variant="outline" onClick={() => draft.settle(c, true)}>
                  저장된 것으로 바꾸기
                </Button>
              </div>
            </li>
          ))}
        </ul>
      </AlertDescription>
    </Alert>
  );
}

/** 거절된 까닭. 다른 곳에서 먼저 고쳤으면 화면은 이미 새 내용이라 "새로 고치라"고 하지 않는다. `mine` = 쓰던 것이 남아 있는 칸 */
export function Refused({ error, mine = false, again = mine ? "한 번 보고 다시 저장해 주십시오." : "다시 눌러 주십시오." }: { error: unknown; mine?: boolean; /** 다음에 할 일 */ again?: string }) {
  if (error instanceof NoAnswer) {
    return (
      <Alert variant="destructive" role="alert">
        <AlertDescription>서버가 답하지 않아 저장하지 못했습니다. {mine ? `쓰던 것은 그대로 있습니다. 연결을 확인하고, ${again}` : `연결을 확인하고, ${again}`}</AlertDescription>
      </Alert>
    );
  }
  if (codeOf(error) !== "version_conflict") return <ProblemBanner error={error} />;
  return (
    <Alert variant="warning" role="alert">
      <AlertDescription>
        {mine
          ? `아직 저장하지 못했습니다. 그사이 다른 곳에서 이 호를 고쳐, 그 내용을 이 화면에 합쳐 놓았습니다. 쓰던 것은 그대로 있습니다. ${again}`
          : `그사이 다른 곳에서 이 호를 고쳐 방금 누른 것은 저장하지 못했습니다. 화면은 이미 새 내용입니다. ${again}`}
      </AlertDescription>
    </Alert>
  );
}
