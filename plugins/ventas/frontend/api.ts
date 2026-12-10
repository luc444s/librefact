import { apiRequest } from "@systutor/shell/api/client";

function buildQuery(params: Record<string, unknown>) {
  const query = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    if (value === undefined || value === null || value === "") continue;
    query.set(key, String(value));
  }
  const qs = query.toString();
  return qs ? `?${qs}` : "";
}

import type {
  SalesOrder,
  SalesOrderCreatePayload,
  SalesOrderDetail,
  SalesOrderPage,
  SalesOrderUpdatePayload,
  SalesOrdersReport,
} from "./types";

const BASE = "/api/v1/plugins/ventas/orders";
const REPORT_BASE = "/api/v1/plugins/ventas/reports";

export function listOrders(params: Record<string, unknown> = {}) {
  return apiRequest<SalesOrderPage>(`${BASE}${buildQuery(params)}`);
}

export function getOrder(id: string) {
  return apiRequest<SalesOrderDetail>(`${BASE}/${id}`);
}

export function createOrder(payload: SalesOrderCreatePayload) {
  return apiRequest<SalesOrder>(`${BASE}`, {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function updateOrder(id: string, payload: SalesOrderUpdatePayload) {
  return apiRequest<SalesOrder>(`${BASE}/${id}`, {
    method: "PATCH",
    body: JSON.stringify(payload),
  });
}

export function confirmOrder(id: string) {
  return apiRequest<SalesOrder>(`${BASE}/${id}/confirm`, { method: "POST" });
}

export function dispatchOrder(id: string, reason?: string) {
  return apiRequest<SalesOrder>(`${BASE}/${id}/dispatch`, {
    method: "POST",
    body: JSON.stringify(reason ? { reason } : {}),
  });
}

export function cancelOrder(id: string, reason?: string) {
  return apiRequest<SalesOrder>(`${BASE}/${id}/cancel`, {
    method: "POST",
    body: JSON.stringify(reason ? { reason } : {}),
  });
}

export function closeOrder(id: string, reason: string) {
  return apiRequest<SalesOrder>(`${BASE}/${id}/close`, {
    method: "POST",
    body: JSON.stringify({ reason }),
  });
}

export async function purgeBetaOrder(id: string): Promise<void> {
  await apiRequest<void>(`${BASE}/${id}/beta`, { method: "DELETE" });
}

export function getSalesOrdersReport(params: { from: string; to: string }) {
  return apiRequest<SalesOrdersReport>(`${REPORT_BASE}/orders${buildQuery(params)}`);
}
