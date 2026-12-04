import { SearchDialog } from "@systutor/shell/ui/search-dialog";

export type ProductSearchDialogItem = {
  id: string;
  sku: string;
  name: string;
  brand_name: string | null;
  condition_code: string;
  is_active: boolean;
};

type ProductSearchDialogProps = {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  onSelect: (product: ProductSearchDialogItem) => void;
  title?: string;
};

async function searchProducts(query: string): Promise<ProductSearchDialogItem[]> {
  // The productos catalog and its search endpoint were removed (A.SPEC 0051).
  // Items are captured as free text instead; keep the dialog API but empty.
  void query;
  return [];
}

export function ProductSearchDialog({
  open,
  onOpenChange,
  onSelect,
  title = "Seleccionar producto",
}: ProductSearchDialogProps) {
  return (
    <SearchDialog<ProductSearchDialogItem>
      open={open}
      onOpenChange={onOpenChange}
      title={title}
      placeholder="GLP 10kg, SKU-001, 7750..."
      fetchFn={searchProducts}
      onSelect={onSelect}
      getRowId={(item) => item.id}
      columns={[
        { key: "sku", header: "SKU", render: (row) => row.sku },
        { key: "name", header: "Producto", render: (row) => row.name },
        { key: "brand", header: "Marca", render: (row) => row.brand_name ?? "-" },
        { key: "condition", header: "Condición", render: (row) => row.condition_code },
        { key: "status", header: "Activo", render: (row) => (row.is_active ? "Sí" : "No") },
      ]}
    />
  );
}
