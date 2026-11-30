import { useCallback, useEffect, useRef, useState } from "react";

import { ApiError } from "../api/client";

export function useAsync<T>(fn: () => Promise<T>, deps: unknown[] = []) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [status, setStatus] = useState<number | null>(null);
  const [loading, setLoading] = useState(true);
  const requestRef = useRef(0);

  // eslint-disable-next-line react-hooks/exhaustive-deps
  const run = useCallback(() => {
    const request = ++requestRef.current;
    setLoading(true);
    fn()
      .then((result) => {
        if (request !== requestRef.current) return;
        setData(result);
        setError(null);
        setStatus(null);
      })
      .catch((e) => {
        if (request !== requestRef.current) return;
        setError(e instanceof Error ? e.message : String(e));
        setStatus(e instanceof ApiError ? e.status : null);
      })
      .finally(() => {
        if (request === requestRef.current) setLoading(false);
      });
  }, deps);

  useEffect(() => {
    run();
  }, [run]);

  return { data, error, status, loading, reload: run };
}
