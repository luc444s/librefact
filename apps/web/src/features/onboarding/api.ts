import { apiRequest } from "@systutor/shell/api/client";

const CONFIGURACION_BASE = "/api/v1/plugins/configuracion";

export type OnboardingStatusValue =
  | "PENDING"
  | "RUNNING"
  | "COMPLETED"
  | "FAILED";

export type OnboardingStatus = {
  required: boolean;
  status: OnboardingStatusValue;
  certificate_configured: boolean;
  secondary_user_configured: boolean;
  ruc: string | null;
  sol_user: string | null;
  secondary_user: string | null;
  last_error_code: string | null;
  last_error_message: string | null;
  completed_at: string | null;
};

export type StartOnboardingPayload = {
  ruc: string;
  sol_user: string;
  sol_password: string;
};

export const onboardingKeys = {
  status: ["configuracion", "onboarding"] as const,
  certificate: ["configuracion", "certificate"] as const,
};

export async function getOnboardingStatus(): Promise<OnboardingStatus> {
  return apiRequest(`${CONFIGURACION_BASE}/billing/onboarding`);
}

export async function startOnboarding(
  payload: StartOnboardingPayload,
): Promise<OnboardingStatus> {
  return apiRequest(`${CONFIGURACION_BASE}/billing/onboarding`, {
    method: "POST",
    body: JSON.stringify(payload),
  });
}
