/**
 * Single catalog-free adapter for the remaining plugins.
 *
 * This application is facturación first: the `productos` plugin and its
 * `prod_*` tables no longer exist. Product ids handled by sales, purchases and
 * CRM are opaque identifiers, and free-text product capture (A.SPEC 0044) is
 * the supported way to describe an item. The adapters below keep the previous
 * public shape so consumer selectors keep compiling, but return empty data.
 */

export type ProductListItem = {
  id: string;
  sku: string;
  name: string;
  line_id: string;
  line_name: string | null;
  brand_id: string | null;
  brand_name: string | null;
  unit_id: string;
  unit_name: string | null;
  subcategory_id: string | null;
  subcategory_name: string | null;
  status_code: string;
  status_name: string | null;
  condition_code: string;
  condition_name: string | null;
  is_service: boolean;
  is_active: boolean;
  default_weight_kg: number | null;
  created_at: string;
  updated_at: string;
};

export type ProductPrice = {
  id: string;
  product_id: string;
  price_list: string;
  amount: number;
  currency: string;
  valid_from: string;
  valid_to: string | null;
  created_by: string;
  created_at: string;
};

/** No catalog exists any more: every query resolves to an empty list. */
export async function listAllProducts(_params: Record<string, unknown> = {}): Promise<ProductListItem[]> {
  return [];
}

/** Prices lived in the removed catalog; sales now items carry their own price. */
export async function listProductPrices(_productId: string): Promise<ProductPrice[]> {
  return [];
}
