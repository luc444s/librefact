import { useEffect, useMemo, useState } from "react";

import { useMutation, useQuery, useQueryClient } from "../../../../apps/web/src/lib/react-query";
import { Link, useNavigate } from "../../../../apps/web/src/lib/router";
import { Alert } from "@systutor/shell/ui/alert";
import { Button } from "@systutor/shell/ui/button";
import { Card, CardContent } from "@systutor/shell/ui/card";

import {
  createDespatch,
  emitDespatch,
  getDespatch,
  getGreConfig,
  greKeys,
  listGreSeries,
  reconcileDespatch,
} from "../api";
import { buildDespatchPayload } from "../form/mapping";
import { createEmptyDespatchForm, createIdempotencyKey } from "../form/state";
import {
  issuesForStep,
  stepHasIssues,
  validateDespatchForm,
} from "../form/validation";
import { isProductionEnvironment } from "../form/catalogs";
import { StepConditional } from "../components/wizard/StepConditional";
import { StepFleet } from "../components/wizard/StepFleet";
import { StepItems } from "../components/wizard/StepItems";
import { StepParties } from "../components/wizard/StepParties";
import { StepReview } from "../components/wizard/StepReview";
import { StepShipment } from "../components/wizard/StepShipment";
import { StepType } from "../components/wizard/StepType";
import type { DespatchFormState, DespatchRead, GreEnvironment, GreStepId } from "../types";
import { GRE_STEPS } from "../form/catalogs";
import { seriesSelectOptions } from "../components/wizard/shared";

export function GreNewPage({ embedded = false }: { embedded?: boolean } = {}) {
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const [form, setForm] = useState<DespatchFormState>(() => createEmptyDespatchForm("BETA"));
  const [step, setStep] = useState<GreStepId>(1);
  const [idempotencyKey, setIdempotencyKey] = useState(createIdempotencyKey);
  const [createdDocument, setCreatedDocument] = useState<DespatchRead | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [emissionAttempted, setEmissionAttempted] = useState(false);
  const [advanceError, setAdvanceError] = useState<string | null>(null);

  const issues = useMemo(() => validateDespatchForm(form), [form]);
  const currentStepIssues = issuesForStep(issues, step);

  function refreshBandeja() {
    queryClient.invalidateQueries({ queryKey: ["gre", "despatches"] });
  }

  const configQuery = useQuery({ queryKey: greKeys.config(), queryFn: getGreConfig });

  useEffect(() => {
    const environment = configQuery.data?.environment as GreEnvironment | undefined;
    if (!environment) return;
    setForm((current) =>
      current.environment === environment ? current : { ...current, environment, series: "" },
    );
  }, [configQuery.data]);

  const seriesQuery = useQuery({
    queryKey: greKeys.series(form.environment),
    queryFn: () => listGreSeries(form.environment),
    enabled: Boolean(configQuery.data),
  });

  useEffect(() => {
    const options = seriesSelectOptions(seriesQuery.data ?? [], form.documentType);
    if (options.length === 0) return;
    if (options.some((option) => option.value === form.series)) return;
    setForm((current) => ({ ...current, series: options[0].value }));
  }, [seriesQuery.data, form.documentType, form.series]);

  const createMutation = useMutation({
    mutationFn: () => createDespatch(buildDespatchPayload(form), idempotencyKey),
    onSuccess: (document) => {
      setActionError(null);
      setCreatedDocument(document);
      refreshBandeja();
    },
    onError: (error) => {
      setActionError(error instanceof Error ? error.message : "No se pudo crear el borrador.");
    },
  });

  const emitMutation = useMutation({
    mutationFn: (id: string) => emitDespatch(id),
    onSuccess: (document) => {
      setActionError(null);
      setCreatedDocument(document);
      refreshBandeja();
    },
    onError: async (error) => {
      setEmissionAttempted(true);
      refreshBandeja();
      const message = error instanceof Error ? error.message : "No se pudo emitir la GRE.";
      setActionError(`${message} No se reenviará automáticamente; usa Conciliar o revisa el detalle.`);
      if (createdDocument) {
        try {
          setCreatedDocument(await getDespatch(createdDocument.id));
        } catch {
          // Keep the last known state; resend remains disabled by emissionAttempted.
        }
      }
    },
  });

  const reconcileMutation = useMutation({
    mutationFn: (id: string) => reconcileDespatch(id),
    onSuccess: (document) => {
      setActionError(null);
      setCreatedDocument(document);
      refreshBandeja();
    },
    onError: (error) => {
      setActionError(error instanceof Error ? error.message : "No se pudo conciliar la GRE.");
    },
  });

  function goNext() {
    if (step >= 7) return;
    if (stepHasIssues(issues, step)) {
      setAdvanceError(`Corrige ${currentStepIssues.length} ${currentStepIssues.length === 1 ? "error" : "errores"} de este paso antes de continuar.`);
      return;
    }
    setAdvanceError(null);
    setStep((step + 1) as GreStepId);
  }

  function goPrevious() {
    setAdvanceError(null);
    if (step > 1) setStep((step - 1) as GreStepId);
  }

  function resetWizard() {
    setForm(createEmptyDespatchForm(form.environment));
    setStep(1);
    setCreatedDocument(null);
    setActionError(null);
    setEmissionAttempted(false);
    setAdvanceError(null);
    setIdempotencyKey(createIdempotencyKey());
  }

  const production = isProductionEnvironment(form.environment);

  const wizard = (
    <Card>
      <CardContent className="space-y-4 pt-4">
        <nav aria-label="Pasos de la guía" className="overflow-x-auto">
          <ol className="flex min-w-max gap-1">
            {GRE_STEPS.map((item) => {
              const hasIssues = stepHasIssues(issues, item.id);
              const isActive = step === item.id;
              return (
                <li key={item.id}>
                  <button
                    type="button"
                    aria-current={isActive ? "step" : undefined}
                    onClick={() => {
                      setAdvanceError(null);
                      setStep(item.id);
                    }}
                    className={`flex items-center gap-2 rounded-md border px-3 py-2 text-sm transition ${
                      isActive
                        ? "border-primary bg-primary/10 font-medium text-primary"
                        : "border-border text-muted-foreground hover:bg-accent"
                    }`}
                  >
                    <span
                      className={`flex h-5 w-5 items-center justify-center rounded-full text-xs ${
                        hasIssues
                          ? "bg-destructive/15 text-destructive"
                          : "bg-muted text-foreground"
                      }`}
                    >
                      {item.id}
                    </span>
                    {item.label}
                  </button>
                </li>
              );
            })}
          </ol>
        </nav>

        <div className="rounded-lg border border-border p-4 sm:p-5">
          <h2 className="mb-4 text-lg font-semibold text-foreground">
            {GRE_STEPS[step - 1].title}
          </h2>

          {step === 1 ? (
            <StepType
              form={form}
              onChange={setForm}
              issues={issues}
              series={seriesQuery.data ?? []}
              seriesLoading={seriesQuery.isLoading}
              seriesError={
                seriesQuery.error instanceof Error ? seriesQuery.error.message : null
              }
            />
          ) : null}
          {step === 2 ? <StepParties form={form} onChange={setForm} issues={issues} /> : null}
          {step === 3 ? <StepShipment form={form} onChange={setForm} issues={issues} /> : null}
          {step === 4 ? <StepFleet form={form} onChange={setForm} issues={issues} /> : null}
          {step === 5 ? <StepItems form={form} onChange={setForm} issues={issues} /> : null}
          {step === 6 ? <StepConditional form={form} onChange={setForm} issues={issues} /> : null}
          {step === 7 ? (
            <StepReview
              form={form}
              issues={issues}
              createdDocument={createdDocument}
              creating={createMutation.isPending}
              emitting={emitMutation.isPending}
              reconciling={reconcileMutation.isPending}
              emissionAttempted={emissionAttempted}
              actionError={actionError}
              onGoToStep={setStep}
              onCreateDraft={() => {
                if (production) {
                  setActionError("Producción SUNAT está deshabilitada en este corte.");
                  return;
                }
                createMutation.mutate();
              }}
              onEmit={() => {
                if (createdDocument) emitMutation.mutate(createdDocument.id);
              }}
              onReconcile={() => {
                if (createdDocument) reconcileMutation.mutate(createdDocument.id);
              }}
              onNewDespatch={resetWizard}
              onOpenDetail={() => {
                if (createdDocument) navigate(`/app/gre/${createdDocument.id}`);
              }}
            />
          ) : null}

          {advanceError ? (
            <div className="mt-4">
              <Alert title="Paso incompleto">{advanceError}</Alert>
            </div>
          ) : null}

          {step < 7 && currentStepIssues.length > 0 ? (
            <div className="mt-4">
              <Alert title={`${currentStepIssues.length} ${currentStepIssues.length === 1 ? "campo por corregir" : "campos por corregir"}`}>
                <ul className="list-disc pl-4">
                  {currentStepIssues.map((issue) => (
                    <li key={`${issue.field}-${issue.message}`}>{issue.message}</li>
                  ))}
                </ul>
              </Alert>
            </div>
          ) : null}
        </div>

        <div className="flex flex-wrap items-center justify-between gap-2">
          <Button type="button" variant="secondary" onClick={goPrevious} disabled={step === 1}>
            Anterior
          </Button>
          <div className="flex items-center gap-2">
            {step < 7 ? (
              <Button type="button" onClick={goNext}>
                Siguiente
              </Button>
            ) : null}
          </div>
        </div>
      </CardContent>
    </Card>
  );

  if (embedded) return <div className="space-y-4">{wizard}</div>;

  return (
    <div className="space-y-4 p-4 sm:p-6">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <Link to="/app/gre" className="text-sm text-primary underline-offset-2 hover:underline">
            ← Volver a la bandeja
          </Link>
          <h1 className="mt-1 text-2xl font-semibold text-foreground">Nueva GRE</h1>
          <p className="text-sm text-muted-foreground">
            Asistente de siete pasos para remitente 09 y transportista 31.
          </p>
        </div>
      </div>

      {wizard}
    </div>
  );
}
