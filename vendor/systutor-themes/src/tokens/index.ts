import type { ThemeName, ThemeTokens } from "./types";
import { light } from "./light";
import { dark } from "./dark";
import { dark_plain } from "./dark_plain";
import { tutora } from "./tutora";
import { tutora_light } from "./tutora_light";
import { tokyo_night } from "./tokyo_night";
import { retro } from "./retro";
import { catpuccin_mocha } from "./catpuccin_mocha";
import { nord } from "./nord";
import { nord_dark } from "./nord_dark";
import { bodega_express } from "./bodega_express";

export type { ThemeName, ThemeTokens } from "./types";

export const themes: Record<ThemeName, ThemeTokens> = {
  light,
  dark,
  dark_plain,
  tutora,
  tutora_light,
  tokyo_night,
  retro,
  catpuccin_mocha,
  nord,
  nord_dark,
  bodega_express,
};

export const THEME_NAMES: ThemeName[] = [
  "dark",
  "dark_plain",
  "tutora",
  "tutora_light",
  "tokyo_night",
  "light",
  "bodega_express",
  "retro",
  "catpuccin_mocha",
  "nord",
  "nord_dark",
];
