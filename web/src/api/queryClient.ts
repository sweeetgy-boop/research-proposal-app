/** 앱 전체의 조회 캐시. 다시 읽었는데 볼 수 없다(403)거나 없다(404)는 답이 오면 전에 받은 내용을 버린다 — 조회 라이브러리는
 *  오류가 나도 앞의 내용을 쥐고 있어, 화면이 그것을 계속 그릴 수 있다(공유가 끊긴 문서, 지운 과제). 화면마다 가리지 않고 여기 한 곳에서
 *  버리므로 새 화면도 따로 할 일이 없다 (ADR 0142). */
import { QueryCache, QueryClient } from "@tanstack/react-query";
import { isApiError } from "./client";

const refused = (e: unknown) => isApiError(e) && (e.status === 403 || e.status === 404);

export function makeQueryClient(): QueryClient {
  return new QueryClient({
    queryCache: new QueryCache({
      onError: (error, query) => {
        if (refused(error) && query.state.data !== undefined) query.setState({ data: undefined });
      },
    }),
    defaultOptions: {
      queries: {
        retry: (count, err) => !(isApiError(err) && err.status < 500) && count < 2,
        refetchOnWindowFocus: false,
        staleTime: 5_000,
      },
    },
  });
}
