import { useEffect, useState } from "react";

import { useQuery } from "../../../../apps/web/src/lib/react-query";
import { useNavigate } from "../../../../apps/web/src/lib/router";
import { useAuthStore } from "../../../../apps/web/src/features/auth/store";
import { Alert } from "@systutor/shell/ui/alert";
import { Button } from "@systutor/shell/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@systutor/shell/ui/card";
import { DataTable } from "@systutor/shell/ui/data-table";
import { Dialog } from "@systutor/shell/ui/dialog";
import { EmptyState } from "@systutor/shell/ui/empty-state";
import { Skeleton } from "@systutor/shell/ui/skeleton";

import { greKeys, listDespatches } from "../api";
import { GRE_DOCUMENT_TYPE_OPTIONS } from "../form/catalogs";
import { documentLabel } from "../form/display";
import { SelectField } from "../components/FormField";
import { GreDetailPage } from "./GreDetailPage";
import { GreNewPage } from "./GreNewPage";
import {
  DocumentStatusBadge,
  TaxStatusBadge,
  TransportStatusBadge,
} from "../components/StatusBadges";
import type { DespatchRead } from "../types";

const EMPTY_PERMISSIONS: string[] = [];
const PAGE_SIZE = 50;

const TRANSPORT_FILTER_OPTIONS = [
  { value: "PENDING", label: "Pendiente de envío" },
  { value: "SENDING", label: "Enviando" },
  { value: "SENT", label: "Enviado a SUNAT" },
  { value: "TIMEOUT", label: "Timeout" },
  { value: "RECONCILING", label: "Conciliando" },
  { value: "DELIVERED", label: "Entregado a SUNAT" },
  { value: "TRANSPORT_ERROR", label: "Error de transporte" },
];

const TAX_FILTER_OPTIONS = [
  { value: "PENDING", label: "Pendiente" },
  { value: "ACCEPTED", label: "Aceptado" },
  { value: "ACCEPTED_WITH_OBSERVATIONS", label: "Aceptado con observaciones" },
  { value: "REJECTED", label: "Rechazado" },
  { value: "UNKNOWN", label: "Incierto" },
];

function formatDate(value: string): string {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value || "—";
  return date.toLocaleString("es-PE", { dateStyle: "short", timeStyle: "short" });
}

export function GreListPage() {
  const navigate = useNavigate();
  const permissions = useAuthStore((state) => state.permissions ?? EMPTY_PERMISSIONS);
  const canManage = permissions.includes("gre.despatch.manage");
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [newOpen, setNewOpen] = useState(false);
  const [documentType, setDocumentType] = useState("");
  const [transportStatus, setTransportStatus] = useState("");
  const [taxStatus, setTaxStatus] = useState("");
  const [offset, setOffset] = useState(0);

  useEffect(() => {
    setOffset(0);
  }, [documentType, transportStatus, taxStatus]);

  const filters = {
    document_type: documentType || undefined,
    transport_status: transportStatus || undefined,
    tax_status: taxStatus || undefined,
    limit: PAGE_SIZE,
    offset,
  };

  const despatchQuery = useQuery({
    queryKey: greKeys.despatches(filters),
    queryFn: () => listDespatches(filters),
  });

  const rows = despatchQuery.data ?? [];

  const bandeja = (
    <div className="space-y-4">
      <Card>
        <CardHeader className="flex flex-row flex-wrap items-start justify-between gap-3">
          <div>
            <CardTitle>Bandeja GRE</CardTitle>
            <CardDescription>
              Guías remotas 09 y 31 con estados documental, de transporte y
              tributario separados.
            </CardDescription>
          </div>
          <div className="flex flex-wrap gap-2">
            <Button type="button" variant="secondary" onClick={() => despatchQuery.refetch()} disabled={despatchQuery.isFetching}>
              {despatchQuery.isFetching ? "Actualizando..." : "Actualizar"}
            </Button>
            {canManage ? (
              <Button type="button" onClick={() => setNewOpen(true)}>
                Nueva GRE
              </Button>
            ) : null}
          </div>
        </CardHeader>
        <CardContent className="space-y-4">
          <div className="grid gap-4 md:grid-cols-3">
            <SelectField
              id="gre-filter-document-type"
              label="Tipo"
              value={documentType}
              onChange={setDocumentType}
              options={GRE_DOCUMENT_TYPE_OPTIONS}
              placeholder="Todos los tipos"
            />
            <SelectField
              id="gre-filter-transport"
              label="Estado de transporte"
              value={transportStatus}
              onChange={setTransportStatus}
              options={TRANSPORT_FILTER_OPTIONS}
              placeholder="Todos"
            />
            <SelectField
              id="gre-filter-tax"
              label="Estado tributario"
              value={taxStatus}
              onChange={setTaxStatus}
              options={TAX_FILTER_OPTIONS}
              placeholder="Todos"
            />
          </div>

          {despatchQuery.error ? (
            <Alert title="No se pudo cargar la bandeja">
              {despatchQuery.error instanceof Error ? despatchQuery.error.message : "Error de API"}
            </Alert>
          ) : null}

          {despatchQuery.isLoading ? (
            <div className="space-y-2">
              <Skeleton className="h-10 w-full" />
              <Skeleton className="h-10 w-full" />
              <Skeleton className="h-10 w-full" />
            </div>
          ) : rows.length === 0 ? (
            <EmptyState
              title="Sin guías para los filtros"
              description="Ajusta los filtros o crea una nueva GRE 09/31."
            />
          ) : (
            <DataTable
              rows={rows}
              rowKey={(row) => row.id}
              emptyMessage="Sin guías"
              onRowClick={(row) => setSelectedId(row.id)}
              columns={[
                {
                  key: "identity",
                  header: "Serie-correlativo",
                  render: (row: DespatchRead) => (
                    <div className="space-y-0.5">
                      <span className="font-medium text-foreground">{documentLabel(row)}</span>
                      <span className="block text-xs text-muted-foreground">Tipo {row.document_type}</span>
                    </div>
                  ),
                },
                {
                  key: "statuses",
                  header: "Estados",
                  render: (row: DespatchRead) => (
                    <div className="flex flex-wrap gap-3">
                      <DocumentStatusBadge status={row.doc_status} />
                      <TransportStatusBadge status={row.transport_status} />
                      <TaxStatusBadge status={row.tax_status} />
                    </div>
                  ),
                },
                {
                  key: "ticket",
                  header: "Ticket",
                  render: (row: DespatchRead) => row.ticket ?? "—",
                },
                {
                  key: "cdr",
                  header: "CDR",
                  render: (row: DespatchRead) => (row.cdr_code ? `${row.cdr_code} · ${row.cdr_description ?? ""}` : "—"),
                },
                {
                  key: "updated",
                  header: "Actualizada",
                  render: (row: DespatchRead) => formatDate(row.updated_at),
                },
              ]}
            />
          )}

          <div className="flex items-center justify-between gap-2">
            <span className="text-xs text-muted-foreground">
              Mostrando {rows.length} de {offset + rows.length} registros
            </span>
            <div className="flex gap-2">
              <Button
                type="button"
                variant="secondary"
                disabled={offset === 0}
                onClick={() => setOffset(Math.max(0, offset - PAGE_SIZE))}
              >
                Anterior
              </Button>
              <Button
                type="button"
                variant="secondary"
                disabled={rows.length < PAGE_SIZE}
                onClick={() => setOffset(offset + PAGE_SIZE)}
              >
                Siguiente
              </Button>
            </div>
          </div>
        </CardContent>
      </Card>
    </div>
  );

  return (
    <div className="space-y-4 p-4 sm:p-6">
      <div>
        <h1 className="text-2xl font-semibold text-foreground">Guías de Remisión</h1>
        <p className="text-sm text-muted-foreground">
          Operación de GRE Remitente 09 y Transportista 31 sobre los contratos
          existentes.
        </p>
      </div>
      {bandeja}

      <Dialog
        open={selectedId !== null}
        title="Detalle de guía"
        description="Estados, artefactos y acciones de la guía seleccionada."
        onClose={() => setSelectedId(null)}
        maxWidthClassName="max-w-[1200px]"
        maxHeightClassName="max-h-[90vh]"
      >
        {selectedId ? <GreDetailPage documentId={selectedId} embedded /> : null}
      </Dialog>

      <Dialog
        open={newOpen}
        title="Nueva GRE"
        description="Asistente de siete pasos para remitente 09 y transportista 31."
        onClose={() => {
          setNewOpen(false);
          despatchQuery.refetch();
        }}
        maxWidthClassName="max-w-[1200px]"
        maxHeightClassName="max-h-[90vh]"
      >
        {newOpen ? <GreNewPage embedded /> : null}
      </Dialog>
    </div>
  );
}
