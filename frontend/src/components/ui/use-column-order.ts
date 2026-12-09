import { useCallback, useEffect, useState } from "react";

function load<T extends string>(key: string, defaults: T[]): T[] {
  try {
    const raw = localStorage.getItem(key);
    if (!raw) return defaults;
    const saved: T[] = JSON.parse(raw);
    // Merge: keep saved order for known keys, append new keys at end
    const known = new Set(saved);
    const extra = defaults.filter((c) => !known.has(c));
    const valid = saved.filter((c) => (defaults as string[]).includes(c));
    return [...valid, ...extra];
  } catch {
    return defaults;
  }
}

export function useColumnOrder<T extends string>(defaults: T[], storageKey: string) {
  const [order, setOrderState] = useState<T[]>(() => load(storageKey, defaults));

  useEffect(() => {
    // If defaults change (new column added), re-merge
    setOrderState((prev) => {
      const known = new Set(prev);
      const extra = defaults.filter((c) => !known.has(c));
      return [...prev.filter((c) => (defaults as string[]).includes(c)), ...extra];
    });
  }, [defaults.join(",")]); // eslint-disable-line react-hooks/exhaustive-deps

  const setOrder = useCallback((next: T[]) => {
    setOrderState(next);
    try { localStorage.setItem(storageKey, JSON.stringify(next)); } catch { /* ignore */ }
  }, [storageKey]);

  const moveColumn = useCallback((fromIndex: number, toIndex: number) => {
    setOrder(
      (prev: T[]) => {
        const next = [...prev];
        const [moved] = next.splice(fromIndex, 1);
        next.splice(toIndex, 0, moved);
        return next;
      }
    );
  }, [setOrder]);

  return { order, moveColumn, setOrder };
}
