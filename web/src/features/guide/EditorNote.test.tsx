import { screen } from "@testing-library/react";
import { mockFetch, renderWithProviders } from "@/test/utils";
import { EditorNote } from "./EditorNote";

it("편집 화면을 쓰는 서버에서만 쓰는 법을 보인다", async () => {
  mockFetch({ "/healthz": { status: "ok", features: { editor: true } } });
  const { unmount } = renderWithProviders(<EditorNote />);
  expect(await screen.findByText("두 화면에서 고칠 때")).toBeVisible();
  unmount();
  mockFetch({ "/healthz": { status: "ok", features: { editor: false } } });
  renderWithProviders(<EditorNote />);
  expect(await screen.findByText(/지금은 쓰지 않습니다/)).toBeVisible();
  expect(screen.queryByText("두 화면에서 고칠 때")).toBeNull();
});
