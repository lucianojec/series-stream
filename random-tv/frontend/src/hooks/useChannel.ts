import { useCallback, useEffect, useState } from "react";

import { getChannelNow } from "../api/client";
import type { ChannelNow } from "../types";

interface ChannelState {
  program: ChannelNow | null;
  error: string | null;
  loading: boolean;
  reload: () => Promise<void>;
}

export function useChannel(): ChannelState {
  const [program, setProgram] = useState<ChannelNow | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);

  const reload = useCallback(async () => {
    try {
      setError(null);
      setProgram(await getChannelNow());
    } catch (e) {
      setProgram(null);
      setError(e instanceof Error ? e.message : "Erro ao carregar a programação.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void reload();
  }, [reload]);

  return { program, error, loading, reload };
}
