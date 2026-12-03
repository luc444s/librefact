import type { InputHTMLAttributes, ReactNode, SelectHTMLAttributes, TextareaHTMLAttributes } from "react";

import { Checkbox } from "@systutor/shell/ui/checkbox";
import { Input } from "@systutor/shell/ui/input";
import { Textarea } from "@systutor/shell/ui/textarea";
import { cn } from "@systutor/shell/ui/cn";

import type { Option } from "../form/catalogs";

type FieldProps = {
  id: string;
  label: string;
  required?: boolean;
  hint?: string;
  error?: string;
  className?: string;
  children: ReactNode;
};

function describedBy(id: string, hint?: string, error?: string): string | undefined {
  const ids = [
    hint ? `${id}-hint` : null,
    error ? `${id}-error` : null,
  ].filter(Boolean);
  return ids.length > 0 ? ids.join(" ") : undefined;
}

export function Field({ id, label, required, hint, error, className, children }: FieldProps) {
  return (
    <div className={cn("space-y-1.5", className)}>
      <label htmlFor={id} className="block text-sm font-medium text-foreground">
        {label}
        {required ? <span className="ml-1 text-destructive" aria-hidden="true">*</span> : null}
      </label>
      {children}
      {hint ? (
        <p id={`${id}-hint`} className="text-xs text-muted-foreground">{hint}</p>
      ) : null}
      {error ? (
        <p id={`${id}-error`} role="alert" className="text-xs font-medium text-destructive">{error}</p>
      ) : null}
    </div>
  );
}

type TextFieldProps = InputHTMLAttributes<HTMLInputElement> & {
  id: string;
  label: string;
  required?: boolean;
  hint?: string;
  error?: string;
  containerClassName?: string;
};

export function TextField({
  id,
  label,
  required,
  hint,
  error,
  containerClassName,
  ...inputProps
}: TextFieldProps) {
  return (
    <Field id={id} label={label} required={required} hint={hint} error={error} className={containerClassName}>
      <Input
        id={id}
        required={required}
        aria-invalid={error ? true : undefined}
        aria-describedby={describedBy(id, hint, error)}
        {...inputProps}
      />
    </Field>
  );
}

type SelectFieldProps = Omit<SelectHTMLAttributes<HTMLSelectElement>, "onChange" | "value"> & {
  id: string;
  label: string;
  value: string;
  onChange: (value: string) => void;
  options: Option[];
  required?: boolean;
  hint?: string;
  error?: string;
  containerClassName?: string;
  placeholder?: string;
};

export function SelectField({
  id,
  label,
  value,
  onChange,
  options,
  required,
  hint,
  error,
  containerClassName,
  placeholder,
  ...selectProps
}: SelectFieldProps) {
  return (
    <Field id={id} label={label} required={required} hint={hint} error={error} className={containerClassName}>
      <select
        id={id}
        value={value}
        required={required}
        onChange={(event) => onChange(event.target.value)}
        aria-invalid={error ? true : undefined}
        aria-describedby={describedBy(id, hint, error)}
        className="w-full rounded-md border border-input bg-surface px-3 py-2 text-sm text-foreground outline-none transition focus:border-ring focus:ring-1 focus:ring-ring disabled:cursor-not-allowed disabled:opacity-60"
        {...selectProps}
      >
        {placeholder ? <option value="">{placeholder}</option> : null}
        {options.map((option) => (
          <option key={option.value} value={option.value}>
            {option.label}
          </option>
        ))}
      </select>
    </Field>
  );
}

type TextAreaFieldProps = TextareaHTMLAttributes<HTMLTextAreaElement> & {
  id: string;
  label: string;
  required?: boolean;
  hint?: string;
  error?: string;
  containerClassName?: string;
};

export function TextAreaField({
  id,
  label,
  required,
  hint,
  error,
  containerClassName,
  ...textareaProps
}: TextAreaFieldProps) {
  return (
    <Field id={id} label={label} required={required} hint={hint} error={error} className={containerClassName}>
      <Textarea
        id={id}
        required={required}
        aria-invalid={error ? true : undefined}
        aria-describedby={describedBy(id, hint, error)}
        {...textareaProps}
      />
    </Field>
  );
}

type CheckboxFieldProps = InputHTMLAttributes<HTMLInputElement> & {
  id: string;
  label: string;
  hint?: string;
};

export function CheckboxField({ id, label, hint, ...inputProps }: CheckboxFieldProps) {
  return (
    <div className="space-y-1">
      <div className="flex items-center gap-2">
        <Checkbox id={id} {...inputProps} />
        <label htmlFor={id} className="text-sm text-foreground">{label}</label>
      </div>
      {hint ? <p className="text-xs text-muted-foreground">{hint}</p> : null}
    </div>
  );
}
