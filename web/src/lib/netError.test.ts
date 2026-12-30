import { errorText } from "./netError";

it.each(["Failed to fetch", "Load failed", "Load failed (example.invalid)", "NetworkError when attempting to fetch resource.", "The network connection was lost."])("%s 는 우리말로 보인다", (message) => {
  expect(errorText(new TypeError(message))).toBe("서버에 연결할 수 없습니다.");
});
it("그 밖의 글은 그대로 둔다", () => {
  expect(errorText(new Error("파일이 너무 큽니다."))).toBe("파일이 너무 큽니다.");
});
