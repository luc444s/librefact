import { AUTH_UNAUTHORIZED_EVENT, getApiBaseUrl, getAuthToken } from "./client";

export const REALTIME_EVENTS_PATH = "/api/v1/core/realtime/events";

export type SystutorRealtimeEvent = {
  tenant_id: string;
  topic: string;
  event: string;
  payload: Record<string, unknown>;
};

export type SubscribeRealtimeOptions = {
  topic?: string;
  onEvent: (event: SystutorRealtimeEvent) => void;
  onOpen?: () => void;
};

const RECONNECT_DELAY_MS = 3_000;

function wait(ms: number) {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

function parseFrame(frame: string): { event: string; data: SystutorRealtimeEvent } | null {
  let eventName = "message";
  let data: string | null = null;
  for (const line of frame.split("\n")) {
    if (line.startsWith("event: ")) eventName = line.slice(7).trim();
    else if (line.startsWith("data: ")) data = line.slice(6);
  }
  if (!data) return null;
  try {
    const parsed = JSON.parse(data) as SystutorRealtimeEvent;
    if (!parsed || typeof parsed !== "object") return null;
    return { event: eventName, data: parsed };
  } catch {
    return null;
  }
}

/**
 * Opening a tenant-scoped SSE stream with the bearer token. Frames are parsed
 * manually because EventSource cannot send an Authorization header.
 */
export function subscribeSystutorEvents({
  topic,
  onEvent,
  onOpen,
}: SubscribeRealtimeOptions): () => void {
  const controller = new AbortController();
  let stopped = false;

  async function run() {
    while (!stopped) {
      try {
        const token = getAuthToken();
        const query = topic ? `?topic=${encodeURIComponent(topic)}` : "";
        const url = `${getApiBaseUrl()}${REALTIME_EVENTS_PATH}${query}`;
        const response = await fetch(url, {
          headers: token ? { Authorization: `Bearer ${token}` } : {},
          signal: controller.signal,
        });
        if (response.status === 401 || response.status === 403) {
          // An expired/invalid token must not loop forever: clear the session
          // once and stop reconnecting with the same credentials.
          stopped = true;
          if (typeof window !== "undefined") {
            window.dispatchEvent(new CustomEvent(AUTH_UNAUTHORIZED_EVENT));
          }
          break;
        }
        if (!response.ok || !response.body) {
          await wait(RECONNECT_DELAY_MS);
          continue;
        }
        onOpen?.();
        const reader = response.body.getReader();
        const decoder = new TextDecoder();
        let buffer = "";
        while (!stopped) {
          const { done, value } = await reader.read();
          if (done) break;
          buffer += decoder.decode(value, { stream: true });
          let boundary = buffer.indexOf("\n\n");
          while (boundary >= 0) {
            const frame = buffer.slice(0, boundary);
            buffer = buffer.slice(boundary + 2);
            const parsed = parseFrame(frame);
            if (parsed && parsed.event !== "ready") onEvent(parsed.data);
            boundary = buffer.indexOf("\n\n");
          }
        }
      } catch (error) {
        if (
          stopped ||
          (error instanceof DOMException && error.name === "AbortError")
        ) {
          break;
        }
      }
      if (!stopped) await wait(RECONNECT_DELAY_MS);
    }
  }

  void run();
  return () => {
    stopped = true;
    controller.abort();
  };
}
