import { useEffect } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { Navigate, Outlet, useLocation } from "react-router-dom";

import { AUTH_UNAUTHORIZED_EVENT } from "@systutor/shell/api/client";

import { clearClientSession } from "./session";
import { useAuthStore } from "./store";

export function shouldRedirectToLogin(token: string | null) {
  return !token;
}

export function RequireAuth() {
  const token = useAuthStore((state) => state.token);
  const location = useLocation();
  const queryClient = useQueryClient();

  useEffect(() => {
    const handleUnauthorized = () => {
      clearClientSession(queryClient);
    };
    window.addEventListener(AUTH_UNAUTHORIZED_EVENT, handleUnauthorized);
    return () => {
      window.removeEventListener(AUTH_UNAUTHORIZED_EVENT, handleUnauthorized);
    };
  }, [queryClient]);

  if (shouldRedirectToLogin(token)) {
    return <Navigate replace to="/login" state={{ from: location }} />;
  }

  return <Outlet />;
}
