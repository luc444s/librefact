export type SalesDocumentType = "FACTURA" | "BOLETA" | "NOTA_VENTA";

export type SalesOrderCustomer = {
  id: string;
  name: string | null;
};

export type SalesOrderItem = {
  id: string;
  product_id: string;
  quantity: number;
  unit_price: number;
  line_total: number;
  tax_rate: number;
  dispatched_qty: number;
};

export type SalesOrderEvent = {
  id: string;
  from_status: string | null;
  to_status: string;
  reason: string | null;
  user_id: string | null;
  created_at: string;
};

export type SalesOrder = {
  id: string;
  customer: SalesOrderCustomer | null;
  document_type: SalesDocumentType;
  customer_name: string | null;
  customer_document_type: string | null;
  customer_document_number: string | null;
  customer_address: string | null;
  status: string;
  order_date: string;
  expected_date: string | null;
  notes: string | null;
  created_by: string;
  created_at: string;
  updated_at: string;
  document_series_id: string | null;
  document_series: string | null;
  document_number: number | null;
  document_full_number: string | null;
  total_amount?: number;
};

export type SalesOrderDetail = SalesOrder & {
  items: SalesOrderItem[];
  events: SalesOrderEvent[];
};

export type SalesOrderPage = {
  items: SalesOrder[];
  total: number;
  limit: number;
  offset: number;
};

export type SalesOrderItemPayload = {
  product_id?: string | null;
  product_code?: string | null;
  sunat_product_code?: string | null;
  sunat_product_scheme?: string | null;
  description: string;
  unit_code?: string;
  unit_scheme?: string | null;
  quantity: number;
  unit_value?: number | null;
  unit_price: number;
  discount_amount?: number;
  tax_affectation_code?: string;
  subtotal?: number | null;
  tax_amount?: number | null;
  line_total?: number | null;
  tax_rate?: number;
};

export type SalesOrderCreatePayload = {
  document_type: SalesDocumentType;
  customer_id?: string | null;
  customer_name?: string | null;
  customer_document_type?: string | null;
  customer_document_number?: string | null;
  customer_address?: string | null;
  expected_date?: string | null;
  notes?: string | null;
  items: SalesOrderItemPayload[];
};

export type SalesOrderUpdatePayload = Partial<SalesOrderCreatePayload>;

export type SalesOrdersReport = {
  summary: { total_amount: number; order_count: number; line_count: number };
  products: Array<{ product_id: string; sku: string | null; name: string | null; quantity: number; amount: number }>;
  orders: Array<{ order_id: string; created_at: string; party_name: string | null; status: string; amount: number; counts_towards_total: boolean; document_full_number: string | null }>;
};
