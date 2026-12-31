import { FormEvent, useEffect, useState } from "react";
import { useParams } from "react-router-dom";

import {
  FISCAL_DOCUMENT_TYPES,
  FISCAL_DOWNLOAD_LINK_SECURITY_ATTRS,
  FISCAL_LOOKUP_CONFIG_ENDPOINT,
  FISCAL_LOOKUP_GENERIC_ERROR,
  FISCAL_LOOKUP_LABELS,
  FISCAL_LOOKUP_NOT_FOUND,
  FISCAL_LOOKUP_SECURITY_ERROR,
  FISCAL_LOOKUP_TITLE,
  FISCAL_LOOKUP_UNAVAILABLE,
  RECAPTCHA_ACTION,
  FiscalLookupErrors,
  FiscalLookupForm,
  FiscalLookupResult,
  buildFiscalLookupHeaders,
  buildFiscalLookupUrl,
  fiscalDownloadLinks,
  isValidRecaptchaSiteKey,
  isValidRuc,
  validateFiscalLookup,
} from "./fiscalLookup";

type Grecaptcha = {
  ready: (callback: () => void) => void;
  execute: (
    siteKey: string,
    options: { action: string },
  ) => Promise<string>;
};

declare global {
  interface Window {
    grecaptcha?: Grecaptcha;
  }
}

const recaptchaScriptPromises = new Map<string, Promise<void>>();

function loadRecaptchaScript(siteKey: string): Promise<void> {
  if (window.grecaptcha) {
    return new Promise<void>((resolve) => {
      window.grecaptcha!.ready(() => resolve());
    });
  }
  const existing = recaptchaScriptPromises.get(siteKey);
  if (existing) return existing;

  const promise = new Promise<void>((resolve, reject) => {
    const selector = `script[data-recaptcha-site-key="${siteKey}"]`;
    const current = document.querySelector<HTMLScriptElement>(selector);
    const script = current ?? document.createElement("script");
    script.src = `https://www.google.com/recaptcha/api.js?render=${encodeURIComponent(
      siteKey,
    )}`;
    script.async = true;
    script.defer = true;
    script.dataset.recaptchaSiteKey = siteKey;
    script.onload = () => {
      if (!window.grecaptcha) {
        reject(new Error("reCAPTCHA no disponible"));
        return;
      }
      window.grecaptcha.ready(() => resolve());
    };
    script.onerror = () => reject(new Error("No se pudo cargar reCAPTCHA"));
    if (!current) document.head.appendChild(script);
  }).catch((error) => {
    recaptchaScriptPromises.delete(siteKey);
    throw error;
  });
  recaptchaScriptPromises.set(siteKey, promise);
  return promise;
}

const colors = {
  page: "#f3f4f6",
  surface: "#ffffff",
  text: "#111827",
  muted: "#4b5563",
  border: "#d1d5db",
  primary: "#1d4ed8",
  primaryText: "#ffffff",
  error: "#b91c1c",
  errorBackground: "#fef2f2",
  overlay: "rgba(17, 24, 39, 0.6)",
};

const labelStyle = {
  display: "block",
  fontSize: "0.875rem",
  fontWeight: 600,
  color: colors.text,
  marginBottom: "0.25rem",
};

const inputStyle = {
  width: "100%",
  boxSizing: "border-box" as const,
  padding: "0.5rem 0.625rem",
  fontSize: "0.95rem",
  color: colors.text,
  backgroundColor: colors.surface,
  border: `1px solid ${colors.border}`,
  borderRadius: "0.375rem",
};

const fieldErrorStyle = {
  margin: "0.25rem 0 0",
  fontSize: "0.8rem",
  color: colors.error,
};

export function FiscalLookupPage() {
  const params = useParams<{ ruc?: string }>();
  const routeRuc = params.ruc ?? "";
  const routeRucValid = isValidRuc(routeRuc);

  const [form, setForm] = useState<FiscalLookupForm>({
    ruc: routeRuc,
    tipo: "01",
    serie: "",
    numero: "",
    total: "",
  });
  const [errors, setErrors] = useState<FiscalLookupErrors>({});
  const [loading, setLoading] = useState(false);
  const [message, setMessage] = useState<string | null>(null);
  const [result, setResult] = useState<FiscalLookupResult | null>(null);
  const [recaptchaSiteKey, setRecaptchaSiteKey] = useState<string | null>(null);
  const [recaptchaReady, setRecaptchaReady] = useState(false);

  useEffect(() => {
    let cancelled = false;
    const prepareRecaptcha = async () => {
      try {
        const response = await fetch(FISCAL_LOOKUP_CONFIG_ENDPOINT, {
          headers: { Accept: "application/json" },
        });
        if (!response.ok) throw new Error("config unavailable");
        const config = (await response.json()) as { recaptcha_site_key?: unknown };
        if (!isValidRecaptchaSiteKey(config.recaptcha_site_key)) {
          throw new Error("invalid site key");
        }
        const siteKey = config.recaptcha_site_key.trim();
        await loadRecaptchaScript(siteKey);
        if (!cancelled) {
          setRecaptchaSiteKey(siteKey);
          setRecaptchaReady(true);
        }
      } catch {
        if (!cancelled) {
          setRecaptchaSiteKey(null);
          setRecaptchaReady(false);
        }
      }
    };
    void prepareRecaptcha();
    return () => {
      cancelled = true;
    };
  }, []);

  const updateField = (field: keyof FiscalLookupForm, value: string) => {
    setForm((current) => ({ ...current, [field]: value }));
    setErrors((current) => ({ ...current, [field]: undefined }));
  };

  const handleSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setMessage(null);
    const validation = validateFiscalLookup(form);
    if (Object.keys(validation).length > 0) {
      setErrors(validation);
      return;
    }
    setErrors({});
    if (!recaptchaReady || !recaptchaSiteKey || !window.grecaptcha) {
      setResult(null);
      setMessage(FISCAL_LOOKUP_SECURITY_ERROR);
      return;
    }
    setLoading(true);
    try {
      const recaptchaToken = await window.grecaptcha.execute(recaptchaSiteKey, {
        action: RECAPTCHA_ACTION,
      });
      if (!recaptchaToken) {
        throw new Error("missing recaptcha token");
      }
      const response = await fetch(buildFiscalLookupUrl(form), {
        headers: buildFiscalLookupHeaders(recaptchaToken),
      });
      if (response.status === 200) {
        const data = (await response.json()) as FiscalLookupResult;
        setResult(data);
        return;
      }
      setResult(null);
      if (response.status === 404) {
        setMessage(FISCAL_LOOKUP_NOT_FOUND);
      } else {
        setMessage(FISCAL_LOOKUP_GENERIC_ERROR);
      }
    } catch {
      setResult(null);
      setMessage(FISCAL_LOOKUP_GENERIC_ERROR);
    } finally {
      setLoading(false);
    }
  };

  const links = result ? fiscalDownloadLinks(result) : [];

  return (
    <main
      style={{
        minHeight: "100vh",
        backgroundColor: colors.page,
        color: colors.text,
        padding: "1.5rem 1rem",
        fontFamily:
          'system-ui, -apple-system, "Segoe UI", Roboto, Helvetica, Arial, sans-serif',
      }}
    >
      <div style={{ maxWidth: "46rem", margin: "0 auto" }}>
        <header style={{ marginBottom: "1.25rem" }}>
          <h1 style={{ fontSize: "1.75rem", margin: 0 }}>{FISCAL_LOOKUP_TITLE}</h1>
          <p style={{ color: colors.muted, marginTop: "0.5rem" }}>
            Consulta un comprobante electrónico por sus datos fiscales y descarga
            su PDF, XML y CDR.
          </p>
        </header>

        {!routeRucValid && (
          <div
            role="alert"
            style={{
              backgroundColor: colors.errorBackground,
              color: colors.error,
              border: `1px solid ${colors.error}`,
              borderRadius: "0.375rem",
              padding: "0.75rem",
              marginBottom: "1rem",
            }}
          >
            La dirección no contiene un RUC válido de 11 dígitos numéricos.
            Ingresa el RUC del emisor manualmente.
          </div>
        )}

        <form
          onSubmit={handleSubmit}
          noValidate
          aria-label={FISCAL_LOOKUP_TITLE}
          style={{
            backgroundColor: colors.surface,
            border: `1px solid ${colors.border}`,
            borderRadius: "0.5rem",
            padding: "1.25rem",
            display: "grid",
            gap: "1rem",
            gridTemplateColumns: "repeat(auto-fit, minmax(13rem, 1fr))",
          }}
        >
          <div>
            <label htmlFor="fiscal-ruc" style={labelStyle}>
              {FISCAL_LOOKUP_LABELS.ruc}
            </label>
            <input
              id="fiscal-ruc"
              name="ruc"
              inputMode="numeric"
              autoComplete="off"
              value={form.ruc}
              onChange={(event) => updateField("ruc", event.target.value)}
              aria-invalid={Boolean(errors.ruc)}
              aria-describedby={errors.ruc ? "fiscal-ruc-error" : undefined}
              style={inputStyle}
            />
            {errors.ruc && (
              <p id="fiscal-ruc-error" style={fieldErrorStyle}>
                {errors.ruc}
              </p>
            )}
          </div>

          <div>
            <label htmlFor="fiscal-tipo" style={labelStyle}>
              {FISCAL_LOOKUP_LABELS.tipo}
            </label>
            <select
              id="fiscal-tipo"
              name="tipo"
              value={form.tipo}
              onChange={(event) => updateField("tipo", event.target.value)}
              aria-invalid={Boolean(errors.tipo)}
              style={inputStyle}
            >
              {FISCAL_DOCUMENT_TYPES.map((option) => (
                <option key={option.value} value={option.value}>
                  {option.value} {option.label}
                </option>
              ))}
            </select>
            {errors.tipo && <p style={fieldErrorStyle}>{errors.tipo}</p>}
          </div>

          <div>
            <label htmlFor="fiscal-serie" style={labelStyle}>
              {FISCAL_LOOKUP_LABELS.serie}
            </label>
            <input
              id="fiscal-serie"
              name="serie"
              maxLength={4}
              autoComplete="off"
              value={form.serie}
              onChange={(event) =>
                updateField("serie", event.target.value.toUpperCase())
              }
              aria-invalid={Boolean(errors.serie)}
              aria-describedby={errors.serie ? "fiscal-serie-error" : undefined}
              style={inputStyle}
            />
            {errors.serie && (
              <p id="fiscal-serie-error" style={fieldErrorStyle}>
                {errors.serie}
              </p>
            )}
          </div>

          <div>
            <label htmlFor="fiscal-numero" style={labelStyle}>
              {FISCAL_LOOKUP_LABELS.numero}
            </label>
            <input
              id="fiscal-numero"
              name="numero"
              inputMode="numeric"
              autoComplete="off"
              value={form.numero}
              onChange={(event) => updateField("numero", event.target.value)}
              aria-invalid={Boolean(errors.numero)}
              aria-describedby={errors.numero ? "fiscal-numero-error" : undefined}
              style={inputStyle}
            />
            {errors.numero && (
              <p id="fiscal-numero-error" style={fieldErrorStyle}>
                {errors.numero}
              </p>
            )}
          </div>

          <div>
            <label htmlFor="fiscal-total" style={labelStyle}>
              {FISCAL_LOOKUP_LABELS.total}
            </label>
            <input
              id="fiscal-total"
              name="total"
              inputMode="decimal"
              autoComplete="off"
              value={form.total}
              onChange={(event) => updateField("total", event.target.value)}
              aria-invalid={Boolean(errors.total)}
              aria-describedby={errors.total ? "fiscal-total-error" : undefined}
              style={inputStyle}
            />
            {errors.total && (
              <p id="fiscal-total-error" style={fieldErrorStyle}>
                {errors.total}
              </p>
            )}
          </div>

          <div style={{ gridColumn: "1 / -1" }}>
            <button
              type="submit"
              disabled={loading}
              style={{
                width: "100%",
                padding: "0.65rem 1rem",
                fontSize: "1rem",
                fontWeight: 600,
                color: colors.primaryText,
                backgroundColor: loading ? colors.muted : colors.primary,
                border: "none",
                borderRadius: "0.375rem",
                cursor: loading ? "not-allowed" : "pointer",
              }}
            >
              {loading ? "Buscando..." : FISCAL_LOOKUP_LABELS.submit}
            </button>
          </div>
        </form>

        {message && (
          <div
            role="status"
            style={{
              marginTop: "1rem",
              padding: "0.75rem",
              backgroundColor: colors.surface,
              border: `1px solid ${colors.border}`,
              borderRadius: "0.375rem",
              color: colors.text,
            }}
          >
            {message}
          </div>
        )}
      </div>

      {result && (
        <div
          role="dialog"
          aria-modal="true"
          aria-label="Comprobante encontrado"
          style={{
            position: "fixed",
            inset: 0,
            backgroundColor: colors.overlay,
            display: "flex",
            alignItems: "center",
            justifyContent: "center",
            padding: "1rem",
            zIndex: 50,
          }}
        >
          <div
            style={{
              width: "min(56rem, 100%)",
              maxHeight: "92vh",
              overflowY: "auto",
              backgroundColor: colors.surface,
              color: colors.text,
              borderRadius: "0.5rem",
              padding: "1rem",
            }}
          >
            <div
              style={{
                display: "flex",
                alignItems: "center",
                justifyContent: "space-between",
                gap: "1rem",
                marginBottom: "0.75rem",
                flexWrap: "wrap",
              }}
            >
              <h2 style={{ fontSize: "1.15rem", margin: 0 }}>
                {result.document_type_label} {result.series}-
                {String(result.number).padStart(8, "0")}
              </h2>
              <button
                type="button"
                onClick={() => setResult(null)}
                style={{
                  padding: "0.4rem 0.75rem",
                  border: `1px solid ${colors.border}`,
                  borderRadius: "0.375rem",
                  backgroundColor: colors.surface,
                  color: colors.text,
                  cursor: "pointer",
                }}
              >
                Cerrar
              </button>
            </div>

            <iframe
              title="Vista previa del PDF del comprobante"
              src={result.pdf_url ?? undefined}
              style={{
                width: "100%",
                height: "60vh",
                border: `1px solid ${colors.border}`,
                borderRadius: "0.375rem",
                backgroundColor: colors.surface,
              }}
            />

            <div
              style={{
                display: "flex",
                flexWrap: "wrap",
                gap: "0.75rem",
                marginTop: "1rem",
              }}
            >
              {links.map((link) =>
                link.available && link.href ? (
                  <a
                    key={link.kind}
                    href={link.href}
                    {...FISCAL_DOWNLOAD_LINK_SECURITY_ATTRS}
                    style={{
                      padding: "0.55rem 0.9rem",
                      borderRadius: "0.375rem",
                      backgroundColor: colors.primary,
                      color: colors.primaryText,
                      textDecoration: "none",
                      fontWeight: 600,
                    }}
                  >
                    {link.label}
                  </a>
                ) : (
                  <button
                    key={link.kind}
                    type="button"
                    disabled
                    style={{
                      padding: "0.55rem 0.9rem",
                      borderRadius: "0.375rem",
                      border: `1px solid ${colors.border}`,
                      backgroundColor: colors.page,
                      color: colors.muted,
                      cursor: "not-allowed",
                    }}
                  >
                    {link.label} ({FISCAL_LOOKUP_UNAVAILABLE})
                  </button>
                ),
              )}
            </div>
          </div>
        </div>
      )}
    </main>
  );
}
