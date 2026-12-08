import { useDeferredValue, useState } from "react";
import { Search } from "lucide-react";
import { cn } from "@/lib/utils";

interface SearchInputProps {
  value: string;
  onChange: (v: string) => void;
  placeholder?: string;
  className?: string;
}

export function SearchInput({
  value,
  onChange,
  placeholder = "Buscar…",
  className,
}: SearchInputProps) {
  return (
    <div className={cn("relative", className)}>
      <Search
        className="absolute left-2.5 top-1/2 -translate-y-1/2 w-3.5 h-3.5 pointer-events-none"
        style={{ color: "var(--text-dim)" }}
      />
      <input
        type="search"
        value={value}
        onChange={(e) => onChange(e.target.value)}
        placeholder={placeholder}
        className="w-full rounded border border-[var(--border)] bg-[var(--surface-2)]
          text-xs text-[var(--text)] py-1.5 pr-3 focus:outline-none
          focus:border-[var(--brand)] transition-colors"
        style={{ paddingLeft: 32 }}
      />
    </div>
  );
}

/** Convenience hook: returns raw + deferred value and setter. */
export function useSearch(initial = "") {
  const [search, setSearch] = useState(initial);
  const deferred = useDeferredValue(search);
  return { search, setSearch, deferred };
}
