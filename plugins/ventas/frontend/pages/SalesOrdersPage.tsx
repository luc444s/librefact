import { useState } from "react";
import { OrdersPanel } from "./sales/OrdersPanel";
import { OrderActionsDialog } from "./sales/OrderActionsDialog";
import type { SalesOrder } from "../types";

export function SalesOrdersPage() {
  const [error, setError] = useState<string | null>(null);
  const [launcherOrder, setLauncherOrder] = useState<SalesOrder | null>(null);

  function openLauncher(order: SalesOrder) {
    setError(null);
    setLauncherOrder(order);
  }

  return (
    <>
      <OrdersPanel error={error} setError={setError} onOrderClick={openLauncher} />
      <OrderActionsDialog order={launcherOrder} onClose={() => setLauncherOrder(null)} />
    </>
  );
}
