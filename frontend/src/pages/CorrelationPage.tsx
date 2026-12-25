import { useState, useEffect } from "react";
import { ConfirmModal } from "@/components/ui/confirm-modal";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { api } from "@/api/client";
import { useFmt } from "@/hooks/usePreferences";
import { useTranslation } from "react-i18next";
import {
  GitMerge, Plus, CheckCircle, XCircle, Clock, AlertTriangle,
  ChevronDown, ChevronRight, Edit2, Trash2, Zap, RefreshCw
} from "lucide-react";

interface CorrelationRule {
  rule_id: string;
  name: string;
  description: string | null;
  enabled: boolean;
  match_severity: string[];
  match_source_kind: string;
  match_labels: Record<string, string>;
  group_by: string[];
  group_window_seconds: number;
  group_wait_seconds: number;
  auto_resolve_seconds: number | null;
  created_at: string;
}

interface AlertGroup {
  group_id: string;
  rule_id: string | null;
  rule_name: string | null;
  fingerprint: string;
  status: "firing" | "acknowledged" | "resolved";
  severity: string;
  alert_count: number;
  labels: Record<string, string>;
  summary: string | null;
  acknowledged_by: string | null;
  acknowledged_at: string | null;
  resolved_at: string | null;
  first_fired_at: string;
  last_updated_at: string;
  members?: AlertMember[];
}

interface AlertMember {
  member_id: string;
  alert_name: string;
  host_id: string | null;
  severity: string;
  labels: Record<string, string>;
  summary: string | null;
  added_at: string;
}

interface Stats {
  firing: number;
  acknowledged: number;
  resolved_24h: number;
  critical_active: number;
  new_last_hour: number;
  new_24h: number;
}

const SEV_STYLES: Record<string, string> = {
  critical: "bg-red-100 text-red-700 dark:bg-red-900/30 dark:text-red-400",
  degraded: "bg-orange-100 text-orange-700 dark:bg-orange-900/30 dark:text-orange-400",
  warning: "bg-yellow-100 text-yellow-700 dark:bg-yellow-900/30 dark:text-yellow-400",
  informational: "bg-blue-100 text-blue-700 dark:bg-blue-900/30 dark:text-blue-400",
  unknown: "bg-gray-100 text-gray-500",
};

const STATUS_STYLES: Record<string, string> = {
  firing: "text-red-500",
  acknowledged: "text-yellow-500",
  resolved: "text-green-500",
};

function StatusIcon({ status }: { status: string }) {
  if (status === "resolved") return <CheckCircle size={13} className="text-green-500" />;
  if (status === "acknowledged") return <Clock size={13} className="text-yellow-500" />;
  return <AlertTriangle size={13} className="text-red-500" />;
}

function SevBadge({ severity }: { severity: string }) {
  return (
    <span className={`inline-flex items-center px-1.5 py-0.5 rounded text-xs font-medium ${SEV_STYLES[severity] || SEV_STYLES.unknown}`}>
      {severity}
    </span>
  );
}

function StatCard({ label, value, sub }: { label: string; value: number | string; sub?: string }) {
  return (
    <div className="bg-[var(--surface)] rounded-xl border border-[var(--border)] p-4">
      <div className="text-2xl font-bold text-[var(--text)]">{value}</div>
      <div className="text-xs font-medium text-gray-500 mt-0.5">{label}</div>
      {sub && <div className="text-xs text-gray-400 mt-0.5">{sub}</div>}
    </div>
  );
}

// ---------------------------------------------------------------------------
// Rule modal
// ---------------------------------------------------------------------------
function RuleModal({ rule, onClose, tenantId }: { rule?: CorrelationRule | null; onClose: () => void; tenantId: string }) {
  const { t: tRM } = useTranslation();
  const qc = useQueryClient();
  const [form, setForm] = useState({
    name: rule?.name ?? "",
    description: rule?.description ?? "",
    enabled: rule?.enabled ?? true,
    match_severity: (rule?.match_severity ?? []).join(", "),
    match_source_kind: rule?.match_source_kind ?? "*",
    group_by: (rule?.group_by ?? []).join(", "),
    group_window_seconds: rule?.group_window_seconds ?? 300,
    group_wait_seconds: rule?.group_wait_seconds ?? 30,
    auto_resolve_seconds: rule?.auto_resolve_seconds ?? "",
  });

  const save = useMutation({
    mutationFn: async () => {
      const payload = {
        name: form.name,
        description: form.description || null,
        enabled: form.enabled,
        match_severity: form.match_severity ? form.match_severity.split(",").map(s => s.trim()).filter(Boolean) : [],
        match_source_kind: form.match_source_kind || "*",
        group_by: form.group_by ? form.group_by.split(",").map(s => s.trim()).filter(Boolean) : [],
        group_window_seconds: Number(form.group_window_seconds),
        group_wait_seconds: Number(form.group_wait_seconds),
        auto_resolve_seconds: form.auto_resolve_seconds ? Number(form.auto_resolve_seconds) : null,
      };
      if (rule) {
        await api.put(`/api/v1/correlation/rules/${rule.rule_id}`, payload);
      } else {
        await api.post("/api/v1/correlation/rules", payload);
      }
    },
    onSuccess: () => { qc.invalidateQueries({ queryKey: ["corr-rules", tenantId] }); onClose(); },
  });

  return (
    <div className="fixed inset-0 bg-black/50 flex items-center justify-center z-50 p-4">
      <div className="bg-[var(--surface)] rounded-xl shadow-2xl w-full max-w-md">
        <div className="p-5 border-b border-[var(--border)] flex items-center justify-between">
          <h3 className="text-base font-semibold text-[var(--text)]">{rule ? tRM("correlation.editRule", "Editar regra") : tRM("correlation.newRule", "Nova regra de correlação")}</h3>
          <button onClick={onClose} className="text-gray-400 hover:text-gray-600 text-xl">×</button>
        </div>
        <div className="p-5 flex flex-col gap-3">
          {[
            [tRM("correlation.form.name", "nome *"), "name", "text"],
            [tRM("correlation.form.description", "descrição"), "description", "text"],
            [tRM("correlation.form.severities", "severidades (vírgula)"), "match_severity", "text"],
            [tRM("correlation.form.sourceKind", "source kind (* = todos)"), "match_source_kind", "text"],
            [tRM("correlation.form.groupBy", "group by (campos, vírgula)"), "group_by", "text"],
            [tRM("correlation.form.groupWindow", "janela de agrupamento (s)"), "group_window_seconds", "number"],
            [tRM("correlation.form.groupWait", "espera inicial (s)"), "group_wait_seconds", "number"],
            [tRM("correlation.form.autoResolve", "auto-resolver (s, opcional)"), "auto_resolve_seconds", "number"],
          ].map(([label, key, type]) => (
            <div key={key}>
              <label className="block text-xs font-medium text-[var(--text-muted)] mb-1">{label}</label>
              <input
                type={type}
                value={String(form[key as keyof typeof form])}
                onChange={e => setForm(p => ({ ...p, [key]: e.target.value }))}
                className="w-full px-3 py-2 rounded border border-[var(--border)] bg-[var(--surface)] text-sm text-[var(--text)] focus:outline-none focus:ring-2 focus:ring-blue-500"
              />
            </div>
          ))}
          <label className="flex items-center gap-2 cursor-pointer">
            <input type="checkbox" checked={form.enabled} onChange={e => setForm(p => ({ ...p, enabled: e.target.checked }))} className="rounded" />
            <span className="text-sm text-[var(--text)]">{tRM("correlation.form.enabled", "Habilitada")}</span>
          </label>
          {save.isError && <p className="text-xs text-red-500">{String(save.error)}</p>}
        </div>
        <div className="p-5 border-t border-[var(--border)] flex justify-end gap-2">
          <button onClick={onClose} className="px-4 py-2 rounded-lg text-sm text-[var(--text-muted)] hover:bg-[var(--surface-2)]">{tRM("common.cancel", "Cancelar")}</button>
          <button onClick={() => save.mutate()} disabled={save.isPending || !form.name.trim()} className="px-4 py-2 rounded-lg text-sm font-medium bg-blue-600 text-white hover:bg-blue-700 disabled:opacity-50">
            {save.isPending ? tRM("common.saving", "Salvando…") : tRM("common.save", "Salvar")}
          </button>
        </div>
      </div>
    </div>
  );
}

// ---------------------------------------------------------------------------
// Alert group detail
// ---------------------------------------------------------------------------
function GroupDetail({ group, onClose, tenantId }: { group: AlertGroup; onClose: () => void; tenantId: string }) {
  const { t: tGD } = useTranslation();
  const fmt = useFmt();
  const qc = useQueryClient();
  const { data } = useQuery<AlertGroup>({
    queryKey: ["corr-group-detail", group.group_id],
    queryFn: () => api.get<AlertGroup>(`/api/v1/correlation/alert-groups/${group.group_id}`),
  });

  const ack = useMutation({
    mutationFn: () => api.post(`/api/v1/correlation/alert-groups/${group.group_id}/acknowledge`),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ["corr-groups", tenantId] }); onClose(); },
  });

  const resolve = useMutation({
    mutationFn: () => api.post(`/api/v1/correlation/alert-groups/${group.group_id}/resolve`),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ["corr-groups", tenantId] }); onClose(); },
  });

  const g = data ?? group;

  return (
    <div className="fixed inset-0 bg-black/50 flex items-center justify-center z-50 p-4">
      <div className="bg-[var(--surface)] rounded-xl shadow-2xl w-full max-w-2xl max-h-[80vh] flex flex-col">
        <div className="p-5 border-b border-[var(--border)] flex items-start justify-between">
          <div>
            <div className="flex items-center gap-2 flex-wrap">
              <StatusIcon status={g.status} />
              <span className={`text-sm font-semibold ${STATUS_STYLES[g.status]}`}>{g.status}</span>
              <SevBadge severity={g.severity} />
              <span className="text-xs text-gray-400">{g.alert_count} {tGD("correlation.alerts", "alertas")}</span>
              {g.rule_name && <span className="text-xs text-gray-400">· {g.rule_name}</span>}
            </div>
            <p className="text-xs text-gray-500 font-mono mt-1">{g.fingerprint}</p>
            {g.summary && <p className="text-sm text-[var(--text)] mt-1">{g.summary}</p>}
          </div>
          <button onClick={onClose} className="text-gray-400 hover:text-gray-600 text-xl ml-4">×</button>
        </div>

        {/* Labels */}
        {Object.keys(g.labels).length > 0 && (
          <div className="px-5 pt-3 pb-0 flex flex-wrap gap-1.5">
            {Object.entries(g.labels).map(([k, v]) => (
              <span key={k} className="inline-flex items-center gap-1 px-2 py-0.5 bg-[var(--surface-2)] rounded text-xs text-[var(--text-muted)]">
                <span className="font-medium">{k}</span>=<span>{v}</span>
              </span>
            ))}
          </div>
        )}

        {/* Members */}
        <div className="flex-1 overflow-y-auto p-5">
          <h4 className="text-xs font-semibold text-gray-500 uppercase tracking-wide mb-2">{tGD("correlation.memberAlerts", "Alertas membros")}</h4>
          {!data ? (
            <div className="text-xs text-gray-400">{tGD("common.loading", "Carregando...")}</div>
          ) : g.members?.length === 0 ? (
            <div className="text-xs text-gray-400">{tGD("correlation.noMembers", "Sem membros registrados.")}</div>
          ) : (
            <table className="w-full text-xs">
              <thead>
                <tr className="text-gray-500 bg-[var(--surface)]">
                  <th className="px-2 py-1.5 text-left font-medium">{tGD("correlation.col.alert", "Alerta")}</th>
                  <th className="px-2 py-1.5 text-left font-medium">{tGD("correlation.col.host", "Host")}</th>
                  <th className="px-2 py-1.5 text-left font-medium">{tGD("correlation.col.sev", "Sev")}</th>
                  <th className="px-2 py-1.5 text-left font-medium">{tGD("correlation.col.summary", "Resumo")}</th>
                  <th className="px-2 py-1.5 text-left font-medium">{tGD("correlation.col.added", "Adicionado")}</th>
                </tr>
              </thead>
              <tbody>
                {g.members?.map(m => (
                  <tr key={m.member_id} className="border-t border-gray-100">
                    <td className="px-2 py-1.5 font-medium text-[var(--text)]">{m.alert_name}</td>
                    <td className="px-2 py-1.5 text-gray-500">{m.host_id || "—"}</td>
                    <td className="px-2 py-1.5"><SevBadge severity={m.severity} /></td>
                    <td className="px-2 py-1.5 text-gray-500 max-w-[180px] truncate">{m.summary || "—"}</td>
                    <td className="px-2 py-1.5 text-gray-400">{fmt.dt(m.added_at)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </div>

        <div className="p-5 border-t border-[var(--border)] flex items-center justify-between">
          <span className="text-xs text-gray-400">
            {tGD("correlation.firedAt", "Iniciado")} {fmt.dt(g.first_fired_at)}
          </span>
          <div className="flex gap-2">
            {g.status === "firing" && (
              <button onClick={() => ack.mutate()} disabled={ack.isPending} className="px-3 py-1.5 rounded-lg text-xs font-medium bg-yellow-500 text-white hover:bg-yellow-600 disabled:opacity-50">
                {tGD("correlation.acknowledge", "Reconhecer")}
              </button>
            )}
            {g.status !== "resolved" && (
              <button onClick={() => resolve.mutate()} disabled={resolve.isPending} className="px-3 py-1.5 rounded-lg text-xs font-medium bg-green-600 text-white hover:bg-green-700 disabled:opacity-50">
                {tGD("correlation.resolve", "Resolver")}
              </button>
            )}
            <button onClick={onClose} className="px-3 py-1.5 rounded-lg text-xs text-[var(--text-muted)] hover:bg-[var(--surface-2)]">
              {tGD("common.close", "Fechar")}
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}

// ---------------------------------------------------------------------------
// Main page
// ---------------------------------------------------------------------------
export function CorrelationPage({ tenantId }: { tenantId: string }) {
  const { t } = useTranslation();
  const fmt = useFmt();
  const qc = useQueryClient();
  const [tab, setTab] = useState<"groups" | "rules">("groups");
  const [statusFilter, setStatusFilter] = useState<string>("firing");
  const [ruleModal, setRuleModal] = useState<{ open: boolean; rule?: CorrelationRule | null }>({ open: false });
  const [selectedGroup, setSelectedGroup] = useState<AlertGroup | null>(null);
  const [liveUpdates, setLiveUpdates] = useState(0);
  const [deleteRuleId, setDeleteRuleId] = useState<string | null>(null);

  const { data: stats } = useQuery<Stats>({
    queryKey: ["corr-stats", tenantId],
    queryFn: () => api.get<Stats>("/api/v1/correlation/stats"),
    refetchInterval: 15000,
  });

  const { data: groups = [], isLoading: loadingGroups } = useQuery<AlertGroup[]>({
    queryKey: ["corr-groups", tenantId, statusFilter],
    queryFn: async () => {
      const params = new URLSearchParams({ status_filter: statusFilter, limit: "100" });
      return api.get<AlertGroup[]>(`/api/v1/correlation/alert-groups?${params}`);
    },
    refetchInterval: 15000,
  });

  const { data: rules = [] } = useQuery<CorrelationRule[]>({
    queryKey: ["corr-rules", tenantId],
    queryFn: () => api.get<CorrelationRule[]>("/api/v1/correlation/rules"),
  });

  // Poll for live group updates every 15s (replaces SSE which cannot carry mTLS client certs)
  useEffect(() => {
    const timer = setInterval(() => {
      setLiveUpdates(n => n + 1);
      qc.invalidateQueries({ queryKey: ["corr-groups", tenantId] });
      qc.invalidateQueries({ queryKey: ["corr-stats", tenantId] });
    }, 15_000);
    return () => clearInterval(timer);
  }, [tenantId, qc]);

  const deleteRule = useMutation({
    mutationFn: (id: string) => api.delete(`/api/v1/correlation/rules/${id}`),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["corr-rules", tenantId] }),
  });

  return (
    <div className="p-6 max-w-6xl mx-auto">
      {/* header */}
      <div className="flex items-center justify-between mb-6">
        <div className="flex items-center gap-3">
          <GitMerge size={22} className="text-purple-500" />
          <h1 className="text-xl font-semibold text-[var(--text)]">{t("nav.correlation", "Correlação de Alertas")}</h1>
          {liveUpdates > 0 && (
            <span className="text-xs text-purple-500 flex items-center gap-1">
              <Zap size={11} /> live
            </span>
          )}
        </div>
      </div>

      {/* stats */}
      {stats && (
        <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-3 mb-6">
          <StatCard label={t("correlation.stat.firing", "Firing")} value={stats.firing} />
          <StatCard label={t("correlation.stat.acknowledged", "Reconhecidos")} value={stats.acknowledged} />
          <StatCard label={t("correlation.stat.criticalActive", "Críticos ativos")} value={stats.critical_active} />
          <StatCard label={t("correlation.stat.resolved24h", "Resolvidos 24h")} value={stats.resolved_24h} />
          <StatCard label={t("correlation.stat.newLastHour", "Novos última hora")} value={stats.new_last_hour} />
          <StatCard label={t("correlation.stat.new24h", "Novos 24h")} value={stats.new_24h} />
        </div>
      )}

      {/* tabs */}
      <div className="flex gap-1 mb-4">
        {[{ id: "groups", label: t("correlation.tabGroups", "Grupos") }, { id: "rules", label: t("correlation.tabRules", "Regras de Correlação") }].map(tabItem => (
          <button
            key={tabItem.id}
            onClick={() => setTab(tabItem.id as "groups" | "rules")}
            className={`px-4 py-2 text-sm font-medium rounded-lg transition-colors ${tab === tabItem.id ? "bg-blue-100 text-blue-700 dark:bg-blue-900/40 dark:text-blue-300" : "text-gray-500 hover:text-gray-700"}`}
          >
            {tabItem.label}
          </button>
        ))}
      </div>

      {/* groups tab */}
      {tab === "groups" && (
        <>
          <div className="flex gap-1 mb-3">
            {["firing", "acknowledged", "resolved"].map(s => (
              <button
                key={s}
                onClick={() => setStatusFilter(s)}
                className={`px-3 py-1 text-xs font-medium rounded-full border transition-colors ${statusFilter === s ? "border-blue-500 bg-blue-50 text-blue-700 dark:bg-blue-900/30 dark:text-blue-300" : "border-[var(--border)] text-gray-500 hover:border-gray-300"}`}
              >
                {s}
              </button>
            ))}
            <button onClick={() => { qc.invalidateQueries({ queryKey: ["corr-groups"] }); }} className="ml-auto p-1.5 text-gray-400 hover:text-gray-600 rounded">
              <RefreshCw size={14} />
            </button>
          </div>

          {loadingGroups ? (
            <div className="text-sm text-gray-400">{t("correlation.loadingGroups", "Carregando grupos...")}</div>
          ) : groups.length === 0 ? (
            <div className="text-center py-16 text-gray-400">
              <GitMerge size={32} className="mx-auto mb-3 opacity-30" />
              <p className="text-sm">{t("correlation.noGroupsStatus", "Nenhum grupo de alerta com status")} "{statusFilter}".</p>
            </div>
          ) : (
            <div className="bg-[var(--surface)] rounded-xl border border-[var(--border)] overflow-hidden">
              {groups.map((g, idx) => (
                <div
                  key={g.group_id}
                  className={`flex items-center gap-3 px-4 py-3 cursor-pointer hover:bg-[var(--surface-2)]/30 ${idx > 0 ? "border-t border-gray-100" : ""}`}
                  onClick={() => setSelectedGroup(g)}
                >
                  <StatusIcon status={g.status} />
                  <div className="flex-1 min-w-0">
                    <div className="flex items-center gap-2 flex-wrap">
                      <SevBadge severity={g.severity} />
                      <span className="text-sm font-medium text-[var(--text)] truncate">
                        {g.summary || `Grupo ${g.fingerprint.slice(0, 8)}`}
                      </span>
                      {g.rule_name && <span className="text-xs text-gray-400">{g.rule_name}</span>}
                    </div>
                    <div className="flex items-center gap-3 mt-0.5">
                      <span className="text-xs text-gray-500">{g.alert_count} alertas</span>
                      {Object.entries(g.labels).slice(0, 3).map(([k, v]) => (
                        <span key={k} className="text-xs text-gray-400">{k}={v}</span>
                      ))}
                    </div>
                  </div>
                  <div className="flex-shrink-0 text-right">
                    <div className="text-xs text-gray-400">
                      {fmt.dt(g.last_updated_at)}
                    </div>
                    {g.acknowledged_by && (
                      <div className="text-xs text-yellow-500">ack: {g.acknowledged_by}</div>
                    )}
                  </div>
                </div>
              ))}
            </div>
          )}
        </>
      )}

      {/* rules tab */}
      {tab === "rules" && (
        <>
          <div className="flex justify-end mb-3">
            <button
              onClick={() => setRuleModal({ open: true, rule: null })}
              className="flex items-center gap-2 px-4 py-2 rounded-lg bg-blue-600 text-white text-sm font-medium hover:bg-blue-700"
            >
              <Plus size={15} /> Nova regra
            </button>
          </div>

          {rules.length === 0 ? (
            <div className="text-center py-12 text-gray-400 text-sm">Nenhuma regra de correlação criada.</div>
          ) : (
            <div className="bg-[var(--surface)] rounded-xl border border-[var(--border)] overflow-hidden">
              {rules.map((r, idx) => (
                <div key={r.rule_id} className={`flex items-center gap-3 px-4 py-3 ${idx > 0 ? "border-t border-gray-100" : ""}`}>
                  <div className={`w-2 h-2 rounded-full flex-shrink-0 ${r.enabled ? "bg-green-500" : "bg-gray-300"}`} />
                  <div className="flex-1 min-w-0">
                    <div className="text-sm font-medium text-[var(--text)]">{r.name}</div>
                    <div className="flex items-center gap-3 mt-0.5 flex-wrap">
                      {r.match_severity.length > 0 && (
                        <span className="text-xs text-gray-500">sev: {r.match_severity.join(", ")}</span>
                      )}
                      {r.group_by.length > 0 && (
                        <span className="text-xs text-gray-500">group_by: {r.group_by.join(", ")}</span>
                      )}
                      <span className="text-xs text-gray-400">janela: {r.group_window_seconds}s</span>
                      {r.auto_resolve_seconds && (
                        <span className="text-xs text-gray-400">auto-resolve: {r.auto_resolve_seconds}s</span>
                      )}
                    </div>
                  </div>
                  <div className="flex items-center gap-1 flex-shrink-0">
                    <button onClick={() => setRuleModal({ open: true, rule: r })} className="p-1.5 rounded text-gray-400 hover:text-gray-600 hover:bg-[var(--surface-2)]">
                      <Edit2 size={14} />
                    </button>
                    <button
                      onClick={() => setDeleteRuleId(r.rule_id)}
                      className="p-1.5 rounded text-gray-400 hover:text-red-500 hover:bg-red-50 dark:hover:bg-red-900/30"
                    >
                      <Trash2 size={14} />
                    </button>
                  </div>
                </div>
              ))}
            </div>
          )}
        </>
      )}

      {ruleModal.open && (
        <RuleModal rule={ruleModal.rule} onClose={() => setRuleModal({ open: false })} tenantId={tenantId} />
      )}
      {selectedGroup && (
        <GroupDetail group={selectedGroup} onClose={() => setSelectedGroup(null)} tenantId={tenantId} />
      )}
      <ConfirmModal
        open={!!deleteRuleId}
        title={t("correlation.deleteRule", "Excluir regra")}
        message={t("common.confirmDelete", "Tem certeza? Esta ação não pode ser desfeita.")}
        confirmLabel={t("common.delete", "Excluir")}
        onConfirm={() => { deleteRule.mutate(deleteRuleId!); setDeleteRuleId(null); }}
        onCancel={() => setDeleteRuleId(null)}
      />
    </div>
  );
}
