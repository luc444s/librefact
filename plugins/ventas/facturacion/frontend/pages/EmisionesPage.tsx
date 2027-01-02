import { useQuery } from "../../../../../apps/web/src/lib/react-query";
import { useState } from "react";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@systutor/shell/ui/card";
import { PaginatedDataTable } from "@systutor/shell/ui/paginated-data-table";
import { listEmissions } from "../api";
import { EmissionDetailDialog } from "../components/EmissionDetailDialog";
import { FiscalStatusBadge, resolveEmissionStatus } from "../components/FiscalStatusBadge";
import type { FiscalEmission } from "../api";

const STATUS_OPTIONS: { value: string; label: string }[] = [
  { value: "", label: "Todos" },
  { value: "PENDING", label: "Pendiente" },
  { value: "SENDING", label: "Enviando" },
  { value: "ACCEPTED", label: "Aceptado" },
  { value: "REJECTED", label: "Rechazado" },
  { value: "ERROR", label: "Error" },
  { value: "UNKNOWN", label: "Desconocido" },
];

const DOC_TYPE_OPTIONS: { value: string; label: string }[] = [
  { value: "", label: "Todos" },
  { value: "FACTURA", label: "Factura" },
  { value: "BOLETA", label: "Boleta" },
];

export function EmisionesPage() {
  const [statusFilter, setStatusFilter] = useState("");
  const [docTypeFilter, setDocTypeFilter] = useState("");
  const [selectedEmission, setSelectedEmission] = useState<FiscalEmission | null>(null);

  const emissionsQuery = useQuery({
    queryKey: ["ventas", "emissions", "list", { status: statusFilter, docType: docTypeFilter }],
    queryFn: () =>
      listEmissions({
        emit_status: statusFilter || undefined,
        document_type: docTypeFilter || undefined,
        limit: 10,
        offset: 0,
      }),
  });

  const emissions = emissionsQuery.data?.items ?? [];

  return (
    <>
      <div className="space-y-4 p-4 sm:p-6">
        <div>
          <h1 className="text-2xl font-semibold text-foreground">Emisiones SUNAT</h1>
          <p className="text-sm text-muted-foreground">
            Historial de emisiones fiscales a SUNAT desde las órdenes de venta.
          </p>
        </div>

        <Card>
          <CardHeader>
            <CardTitle>Historial de emisiones</CardTitle>
            <CardDescription>
              Comprobantes enviados, su estado tributario, intentos y respuesta de SUNAT.
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-4">
            <div className="grid gap-4 md:grid-cols-2">
              <label className="block space-y-1.5 text-sm">
                <span className="block font-medium text-foreground">Estado</span>
                <select
                  value={statusFilter}
                  onChange={(e) => { setStatusFilter(e.target.value); }}
                  className="w-full rounded-md border border-input bg-surface px-3 py-2 text-sm text-foreground outline-none transition focus:border-ring focus:ring-1 focus:ring-ring"
                >
                  {STATUS_OPTIONS.map((opt) => (
                    <option key={opt.value} value={opt.value}>{opt.label}</option>
                  ))}
                </select>
              </label>
              <label className="block space-y-1.5 text-sm">
                <span className="block font-medium text-foreground">Tipo de documento</span>
                <select
                  value={docTypeFilter}
                  onChange={(e) => { setDocTypeFilter(e.target.value); }}
                  className="w-full rounded-md border border-input bg-surface px-3 py-2 text-sm text-foreground outline-none transition focus:border-ring focus:ring-1 focus:ring-ring"
                >
                  {DOC_TYPE_OPTIONS.map((opt) => (
                    <option key={opt.value} value={opt.value}>{opt.label}</option>
                  ))}
                </select>
              </label>
            </div>

            <PaginatedDataTable
              onRowClick={(row) => setSelectedEmission(row)}
              columns={[
                {
                  key: "doc",
                  header: "Documento",
                  render: (row) => `${row.document_type} ${row.document_series}-${row.document_number}`,
                },
                {
                  key: "status",
                  header: "Estado",
                  render: (row) => <FiscalStatusBadge status={resolveEmissionStatus(row)} />,
                },
                { key: "attempts", header: "Intentos", render: (row) => String(row.attempt_count) },
                {
                  key: "last_attempt",
                  header: "Último intento",
                  render: (row) => row.last_attempt_at ? new Date(row.last_attempt_at).toLocaleString() : "-",
                },
              ]}
              rows={emissions}
              rowKey={(row) => row.id}
              emptyMessage="No hay emisiones registradas."
              pageSize={10}
            />
          </CardContent>
        </Card>
      </div>

      <EmissionDetailDialog
        emission={selectedEmission}
        onClose={() => setSelectedEmission(null)}
      />
    </>
  );
}
