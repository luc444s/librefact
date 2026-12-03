import { FormEvent, useMemo, useState } from "react";

import { useMutation, useQuery, useQueryClient } from "../../../../apps/web/src/lib/react-query";
import { useAuthStore } from "../../../../apps/web/src/features/auth/store";
import { Alert } from "@systutor/shell/ui/alert";
import { Button } from "@systutor/shell/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@systutor/shell/ui/card";
import { Dialog } from "@systutor/shell/ui/dialog";
import { Input } from "@systutor/shell/ui/input";
import { Select } from "@systutor/shell/ui/select";

import { configuracionKeys, createDocumentSeries, listDocumentSeries, updateDocumentSeries } from "../api";
import type { DocumentSeries, DocumentType } from "../types";
import { createGreSeries, getGreConfig, greKeys, listGreSeries } from "../../../gre/frontend/api";
import { GRE_ENVIRONMENTS } from "../../../gre/frontend/form/catalogs";
import type { GreDocumentType, GreEnvironment, SeriesRead } from "../../../gre/frontend/types";

type GreSeriesType = "GRE_REMITENTE" | "GRE_TRANSPORTISTA";
type SeriesType = DocumentType | GreSeriesType;

type FormState = {
  document_type: SeriesType;
  series: string;
  initial_number: string;
  branch_id: string;
  is_default: boolean;
  is_active: boolean;
};

const EMPTY_FORM: FormState = {
  document_type: "FACTURA",
  series: "F001",
  initial_number: "1",
  branch_id: "",
  is_default: true,
  is_active: true,
};

const DEFAULT_SERIES: Record<SeriesType, string> = {
  FACTURA: "F001",
  BOLETA: "B001",
  NOTA_VENTA: "N001",
  NOTA_CREDITO: "F001",
  NOTA_DEBITO: "F001",
  GRE_REMITENTE: "T001",
  GRE_TRANSPORTISTA: "V001",
};

const GRE_TYPE_FOR_DOCUMENT: Record<GreDocumentType, GreSeriesType> = {
  "09": "GRE_REMITENTE",
  "31": "GRE_TRANSPORTISTA",
};

const GRE_DOCUMENT_FOR_TYPE: Record<GreSeriesType, GreDocumentType> = {
  GRE_REMITENTE: "09",
  GRE_TRANSPORTISTA: "31",
};

function isGreType(value: SeriesType): value is GreSeriesType {
  return value === "GRE_REMITENTE" || value === "GRE_TRANSPORTISTA";
}

function greEnvironmentLabel(value: string): string {
  return GRE_ENVIRONMENTS.find((environment) => environment.value === value)?.label ?? value;
}

type UnifiedRow = {
  key: string;
  kind: "document" | "gre";
  typeLabel: string;
  series: string;
  initialLabel: string;
  next: number;
  branchLabel: string;
  active: boolean;
  isDefault: boolean;
  document?: DocumentSeries;
  gre?: SeriesRead;
};

export function DocumentSeriesPage({ embedded = false }: { embedded?: boolean }) {
  const queryClient = useQueryClient();
  const permissions = useAuthStore((state) => state.permissions ?? []);
  const canReadGre = permissions.includes("gre.series.read");
  const [form, setForm] = useState<FormState>(EMPTY_FORM);
  const [editing, setEditing] = useState<DocumentSeries | null>(null);
  const [editingGre, setEditingGre] = useState<SeriesRead | null>(null);
  const [isFormOpen, setIsFormOpen] = useState(false);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);

  const seriesQuery = useQuery({
    queryKey: configuracionKeys.documentSeries,
    queryFn: listDocumentSeries,
  });

  const configQuery = useQuery({
    queryKey: greKeys.config(),
    queryFn: getGreConfig,
    enabled: canReadGre,
  });
  const greEnvironment = (configQuery.data?.environment ?? "BETA") as GreEnvironment;

  const greSeriesQuery = useQuery({
    queryKey: greKeys.series(greEnvironment),
    queryFn: () => listGreSeries(greEnvironment),
    enabled: canReadGre && Boolean(configQuery.data),
  });

  const createMutation = useMutation({
    mutationFn: createDocumentSeries,
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: configuracionKeys.documentSeries });
      setForm(EMPTY_FORM);
      setIsFormOpen(false);
      setErrorMessage(null);
    },
    onError: (error: Error) => setErrorMessage(error.message),
  });

  const updateMutation = useMutation({
    mutationFn: ({ id, payload }: { id: string; payload: { branch_id: string | null; is_default: boolean; is_active: boolean } }) =>
      updateDocumentSeries(id, payload),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: configuracionKeys.documentSeries });
      setEditing(null);
      setEditingGre(null);
      setForm(EMPTY_FORM);
      setIsFormOpen(false);
      setErrorMessage(null);
    },
    onError: (error: Error) => setErrorMessage(error.message),
  });

  const greCreateMutation = useMutation({
    mutationFn: createGreSeries,
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: greKeys.series(greEnvironment) });
      setEditing(null);
      setEditingGre(null);
      setForm(EMPTY_FORM);
      setIsFormOpen(false);
      setErrorMessage(null);
    },
    onError: (error: Error) => setErrorMessage(error.message),
  });

  function startEdit(row: DocumentSeries) {
    setEditing(row);
    setEditingGre(null);
    setForm({
      document_type: row.document_type,
      series: row.series,
      initial_number: String(row.initial_number),
      branch_id: row.branch_id ?? "",
      is_default: row.is_default,
      is_active: row.is_active,
    });
    setErrorMessage(null);
    setIsFormOpen(true);
  }

  function startEditGre(row: SeriesRead) {
    setEditing(null);
    setEditingGre(row);
    setForm({
      document_type: GRE_TYPE_FOR_DOCUMENT[row.document_type as GreDocumentType] ?? "GRE_REMITENTE",
      series: row.series,
      initial_number: String(row.next_number),
      branch_id: "",
      is_default: false,
      is_active: row.enabled,
    });
    setErrorMessage(null);
    setIsFormOpen(true);
  }

  function startCreate() {
    setEditing(null);
    setEditingGre(null);
    setForm(EMPTY_FORM);
    setErrorMessage(null);
    setIsFormOpen(true);
  }

  function closeForm() {
    setIsFormOpen(false);
    setEditing(null);
    setEditingGre(null);
    setForm(EMPTY_FORM);
    setErrorMessage(null);
  }

  function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const initialNumber = Number(form.initial_number);
    const series = form.series.trim().toUpperCase();

    if (isGreType(form.document_type)) {
      const prefix = form.document_type === "GRE_REMITENTE" ? "T" : "V";
      if (!new RegExp(`^${prefix}\\d{3}$`).test(series)) {
        setErrorMessage(`La serie ${form.document_type} debe empezar con ${prefix} y tener 4 caracteres.`);
        return;
      }
      if (!Number.isInteger(initialNumber) || initialNumber < 1) {
        setErrorMessage("La semilla de correlativo debe ser un entero mayor a cero.");
        return;
      }
      if (editingGre && initialNumber < editingGre.next_number) {
        setErrorMessage(
          `No se puede retroceder el correlativo: la serie ya está en ${editingGre.next_number}.`,
        );
        return;
      }
      greCreateMutation.mutate({
        environment: greEnvironment,
        document_type: GRE_DOCUMENT_FOR_TYPE[form.document_type],
        series,
        next_number: initialNumber,
        enabled: form.is_active,
      });
      return;
    }

    if (!Number.isInteger(initialNumber) || initialNumber < 1) {
      setErrorMessage("El número inicial debe ser un entero mayor a cero.");
      return;
    }

    if (editing) {
      updateMutation.mutate({
        id: editing.id,
        payload: {
          branch_id: form.branch_id.trim() || null,
          is_default: form.is_default,
          is_active: form.is_active,
        },
      });
      return;
    }

    createMutation.mutate({
      document_type: form.document_type,
      series,
      initial_number: initialNumber,
      branch_id: form.branch_id.trim() || null,
      is_default: form.is_default,
      is_active: form.is_active,
    });
  }

  const rows = useMemo<UnifiedRow[]>(() => {
    const normal: UnifiedRow[] = (seriesQuery.data ?? []).map((row) => ({
      key: row.id,
      kind: "document",
      typeLabel: row.document_type,
      series: row.series,
      initialLabel: String(row.initial_number),
      next: row.next_number,
      branchLabel: row.branch_id ?? "Global",
      active: row.is_active,
      isDefault: row.is_default,
      document: row,
    }));
    const gre: UnifiedRow[] = (greSeriesQuery.data ?? []).map((row: SeriesRead) => ({
      key: row.id,
      kind: "gre",
      typeLabel: GRE_TYPE_FOR_DOCUMENT[row.document_type as GreDocumentType] ?? row.document_type,
      series: row.series,
      initialLabel: "—",
      next: row.next_number,
      branchLabel: greEnvironmentLabel(row.environment),
      active: row.enabled,
      isDefault: false,
      gre: row,
    }));
    return [...normal, ...gre].sort(
      (left, right) =>
        left.typeLabel.localeCompare(right.typeLabel) || left.series.localeCompare(right.series),
    );
  }, [seriesQuery.data, greSeriesQuery.data]);

  const isSaving =
    createMutation.isPending || updateMutation.isPending || greCreateMutation.isPending;
  const isGreForm = isGreType(form.document_type);
  const seriesPrefix = form.document_type === "GRE_REMITENTE" ? "T" : form.document_type === "GRE_TRANSPORTISTA" ? "V" : "";

  const typeOptions = [
    { value: "FACTURA", label: "Factura" },
    { value: "BOLETA", label: "Boleta" },
    { value: "NOTA_VENTA", label: "Nota de venta" },
    { value: "NOTA_CREDITO", label: "Nota de crédito (07)" },
    { value: "NOTA_DEBITO", label: "Nota de débito (08)" },
    ...(canReadGre
      ? [
          { value: "GRE_REMITENTE", label: "GRE_REMITENTE — Remitente (09)" },
          { value: "GRE_TRANSPORTISTA", label: "GRE_TRANSPORTISTA — Transportista (31)" },
        ]
      : []),
  ];

  const queryError = seriesQuery.error ?? greSeriesQuery.error;

  return (
    <div className={embedded ? "space-y-6" : "space-y-6 p-6"}>
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
          {!embedded ? <p className="text-sm font-medium uppercase tracking-wide text-muted-foreground">Configuración / Facturación</p> : null}
          <h1 className={embedded ? "text-lg font-semibold text-foreground" : "text-2xl font-semibold text-foreground"}>Series y correlativos</h1>
          <p className="text-sm text-muted-foreground">
            Configura series de facturación y GRE_REMITENTE / GRE_TRANSPORTISTA.
          </p>
        </div>
        <div className="flex flex-wrap items-end gap-2">
          <Button type="button" onClick={startCreate}>Nueva serie</Button>
        </div>
      </div>

      {queryError ? <Alert title="No se pudo cargar series">{queryError.message}</Alert> : null}
      {errorMessage ? <Alert title="No se pudo guardar">{errorMessage}</Alert> : null}

      <Card>
        <CardHeader>
          <CardTitle>Series configuradas</CardTitle>
          <CardDescription>{rows.length} serie{rows.length === 1 ? "" : "s"} registrada{rows.length === 1 ? "" : "s"}. Haz doble clic en una fila para editarla.</CardDescription>
        </CardHeader>
        <CardContent>
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead className="text-xs uppercase text-muted-foreground">
                <tr>
                  <th className="px-3 py-2">Tipo</th>
                  <th className="px-3 py-2">Serie</th>
                  <th className="px-3 py-2">Inicial</th>
                  <th className="px-3 py-2">Siguiente</th>
                  <th className="px-3 py-2">Sucursal / Ambiente</th>
                  <th className="px-3 py-2">Estado</th>
                  <th className="px-3 py-2">Acciones</th>
                </tr>
              </thead>
              <tbody>
                {rows.map((row) => (
                  <tr
                    key={row.key}
                    className={row.document || row.gre ? "cursor-pointer border-t border-border hover:bg-muted/40" : "border-t border-border"}
                    onDoubleClick={() => {
                      if (row.document) startEdit(row.document);
                      else if (row.gre) startEditGre(row.gre);
                    }}
                  >
                    <td className="px-3 py-2">{row.typeLabel}</td>
                    <td className="px-3 py-2 font-medium">{row.series}</td>
                    <td className="px-3 py-2">{row.initialLabel}</td>
                    <td className="px-3 py-2">{row.next}</td>
                    <td className="px-3 py-2">{row.branchLabel}</td>
                    <td className="px-3 py-2">
                      {row.active ? "Activa" : "Inactiva"}{row.isDefault ? " · Predeterminada" : ""}
                    </td>
                    <td className="px-3 py-2">
                      {row.document ? (
                        <Button type="button" variant="secondary" onClick={() => startEdit(row.document!)}>Editar</Button>
                      ) : row.gre ? (
                        <Button type="button" variant="secondary" onClick={() => startEditGre(row.gre!)}>Editar</Button>
                      ) : null}
                    </td>
                  </tr>
                ))}
                {rows.length === 0 ? (
                  <tr>
                    <td className="px-3 py-6 text-center text-muted-foreground" colSpan={7}>
                      No hay series configuradas.
                    </td>
                  </tr>
                ) : null}
              </tbody>
            </table>
          </div>
        </CardContent>
      </Card>

      <Dialog
        open={isFormOpen}
        title={editing ? "Editar serie" : editingGre ? "Editar serie GRE" : "Nueva serie"}
        description={
          editing
            ? "Solo cambia sucursal, activo y predeterminado."
            : editingGre
              ? "Solo avanza el correlativo y cambia la habilitación; tipo y serie no se editan."
              : isGreForm
                ? `La serie GRE se crea en el ambiente configurado (${greEnvironmentLabel(greEnvironment)}).`
                : "El correlativo siguiente se inicia con el número inicial."
        }
        onClose={closeForm}
        maxWidthClassName="max-w-md"
      >
        <form className="space-y-4" onSubmit={handleSubmit}>
          <Select
            value={form.document_type}
            onChange={(value) =>
              setForm((current) => ({
                ...current,
                document_type: value as SeriesType,
                series: DEFAULT_SERIES[value as SeriesType],
              }))
            }
            disabled={editing !== null || editingGre !== null}
            placeholder="Tipo de documento"
            options={typeOptions}
          />
          <Input
            value={form.series}
            onChange={(event) => setForm((current) => ({ ...current, series: event.target.value }))}
            disabled={editing !== null || editingGre !== null}
            placeholder={isGreForm ? `${seriesPrefix}001` : "F001"}
          />
          <Input
            type="number"
            min={1}
            value={form.initial_number}
            onChange={(event) => setForm((current) => ({ ...current, initial_number: event.target.value }))}
            disabled={editing !== null}
            placeholder={isGreForm ? "Semilla de correlativo" : "Número inicial"}
          />
          {!isGreForm ? (
            <Input
              value={form.branch_id}
              onChange={(event) => setForm((current) => ({ ...current, branch_id: event.target.value }))}
              placeholder="Sucursal opcional (UUID)"
            />
          ) : null}
          {!isGreForm ? (
            <label className="flex items-center gap-2 text-sm text-foreground">
              <input
                type="checkbox"
                checked={form.is_default}
                onChange={(event) => setForm((current) => ({ ...current, is_default: event.target.checked }))}
              />
              Predeterminada
            </label>
          ) : null}
          <label className="flex items-center gap-2 text-sm text-foreground">
            <input
              type="checkbox"
              checked={form.is_active}
              onChange={(event) => setForm((current) => ({ ...current, is_active: event.target.checked }))}
            />
            {isGreForm ? "Habilitada" : "Activa"}
          </label>
          <div className="flex justify-end gap-2 pt-2">
            <Button type="button" variant="secondary" onClick={closeForm}>Cancelar</Button>
            <Button type="submit" disabled={isSaving}>{editing || editingGre ? "Guardar" : "Crear"}</Button>
          </div>
        </form>
      </Dialog>
    </div>
  );
}
