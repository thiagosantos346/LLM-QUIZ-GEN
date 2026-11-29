// SPDX-License-Identifier: AGPL-3.0-only

"use client";

import { useCallback, useEffect, useState } from "react";

interface Snapshot<T> {
  readonly fn: () => Promise<T>;
  readonly nonce: number;
  readonly data?: T;
  readonly error?: string;
}

/** Loads async data. `fn` must be memoized (useCallback); a new `fn` triggers a reload. */
export function useAsyncData<T>(fn: () => Promise<T>) {
  const [nonce, setNonce] = useState(0);
  const [snap, setSnap] = useState<Snapshot<T> | null>(null);

  useEffect(() => {
    let cancelled = false;
    fn().then(
      (data) => !cancelled && setSnap({ fn, nonce, data }),
      (e: unknown) => !cancelled && setSnap({ fn, nonce, error: e instanceof Error ? e.message : String(e) })
    );
    return () => {
      cancelled = true;
    };
  }, [fn, nonce]);

  const current = snap && snap.fn === fn && snap.nonce === nonce ? snap : null;
  const reload = useCallback(() => setNonce((n) => n + 1), []);
  return {
    data: current?.data ?? snap?.data,
    loading: current === null,
    error: current?.error,
    reload,
  };
}
