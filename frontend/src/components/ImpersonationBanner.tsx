import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Eye, X } from "lucide-react";
import { api } from "@/api/client";

interface ImpersonationBannerProps {
  displayName: string;
  tenantName: string;
}

export function ImpersonationBanner({ displayName, tenantName }: ImpersonationBannerProps) {
  const qc = useQueryClient();

  const mutEnd = useMutation({
    mutationFn: () => api.delete("/api/admin/impersonate"),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["session"] });
    },
  });

  return (
    <div
      className="flex items-center justify-between gap-3 px-4 py-2 text-xs font-medium flex-shrink-0"
      style={{
        background: "#fef3c7",
        borderBottom: "1px solid #fcd34d",
        color: "#92400e",
      }}
    >
      <div className="flex items-center gap-2">
        <Eye size={13} />
        <span>
          Visualizando como <strong>{displayName}</strong> em{" "}
          <strong>{tenantName}</strong> — somente leitura
        </span>
      </div>
      <button
        onClick={() => mutEnd.mutate()}
        disabled={mutEnd.isPending}
        className="flex items-center gap-1 px-2 py-0.5 rounded text-xs font-semibold transition-colors hover:bg-amber-200 disabled:opacity-50 cursor-pointer"
        style={{ color: "#92400e" }}
        title="Encerrar visualização"
      >
        <X size={12} />
        Encerrar
      </button>
    </div>
  );
}
