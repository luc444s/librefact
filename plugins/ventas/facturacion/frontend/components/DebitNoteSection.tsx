import { useEffect, useState } from "react";

import { useMutation, useQuery, useQueryClient } from "../../../../../apps/web/src/lib/react-query";
import { Alert } from "@systutor/shell/ui/alert";
import { Badge } from "@systutor/shell/ui/badge";
import { Button } from "@systutor/shell/ui/button";
import { Input } from "@systutor/shell/ui/input";

import { configuracionKeys, listDocumentSeries } from "../../../../configuracion/frontend/api";
import {
  createDebitNote,
  downloadDebitNoteArtifact,
  getDebitNoteContext,
  getDebitNotePreview,
  listDebitNotes,
  reconcileDebitNote,
  repairDebitNoteArtifacts,
  type FiscalEmission,
} from "../api";
import {
  availableDebitNoteSeries,
  buildDebitNotePayload,
  calculatePreview,
  DEBIT_NOTE_REASONS,
  debitNoteStatusLabel,
  validateDebitNote,
} from "../debitNoteRules";
import { FiscalDocumentPreviewDialog } from "./FiscalDocumentPreviewDialog";

export function DebitNoteSection({ emission }: { emission: FiscalEmission }) {
  const client = useQueryClient();
  const [series, setSeries] = useState("");
  const [reasonCode, setReasonCode] = useState<"01" | "02" | "03">("02");
  const [reason, setReason] = useState("AUMENTO EN EL VALOR");
  const [amount, setAmount] = useState("");
  const [lineAmounts, setLineAmounts] = useState<Record<string, string>>({});
  const [error, setError] = useState<string | null>(null);
  const [previewNoteId, setPreviewNoteId] = useState<string | null>(null);

  const context = useQuery({
    queryKey: ["ventas", "debit-context", emission.id],
    queryFn: () => getDebitNoteContext(emission.id),
  });
  const notesQuery = useQuery({
    queryKey: ["ventas", "debit-notes", emission.id],
    queryFn: () => listDebitNotes(emission.id),
  });
  const seriesQuery = useQuery({
    queryKey: configuracionKeys.documentSeries,
    queryFn: listDocumentSeries,
  });

  const notes = (notesQuery.data ?? []).filter(
    (note) => note.affected_document_id === emission.id,
  );
  const previewQuery = useQuery({
    queryKey: ["fiscal-preview", "debit-note", previewNoteId],
    queryFn: () => getDebitNotePreview(previewNoteId!),
    enabled: Boolean(previewNoteId),
  });

  const expectedSeriesPrefix = emission.document_type === "BOLETA" ? "B" : "F";
  const available = availableDebitNoteSeries(seriesQuery.data ?? []).filter((item) =>
    item.series.startsWith(expectedSeriesPrefix),
  );
  useEffect(() => {
    if (!available.length) {
      if (series) setSeries("");
      return;
    }
    if (!series || !available.some((item) => item.series === series)) {
      setSeries(available[0].series);
    }
  }, [available, series]);

  const values = { affectedDocumentId: emission.id, series, reasonCode, reason, amount, lineAmounts };
  const validation = validateDebitNote(values);
  const taxPreview = calculatePreview(amount || "0");
  const refresh = () => client.invalidateQueries({ queryKey: ["ventas", "debit-notes"] });
  const create = useMutation({
    mutationFn: () => createDebitNote(buildDebitNotePayload(values), crypto.randomUUID()),
    onSuccess: () => {
      setAmount("");
      setLineAmounts({});
      void refresh();
    },
    onError: (cause) =>
      setError(cause instanceof Error ? cause.message : "No se pudo emitir"),
  });
  const reconcile = useMutation({ mutationFn: reconcileDebitNote, onSuccess: refresh });
  const repair = useMutation({ mutationFn: repairDebitNoteArtifacts, onSuccess: refresh });

  async function download(id: string, kind: "xml" | "pdf" | "cdr") {
    const file = await downloadDebitNoteArtifact(id, kind);
    const bytes = Uint8Array.from(atob(file.content_base64), (character) => character.charCodeAt(0));
    const url = URL.createObjectURL(new Blob([bytes], { type: file.mime_type }));
    const link = document.createElement("a");
    link.href = url;
    link.download = file.filename;
    link.click();
    URL.revokeObjectURL(url);
  }

  return (
    <div className="space-y-4">
      {error ? <Alert title="Nota de débito">{error}</Alert> : null}

      <div className="grid gap-3 sm:grid-cols-2">
        <label className="space-y-1 text-sm">
          Serie 08
          <select
            className="h-9 w-full rounded-md border bg-background px-3"
            value={series}
            onChange={(event) => setSeries(event.target.value)}
          >
            {available.map((item) => (
              <option key={item.id} value={item.series}>
                {item.series}
              </option>
            ))}
          </select>
        </label>
        <label className="space-y-1 text-sm">
          Motivo Catálogo 10
          <select
            className="h-9 w-full rounded-md border bg-background px-3"
            value={reasonCode}
            onChange={(event) => {
              const code = event.target.value as typeof reasonCode;
              setReasonCode(code);
              setReason(DEBIT_NOTE_REASONS.find((item) => item.code === code)?.label ?? "");
              setLineAmounts({});
            }}
          >
            {DEBIT_NOTE_REASONS.map((item) => (
              <option key={item.code} value={item.code}>
                {item.code} · {item.label}
              </option>
            ))}
          </select>
        </label>
      </div>
      <label className="block space-y-1 text-sm">
        Sustento
        <Input value={reason} onChange={(event) => setReason(event.target.value)} />
      </label>
      <label className="block space-y-1 text-sm">
        Incremento global con IGV
        <Input
          type="number"
          min="0.01"
          step="0.01"
          value={amount}
          onChange={(event) => {
            setAmount(event.target.value);
            setLineAmounts({});
          }}
        />
      </label>
      {reasonCode === "02" && context.data ? (
        <div className="space-y-2">
          <p className="text-sm font-medium">O incremento por líneas</p>
          {context.data.lines.map((line) => (
            <label key={line.source_item_id} className="flex items-center gap-2 text-xs">
              <span className="flex-1">
                {line.line_number}. {line.description}
              </span>
              <Input
                className="w-32"
                type="number"
                min="0.01"
                step="0.01"
                value={lineAmounts[line.source_item_id] ?? ""}
                onChange={(event) => {
                  setAmount("");
                  setLineAmounts((current) => ({
                    ...current,
                    [line.source_item_id]: event.target.value,
                  }));
                }}
              />
            </label>
          ))}
        </div>
      ) : null}
      <div className="rounded-md bg-muted/40 p-3 text-sm">
        Base {taxPreview.taxable.toFixed(2)} · IGV {taxPreview.igv.toFixed(2)} · Total{" "}
        {taxPreview.total.toFixed(2)}
      </div>
      <Button disabled={Boolean(validation) || create.isPending} onClick={() => create.mutate()}>
        Emitir nota de débito
      </Button>
      {validation ? <p className="text-xs text-muted-foreground">{validation}</p> : null}

      <div className="space-y-2">
        {notes.map((note) => (
          <div key={note.id} className="rounded-md bg-muted/40 p-3 text-sm">
            <p className="font-medium">
              08 {note.series}-{note.number} · {note.currency} {Number(note.total).toFixed(2)}
            </p>
            <div className="flex flex-wrap gap-2">
              <Badge>{debitNoteStatusLabel(note.transport_status)}</Badge>
              <Badge>{debitNoteStatusLabel(note.tax_status)}</Badge>
              {(["xml", "pdf", "cdr"] as const).map((kind) => (
                <Button key={kind} size="sm" variant="secondary" onClick={() => void download(note.id, kind)}>
                  {kind.toUpperCase()}
                </Button>
              ))}
              <Button size="sm" variant="secondary" onClick={() => setPreviewNoteId(note.id)}>
                Mostrar comprobante
              </Button>
              {note.tax_status === "UNKNOWN" ? (
                <>
                  <Button size="sm" onClick={() => reconcile.mutate(note.id)}>
                    Conciliar
                  </Button>
                  <Button size="sm" onClick={() => repair.mutate(note.id)}>
                    Reparar
                  </Button>
                </>
              ) : null}
            </div>
          </div>
        ))}
      </div>

      <FiscalDocumentPreviewDialog
        open={previewNoteId !== null}
        preview={previewQuery.data ?? null}
        loading={previewQuery.isLoading}
        error={
          previewQuery.error instanceof Error
            ? previewQuery.error.message
            : previewQuery.isError
              ? "No se pudo cargar la previsualización de la nota de débito."
              : null
        }
        onClose={() => setPreviewNoteId(null)}
      />
    </div>
  );
}
