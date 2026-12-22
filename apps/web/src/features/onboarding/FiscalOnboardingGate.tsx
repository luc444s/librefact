import { useQuery } from "@tanstack/react-query";
import type { ReactNode } from "react";

import { useAuthStore } from "../auth/store";
import { getOnboardingStatus, onboardingKeys, type OnboardingStatus } from "./api";
import { WelcomeOnboardingForm } from "./WelcomeOnboardingForm";

export function shouldBlockOnboarding(
  status: OnboardingStatus | null | undefined,
): boolean {
  return status?.required === true;
}

type FiscalOnboardingGateProps = {
  children: ReactNode;
};

export function FiscalOnboardingGate({ children }: FiscalOnboardingGateProps) {
  const token = useAuthStore((state) => state.token);
  const onboardingQuery = useQuery({
    queryKey: onboardingKeys.status,
    queryFn: getOnboardingStatus,
    enabled: Boolean(token),
  });

  if (!token) {
    return <>{children}</>;
  }

  if (onboardingQuery.isPending && !onboardingQuery.isError) {
    return (
      <div className="flex min-h-screen items-center justify-center text-sm text-muted-foreground">
        Cargando contexto del tenant...
      </div>
    );
  }

  if (onboardingQuery.isSuccess && shouldBlockOnboarding(onboardingQuery.data)) {
    return <WelcomeOnboardingForm initialStatus={onboardingQuery.data} />;
  }

  // Error de red, 404 o plugin deshabilitado: nunca bloquea ni cierra sesión.
  return <>{children}</>;
}
