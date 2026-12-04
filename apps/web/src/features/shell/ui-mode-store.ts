import { useStore, type UseBoundStore } from "zustand/react";
import { createStore, type StoreApi } from "zustand/vanilla";

const UI_MODE_STORAGE_KEY = "systutor.ui.mode";

export type UiMode = "dynamic" | "classic";

export function readStoredUiMode(): UiMode {
  if (typeof window === "undefined") {
    return "dynamic";
  }

  return window.localStorage.getItem(UI_MODE_STORAGE_KEY) === "classic"
    ? "classic"
    : "dynamic";
}

type UiModeState = {
  mode: UiMode;
  setMode: (mode: UiMode) => void;
};

const uiModeStore = createStore<UiModeState>((set) => ({
  mode: readStoredUiMode(),
  setMode: (mode) => {
    if (typeof window !== "undefined") {
      window.localStorage.setItem(UI_MODE_STORAGE_KEY, mode);
    }

    set({ mode });
  },
}));

export const useUiModeStore = Object.assign(
  <T>(selector: (state: UiModeState) => T) => useStore(uiModeStore, selector),
  uiModeStore,
) as UseBoundStore<StoreApi<UiModeState>>;

export const UI_MODE_STORAGE = UI_MODE_STORAGE_KEY;
