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

/** Extract date parts in a given timezone. */
function dateParts(d: Date, timeZone: string) {
  const fmt = (opts: Intl.DateTimeFormatOptions) =>
    new Intl.DateTimeFormat("en", { ...opts, timeZone }).format(d);
  return {
    yyyy: fmt({ year: "numeric" }),
    mm:   fmt({ month: "2-digit" }),
    dd:   fmt({ day: "2-digit" }),
    hh:   fmt({ hour: "2-digit", hour12: false }),
    mi:   fmt({ minute: "2-digit" }),
    ss:   fmt({ second: "2-digit" }),
  };
}

/** Apply a date_format pattern ("DD/MM/YYYY", "MM/DD/YYYY", "YYYY-MM-DD") to parts. */
function applyFormat(parts: ReturnType<typeof dateParts>, dateFormat: string): string {
  return dateFormat
    .replace("YYYY", parts.yyyy)
    .replace("MM",   parts.mm)
    .replace("DD",   parts.dd);
}

/** Format a date+time using the user's effective timezone and date_format. */
export function fmtDateTime(
  value: string | Date | null | undefined,
  timezone: string,
  dateFormat = "DD/MM/YYYY"
): string {
  if (!value) return "—";
  try {
    const d = typeof value === "string" ? new Date(value) : value;
    const p = dateParts(d, timezone);
    return `${applyFormat(p, dateFormat)} ${p.hh}:${p.mi}:${p.ss}`;
  } catch {
    return String(value);
  }
}

/** Format only the date part using the user's effective timezone and date_format. */
export function fmtDate(
  value: string | Date | null | undefined,
  timezone: string,
  dateFormat = "DD/MM/YYYY"
): string {
  if (!value) return "—";
  try {
    const d = typeof value === "string" ? new Date(value) : value;
    return applyFormat(dateParts(d, timezone), dateFormat);
  } catch {
    return String(value);
  }
}

/**
 * Hook that returns pre-bound formatters using the user's effective timezone
 * and date_format preference.
 *   const fmt = useFmt();
 *   fmt.dt(row.occurred_at)   // date + time
 *   fmt.d(row.created_at)     // date only
 */
export function useFmt() {
  const { timezone, date_format } = usePreferences();
  return useMemo(
    () => ({
      dt: (v: string | Date | null | undefined) => fmtDateTime(v, timezone, date_format),
      d:  (v: string | Date | null | undefined) => fmtDate(v, timezone, date_format),
      tz: timezone,
      df: date_format,
    }),
    [timezone, date_format]
  );
}
