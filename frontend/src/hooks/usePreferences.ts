import { useMemo } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "@/api/client";

export interface UserPreferences {
  timezone: string;
  date_format: string;
  timezone_source: "user" | "tenant";
  date_format_source: "user" | "tenant";
  tenant_timezone: string;
  tenant_date_format: string;
  user_timezone: string | null;
  user_date_format: string | null;
}

const FALLBACK: UserPreferences = {
  timezone: "America/Sao_Paulo",
  date_format: "DD/MM/YYYY",
  timezone_source: "tenant",
  date_format_source: "tenant",
  tenant_timezone: "America/Sao_Paulo",
  tenant_date_format: "DD/MM/YYYY",
  user_timezone: null,
  user_date_format: null,
};

export function usePreferences() {
  const q = useQuery<UserPreferences>({
    queryKey: ["user-preferences"],
    queryFn: () => api.get<UserPreferences>("/api/v1/me/preferences"),
    staleTime: 60_000,
    retry: false,
  });
  return q.data ?? FALLBACK;
}

/** Format a date/ISO string using the user's effective timezone. */
export function fmtDateTime(
  value: string | Date | null | undefined,
  timezone: string,
  locale = "pt-BR"
): string {
  if (!value) return "—";
  try {
    const d = typeof value === "string" ? new Date(value) : value;
    return new Intl.DateTimeFormat(locale, {
      timeZone: timezone,
      year: "numeric",
      month: "2-digit",
      day: "2-digit",
      hour: "2-digit",
      minute: "2-digit",
      second: "2-digit",
      hour12: false,
    }).format(d);
  } catch {
    return String(value);
  }
}

/** Format only the date part. */
export function fmtDate(
  value: string | Date | null | undefined,
  timezone: string,
  locale = "pt-BR"
): string {
  if (!value) return "—";
  try {
    const d = typeof value === "string" ? new Date(value) : value;
    return new Intl.DateTimeFormat(locale, {
      timeZone: timezone,
      year: "numeric",
      month: "2-digit",
      day: "2-digit",
    }).format(d);
  } catch {
    return String(value);
  }
}

/**
 * Hook that returns pre-bound formatters using the user's effective timezone.
 * Use inside React components:
 *   const fmt = useFmt();
 *   fmt.dt(row.occurred_at)   // date + time
 *   fmt.d(row.created_at)     // date only
 */
export function useFmt() {
  const { timezone } = usePreferences();
  return useMemo(
    () => ({
      dt: (v: string | Date | null | undefined) => fmtDateTime(v, timezone),
      d: (v: string | Date | null | undefined) => fmtDate(v, timezone),
      tz: timezone,
    }),
    [timezone]
  );
}
