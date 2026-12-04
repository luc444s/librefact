import { useLogoutAction } from "../../features/auth/useLogoutAction";
import { useUiModeStore } from "./ui-mode-store";
import { UiModeSwitch } from "./UiModeSwitch";

/**
 * Widget flotante de conmutación Dinámico/Clásico. Vive por encima del layout
 * en todos los modos, de modo que siempre haya una vía de escape visible,
 * incluso en rutas que el modo actual oculta de la navegación.
 *
 * En modo dinámico no hay sidebar, así que también expone el cierre de sesión
 * en la esquina inferior izquierda (el switch de modo queda a la derecha).
 */
export function FloatingUiModeSwitch() {
  const mode = useUiModeStore((state) => state.mode);
  const logout = useLogoutAction();

  return (
    <>
      {mode === "dynamic" ? (
        <button
          type="button"
          onClick={logout}
          className="fixed bottom-3 left-3 z-50 rounded-lg border border-border bg-card/95 px-3 py-1.5 text-xs font-medium text-muted-foreground shadow-lg backdrop-blur transition hover:text-foreground"
        >
          Cerrar sesión
        </button>
      ) : null}
      <div className="fixed bottom-3 right-3 z-50 rounded-lg border border-border bg-card/95 p-1 shadow-lg backdrop-blur">
        <UiModeSwitch compact />
      </div>
    </>
  );
}
