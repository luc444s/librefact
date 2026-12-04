import { useMutation } from "@tanstack/react-query";
import { FormEvent, useEffect, useRef, useState } from "react";
import { Navigate, useLocation, useNavigate } from "react-router-dom";

import { login } from "./api";
import { useAuthStore } from "./store";
import { MODE_FALLBACK_PATH } from "../../features/shell/navigation";
import { readStoredUiMode } from "../../features/shell/ui-mode-store";
import { useUiModeStore } from "../../features/shell/ui-mode-store";
import { ApiError } from "@systutor/shell/api/client";
import { Alert } from "@systutor/shell/ui/alert";
import { Button } from "@systutor/shell/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@systutor/shell/ui/card";
import { Input } from "@systutor/shell/ui/input";

type LocationState = {
  from?: {
    pathname?: string;
  };
};

export function LoginPage() {
  const token = useAuthStore((state) => state.token);
  const setSession = useAuthStore((state) => state.setSession);
  const hydrateUserContext = useAuthStore((state) => state.hydrateUserContext);
  const setUiMode = useUiModeStore((state) => state.setMode);
  const navigate = useNavigate();
  const location = useLocation();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  // El aterrizaje post-login depende del modo de navegación guardado:
  // dinámico -> Centro de ventas, clásico -> Dashboard.
  const defaultRedirect = MODE_FALLBACK_PATH[readStoredUiMode()];
  const from = (location.state as LocationState | null)?.from?.pathname ?? defaultRedirect;

  const loggedInRef = useRef(false);

  const loginMutation = useMutation({
    mutationFn: login,
    onSuccess: (response) => {
      setSession(response.access_token);
      hydrateUserContext(response.user);
      loggedInRef.current = true;
      const isPlatformAdmin = response.user.permissions.includes("core.platform.admin");
      if (!isPlatformAdmin) {
        setUiMode("dynamic");
      }
      if (response.user.category === "driver") {
        navigate("/app/logistics/vehicle-sessions", { replace: true });
      } else if (!isPlatformAdmin) {
        navigate(MODE_FALLBACK_PATH.dynamic, { replace: true });
      } else {
        navigate(from, { replace: true });
      }
    },
  });

  useEffect(() => {
    if (token && !loggedInRef.current) {
      navigate(defaultRedirect, { replace: true });
    }
  }, [navigate, token]);

  if (token && !loggedInRef.current) {
    return <Navigate replace to={defaultRedirect} />;
  }

  function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    loginMutation.mutate({ email, password });
  }

  const errorMessage =
    loginMutation.error instanceof ApiError
      ? loginMutation.error.message
      : loginMutation.error
        ? "No fue posible iniciar sesion."
        : null;

  return (
    <main className="flex min-h-screen items-center justify-center px-4 py-8">
      <Card className="w-full max-w-md">
        <CardHeader>
          <CardTitle>SYSTUTOR</CardTitle>
          <CardDescription>
            Inicia sesion para acceder al shell del core y revisar el estado del sistema.
          </CardDescription>
        </CardHeader>
        <CardContent>
          <form className="space-y-4" onSubmit={handleSubmit}>
            {errorMessage ? <Alert title="Login fallido">{errorMessage}</Alert> : null}

            <div className="space-y-2">
              <label className="text-sm font-medium text-foreground" htmlFor="email">
                Correo electrónico
              </label>
              <Input
                id="email"
                type="email"
                autoComplete="email"
                placeholder="tu@empresa.com"
                value={email}
                onChange={(event) => setEmail(event.target.value)}
              />
            </div>

            <div className="space-y-2">
              <label className="text-sm font-medium text-foreground" htmlFor="password">
                Contraseña
              </label>
              <Input
                id="password"
                type="password"
                autoComplete="current-password"
                value={password}
                onChange={(event) => setPassword(event.target.value)}
              />
            </div>

            <Button className="w-full" disabled={loginMutation.isPending} type="submit">
              {loginMutation.isPending ? "Ingresando..." : "Ingresar"}
            </Button>
          </form>
        </CardContent>
      </Card>
    </main>
  );
}
