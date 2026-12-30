import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { QueryClientProvider } from "@tanstack/react-query";
import { BrowserRouter } from "react-router";
import "./index.css";
import App from "./App";
import { LogoutGate } from "@/features/auth/LogoutGate";
import { ToastProvider } from "@/components/ui/toast";
import { makeQueryClient } from "@/api/queryClient";
import { answerOtherTabs } from "@/auth/beforeLogout";
import { watchWindow } from "@/auth/leave";

watchWindow();
answerOtherTabs();
const queryClient = makeQueryClient();

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <QueryClientProvider client={queryClient}>
      <BrowserRouter>
        <ToastProvider>
          <LogoutGate>
            <App />
          </LogoutGate>
        </ToastProvider>
      </BrowserRouter>
    </QueryClientProvider>
  </StrictMode>,
);
