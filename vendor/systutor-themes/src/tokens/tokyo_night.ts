import { NO_OVERRIDE, type ThemeTokens } from "./types";

/**
 * Tokyo Night: deep blue-night surfaces, soft blue primary and purple accents.
 * Palette based on the classic Tokyo Night editor theme.
 */
export const tokyo_night: ThemeTokens = {
  colorScheme: "dark",
  background: "235 19% 13%",
  foreground: "229 73% 86%",
  card: "234 20% 16%",
  cardForeground: "229 73% 86%",
  popover: "234 20% 16%",
  popoverForeground: "229 73% 86%",
  primary: "218 89% 72%",
  primaryForeground: "235 19% 13%",
  secondary: "235 23% 21%",
  secondaryForeground: "229 73% 86%",
  muted: "234 20% 16%",
  mutedForeground: "235 15% 45%",
  accent: "267 84% 79%",
  accentForeground: "235 19% 13%",
  destructive: "350 89% 71%",
  destructiveForeground: "235 19% 13%",
  success: "96 56% 61%",
  warning: "38 67% 64%",
  border: "235 23% 21%",
  input: "235 20% 31%",
  ring: "218 89% 72%",
  sidebar: "240 12% 10%",
  sidebarForeground: "229 73% 86%",
  sidebarMuted: "235 15% 55%",
  chrome: "240 12% 10%",
  chromeForeground: "229 73% 86%",
  chromeMuted: "235 15% 55%",
  surface: "234 20% 16%",
  surfaceAlt: "235 23% 21%",
  radius: "0.5rem",
  cardShadow: "0 0 0 0 transparent",
  ...NO_OVERRIDE,
  tableZebra: "surface-alt",
  headerStyle: "themed",
  sidebarActiveStyle: "themed",
};
