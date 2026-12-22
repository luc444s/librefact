import { describe, expect, it } from "vitest";

import { onboardingKeys, type OnboardingStatus } from "./features/onboarding/api";
import { shouldBlockOnboarding } from "./features/onboarding/FiscalOnboardingGate";
import {
  formatElapsedTime,
  ONBOARDING_STAGES,
  onboardingStageIndex,
  validateOnboardingForm,
} from "./features/onboarding/WelcomeOnboardingForm";

function status(overrides: Partial<OnboardingStatus> = {}): OnboardingStatus {
  return {
    required: false,
    status: "COMPLETED",
    certificate_configured: true,
    secondary_user_configured: true,
    ruc: "20123456789",
    sol_user: "PRIMARY1",
    secondary_user: "BOT12345",
    last_error_code: null,
    last_error_message: null,
    completed_at: "2026-01-01T00:00:00+00:00",
    ...overrides,
  };
}

describe("FiscalOnboardingGate rules", () => {
  it("only blocks when a successful response has required=true", () => {
    expect(shouldBlockOnboarding(status({ required: true, certificate_configured: false }))).toBe(true);
    expect(shouldBlockOnboarding(status({ required: false }))).toBe(false);
    // Ante error/404 no hay data: el gate no bloquea ni llamaría al helper con required=true.
    expect(shouldBlockOnboarding(undefined)).toBe(false);
    expect(shouldBlockOnboarding(null)).toBe(false);
  });

  it("keeps certificate invalidation key aligned with configuracion", () => {
    expect(onboardingKeys.certificate).toEqual(["configuracion", "certificate"]);
    expect(onboardingKeys.status).toEqual(["configuracion", "onboarding"]);
  });
});

describe("WelcomeOnboardingForm validation", () => {
  it("requires an 11 digit RUC and non-empty SOL credentials", () => {
    expect(
      validateOnboardingForm({
        ruc: "20123456789",
        sol_user: "PRIMARY1",
        sol_password: "secret",
      }),
    ).toBeNull();
    expect(
      validateOnboardingForm({ ruc: "123", sol_user: "PRIMARY1", sol_password: "secret" }),
    ).toContain("11 dígitos");
    expect(
      validateOnboardingForm({
        ruc: "2012345678A",
        sol_user: "PRIMARY1",
        sol_password: "secret",
      }),
    ).toContain("11 dígitos");
    expect(
      validateOnboardingForm({
        ruc: "20123456789",
        sol_user: "   ",
        sol_password: "secret",
      }),
    ).toContain("usuario SOL");
    expect(
      validateOnboardingForm({
        ruc: "20123456789",
        sol_user: "PRIMARY1",
        sol_password: "",
      }),
    ).toContain("contraseña SOL");
  });
});

describe("Onboarding waiting animation helpers", () => {
  it("advances through the provisioning stages as time passes", () => {
    expect(onboardingStageIndex(0)).toBe(0);
    expect(onboardingStageIndex(11)).toBe(0);
    expect(onboardingStageIndex(12)).toBe(1);
    expect(onboardingStageIndex(35)).toBe(2);
    expect(onboardingStageIndex(70)).toBe(3);
    expect(onboardingStageIndex(600)).toBe(3);
    expect(ONBOARDING_STAGES).toHaveLength(4);
  });

  it("formats elapsed time as minutes and seconds", () => {
    expect(formatElapsedTime(0)).toBe("0:00");
    expect(formatElapsedTime(9)).toBe("0:09");
    expect(formatElapsedTime(65)).toBe("1:05");
    expect(formatElapsedTime(-3)).toBe("0:00");
  });
});
