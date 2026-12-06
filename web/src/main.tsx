import React from "react";
import ReactDOM from "react-dom/client";
import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import { QueryClient, QueryClientProvider, useQuery } from "@tanstack/react-query";
import "@fontsource-variable/fraunces/opsz.css";
import "@fontsource-variable/fraunces/opsz-italic.css";
import "@fontsource/instrument-sans/400.css";
import "@fontsource/instrument-sans/500.css";
import "@fontsource/ibm-plex-mono/400.css";
import "./styles/tokens.css";
import "./styles/base.css";
import { ApiError, api } from "./api";
import { SignIn } from "./routes/SignIn";
import { Inbox } from "./routes/Inbox";
import { Settings } from "./routes/Settings";
import { PageLoader } from "./components/Loader";

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      retry: (n, err) => !(err instanceof ApiError && err.status < 500) && n < 2,
      refetchOnWindowFocus: true,
    },
  },
});

function RequireAuth({ children }: { children: React.ReactElement }) {
  const me = useQuery({ queryKey: ["me"], queryFn: api.me });
  if (me.isPending)
    return <PageLoader hint="This can take up to a minute if InboxIQ hasn't been used for a while." />;
  if (me.error instanceof ApiError && me.error.status === 401) return <Navigate to="/" replace />;
  if (me.error) return <p style={{ padding: 24 }}>Could not reach the server. Try again shortly.</p>;
  return children;
}

ReactDOM.createRoot(document.getElementById("root")!).render(
  <React.StrictMode>
    <QueryClientProvider client={queryClient}>
      <BrowserRouter>
        <Routes>
          <Route path="/" element={<SignIn />} />
          <Route path="/inbox" element={<RequireAuth><Inbox /></RequireAuth>} />
          <Route path="/settings" element={<RequireAuth><Settings /></RequireAuth>} />
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </BrowserRouter>
    </QueryClientProvider>
  </React.StrictMode>,
);
