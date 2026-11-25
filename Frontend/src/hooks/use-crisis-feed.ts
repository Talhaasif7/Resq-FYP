import { useEffect, useMemo, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { z } from "zod";
import { api, API_URL } from "@/lib/api";
import { crisisSchema } from "@/lib/contracts";
import { readSnapshot, saveSnapshot } from "@/lib/offline-cache";

const feedSchema = z.array(crisisSchema);

export function useCrisisFeed() {
  const client = useQueryClient();
  const [connection, setConnection] = useState<"connecting" | "live" | "polling" | "offline">(
    "connecting",
  );
  // Last saved verified alerts render immediately, and stay visible offline.
  const snapshot = useMemo(() => readSnapshot("feed", feedSchema), []);
  const query = useQuery({
    queryKey: ["crises"],
    queryFn: async ({ signal }) => {
      const data = await api("/verify/feed", feedSchema, { signal });
      saveSnapshot("feed", data);
      return data;
    },
    initialData: snapshot?.data,
    initialDataUpdatedAt: snapshot?.savedAt,
    staleTime: 15000,
    retry: 1,
    refetchInterval: connection === "live" ? 60000 : 30000,
  });
  const { refetch } = query;

  useEffect(() => {
    let disposed = false;
    let socket: WebSocket | undefined;
    let retryTimer: ReturnType<typeof setTimeout> | undefined;
    let heartbeatTimer: ReturnType<typeof setTimeout> | undefined;
    let attempts = 0;
    const disconnect = () => {
      clearTimeout(heartbeatTimer);
      if (socket) {
        socket.onclose = null;
        socket.onerror = null;
        socket.onmessage = null;
        socket.close();
        socket = undefined;
      }
    };
    const connect = () => {
      if (disposed) return;
      clearTimeout(retryTimer);
      disconnect();
      if (!navigator.onLine) {
        setConnection("offline");
        return;
      }
      const url = new URL(`${API_URL}/verify/stream`, window.location.href);
      url.protocol = url.protocol === "https:" ? "wss:" : "ws:";
      const current = new WebSocket(url);
      socket = current;
      current.onmessage = (event: MessageEvent<string>) => {
        if (disposed || socket !== current) return;
        try {
          const payload: unknown = JSON.parse(event.data);
          const result = z
            .object({ type: z.enum(["connected", "feed_updated", "heartbeat"]) })
            .safeParse(payload);
          if (!result.success) return;
          attempts = 0;
          setConnection("live");
          clearTimeout(heartbeatTimer);
          heartbeatTimer = setTimeout(() => current.close(), 45000);
          if (result.data.type !== "heartbeat") {
            void client.invalidateQueries({ queryKey: ["crises"] });
            void client.invalidateQueries({ queryKey: ["official-advisories"] });
          }
        } catch {
          /* Ignore malformed notifications; polling still refreshes the feed. */
        }
      };
      current.onerror = () => current.close();
      current.onclose = () => {
        clearTimeout(heartbeatTimer);
        if (disposed || socket !== current) return;
        setConnection(navigator.onLine ? "polling" : "offline");
        retryTimer = setTimeout(
          connect,
          Math.min(30000, 1000 * 2 ** attempts++) + Math.random() * 500,
        );
      };
    };
    const online = () => {
      setConnection("connecting");
      connect();
      void refetch();
    };
    const offline = () => {
      clearTimeout(retryTimer);
      disconnect();
      setConnection("offline");
    };
    connect();
    window.addEventListener("online", online);
    window.addEventListener("offline", offline);
    return () => {
      disposed = true;
      clearTimeout(retryTimer);
      disconnect();
      window.removeEventListener("online", online);
      window.removeEventListener("offline", offline);
    };
  }, [client, refetch]);
  return { ...query, connection };
}
