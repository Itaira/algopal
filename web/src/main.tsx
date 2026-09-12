import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import "@fontsource-variable/geist";
import "@fontsource-variable/geist-mono";
import "./styles/tokens.css";
import "./styles/base.css";
import "./styles/components.css";
import "./styles/pages.css";
import { App } from "./App";

// After a rebuild, an open tab may ask for code chunks that no longer exist: reload once to get the new build.
window.addEventListener("vite:preloadError", () => {
  if (sessionStorage.getItem("reloaded-for-build") !== "1") {
    sessionStorage.setItem("reloaded-for-build", "1");
    location.reload();
  }
});
window.addEventListener("load", () => setTimeout(() => sessionStorage.removeItem("reloaded-for-build"), 10_000));

const qc = new QueryClient({
  defaultOptions: { queries: { staleTime: 10_000, refetchOnWindowFocus: true, retry: 1 } },
});

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <QueryClientProvider client={qc}>
      <App />
    </QueryClientProvider>
  </StrictMode>,
);
