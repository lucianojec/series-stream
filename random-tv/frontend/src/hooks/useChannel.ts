import { useCallback, useEffect, useRef, useState } from "react";

import { ApiError, getChannelNow } from "../api/client";
import type { ChannelNow } from "../types";

/** What is on air, and when the server said so (to keep counting from its offset). */
export interface Airing {
  program: ChannelNow;
  fetchedAt: number;
}

interface ChannelState {
  airing: Airing | null;
  error: string | null;
  unauthorized: boolean;
  loading: boolean;
  /** Ask the server again what is on air. Never rejects. */
  refresh: () => Promise<Airing | null>;
}

const NETWORK_ERROR = "Sem conexão com o servidor. Verifique a rede e tente novamente.";

export function useChannel(channelId: number): ChannelState {
  const [airing, setAiring] = useState<Airing | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [unauthorized, setUnauthorized] = useState(false);
  const [loading, setLoading] = useState(true);
  // Answers to older requests (or to another channel) are dropped.
  const requestRef = useRef(0);

  const refresh = useCallback(async () => {
    const request = ++requestRef.current;
    try {
      const program = await getChannelNow(channelId);
      if (request !== requestRef.current) return null;
      const result = { program, fetchedAt: Date.now() };
      setAiring(result);
      setError(null);
      return result;
    } catch (e) {
      if (request !== requestRef.current) return null;
      if (e instanceof ApiError && e.status < 500) {
        // The server answered that this channel cannot be watched.
        setUnauthorized(e.status === 401);
        setAiring(null);
        setError(e.message);
      } else {
        // A temporary failure does not interrupt what is already playing.
        setError(e instanceof ApiError ? e.message : NETWORK_ERROR);
      }
      return null;
    } finally {
      if (request === requestRef.current) setLoading(false);
    }
  }, [channelId]);

  useEffect(() => {
    setAiring(null);
    setError(null);
    setLoading(true);
    void refresh();
    return () => {
      requestRef.current++;
    };
  }, [refresh]);

  return { airing, error, unauthorized, loading, refresh };
}
