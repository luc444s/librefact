import type { GreFormIssue, SeriesRead } from "../../types";
import { documentTypePrefix } from "../../form/catalogs";

export function errorFor(issues: GreFormIssue[], field: string): string | undefined {
  return issues.find((issue) => issue.field === field)?.message;
}

export function seriesSelectOptions(
  series: SeriesRead[],
  documentType: "09" | "31",
): Array<{ value: string; label: string }> {
  const prefix = documentTypePrefix(documentType);
  const compatible = series.filter(
    (item) =>
      item.document_type === documentType &&
      item.series.startsWith(prefix) &&
      item.enabled,
  );
  return compatible.map((item) => ({
    value: item.series,
    label: `${item.series} — siguiente ${item.next_number}`,
  }));
}

export function replaceAt<T>(items: T[], index: number, value: T): T[] {
  return items.map((item, itemIndex) => (itemIndex === index ? value : item));
}

export function removeAt<T>(items: T[], index: number): T[] {
  return items.filter((_item, itemIndex) => itemIndex !== index);
}
