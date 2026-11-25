import { useEffect, useRef, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { z } from "zod";
import { API_URL } from "@/lib/api";
import { crisisSchema, type Crisis } from "@/lib/contracts";

export const emergencyEventSchema = z.object({
  type: z.literal("alert_published"),
  event_id: z.string().min(8).max(128),
  published_at: z.iso.datetime({ offset: true }),
  alert: crisisSchema,
});
export type EmergencyEvent = z.infer<typeof emergencyEventSchema>;
const seen = new Set<string>();

export function useEmergencyWebSockets(onAlert: (event: EmergencyEvent) => void) {
  const callback = useRef(onAlert);
  callback.current = onAlert;
  const client = useQueryClient();
  const [connected, setConnected] = useState(false);
  useEffect(() => {
    let disposed = false;
    let socket: WebSocket | undefined;
    let retry: ReturnType<typeof setTimeout> | undefined;
    let heartbeat: ReturnType<typeof setTimeout> | undefined;
    let attempts = 0;
    const connect = () => {
      if (disposed || !navigator.onLine) return;
      const url = new URL(`${API_URL}/ws/alerts`, location.href);
      url.protocol = url.protocol === "https:" ? "wss:" : "ws:";
      const current = new WebSocket(url);
      socket = current;
      const alive = () => {
        clearTimeout(heartbeat);
        heartbeat = setTimeout(() => current.close(), 35000);
      };
      current.onopen = () => {
        if (disposed || socket !== current) return;
        attempts = 0;
        setConnected(true);
        alive();
      };
      current.onmessage = (message: MessageEvent<string>) => {
        if (disposed || socket !== current) return;
        try {
          const payload: unknown = JSON.parse(message.data);
          const control = z
            .object({ type: z.enum(["connected", "ping", "resync_required"]) })
            .safeParse(payload);
          if (control.success) {
            alive();
            if (control.data.type === "ping" || control.data.type === "connected")
              current.send("pong");
            if (control.data.type !== "ping")
              void client.invalidateQueries({ queryKey: ["crises"] });
            return;
          }
          const result = emergencyEventSchema.safeParse(payload);
          if (
            !result.success ||
            !result.data.alert.verified ||
            result.data.alert.status !== "verified"
          )
            return;
          alive();
          const event = result.data;
          const age = Date.now() - Date.parse(event.published_at);
          if (age < -30000 || age >= 120000) {
            void client.invalidateQueries({ queryKey: ["crises"] });
            return;
          }
          if (seen.has(event.event_id)) return;
          seen.add(event.event_id);
          if (seen.size > 256) seen.delete(seen.values().next().value!);
          // Update geometry immediately from the validated committed event; a
          // REST refresh reconciles removals and the full published feed.
          client.setQueryData<Crisis[]>(["crises"], (old = []) =>
            [event.alert, ...old.filter((item) => item.id !== event.alert.id)].slice(0, 100),
          );
          void client.invalidateQueries({ queryKey: ["crises"] });
          callback.current(event);
        } catch {
          /* Malformed frames never trigger audio or notifications. */
        }
      };
      current.onerror = () => current.close();
      current.onclose = () => {
        if (disposed || socket !== current) return;
        clearTimeout(heartbeat);
        setConnected(false);
        if (!disposed)
          retry = setTimeout(
            connect,
            Math.min(30000, 1000 * 2 ** attempts++) + Math.random() * 300,
          );
      };
    };
    const online = () => {
      clearTimeout(retry);
      socket?.close();
      connect();
    };
    const offline = () => {
      clearTimeout(retry);
      socket?.close();
      setConnected(false);
    };
    connect();
    window.addEventListener("online", online);
    window.addEventListener("offline", offline);
    return () => {
      disposed = true;
      clearTimeout(retry);
      clearTimeout(heartbeat);
      if (socket) {
        socket.onclose = null;
        socket.close();
      }
      window.removeEventListener("online", online);
      window.removeEventListener("offline", offline);
    };
  }, [client]);
  return connected;
}
