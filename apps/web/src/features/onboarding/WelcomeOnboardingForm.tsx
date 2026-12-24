import { useMutation, useQueryClient } from "@tanstack/react-query";
import { FormEvent, useEffect, useState } from "react";

import { Alert } from "@systutor/shell/ui/alert";
import { Button } from "@systutor/shell/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@systutor/shell/ui/card";
import { Input } from "@systutor/shell/ui/input";

import {
  getOnboardingStatus,
  onboardingKeys,
  startOnboarding,
  type OnboardingStatus,
} from "./api";

export type OnboardingFormValues = {
  ruc: string;
  sol_user: string;
  sol_password: string;
};

export const ONBOARDING_STAGES = [
  "Iniciando sesión en SUNAT con tus credenciales SOL...",
  "Creando tu usuario secundario y asignando los permisos necesarios...",
  "Solicitando el Certificado Digital Tributario y descargándolo desde Reniec...",
  "Instalando el certificado en tu empresa y verificando la configuración...",
] as const;

export function onboardingStageIndex(elapsedSeconds: number): number {
  if (elapsedSeconds < 12) return 0;
  if (elapsedSeconds < 35) return 1;
  if (elapsedSeconds < 70) return 2;
  return 3;
}

export function formatElapsedTime(elapsedSeconds: number): string {
  const total = Math.max(0, Math.floor(elapsedSeconds));
  const minutes = Math.floor(total / 60);
  const seconds = total % 60;
  return `${minutes}:${String(seconds).padStart(2, "0")}`;
}

export function validateOnboardingForm(values: OnboardingFormValues): string | null {
  if (!/^\d{11}$/.test(values.ruc.trim())) {
    return "El RUC debe tener 11 dígitos.";
  }
  if (!values.sol_user.trim()) {
    return "Ingresa el usuario SOL.";
  }
  if (!values.sol_password) {
    return "Ingresa la contraseña SOL.";
  }
  return null;
}

type WelcomeOnboardingFormProps = {
  initialStatus?: OnboardingStatus;
};

export function WelcomeOnboardingForm({ initialStatus }: WelcomeOnboardingFormProps) {
  const queryClient = useQueryClient();
  const [ruc, setRuc] = useState("");
  const [solUser, setSolUser] = useState("");
  const [solPassword, setSolPassword] = useState("");
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [elapsedSeconds, setElapsedSeconds] = useState(0);
  const [status, setStatus] = useState<OnboardingStatus | undefined>(initialStatus);

  useEffect(() => {
    setStatus(initialStatus);
  }, [initialStatus]);

  const mutation = useMutation({
    mutationFn: startOnboarding,
    onSuccess: async (data) => {
      setSolPassword("");
      setErrorMessage(null);
      setStatus(data);
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: onboardingKeys.certificate }),
        queryClient.invalidateQueries({ queryKey: onboardingKeys.status }),
      ]);
    },
    onError: (error: Error) => {
      setErrorMessage(
        error.message ||
          "No se pudo completar el onboarding fiscal. Revisa los datos e inténtalo nuevamente.",
      );
    },
  });

  const running = status?.status === "RUNNING";
  const pending = mutation.isPending || running;

  useEffect(() => {
    if (!running) return;
    let cancelled = false;
    const timer = window.setInterval(async () => {
      try {
        const next = await getOnboardingStatus();
        if (cancelled) return;
        setStatus(next);
        if (next.status !== "RUNNING") {
          await Promise.all([
            queryClient.invalidateQueries({ queryKey: onboardingKeys.status }),
            queryClient.invalidateQueries({ queryKey: onboardingKeys.certificate }),
          ]);
        }
      } catch {
        // La provisión sigue en segundo plano; se reintenta en el próximo tick.
      }
    }, 3000);
    return () => {
      cancelled = true;
      window.clearInterval(timer);
    };
  }, [running, queryClient]);

  useEffect(() => {
    if (!pending) {
      setElapsedSeconds(0);
      return;
    }
    const startedAt = Date.now();
    setElapsedSeconds(0);
    const timer = window.setInterval(() => {
      setElapsedSeconds(Math.floor((Date.now() - startedAt) / 1000));
    }, 1000);
    return () => window.clearInterval(timer);
  }, [pending]);

  function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const validation = validateOnboardingForm({
      ruc,
      sol_user: solUser,
      sol_password: solPassword,
    });
    if (validation) {
      setErrorMessage(validation);
      return;
    }
    setErrorMessage(null);
    mutation.mutate({
      ruc: ruc.trim(),
      sol_user: solUser.trim(),
      sol_password: solPassword,
    });
  }

  const stageIndex = onboardingStageIndex(elapsedSeconds);
  const stageLabel = ONBOARDING_STAGES[stageIndex];
  const lastErrorMessage =
    errorMessage ?? status?.last_error_message ?? null;

  return (
    <main className="flex min-h-screen items-center justify-center bg-background px-4 py-8">
      <Card className="w-full max-w-lg">
        <CardHeader>
          <CardTitle>Bienvenido a Librefact</CardTitle>
          <CardDescription>
            Para habilitar la facturación electrónica de tu empresa necesitamos configurar
            tu Certificado Digital Tributario. Ingresa tus credenciales SOL y el sistema
            creará automáticamente tu usuario secundario, asignará los permisos y descargará
            e instalará tu certificado SUNAT.
          </CardDescription>
        </CardHeader>
        <CardContent>
          <form className="space-y-4" onSubmit={handleSubmit}>
            {lastErrorMessage ? (
              <Alert title="No se pudo completar la configuración">
                {lastErrorMessage}
              </Alert>
            ) : null}

            <div className="space-y-2">
              <label className="text-sm font-medium text-foreground" htmlFor="onboarding-ruc">
                RUC
              </label>
              <Input
                id="onboarding-ruc"
                inputMode="numeric"
                autoComplete="off"
                placeholder="20123456789"
                value={ruc}
                disabled={pending}
                onChange={(event) => setRuc(event.target.value)}
              />
            </div>

            <div className="space-y-2">
              <label className="text-sm font-medium text-foreground" htmlFor="onboarding-sol-user">
                Usuario SOL
              </label>
              <Input
                id="onboarding-sol-user"
                autoComplete="username"
                placeholder="Usuario SOL principal"
                value={solUser}
                disabled={pending}
                onChange={(event) => setSolUser(event.target.value)}
              />
            </div>

            <div className="space-y-2">
              <label className="text-sm font-medium text-foreground" htmlFor="onboarding-sol-password">
                Contraseña SOL
              </label>
              <Input
                id="onboarding-sol-password"
                type="password"
                autoComplete="current-password"
                placeholder="Contraseña SOL"
                value={solPassword}
                disabled={pending}
                onChange={(event) => setSolPassword(event.target.value)}
              />
            </div>

            <p className="text-xs text-muted-foreground">
              La provisión puede tardar varios minutos mientras SUNAT procesa el usuario
              secundario y el certificado. No cierres esta ventana.
            </p>

            {pending ? (
              <div
                aria-live="polite"
                aria-busy="true"
                className="space-y-3 rounded-md border border-border bg-muted/30 p-4"
              >
                <div className="flex items-center gap-3">
                  <span className="relative grid h-9 w-9 shrink-0 place-items-center">
                    <span className="absolute inset-0 rounded-full border-2 border-border" />
                    <span className="absolute inset-0 animate-spin rounded-full border-2 border-transparent border-t-primary border-r-primary" />
                    <span className="onboarding-step-dot h-2.5 w-2.5 rounded-full bg-primary" />
                  </span>
                  <div className="min-w-0">
                    <p className="text-sm font-medium text-foreground">{stageLabel}</p>
                    <p className="text-xs text-muted-foreground">
                      Paso {stageIndex + 1} de {ONBOARDING_STAGES.length} · Esperando a SUNAT · {formatElapsedTime(elapsedSeconds)}
                    </p>
                  </div>
                </div>
                <div
                  className="onboarding-progress"
                  role="progressbar"
                  aria-label="Provisión de usuario secundario y certificado en curso"
                >
                  <div className="onboarding-progress-bar" />
                </div>
                <div className="grid grid-cols-4 gap-1.5">
                  {ONBOARDING_STAGES.map((stage, index) => (
                    <span
                      key={stage}
                      className={`h-1 rounded-full transition-colors duration-500 ${
                        index < stageIndex
                          ? "bg-primary/70"
                          : index === stageIndex
                            ? "bg-primary"
                            : "bg-border"
                      }`}
                    />
                  ))}
                </div>
                <p className="text-xs text-muted-foreground">
                  Mantén esta ventana abierta mientras SUNAT completa la provisión. La
                  pantalla continuará automáticamente cuando termine.
                </p>
              </div>
            ) : null}

            <Button className="w-full" type="submit" disabled={pending}>
              {pending
                ? "Configurando certificado y usuario secundario..."
                : "Configurar facturación electrónica"}
            </Button>
          </form>
        </CardContent>
      </Card>
    </main>
  );
}
