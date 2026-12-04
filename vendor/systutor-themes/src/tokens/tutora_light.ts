import { NO_OVERRIDE, type ThemeTokens } from "./types";

const FLAT_BACKGROUND = "220 20% 98%";

/**
 * Tutora Business light theme.
 * Same flat, square geometry as the dark variant, with a deep petroleum blue
 * primary accent on a cool off-white background.
 */
export const tutora_light: ThemeTokens = {
  colorScheme: "light",
  background: FLAT_BACKGROUND,
  foreground: "220 20% 12%",
  card: FLAT_BACKGROUND,
  cardForeground: "220 20% 12%",
  popover: FLAT_BACKGROUND,
  popoverForeground: "220 20% 12%",
  primary: "187 70% 30%",
  primaryForeground: "0 0% 100%",
  secondary: FLAT_BACKGROUND,
  secondaryForeground: "220 20% 12%",
  muted: FLAT_BACKGROUND,
  mutedForeground: "220 10% 42%",
  accent: "187 70% 30%",
  accentForeground: "0 0% 100%",
  destructive: "0 63% 45%",
  destructiveForeground: "0 0% 100%",
  success: "142 69% 36%",
  warning: "38 92% 45%",
  border: "220 14% 84%",
  input: "220 14% 72%",
  ring: "187 70% 30%",
  sidebar: "220 20% 96%",
  sidebarForeground: "220 20% 12%",
  sidebarMuted: "220 10% 42%",
  chrome: "220 20% 98%",
  chromeForeground: "220 20% 12%",
  chromeMuted: "220 10% 42%",
  surface: FLAT_BACKGROUND,
  surfaceAlt: FLAT_BACKGROUND,
  radius: "0",
  cardShadow: "0 0 0 0 transparent",
  ...NO_OVERRIDE,
  enforceRadius: "none",
  enforceShadow: "none",
  tableBackground: "transparent",
};
