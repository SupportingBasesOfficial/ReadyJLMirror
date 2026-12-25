import { useState } from "react";
import { useTranslation } from "react-i18next";
import { SearchInput, useSearch } from "@/components/ui/search-input";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { api } from "@/api/client";
import { useCanOperate } from "@/hooks/usePermission";
import { Card, CardHeader } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Spinner } from "@/components/ui/spinner";
import { ConfirmModal } from "@/components/ui/confirm-modal";
import { useToast } from "@/components/ui/toast";

interface PolicyVersion {
  policy_id: string;
  policy_version: number;
  source_kind: "monitoring_problem" | "monitoring_health_projection";
  problem_min_severity: string | null;
  health_classes: string[] | null;
  monitoring_source_id: string | null;
  monitoring_resource_id: string | null;
  superseded: boolean;
  effective_enabled: boolean;
  is_effective: boolean;
  created_at: string;
  escalation_policy_id?: string | null;
}

interface MonitoringSource {
  monitoring_source_id: string;
  display_name: string;
}

const SEVERITIES = ["informational", "warning", "degraded", "critical"];
const HEALTH_CLASSES = ["unknown", "healthy", "degraded", "unhealthy"];

function severityVariant(s: string): "success" | "warning" | "danger" | "muted" {
  if (s === "critical") return "danger";
  if (s === "degraded") return "warning";
  if (s === "warning") return "warning";
  return "muted";
}

function groupPolicies(versions: PolicyVersion[]): Map<string, PolicyVersion[]> {
  const map = new Map<string, PolicyVersion[]>();
  for (const v of versions) {
    if (!map.has(v.policy_id)) map.set(v.policy_id, []);
    map.get(v.policy_id)!.push(v);
  }
  return map;
}

function conditionLabel(v: PolicyVersion): string {
  if (v.source_kind === "monitoring_problem") {
    return `severity ≥ ${v.problem_min_severity ?? "?"}`;
  }
  return `health in [${(v.health_classes ?? []).join(", ")}]`;
}

interface EscalationPolicy {
  policy_id: string;
  name?: string;
}

interface PolicyFormData {
  policy_id: string;
  source_kind: "monitoring_problem" | "monitoring_health_projection";
  problem_min_severity: string;
  health_classes: string[];
  monitoring_source_id: string;
  escalation_policy_id: string;
}

const EMPTY_FORM: PolicyFormData = {
  policy_id: "",
  source_kind: "monitoring_problem",
  problem_min_severity: "warning",
  health_classes: ["degraded", "unhealthy"],
  monitoring_source_id: "",
  escalation_policy_id: "",
};

function PolicyForm({
  initial,
  onDone,
  sources,
  escalationPolicies,
}: {
  initial?: Partial<PolicyFormData>;
  onDone: () => void;
  sources: MonitoringSource[];
  escalationPolicies: EscalationPolicy[];
}) {
  const { t } = useTranslation();
  const { toast } = useToast();
  const qc = useQueryClient();
  const [form, setForm] = useState<PolicyFormData>({ ...EMPTY_FORM, ...initial });
  const [error, setError] = useState<string | null>(null);

  const create = useMutation({
    mutationFn: () => {
      const body: Record<string, unknown> = {
        policy_id: form.policy_id,
        source_kind: form.source_kind,
        make_effective: true,
      };
      if (form.source_kind === "monitoring_problem") {
        body.problem_min_severity = form.problem_min_severity;
      } else {
        body.health_classes = form.health_classes;
      }
      if (form.monitoring_source_id) {
        body.monitoring_source_id = form.monitoring_source_id;
      }
      if (form.escalation_policy_id) {
        body.escalation_policy_id = form.escalation_policy_id;
      }
      return api.post("/api/v1/alerting/policies", body);
    },
    onSuccess: () => {
      toast("Política criada e ativada.", "success");
      qc.invalidateQueries({ queryKey: ["alert-policies"] });
      onDone();
    },
    onError: (e: Error) => {
      setError(e.message);
      toast(e.message || "Erro ao criar política.", "error");
    },
  });

  const toggleHC = (hc: string) => {
    setForm((f) => ({
      ...f,
      health_classes: f.health_classes.includes(hc)
        ? f.health_classes.filter((c) => c !== hc)
        : [...f.health_classes, hc],
    }));
  };

  return (
    <div className="space-y-3 text-xs">
      <div className="grid grid-cols-2 gap-3">
        <div>
          <label className="block text-[var(--text-muted)] mb-1">{t("alertPolicies.policyId")}</label>
          <input
            value={form.policy_id}
            onChange={(e) => setForm((f) => ({ ...f, policy_id: e.target.value }))}
            readOnly={!!initial?.policy_id}
            placeholder="e.g. jl-prod-warn"
            className="w-full px-2 py-1.5 rounded border border-[var(--border)]
              bg-[var(--surface-2)] text-[var(--text)] font-mono text-xs
              disabled:opacity-60"
          />
        </div>
        <div>
          <label className="block text-[var(--text-muted)] mb-1">{t("alertPolicies.sourceKind")}</label>
          <select
            value={form.source_kind}
            onChange={(e) =>
              setForm((f) => ({
                ...f,
                source_kind: e.target.value as PolicyFormData["source_kind"],
              }))
            }
            className="w-full px-2 py-1.5 rounded border border-[var(--border)]
              bg-[var(--surface-2)] text-[var(--text)] text-xs cursor-pointer"
          >
            <option value="monitoring_problem">monitoring_problem</option>
            <option value="monitoring_health_projection">monitoring_health_projection</option>
          </select>
        </div>
      </div>

      {form.source_kind === "monitoring_problem" ? (
        <div>
          <label className="block text-[var(--text-muted)] mb-1">
            {t("alertPolicies.minSeverity")}
          </label>
          <select
            value={form.problem_min_severity}
            onChange={(e) =>
              setForm((f) => ({ ...f, problem_min_severity: e.target.value }))
            }
            className="px-2 py-1.5 rounded border border-[var(--border)]
              bg-[var(--surface-2)] text-[var(--text)] text-xs cursor-pointer"
          >
            {SEVERITIES.map((s) => (
              <option key={s} value={s}>{s}</option>
            ))}
          </select>
        </div>
      ) : (
        <div>
          <label className="block text-[var(--text-muted)] mb-1">{t("alertPolicies.healthClasses")}</label>
          <div className="flex gap-2 flex-wrap">
            {HEALTH_CLASSES.map((hc) => (
              <label key={hc} className="flex items-center gap-1 cursor-pointer">
                <input
                  type="checkbox"
                  checked={form.health_classes.includes(hc)}
                  onChange={() => toggleHC(hc)}
                />
                <span>{hc}</span>
              </label>
            ))}
          </div>
        </div>
      )}

      <div>
        <label className="block text-[var(--text-muted)] mb-1">
          Fonte de monitoramento (escopo opcional)
        </label>
        {sources.length > 0 ? (
          <select
            value={form.monitoring_source_id}
            onChange={(e) =>
              setForm((f) => ({ ...f, monitoring_source_id: e.target.value }))
            }
            className="w-full px-2 py-1.5 rounded border border-[var(--border)]
              bg-[var(--surface-2)] text-[var(--text)] text-xs cursor-pointer"
          >
            <option value="">{t("alertpolicies.filter.all_sources", "Todas as fontes")}</option>
            {sources.map((s) => (
              <option key={s.monitoring_source_id} value={s.monitoring_source_id}>
                {s.display_name} ({s.monitoring_source_id})
              </option>
            ))}
          </select>
        ) : (
          <input
            value={form.monitoring_source_id}
            onChange={(e) =>
              setForm((f) => ({ ...f, monitoring_source_id: e.target.value }))
            }
            placeholder="mon-src_…"
            className="w-full px-2 py-1.5 rounded border border-[var(--border)]
              bg-[var(--surface-2)] text-[var(--text)] font-mono text-xs"
          />
        )}
      </div>

      <div>
        <label className="block text-[var(--text-muted)] mb-1">{t("alertpolicies.form.escalation", "Política de escalação (opcional)")}</label>
        <select
          value={form.escalation_policy_id}
          onChange={(e) => setForm((f) => ({ ...f, escalation_policy_id: e.target.value }))}
          className="w-full px-2 py-1.5 rounded border border-[var(--border)]
            bg-[var(--surface-2)] text-[var(--text)] text-xs cursor-pointer"
        >
          <option value="">{t("common.none", "Nenhuma")}</option>
          {escalationPolicies.map((ep) => (
            <option key={ep.policy_id} value={ep.policy_id}>
              {ep.name ?? ep.policy_id}
            </option>
          ))}
        </select>
      </div>

      {error && <p className="text-[var(--red)] text-xs">{error}</p>}

      <div className="flex gap-2">
        <Button
          size="sm"
          onClick={() => create.mutate()}
          disabled={!form.policy_id || create.isPending}
        >
          {create.isPending ? <Spinner className="w-3 h-3" /> : t("alertPolicies.createBtn")}
        </Button>
        <Button size="sm" variant="secondary" onClick={onDone}>
          {t("common.cancel")}
        </Button>
      </div>
    </div>
  );
}

export function AlertPoliciesPage({ tenantId: _tenantId }: { tenantId: string }) {
  const { t } = useTranslation();
  const canOperate = useCanOperate();
  const { toast } = useToast();
  const qc = useQueryClient();
  const [showForm, setShowForm] = useState(false);
  const [newVersionFor, setNewVersionFor] = useState<string | null>(null);
  const [expanded, setExpanded] = useState<Set<string>>(new Set());
  const [deletingPolicyId, setDeletingPolicyId] = useState<string | null>(null);
  const { search, setSearch, deferred: q_lower } = useSearch();

  const q = useQuery({
    queryKey: ["alert-policies"],
    queryFn: () => api.get<PolicyVersion[]>("/api/v1/alerting/policies"),
    refetchInterval: 60_000,
  });

  const sourcesQ = useQuery({
    queryKey: ["monitoring-sources-for-policy"],
    queryFn: () => api.get<MonitoringSource[]>("/api/v1/monitoring/sources"),
    staleTime: 5 * 60_000,
  });

  const escalationQ = useQuery({
    queryKey: ["escalation-policies-for-alert"],
    queryFn: () => api.get<EscalationPolicy[]>("/api/v1/alerting/escalation-policies"),
    staleTime: 5 * 60_000,
  });

  const toggleEffective = useMutation({
    mutationFn: ({ policy_id, policy_version, enabled }: {
      policy_id: string; policy_version: number; enabled: boolean;
    }) =>
      api.post(`/api/v1/alerting/policies/${policy_id}/effective`, {
        policy_version,
        enabled,
      }),
    onSuccess: (_data, vars) => {
      toast(vars.enabled ? "Política ativada." : "Política desativada.", "success");
      qc.invalidateQueries({ queryKey: ["alert-policies"] });
    },
    onError: () => {
      toast("Erro ao alterar status da política.", "error");
    },
  });

  const deletePolicyMut = useMutation({
    mutationFn: (policyId: string) =>
      api.delete(`/api/v1/alerting/policies/${policyId}`),
    onSuccess: () => {
      toast("Política excluída.", "success");
      qc.invalidateQueries({ queryKey: ["alert-policies"] });
      setDeletingPolicyId(null);
    },
    onError: () => {
      toast("Erro ao excluir política.", "error");
      setDeletingPolicyId(null);
    },
  });

  const versions = q.data ?? [];
  const filteredVersions = q_lower
    ? versions.filter((v) => {
        const hay = `${v.policy_id} ${v.monitoring_source_id ?? ""} ${v.monitoring_resource_id ?? ""} ${v.source_kind}`.toLowerCase();
        return hay.includes(q_lower);
      })
    : versions;
  const grouped = groupPolicies(filteredVersions);
  const sources = sourcesQ.data ?? [];

  return (
    <div className="space-y-4">
      {deletingPolicyId && (
        <ConfirmModal
          title="Excluir política de alertas"
          description={`Excluir a política "${deletingPolicyId}" e todas as suas versões? Esta ação não pode ser desfeita.`}
          confirmLabel="Excluir"
          destructive
          isPending={deletePolicyMut.isPending}
          onConfirm={() => deletePolicyMut.mutate(deletingPolicyId)}
          onCancel={() => setDeletingPolicyId(null)}
        />
      )}

      <div className="flex items-center justify-between">
        <div>
          <h2 className="text-base font-semibold">{t("alertPolicies.title")}</h2>
          <p className="text-[10px] text-[var(--text-muted)] mt-0.5">
            {t("alertPolicies.subtitle")}
          </p>
        </div>
        <div className="flex items-center gap-2 flex-wrap">
          <SearchInput
            value={search}
            onChange={setSearch}
            placeholder={t("alertPolicies.search", { defaultValue: "Buscar política…" })}
            className="w-52"
          />
          {q.isFetching && <Spinner className="w-3 h-3" />}
          {canOperate && (
            <Button size="sm" onClick={() => { setShowForm(true); setNewVersionFor(null); }}>
              {t("alertPolicies.newPolicy")}
            </Button>
          )}
        </div>
      </div>

      {canOperate && (showForm && !newVersionFor) && (
        <Card className="flex flex-col gap-3">
          <CardHeader>
            <span className="text-sm font-medium">{t("alertPolicies.createTitle")}</span>
          </CardHeader>
          <PolicyForm sources={sources} escalationPolicies={escalationQ.data ?? []} onDone={() => setShowForm(false)} />
        </Card>
      )}

      {q.isLoading ? (
        <Spinner className="w-5 h-5" />
      ) : q.isError ? (
        <p className="text-xs text-[var(--red)]">{t("alertPolicies.loadError")}</p>
      ) : grouped.size === 0 ? (
        <p className="text-xs text-[var(--text-muted)]">{t("alertPolicies.noItems")}</p>
      ) : (
        <div className="space-y-3">
          {Array.from(grouped.entries()).map(([policyId, pvs]) => {
            const effective = pvs.find((v) => v.is_effective);
            const historical = pvs.filter((v) => !v.is_effective);
            const isExpanded = expanded.has(policyId);

            return (
              <Card key={policyId} className="flex flex-col gap-3">
                <div className="flex items-center justify-between">
                  <div className="flex items-center gap-2">
                    <span className="font-mono text-sm text-[var(--brand)]">{policyId}</span>
                    {effective && (
                      <Badge variant="muted">v{effective.policy_version}</Badge>
                    )}
                    {effective?.source_kind === "monitoring_problem" && (
                      <Badge variant={severityVariant(effective.problem_min_severity ?? "")}>
                        {conditionLabel(effective)}
                      </Badge>
                    )}
                    {effective?.source_kind === "monitoring_health_projection" && (
                      <Badge variant="warning">{conditionLabel(effective)}</Badge>
                    )}
                  </div>
                  <div className="flex items-center gap-2">
                    {canOperate && effective && (
                      <Button
                        size="sm"
                        variant="secondary"
                        onClick={() =>
                          toggleEffective.mutate({
                            policy_id: policyId,
                            policy_version: effective.policy_version,
                            enabled: !effective.effective_enabled,
                          })
                        }
                        disabled={toggleEffective.isPending}
                      >
                        {effective.effective_enabled ? t("alertPolicies.disable") : t("alertPolicies.enable")}
                      </Button>
                    )}
                    {canOperate && (
                      <Button
                        size="sm"
                        variant="secondary"
                        onClick={() => {
                          setNewVersionFor(policyId);
                          setShowForm(true);
                        }}
                      >
                        {t("alertPolicies.newVersion")}
                      </Button>
                    )}
                    {historical.length > 0 && (
                      <button
                        onClick={() =>
                          setExpanded((s) => {
                            const n = new Set(s);
                            n.has(policyId) ? n.delete(policyId) : n.add(policyId);
                            return n;
                          })
                        }
                        className="text-xs text-[var(--text-muted)] hover:text-[var(--text)] cursor-pointer"
                      >
                        {isExpanded ? t("alertPolicies.hide") : t("alertPolicies.history", { count: historical.length })}
                      </button>
                    )}
                    {canOperate && (
                      <button
                        onClick={() => setDeletingPolicyId(policyId)}
                        className="text-xs text-[var(--text-muted)] hover:text-[var(--red)] underline cursor-pointer"
                      >
                        Excluir
                      </button>
                    )}
                  </div>
                </div>

                {effective?.monitoring_source_id && (
                  <p className="text-xs text-[var(--text-muted)]">
                    Scope: <span className="font-mono">{effective.monitoring_source_id}</span>
                  </p>
                )}

                {canOperate && newVersionFor === policyId && showForm && (
                  <div className="border-t border-[var(--border)] pt-3">
                    <p className="text-xs text-[var(--text-muted)] mb-2">New version for {policyId}</p>
                    <PolicyForm
                      sources={sources}
                      escalationPolicies={escalationQ.data ?? []}
                      initial={{ policy_id: policyId, source_kind: effective?.source_kind }}
                      onDone={() => { setShowForm(false); setNewVersionFor(null); }}
                    />
                  </div>
                )}

                {isExpanded && historical.length > 0 && (
                  <div className="border-t border-[var(--border)] pt-2 space-y-1">
                    {historical.map((v) => (
                      <div key={v.policy_version} className="flex items-center gap-2 text-xs text-[var(--text-muted)]">
                        <span className="font-mono">v{v.policy_version}</span>
                        <span>{conditionLabel(v)}</span>
                        {v.superseded && <Badge variant="muted">superseded</Badge>}
                      </div>
                    ))}
                  </div>
                )}
              </Card>
            );
          })}
        </div>
      )}
    </div>
  );
}
