import { useState } from "react";
import { useQuery } from "../../../../../apps/web/src/lib/react-query";
import { Alert } from "@systutor/shell/ui/alert";
import { Badge } from "@systutor/shell/ui/badge";
import { Button } from "@systutor/shell/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@systutor/shell/ui/card";
import { PaginatedDataTable } from "@systutor/shell/ui/paginated-data-table";
import { listOrders } from "../../api";
import { NewSaleDialog } from "./NewSaleDialog";
import type { SalesDocumentType, SalesOrder } from "../../types";

const STATUS_BADGE: Record<string, string> = {
  DRAFT: "border-border bg-muted text-muted-foreground",
  CONFIRMED: "border-primary/30 bg-primary/10 text-primary",
  PARTIAL: "border-warning/30 bg-warning/10 text-warning",
  DISPATCHED: "border-success/30 bg-success/10 text-success",
  CLOSED: "border-border bg-secondary text-secondary-foreground",
  CANCELLED: "border-destructive/30 bg-destructive/10 text-destructive",
};

const STATUS_LABEL: Record<string, string> = {
  DRAFT: "Borrador",
  CONFIRMED: "Confirmado",
  PARTIAL: "Parcial",
  DISPATCHED: "Despachado",
  CLOSED: "Cerrado",
  CANCELLED: "Cancelado",
};

type OrdersPanelProps = {
  error: string | null;
  setError: (value: string | null) => void;
  onOrderClick: (order: SalesOrder) => void;
};

export function OrdersPanel({ error, setError, onOrderClick }: OrdersPanelProps) {
  const [statusFilter, setStatusFilter] = useState("");
  const [isCreateOpen, setIsCreateOpen] = useState(false);
  const [createDocumentType, setCreateDocumentType] = useState<SalesDocumentType>("NOTA_VENTA");

  const ordersQuery = useQuery({
    queryKey: ["ventas", "orders", { status: statusFilter }],
    queryFn: () => listOrders({ status: statusFilter || undefined, limit: 20, offset: 0 }),
  });

  const orders = ordersQuery.data?.items ?? [];

  return (
    <>
      <div className="space-y-4 p-4 sm:p-6">
        <div>
          <h1 className="text-2xl font-semibold text-foreground">Ventas</h1>
          <p className="text-sm text-muted-foreground">
            Gestiona órdenes de clientes y cruza el flujo comercial con CRM,
            inventario y logística.
          </p>
        </div>

        <Card>
          <CardHeader className="flex flex-row flex-wrap items-start justify-between gap-3">
            <div>
              <CardTitle>Órdenes de venta</CardTitle>
              <CardDescription>
                Pedidos comerciales con su estado y documento asociado.
              </CardDescription>
            </div>
            <div className="flex flex-wrap gap-2">
              <Button
                onClick={() => {
                  setCreateDocumentType("NOTA_VENTA");
                  setError(null);
                  setIsCreateOpen(true);
                }}
              >
                Nueva orden
              </Button>
            </div>
          </CardHeader>
          <CardContent className="space-y-4">
            {error ? <Alert title="Error">{error}</Alert> : null}

            <div className="grid gap-4 md:grid-cols-3">
              <label className="block space-y-1.5 text-sm">
                <span className="block font-medium text-foreground">Estado</span>
                <select
                  value={statusFilter}
                  onChange={(e) => {
                    setStatusFilter(e.target.value);
                  }}
                  className="w-full rounded-md border border-input bg-surface px-3 py-2 text-sm text-foreground outline-none transition focus:border-ring focus:ring-1 focus:ring-ring"
                >
                  <option value="">Todos</option>
                  <option value="DISPATCHED">Despachado</option>
                  <option value="CANCELLED">Cancelado</option>
                  <option value="CLOSED">Cerrado</option>
                </select>
              </label>
            </div>

            <PaginatedDataTable
              onRowClick={onOrderClick}
              columns={[
                { key: "doc", header: "Documento", render: (row) => row.document_full_number ?? "-" },
                { key: "customer", header: "Cliente", render: (row) => row.customer?.name ?? row.customer_name ?? "-" },
                {
                  key: "status",
                  header: "Estado",
                  render: (row) => <Badge className={STATUS_BADGE[row.status] ?? ""}>{STATUS_LABEL[row.status] ?? row.status}</Badge>,
                },
                { key: "date", header: "Fecha", render: (row) => row.order_date },
              ]}
              rows={orders}
              rowKey={(row) => row.id}
              emptyMessage="No hay órdenes de venta."
              pageSize={10}
            />
          </CardContent>
        </Card>
      </div>

      <NewSaleDialog
        open={isCreateOpen}
        initialDocumentType={createDocumentType}
        onClose={() => setIsCreateOpen(false)}
      />
    </>
  );
}
