import { useEffect, useMemo } from "react";

import { subscribeSystutorEvents } from "@systutor/shell/api/realtime";
import { useQuery, useQueryClient } from "../../../../apps/web/src/lib/react-query";
import { listOrders } from "../api";
import {
  listCreditNotes,
  listDebitNotes,
  listEmissions,
  listFiscalAnnulments,
} from "../../facturacion/frontend/api";
import { listDespatches } from "../../../gre/frontend/api";
import { listNubefactDocuments } from "../../../nubefact_compat/frontend/api";
import { normalizeUnifiedFeed, type UnifiedDoc } from "./feed";

const FEED_LIMIT = 200;

type UseUnifiedFeedInput = {
  includeGre: boolean;
  includeExternal?: boolean;
};

type UseUnifiedFeedResult = {
  docs: UnifiedDoc[];
  isLoading: boolean;
  error: string | null;
  refetch: () => void;
};

export function useUnifiedFeed({
  includeGre,
  includeExternal = false,
}: UseUnifiedFeedInput): UseUnifiedFeedResult {
  const queryClient = useQueryClient();

  const ordersQuery = useQuery({
    queryKey: ["ventas", "orders", { center: true }],
    queryFn: () => listOrders({ limit: FEED_LIMIT, offset: 0 }),
  });

  const emissionsQuery = useQuery({
    queryKey: ["ventas", "emissions", "list", { center: true }],
    queryFn: () => listEmissions({ limit: FEED_LIMIT, offset: 0 }),
  });

  const creditNotesQuery = useQuery({
    queryKey: ["ventas", "credit-notes", { center: true }],
    queryFn: () => listCreditNotes({ limit: FEED_LIMIT }),
  });

  const debitNotesQuery = useQuery({
    queryKey: ["ventas", "debit-notes", { center: true }],
    queryFn: () => listDebitNotes(),
  });

  const annulmentsQuery = useQuery({
    queryKey: ["fiscal-annulments", "list", { center: true }],
    queryFn: () => listFiscalAnnulments(),
  });

  // LISTEN/NOTIFY via SSE: no polling. The backend emits only after commit.
  useEffect(
    () =>
      subscribeSystutorEvents({
        topic: "fiscal.annulments",
        onOpen: () => {
          void queryClient.invalidateQueries({
            queryKey: ["fiscal-annulments", "list"],
          });
          void queryClient.invalidateQueries({ queryKey: ["fiscal-annulment"] });
        },
        onEvent: () => {
          void queryClient.invalidateQueries({
            queryKey: ["fiscal-annulments", "list"],
          });
          void queryClient.invalidateQueries({ queryKey: ["fiscal-annulment"] });
        },
      }),
    [queryClient],
  );

  const despatchesQuery = useQuery({
    queryKey: ["gre", "despatches", { center: true }],
    queryFn: () => listDespatches({ limit: FEED_LIMIT, offset: 0 }),
    enabled: includeGre,
  });

  const externalDocumentsQuery = useQuery({
    queryKey: ["nubefact-compat", "documents", { center: true }],
    queryFn: listNubefactDocuments,
    enabled: includeExternal,
  });

  const docs = useMemo(
    () =>
      normalizeUnifiedFeed({
        orders: ordersQuery.data?.items ?? [],
        emissions: emissionsQuery.data?.items ?? [],
        despatches: includeGre ? despatchesQuery.data ?? [] : [],
        creditNotes: creditNotesQuery.data ?? [],
        debitNotes: debitNotesQuery.data ?? [],
        annulments: annulmentsQuery.data ?? [],
        externalDocuments: includeExternal ? externalDocumentsQuery.data ?? [] : [],
      }),
    [
      ordersQuery.data,
      emissionsQuery.data,
      despatchesQuery.data,
      creditNotesQuery.data,
      debitNotesQuery.data,
      annulmentsQuery.data,
      externalDocumentsQuery.data,
      includeGre,
      includeExternal,
    ],
  );

  const queries = [
    ordersQuery,
    emissionsQuery,
    creditNotesQuery,
    debitNotesQuery,
    ...(includeGre ? [despatchesQuery] : []),
  ];
  const failed = queries.find((query) => query.error);
  const isLoading =
    queries.some((query) => query.isLoading) ||
    (includeExternal && externalDocumentsQuery.isLoading);

  return {
    docs,
    isLoading,
    error: failed?.error instanceof Error ? failed.error.message : null,
    refetch: () => {
      for (const query of queries) {
        void query.refetch();
      }
      if (includeExternal) {
        void externalDocumentsQuery.refetch();
      }
    },
  };
}
