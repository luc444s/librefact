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
import { normalizeUnifiedFeed, type UnifiedDoc } from "./feed";

const FEED_LIMIT = 200;

const FEED_QUERY_KEYS: string[][] = [
  ["ventas", "orders"],
  ["ventas", "emissions"],
  ["ventas", "credit-notes"],
  ["ventas", "debit-notes"],
  ["fiscal-annulments"],
  ["gre", "despatches"],
];

const TOPIC_QUERY_KEYS: Record<string, string[][]> = {
  "fiscal.emissions": [
    ["ventas", "orders"],
    ["ventas", "emissions"],
  ],
  "fiscal.annulments": [
    ["fiscal-annulments"],
    ["fiscal-annulment"],
    ["ventas", "emissions"],
  ],
  "fiscal.credit-notes": [
    ["ventas", "credit-notes"],
    ["ventas", "emissions"],
  ],
  "fiscal.debit-notes": [
    ["ventas", "debit-notes"],
    ["ventas", "emissions"],
  ],
  "gre.despatches": [["gre", "despatches"]],
};

type UseUnifiedFeedInput = {
  includeGre: boolean;
};

type UseUnifiedFeedResult = {
  docs: UnifiedDoc[];
  isLoading: boolean;
  error: string | null;
  refetch: () => void;
};

export function useUnifiedFeed({ includeGre }: UseUnifiedFeedInput): UseUnifiedFeedResult {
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
  // One tenant-scoped stream receives every topic; no topic filter is applied.
  useEffect(() => {
    const invalidate = (keys: string[][]) => {
      for (const queryKey of keys) {
        void queryClient.invalidateQueries({ queryKey });
      }
    };
    return subscribeSystutorEvents({
      onOpen: () => invalidate(FEED_QUERY_KEYS),
      onEvent: (event) => {
        const keys = TOPIC_QUERY_KEYS[event.topic];
        if (keys) invalidate(keys);
      },
    });
  }, [queryClient]);

  const despatchesQuery = useQuery({
    queryKey: ["gre", "despatches", { center: true }],
    queryFn: () => listDespatches({ limit: FEED_LIMIT, offset: 0 }),
    enabled: includeGre,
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
      }),
    [
      ordersQuery.data,
      emissionsQuery.data,
      despatchesQuery.data,
      creditNotesQuery.data,
      debitNotesQuery.data,
      annulmentsQuery.data,
      includeGre,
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

  return {
    docs,
    isLoading: queries.some((query) => query.isLoading),
    error: failed?.error instanceof Error ? failed.error.message : null,
    refetch: () => {
      for (const query of queries) {
        void query.refetch();
      }
    },
  };
}
