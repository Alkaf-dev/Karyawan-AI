"use client";

import { useEffect } from "react";

import { API_URL, tokenStore } from "@/lib/api";
import type { OfficeEvent, OfficeSnapshot } from "@/lib/office-types";
import { useOfficeStore } from "@/stores/office-store";

function websocketUrl(businessId: string, lastSequence: number, token: string) {
  const base = API_URL.replace(/^http/, "ws").replace(/\/$/, "");
  const query = new URLSearchParams({
    token,
    business_id: businessId,
    last_sequence: String(lastSequence),
  });
  return `${base}/office/ws?${query.toString()}`;
}

export function useOfficeSocket(businessId: string | null) {
  const setSnapshot = useOfficeStore((state) => state.setSnapshot);
  const setStatus = useOfficeStore((state) => state.setStatus);
  const applyEvent = useOfficeStore((state) => state.applyEvent);
  const reset = useOfficeStore((state) => state.reset);

  useEffect(() => {
    if (!businessId) {
      reset();
      return;
    }

    let disposed = false;
    let socket: WebSocket | null = null;
    let retryTimer: number | undefined;
    let pingTimer: number | undefined;
    let attempt = 0;

    const connect = () => {
      if (disposed) return;
      const token = tokenStore.access();
      if (!token) {
        setStatus("offline");
        return;
      }
      setStatus(attempt === 0 ? "connecting" : "reconnecting");
      const url = websocketUrl(
        businessId,
        useOfficeStore.getState().lastSequence,
        token,
      );
      socket = new WebSocket(url);

      socket.onopen = () => {
        attempt = 0;
        setStatus("live");
        pingTimer = window.setInterval(() => {
          if (socket?.readyState === WebSocket.OPEN) {
            socket.send(JSON.stringify({ type: "ping" }));
          }
        }, 20_000);
      };

      socket.onmessage = (message) => {
        let payload: Record<string, unknown>;
        try {
          payload = JSON.parse(message.data as string) as Record<string, unknown>;
        } catch {
          return;
        }
        if (payload.type === "office.snapshot") {
          setSnapshot(payload.snapshot as OfficeSnapshot);
          setStatus("live");
          return;
        }
        if (payload.type === "office.event") {
          applyEvent(payload as unknown as OfficeEvent);
          return;
        }
        if (payload.type === "office.error") {
          setStatus("offline");
        }
      };

      socket.onclose = () => {
        if (pingTimer) window.clearInterval(pingTimer);
        pingTimer = undefined;
        if (disposed) return;
        setStatus("reconnecting");
        attempt += 1;
        const delay = Math.min(1000 * 2 ** Math.min(attempt, 4), 15_000);
        retryTimer = window.setTimeout(connect, delay);
      };

      socket.onerror = () => {
        setStatus("reconnecting");
      };
    };

    connect();

    return () => {
      disposed = true;
      if (retryTimer) window.clearTimeout(retryTimer);
      if (pingTimer) window.clearInterval(pingTimer);
      if (socket) {
        socket.onclose = null;
        socket.close();
      }
    };
  }, [businessId, applyEvent, reset, setSnapshot, setStatus]);
}
