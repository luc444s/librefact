import { useMutation, useQueryClient } from "../../../../../apps/web/src/lib/react-query";
import { useState } from "react";
import { Button } from "@systutor/shell/ui/button";
import { emitSunatOrder, retryEmission, listOrderEmissions } from "../api";
import { FiscalStatusBadge, resolveEmissionStatus } from "./FiscalStatusBadge";
import type { FiscalEmission } from "../api";
import type { SalesDocumentType } from "../../../types";

type EmitSunatButtonProps = {
  orderId: string;
  documentType: SalesDocumentType;
  latestEmission: FiscalEmission | null | undefined;
};

export function EmitSunatButton({ orderId, documentType, latestEmission }: EmitSunatButtonProps) {
  const queryClient = useQueryClient();
  const [error, setError] = useState<string | null>(null);

  const emitMut = useMutation({
    mutationFn: () => emitSunatOrder(orderId),
    onSuccess: (emission) => {
      setError(null);
      queryClient.invalidateQueries({ queryKey: ["ventas", "emissions"] });
      queryClient.invalidateQueries({ queryKey: ["ventas", "orders"] });
    },
    onError: (err) => setError(err instanceof Error ? err.message : "Error al emitir a SUNAT"),
  });

  const retryMut = useMutation({
    mutationFn: (emissionId: string) => retryEmission(emissionId),
    onSuccess: (emission) => {
      setError(null);
      queryClient.invalidateQueries({ queryKey: ["ventas", "emissions"] });
      queryClient.invalidateQueries({ queryKey: ["ventas", "orders"] });
    },
    onError: (err) => setError(err instanceof Error ? err.message : "Error al reintentar emisión"),
  });

  if (documentType === "NOTA_VENTA") return null;

  const effectiveStatus = latestEmission ? resolveEmissionStatus(latestEmission) : null;
  const isAccepted = effectiveStatus === "ACCEPTED";
  const isRejected = effectiveStatus === "REJECTED";
  const isError = effectiveStatus === "ERROR";
  const isSending = effectiveStatus === "SENDING";
  const isPending = effectiveStatus === "PENDING";

  if (isAccepted) {
    return <FiscalStatusBadge status="ACCEPTED" />;
  }

  if (isRejected) {
    return (
      <div className="flex flex-col gap-1">
        <FiscalStatusBadge status="REJECTED" />
        {(latestEmission?.sunat_error_message || latestEmission?.cdr_description) && (
          <p className="text-xs text-destructive">
            {latestEmission?.sunat_error_message || latestEmission?.cdr_description}
          </p>
        )}
        <Button
          type="button"
          variant="secondary"
          size="sm"
          onClick={() => latestEmission && retryMut.mutate(latestEmission.id)}
          disabled={retryMut.isPending}
        >
          {retryMut.isPending ? "Reenviando..." : "Reenviar a SUNAT"}
        </Button>
        {error && <p className="text-xs text-destructive">{error}</p>}
      </div>
    );
  }

  if (isError) {
    return (
      <div className="flex flex-col gap-1">
        <FiscalStatusBadge status="ERROR" />
        <Button
          type="button"
          variant="secondary"
          size="sm"
          onClick={() => latestEmission && retryMut.mutate(latestEmission.id)}
          disabled={retryMut.isPending}
        >
          {retryMut.isPending ? "Reintentando..." : "Reintentar"}
        </Button>
      </div>
    );
  }

  if (isSending || isPending) {
    return <FiscalStatusBadge status={latestEmission?.status ?? "PENDING"} />;
  }

  return (
    <div className="flex flex-col gap-1">
      <Button
        type="button"
        variant="secondary"
        size="sm"
        onClick={() => emitMut.mutate()}
        disabled={emitMut.isPending}
      >
        {emitMut.isPending ? "Enviando SUNAT..." : "Enviar SUNAT"}
      </Button>
      {error && <p className="text-xs text-destructive">{error}</p>}
    </div>
  );
}
