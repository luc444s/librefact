import { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "../../../../../apps/web/src/lib/react-query";
import { Button } from "@systutor/shell/ui/button";
import { Dialog } from "@systutor/shell/ui/dialog";
import { listOrderEmissions } from "../../../facturacion/frontend/api";
import { EmitSunatButton } from "../../../facturacion/frontend/components/EmitSunatButton";
import { cancelOrder, closeOrder, purgeBetaOrder } from "../../api";
import type { SalesOrder } from "../../types";

export type OrderActionsDialogProps = {
  order: SalesOrder | null;
  onClose: () => void;
};

export function OrderActionsDialog({ order, onClose }: OrderActionsDialogProps) {
  const queryClient = useQueryClient();
  const [error, setError] = useState<string | null>(null);
  const [currentOrder, setCurrentOrder] = useState<SalesOrder | null>(order);
  const [isCloseDialogOpen, setIsCloseDialogOpen] = useState(false);
  const [closeReason, setCloseReason] = useState("");
  const [isPurgeDialogOpen, setIsPurgeDialogOpen] = useState(false);

  useEffect(() => {
    setCurrentOrder(order);
    setError(null);
    setIsCloseDialogOpen(false);
    setCloseReason("");
    setIsPurgeDialogOpen(false);
  }, [order]);

  const emissionsQuery = useQuery({
    queryKey: ["ventas", "emissions", currentOrder?.id],
    queryFn: () => listOrderEmissions(currentOrder!.id, { limit: 100 }),
    enabled: currentOrder !== null,
  });
  const emissions = emissionsQuery.data?.items ?? [];
  const latestEmission = emissions[0] ?? null;
  const hasProductionEmission = emissions.some(
    (emission) => emission.environment !== "BETA",
  );
  const hasBetaEmission = emissions.some((emission) => emission.environment === "BETA");
  const canPurgeBetaOrder =
    !hasProductionEmission &&
    (hasBetaEmission ||
      (emissions.length === 0 &&
        (currentOrder?.status === "CANCELLED" || currentOrder?.status === "CLOSED")));

  const cancelMut = useMutation({
    mutationFn: (orderId: string) => cancelOrder(orderId),
    onSuccess: (updatedOrder) => {
      setCurrentOrder(updatedOrder);
      setError(null);
      queryClient.invalidateQueries({ queryKey: ["ventas", "orders"] });
      queryClient.invalidateQueries({ queryKey: ["ventas", "center"] });
    },
    onError: (err) => setError(err instanceof Error ? err.message : "Error al cancelar"),
  });

  const closeMut = useMutation({
    mutationFn: (orderId: string) => closeOrder(orderId, closeReason),
    onSuccess: (updatedOrder) => {
      setCurrentOrder(updatedOrder);
      setIsCloseDialogOpen(false);
      setCloseReason("");
      setError(null);
      queryClient.invalidateQueries({ queryKey: ["ventas", "orders"] });
      queryClient.invalidateQueries({ queryKey: ["ventas", "center"] });
    },
    onError: (err) => setError(err instanceof Error ? err.message : "Error al cerrar"),
  });

  const purgeMut = useMutation({
    mutationFn: (orderId: string) => purgeBetaOrder(orderId),
    onSuccess: async () => {
      setError(null);
      setIsPurgeDialogOpen(false);
      await queryClient.invalidateQueries({ queryKey: ["ventas"] });
      onClose();
    },
    onError: (err) => setError(err instanceof Error ? err.message : "Error al eliminar"),
  });

  const visibleOrder = currentOrder;

  return (
    <>
      <Dialog
        open={visibleOrder !== null}
        title={
          visibleOrder
            ? `Acciones · ${visibleOrder.document_full_number ?? visibleOrder.id.slice(0, 8)} · ${visibleOrder.customer?.name ?? "Sin cliente"}`
            : "Acciones de pedido"
        }
        description={visibleOrder ? `${visibleOrder.status}` : undefined}
        onClose={onClose}
        maxWidthClassName="max-w-md"
        zIndexClassName="z-[990]"
      >
        <div className="space-y-4">
          {error ? <p className="text-sm text-destructive">{error}</p> : null}
          <p className="text-sm text-muted-foreground">
            Selecciona una acción del pedido sin perder el contexto activo.
          </p>

          <div className="space-y-2">
            <p className="text-xs font-medium uppercase tracking-wide text-muted-foreground">Acciones del pedido</p>
            <div className="grid gap-3">
              {visibleOrder?.status === "DISPATCHED" ? (
                <Button type="button" variant="secondary" className="w-full" onClick={() => setIsCloseDialogOpen(true)}>
                  Cerrar
                </Button>
              ) : null}
              {visibleOrder && (visibleOrder.status === "DRAFT" || visibleOrder.status === "CONFIRMED" || visibleOrder.status === "PARTIAL") ? (
                <Button
                  type="button"
                  variant="secondary"
                  className="w-full"
                  onClick={() => cancelMut.mutate(visibleOrder.id)}
                  disabled={cancelMut.isPending}
                >
                  {cancelMut.isPending ? "Cancelando..." : "Cancelar"}
                </Button>
              ) : null}
            </div>
          </div>

          {visibleOrder &&
          (visibleOrder.document_type === "FACTURA" || visibleOrder.document_type === "BOLETA") &&
          emissionsQuery.isSuccess &&
          canPurgeBetaOrder ? (
            <div className="space-y-2 rounded-xl border border-destructive/30 bg-destructive/5 p-3">
              <p className="text-xs font-medium uppercase tracking-wide text-destructive">Zona de pruebas</p>
              <p className="text-sm text-muted-foreground">
                Elimina definitivamente este pedido y todos sus comprobantes BETA.
              </p>
              <Button
                type="button"
                variant="secondary"
                className="w-full"
                onClick={() => {
                  setError(null);
                  setIsPurgeDialogOpen(true);
                }}
              >
                Eliminar pedido BETA
              </Button>
            </div>
          ) : null}

          {visibleOrder && (visibleOrder.status === "CONFIRMED" || visibleOrder.status === "PARTIAL" || visibleOrder.status === "DISPATCHED") && (visibleOrder.document_type === "FACTURA" || visibleOrder.document_type === "BOLETA") ? (
            <div className="space-y-2">
              <p className="text-xs font-medium uppercase tracking-wide text-muted-foreground">Emisión SUNAT</p>
              <EmitSunatButton
                orderId={visibleOrder.id}
                documentType={visibleOrder.document_type}
                latestEmission={latestEmission}
              />
            </div>
          ) : null}
        </div>
      </Dialog>

      <Dialog
        open={isCloseDialogOpen}
        title="Cerrar pedido administrativamente"
        description="El cierre registra diferencias aceptadas. Requiere motivo y es irreversible."
        onClose={() => {
          setIsCloseDialogOpen(false);
          setCloseReason("");
        }}
        zIndexClassName="z-[995]"
      >
        <form
          onSubmit={(e) => {
            e.preventDefault();
            if (visibleOrder && closeReason.trim()) closeMut.mutate(visibleOrder.id);
          }}
        >
          <div className="space-y-3">
            <label className="block space-y-1 text-sm">
              <span className="text-muted-foreground">Motivo del cierre *</span>
              <textarea
                rows={3}
                value={closeReason}
                onChange={(e) => setCloseReason(e.target.value)}
                placeholder="Ej: pedido cerrado por ajuste comercial"
                required
                className="min-h-20 w-full rounded-md border border-input bg-background px-3 py-2 text-sm outline-none focus-visible:ring-2 focus-visible:ring-ring"
              />
            </label>
            <div className="flex justify-end gap-2">
              <Button
                type="button"
                variant="secondary"
                onClick={() => {
                  setIsCloseDialogOpen(false);
                  setCloseReason("");
                }}
              >
                Cancelar
              </Button>
              <Button type="submit" disabled={!closeReason.trim() || closeMut.isPending}>
                {closeMut.isPending ? "Cerrando..." : "Cerrar pedido"}
              </Button>
            </div>
          </div>
        </form>
      </Dialog>

      <Dialog
        open={isPurgeDialogOpen && visibleOrder !== null}
        title="Eliminar pedido BETA"
        description={
          visibleOrder
            ? `${visibleOrder.document_full_number ?? visibleOrder.id.slice(0, 8)} · ${visibleOrder.customer?.name ?? "Sin cliente"}`
            : undefined
        }
        onClose={() => {
          if (!purgeMut.isPending) setIsPurgeDialogOpen(false);
        }}
        zIndexClassName="z-[995]"
        actions={
          <div className="flex flex-wrap justify-end gap-2">
            <Button
              type="button"
              variant="secondary"
              disabled={purgeMut.isPending}
              onClick={() => setIsPurgeDialogOpen(false)}
            >
              Cancelar
            </Button>
            <Button
              type="button"
              disabled={purgeMut.isPending}
              onClick={() => visibleOrder && purgeMut.mutate(visibleOrder.id)}
            >
              {purgeMut.isPending ? "Eliminando..." : "Eliminar todo"}
            </Button>
          </div>
        }
      >
        <div className="space-y-3 text-sm">
          <p>
            Se eliminará <strong>definitivamente</strong> el pedido, sus ítems, eventos y
            todos sus comprobantes BETA asociados.
          </p>
          <p className="text-muted-foreground">
            Esta acción no se puede deshacer y libera los correlativos usados.
          </p>
          {error ? <p className="text-sm text-destructive">{error}</p> : null}
        </div>
      </Dialog>
    </>
  );
}
