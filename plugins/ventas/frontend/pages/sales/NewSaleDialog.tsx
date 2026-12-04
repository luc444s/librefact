import { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "../../../../../apps/web/src/lib/react-query";
import { Alert } from "@systutor/shell/ui/alert";
import { Button } from "@systutor/shell/ui/button";
import { Combobox } from "@systutor/shell/ui/combobox";
import { Dialog } from "@systutor/shell/ui/dialog";
import { Input } from "@systutor/shell/ui/input";
import { DataTable } from "@systutor/shell/ui/data-table";
import { listCustomers } from "../../../../crm/frontend/api";
import { createOrder } from "../../api";
import type { SalesDocumentType, SalesOrder, SalesOrderItemPayload } from "../../types";

const DOCUMENT_TYPE_OPTIONS: Array<{ value: SalesDocumentType; label: string }> = [
  { value: "FACTURA", label: "Factura" },
  { value: "BOLETA", label: "Boleta" },
  { value: "NOTA_VENTA", label: "Nota de venta" },
];

type CreateFormState = {
  document_type: SalesDocumentType;
  customer_id: string;
  customer_name: string;
  customer_document_type: string;
  customer_document_number: string;
  customer_address: string;
  items: SalesOrderItemPayload[];
  notes: string;
};

type ItemDraft = {
  product_id: string;
  description: string;
  quantity: string;
  unit_price: string;
  line_total: string;
  tax_rate: string;
};

const EMPTY_ITEM_DRAFT: ItemDraft = {
  product_id: "",
  description: "",
  quantity: "1",
  unit_price: "",
  line_total: "",
  tax_rate: "18",
};

function createEmptyForm(documentType: SalesDocumentType): CreateFormState {
  return {
    document_type: documentType,
    customer_id: "",
    customer_name: "",
    customer_document_type: "",
    customer_document_number: "",
    customer_address: "",
    items: [],
    notes: "",
  };
}

export type NewSaleDialogProps = {
  open: boolean;
  initialDocumentType?: SalesDocumentType;
  onClose: () => void;
  onCreated?: (order: SalesOrder) => void;
};

export function NewSaleDialog({
  open,
  initialDocumentType = "NOTA_VENTA",
  onClose,
  onCreated,
}: NewSaleDialogProps) {
  const queryClient = useQueryClient();
  const [error, setError] = useState<string | null>(null);
  const [isItemDialogOpen, setIsItemDialogOpen] = useState(false);
  const [editingItemIndex, setEditingItemIndex] = useState<number | null>(null);
  const [batchTotalTouched, setBatchTotalTouched] = useState(false);
  const [itemDraft, setItemDraft] = useState<ItemDraft>(EMPTY_ITEM_DRAFT);
  const [createForm, setCreateForm] = useState<CreateFormState>(() =>
    createEmptyForm(initialDocumentType),
  );

  useEffect(() => {
    if (!open) return;
    setCreateForm(createEmptyForm(initialDocumentType));
    setError(null);
    setIsItemDialogOpen(false);
    setEditingItemIndex(null);
    setBatchTotalTouched(false);
    setItemDraft(EMPTY_ITEM_DRAFT);
  }, [open, initialDocumentType]);

  const customersQuery = useQuery({
    queryKey: ["crm", "customers", "ventas-orders-picker"],
    queryFn: () => listCustomers({ limit: 100, offset: 0 }),
    enabled: open,
  });

  const createMut = useMutation({
    mutationFn: () =>
      createOrder({
        document_type: createForm.document_type,
        customer_id: createForm.customer_id || null,
        customer_name: createForm.customer_name || null,
        customer_document_type: createForm.customer_document_type || null,
        customer_document_number: createForm.customer_document_number || null,
        customer_address: createForm.customer_address || null,
        items: createForm.items,
        notes: createForm.notes || null,
      }),
    onSuccess: (order) => {
      queryClient.invalidateQueries({ queryKey: ["ventas", "orders"] });
      queryClient.invalidateQueries({ queryKey: ["ventas", "center"] });
      setError(null);
      onCreated?.(order);
      onClose();
    },
    onError: (err) => setError(err instanceof Error ? err.message : "Error al crear pedido"),
  });

  const customers = customersQuery.data?.items ?? [];
  const customerOptions = customers.map((customer) => ({
    value: customer.id,
    label: customer.display_name ?? customer.legal_name ?? customer.document_number ?? "Sin nombre",
  }));
  const rucCustomerOptions = customers
    .filter((customer) => customer.document_type_code === "RUC" && customer.document_number)
    .map((customer) => ({
      value: customer.id,
      label: customer.display_name ?? customer.legal_name ?? customer.document_number ?? "Sin nombre",
    }));
  const itemRows = createForm.items.map((item, index) => ({ ...item, index }));
  const fiscalTotals = createForm.items.reduce(
    (totals, item) => {
      const lineTotal = Number(item.line_total ?? item.quantity * item.unit_price);
      const taxRate = Number(item.tax_rate ?? 18);
      const taxable = taxRate === 0 ? lineTotal : lineTotal / (1 + taxRate / 100);
      const igv = lineTotal - taxable;
      return {
        taxable: totals.taxable + taxable,
        igv: totals.igv + igv,
        total: totals.total + lineTotal,
      };
    },
    { taxable: 0, igv: 0, total: 0 },
  );
  const inferredLineTotal = (() => {
    const quantity = Number(itemDraft.quantity.trim().replace(",", "."));
    const unitPrice = Number(itemDraft.unit_price.trim().replace(",", "."));
    if (!quantity || !unitPrice) return null;
    return Number((quantity * unitPrice).toFixed(2));
  })();

  useEffect(() => {
    if (!isItemDialogOpen || batchTotalTouched) return;
    setItemDraft((current) => {
      const nextLineTotal = inferredLineTotal === null ? "" : String(inferredLineTotal);
      return current.line_total === nextLineTotal ? current : { ...current, line_total: nextLineTotal };
    });
  }, [batchTotalTouched, inferredLineTotal, isItemDialogOpen]);

  function openNewItemDialog() {
    setEditingItemIndex(null);
    setItemDraft(EMPTY_ITEM_DRAFT);
    setBatchTotalTouched(false);
    setIsItemDialogOpen(true);
  }

  function openEditItemDialog(index: number) {
    const item = createForm.items[index];
    if (!item) return;
    setEditingItemIndex(index);
    setItemDraft({
      product_id: item.product_id ?? "",
      description: item.description ?? "",
      quantity: String(item.quantity),
      unit_price: String(item.unit_price),
      line_total: String(item.line_total ?? Number((item.quantity * item.unit_price).toFixed(2))),
      tax_rate: String(item.tax_rate ?? 18),
    });
    setBatchTotalTouched(false);
    setIsItemDialogOpen(true);
  }

  function saveItemDraft() {
    const normalizedUnitPrice = itemDraft.unit_price.trim().replace(",", ".");
    const normalizedQuantity = itemDraft.quantity.trim().replace(",", ".");
    const normalizedLineTotal = itemDraft.line_total.trim().replace(",", ".");
    const parsedTaxRate = Number(itemDraft.tax_rate.trim().replace(",", "."));
    const parsedLineTotal = normalizedLineTotal ? Number(normalizedLineTotal) : inferredLineTotal;
    const nextItem: SalesOrderItemPayload = {
      product_id: itemDraft.product_id || null,
      description: itemDraft.description,
      unit_code: "NIU",
      quantity: Number(normalizedQuantity) || 0,
      unit_price: Number(normalizedUnitPrice) || 0,
      line_total: parsedLineTotal ?? undefined,
      tax_rate: Number.isFinite(parsedTaxRate) ? parsedTaxRate : 18,
    };
    setCreateForm((current) => {
      const items = [...current.items];
      if (editingItemIndex === null) {
        return { ...current, items: [...items, nextItem] };
      }
      items[editingItemIndex] = nextItem;
      return { ...current, items };
    });
    setIsItemDialogOpen(false);
    setBatchTotalTouched(false);
  }

  function removeItem(index: number) {
    setCreateForm((current) => ({
      ...current,
      items: current.items.filter((_, currentIndex) => currentIndex !== index),
    }));
  }

  const submitDisabled =
    createMut.isPending ||
    (createForm.document_type === "FACTURA" &&
      (!createForm.customer_document_number || !createForm.customer_name)) ||
    (createForm.document_type === "BOLETA" &&
      (!/^\d{8}$/.test(createForm.customer_document_number) || !createForm.customer_name));

  return (
    <>
      <Dialog
        open={open}
        title={`Nueva ${createForm.document_type === "NOTA_VENTA" ? "nota de venta" : createForm.document_type.toLowerCase()}`}
        description="Selecciona el tipo, el cliente y agrega los ítems del documento."
        onClose={onClose}
      >
        <form
          className="space-y-4"
          onSubmit={(e) => {
            e.preventDefault();
            createMut.mutate();
          }}
        >
          {error ? <Alert title="Error al crear">{error}</Alert> : null}

          <label className="block space-y-2 text-sm text-foreground">
            <span>Tipo de documento</span>
            <select
              value={createForm.document_type}
              onChange={(e) => {
                const documentType = e.target.value as SalesDocumentType;
                setCreateForm((current) => ({
                  ...current,
                  document_type: documentType,
                  customer_id: "",
                  customer_name: "",
                  customer_document_type: documentType === "BOLETA" ? "1" : "",
                  customer_document_number: "",
                  customer_address: "",
                }));
              }}
              className="h-9 rounded-md border border-input bg-background px-3 text-sm"
            >
              {DOCUMENT_TYPE_OPTIONS.map((option) => (
                <option key={option.value} value={option.value}>
                  {option.label}
                </option>
              ))}
            </select>
          </label>

          {createForm.document_type === "FACTURA" ? (
            <div className="space-y-4 rounded-lg border border-border bg-muted/20 p-4">
              <label className="block space-y-2 text-sm text-foreground">
                <span>Cliente RUC registrado opcional</span>
                <Combobox
                  value={createForm.customer_id}
                  onChange={(value) => {
                    const selected = customers.find((customer) => customer.id === value);
                    setCreateForm((current) => ({
                      ...current,
                      customer_id: value,
                      customer_name: selected?.display_name ?? selected?.legal_name ?? current.customer_name,
                      customer_document_type: selected?.document_type_code ?? (current.customer_document_type || "RUC"),
                      customer_document_number: selected?.document_number ?? current.customer_document_number,
                      customer_address: selected?.fiscal_address_summary ?? current.customer_address,
                    }));
                  }}
                  options={rucCustomerOptions}
                  placeholder="Usar cliente existente"
                  searchPlaceholder="Buscar cliente"
                />
              </label>
              <div className="grid gap-4 md:grid-cols-2">
                <label className="block space-y-2 text-sm text-foreground">
                  <span>RUC *</span>
                  <Input
                    value={createForm.customer_document_number}
                    onChange={(e) => setCreateForm((current) => ({ ...current, customer_document_number: e.target.value }))}
                    placeholder="11 dígitos"
                  />
                </label>
                <label className="block space-y-2 text-sm text-foreground">
                  <span>Razón social / nombre completo *</span>
                  <Input
                    value={createForm.customer_name}
                    onChange={(e) => setCreateForm((current) => ({ ...current, customer_name: e.target.value }))}
                  />
                </label>
              </div>
              <label className="block space-y-2 text-sm text-foreground">
                <span>Dirección fiscal</span>
                <Input
                  value={createForm.customer_address}
                  onChange={(e) => setCreateForm((current) => ({ ...current, customer_address: e.target.value }))}
                  placeholder="Dirección fiscal del cliente"
                />
              </label>
            </div>
          ) : createForm.document_type === "BOLETA" ? (
            <div className="space-y-4">
              <label className="block space-y-2 text-sm text-foreground">
                <span>Cliente registrado opcional</span>
                <Combobox
                  value={createForm.customer_id}
                  onChange={(value) => {
                    const selected = customers.find((customer) => customer.id === value);
                    setCreateForm((current) => ({
                      ...current,
                      customer_id: value,
                      customer_name: selected?.display_name ?? selected?.legal_name ?? current.customer_name,
                      customer_document_type: selected?.document_type_code ?? current.customer_document_type,
                      customer_document_number: selected?.document_number ?? current.customer_document_number,
                      customer_address: selected?.fiscal_address_summary ?? current.customer_address,
                    }));
                  }}
                  options={customerOptions}
                  placeholder="Sin cliente registrado"
                  searchPlaceholder="Buscar cliente"
                />
              </label>
              <div className="grid gap-4 md:grid-cols-3">
                <label className="block space-y-2 text-sm text-foreground">
                  <span>Nombre del cliente</span>
                  <Input
                    value={createForm.customer_name}
                    onChange={(e) => setCreateForm((current) => ({ ...current, customer_name: e.target.value }))}
                  />
                </label>
                <label className="block space-y-2 text-sm text-foreground">
                  <span>Tipo doc.</span>
                  <Input value="DNI" disabled />
                </label>
                <label className="block space-y-2 text-sm text-foreground">
                  <span>Número doc.</span>
                  <Input
                    value={createForm.customer_document_number}
                    onChange={(e) => setCreateForm((current) => ({ ...current, customer_document_number: e.target.value }))}
                    placeholder="8 dígitos (DNI)"
                  />
                </label>
                <label className="block space-y-2 text-sm text-foreground md:col-span-3">
                  <span>Dirección</span>
                  <Input
                    value={createForm.customer_address}
                    onChange={(e) => setCreateForm((current) => ({ ...current, customer_address: e.target.value }))}
                  />
                </label>
              </div>
            </div>
          ) : null}

          <div className="space-y-2">
            <div className="flex items-center justify-between">
              <span className="text-sm text-foreground">Productos</span>
              <Button type="button" variant="secondary" onClick={openNewItemDialog}>
                + Agregar
              </Button>
            </div>
            <DataTable
              dense
              columns={[
                {
                  key: "product",
                  header: "Producto",
                  render: (row: (typeof itemRows)[number]) => row.description ?? "Sin producto",
                },
                { key: "quantity", header: "Cantidad", render: (row: (typeof itemRows)[number]) => row.quantity },
                { key: "unit_price", header: "Precio unitario", render: (row: (typeof itemRows)[number]) => row.unit_price },
                { key: "tax_rate", header: "IGV %", render: (row: (typeof itemRows)[number]) => row.tax_rate ?? 18 },
                {
                  key: "line_total",
                  header: "Total",
                  render: (row: (typeof itemRows)[number]) => row.line_total ?? Number((row.quantity * row.unit_price).toFixed(2)),
                },
                {
                  key: "actions",
                  header: "",
                  render: (row: (typeof itemRows)[number]) => (
                    <div className="flex gap-2">
                      <Button type="button" variant="secondary" onClick={() => openEditItemDialog(row.index)}>
                        Editar
                      </Button>
                      <Button type="button" variant="secondary" onClick={() => removeItem(row.index)}>
                        X
                      </Button>
                    </div>
                  ),
                },
              ]}
              rows={itemRows}
              rowKey={(row) => String(row.index)}
              emptyMessage="Todavía no agregaste productos."
            />
          </div>

          {createForm.document_type !== "NOTA_VENTA" ? (
            <div className="grid gap-3 rounded-lg border border-border bg-muted/20 p-4 text-sm md:grid-cols-3">
              <div>
                <p className="text-xs uppercase tracking-wide text-muted-foreground">Base</p>
                <p className="font-semibold">S/ {fiscalTotals.taxable.toFixed(2)}</p>
              </div>
              <div>
                <p className="text-xs uppercase tracking-wide text-muted-foreground">IGV</p>
                <p className="font-semibold">S/ {fiscalTotals.igv.toFixed(2)}</p>
              </div>
              <div>
                <p className="text-xs uppercase tracking-wide text-muted-foreground">Total</p>
                <p className="font-semibold">S/ {fiscalTotals.total.toFixed(2)}</p>
              </div>
            </div>
          ) : null}

          <label className="block space-y-2 text-sm text-foreground">
            <span>Notas</span>
            <Input
              value={createForm.notes}
              onChange={(e) => setCreateForm((current) => ({ ...current, notes: e.target.value }))}
            />
          </label>

          <div className="flex justify-end gap-3">
            <Button type="button" variant="secondary" onClick={onClose}>
              Cancelar
            </Button>
            <Button type="submit" disabled={submitDisabled}>
              {createMut.isPending ? "Creando..." : "Crear"}
            </Button>
          </div>
        </form>
      </Dialog>

      <Dialog
        open={isItemDialogOpen}
        title={editingItemIndex === null ? "Agregar producto" : "Editar producto"}
        description="Escribe el producto y completa cantidad, precio unitario y total antes de volver a la tabla."
        onClose={() => setIsItemDialogOpen(false)}
        maxWidthClassName="max-w-xl"
        zIndexClassName="z-[1100]"
      >
        <form
          className="space-y-4"
          onSubmit={(e) => {
            e.preventDefault();
            saveItemDraft();
          }}
        >
          <label className="block space-y-2 text-sm text-foreground">
            <span>Producto</span>
            <Input
              value={itemDraft.description}
              onChange={(e) => setItemDraft((current) => ({ ...current, description: e.target.value }))}
              placeholder="Nombre del producto"
            />
          </label>
          <div className="grid gap-4 md:grid-cols-2">
            <label className="block space-y-2 text-sm text-foreground">
              <span>Cantidad</span>
              <Input
                value={itemDraft.quantity}
                onChange={(e) => setItemDraft((current) => ({ ...current, quantity: e.target.value }))}
                placeholder="1"
              />
            </label>
            <label className="block space-y-2 text-sm text-foreground">
              <span>Precio unitario</span>
              <Input
                value={itemDraft.unit_price}
                onChange={(e) => setItemDraft((current) => ({ ...current, unit_price: e.target.value }))}
                placeholder="Precio con IGV"
              />
            </label>
            <label className="block space-y-2 text-sm text-foreground">
              <span>IGV %</span>
              <Input
                value={itemDraft.tax_rate}
                onChange={(e) => setItemDraft((current) => ({ ...current, tax_rate: e.target.value }))}
                placeholder="18"
              />
            </label>
            <div className="space-y-2">
              <label className="block space-y-2 text-sm text-foreground">
                <span>Total</span>
                <Input
                  value={itemDraft.line_total}
                  onChange={(e) => {
                    setBatchTotalTouched(true);
                    setItemDraft((current) => ({ ...current, line_total: e.target.value }));
                  }}
                  placeholder="Total con IGV"
                />
              </label>
              <p className="text-xs text-muted-foreground">Se autocalcula con cantidad y precio, pero puedes modificarlo.</p>
            </div>
          </div>
          <div className="flex justify-end gap-3">
            <Button type="button" variant="secondary" onClick={() => setIsItemDialogOpen(false)}>
              Cancelar
            </Button>
            <Button type="submit" disabled={!itemDraft.description.trim() || !itemDraft.unit_price}>
              Guardar
            </Button>
          </div>
        </form>
      </Dialog>
    </>
  );
}
