import { NO_OVERRIDE, type ThemeTokens } from "./types";

/**
 * Monochrome dark theme: very dark gray/near-black surfaces with thin dark-gray
 * separators and near-white text/accents. It keeps the Catppuccin Mocha
 * skeleton (square geometry, no shadows, zebra surfaces and flat tables).
 */
export const dark_plain: ThemeTokens = {
  colorScheme: "dark",
  background: "0 0% 3%",
  foreground: "0 0% 97%",
  card: "0 0% 6%",
  cardForeground: "0 0% 97%",
  popover: "0 0% 7%",
  popoverForeground: "0 0% 97%",
  primary: "0 0% 100%",
  primaryForeground: "0 0% 3%",
  secondary: "0 0% 11%",
  secondaryForeground: "0 0% 97%",
  muted: "0 0% 10%",
  mutedForeground: "0 0% 72%",
  accent: "0 0% 15%",
  accentForeground: "0 0% 100%",
  destructive: "0 0% 86%",
  destructiveForeground: "0 0% 3%",
  success: "0 0% 96%",
  warning: "0 0% 90%",
  border: "0 0% 18%",
  input: "0 0% 24%",
  ring: "0 0% 72%",
  sidebar: "0 0% 2%",
  sidebarForeground: "0 0% 97%",
  sidebarMuted: "0 0% 66%",
  surface: "0 0% 6%",
  surfaceAlt: "0 0% 9%",
  radius: "2px",
  cardShadow: "0 0 0 0 transparent",
  ...NO_OVERRIDE,
  enforceRadius: "none",
  enforceShadow: "none",
  tableBorder: "none",
  tableZebra: "surface-alt",
  tableBorderCollapse: "separate",
  tableHeaderBg: "none",
  headerStyle: "themed",
  sidebarActiveStyle: "primary",
};
