import { lazy, Suspense } from "react";
import { Navigate, Route, Routes } from "react-router";
import { Layout } from "@/components/Layout";
import { RequireAuth } from "@/auth/RequireAuth";
import { ScreenFallback } from "@/app/FeatureScreen";
import { featureRoutes } from "@/app/routes";
import { useRegistry, useServerFeatures } from "@/app/useFeatures";

// 경로별 코드 분할 — 첫 화면(로그인·입력)만 먼저 받는다.
const Login = lazy(() => import("@/routes/Login"));
const Home = lazy(() => import("@/routes/Home"));
const Idea = lazy(() => import("@/routes/Idea"));
const Precheck = lazy(() => import("@/routes/Precheck"));
const Clarify = lazy(() => import("@/routes/Clarify"));
const Brief = lazy(() => import("@/routes/Brief"));
const RunLayout = lazy(() => import("@/routes/run/RunLayout"));
const Progress = lazy(() => import("@/routes/run/Progress"));
const Draft = lazy(() => import("@/routes/run/Draft"));
const Edit = lazy(() => import("@/routes/run/Edit"));
const Versions = lazy(() => import("@/routes/run/Versions"));
const FinalReview = lazy(() => import("@/routes/run/FinalReview"));
const Finalize = lazy(() => import("@/routes/run/Finalize"));
const SubmitCheck = lazy(() => import("@/routes/run/SubmitCheck"));
const RunIdea = lazy(() => import("@/routes/run/RunIdea"));
const RunPrecheck = lazy(() => import("@/routes/run/RunPrecheck"));
const Search = lazy(() => import("@/routes/Search"));

/** 화면 등록 — 제안서 작성 흐름(`/new…`, `/runs/:id/…`)과 홈·자료 검색은 여기에, 그 밖의 화면은 각 기능의
 *  `features/<기능>/feature.tsx` 가 등록하고(기능 등록 틀, ADR 0091) 아래 `featureRoutes` 한 군데에서 펼친다. */
export default function App() {
  const registry = useRegistry();
  const features = useServerFeatures();
  return (
    <Suspense fallback={<ScreenFallback />}>
      <Routes>
        <Route element={<Layout />}>
          <Route path="/login" element={<Login />} />
          <Route index element={<Home />} />
          <Route element={<RequireAuth />}>
            <Route path="/new" element={<Idea />} />
            <Route path="/new/precheck" element={<Precheck />} />
            <Route path="/new/brief" element={<Brief />} />
            <Route path="/new/clarify" element={<Clarify />} />
            <Route path="/runs/:id" element={<RunLayout />}>
              <Route index element={<Progress />} />
              <Route path="idea" element={<RunIdea />} />
              <Route path="precheck" element={<RunPrecheck />} />
              <Route path="draft" element={<Draft />} />
              <Route path="edit" element={<Edit />} />
              <Route path="versions" element={<Versions />} />
              <Route path="final-review" element={<FinalReview />} />
              <Route path="submit-check" element={<SubmitCheck />} />
              <Route path="finalize" element={<Finalize />} />
            </Route>
            <Route path="/search" element={<Search />} />
          </Route>
          {featureRoutes(registry.routes, features)}
          <Route path="*" element={<Navigate to="/" replace />} />
        </Route>
      </Routes>
    </Suspense>
  );
}
