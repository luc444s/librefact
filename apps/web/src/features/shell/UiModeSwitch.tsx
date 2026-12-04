import { useLocation, useNavigate } from "react-router-dom";

import {
  isRouteHiddenInMode,
  MODE_FALLBACK_PATH,
} from "../../features/shell/navigation";
import { useUiModeStore, type UiMode } from "./ui-mode-store";

const MODES: Array<{ value: UiMode; label: string }> = [
  { value: "dynamic", label: "Dinámico" },
  { value: "classic", label: "Clásico" },
];

type UiModeSwitchProps = {
  className?: string;
  compact?: boolean;
};

export function UiModeSwitch({ className = "", compact = false }: UiModeSwitchProps) {
  const mode = useUiModeStore((state) => state.mode);
  const setMode = useUiModeStore((state) => state.setMode);
  const navigate = useNavigate();
  const location = useLocation();

  function applyMode(nextMode: UiMode) {
    setMode(nextMode);

    // Dinámico siempre aterriza en su landing (Centro de ventas), aunque la
    // página actual siga visible en ese modo. Clásico solo redirige si la
    // página actual no existe en su menú (p. ej. el propio Centro).
    if (nextMode === "dynamic") {
      navigate(MODE_FALLBACK_PATH.dynamic, { replace: true });
      return;
    }
    if (isRouteHiddenInMode(location.pathname, nextMode)) {
      navigate(MODE_FALLBACK_PATH[nextMode], { replace: true });
    }
  }

  return (
    <div
      role="group"
      aria-label="Modo de navegación"
      className={`inline-flex items-center gap-1 rounded-md border border-border bg-card p-0.5 ${className}`}
    >
      {!compact ? (
        <span className="px-1.5 text-[11px] uppercase tracking-wide text-muted-foreground">
          Modo
        </span>
      ) : null}
      {MODES.map((option) => {
        const isActive = option.value === mode;
        return (
          <button
            key={option.value}
            type="button"
            aria-pressed={isActive}
            onClick={() => applyMode(option.value)}
            className={[
              "rounded px-2 py-1 text-xs font-medium transition",
              isActive
                ? "bg-accent text-accent-foreground"
                : "text-muted-foreground hover:text-foreground",
            ].join(" ")}
          >
            {option.label}
          </button>
        );
      })}
    </div>
  );
}
