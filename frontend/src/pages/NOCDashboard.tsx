import { useEffect, useRef, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { useFmt } from "@/hooks/usePreferences";
import { Link, useNavigate } from "react-router-dom";
import { api } from "@/api/client";
import { Card, CardHeader } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Spinner } from "@/components/ui/spinner";
import { GripVertical, ChevronUp, ChevronDown } from "lucide-react";
import { PageHeader } from "@/components/ui/page-header";
import { useSession } from "@/hooks/useSession";
import { SetupWizard } from "@/components/SetupWizard";
import { useTranslation } from "react-i18next";

interface RawAlert {
  alert_id: string;
  lifecycle_state: string;
  source_kind: string;
  monitoring_source_id: string;
  monitoring_resource_id: string;
  source_evidence_summary: { severity_class?: string; problem_id?: string; health_classes?: string[] };
  opened_at: string;
  resolved_at?: string;
}

interface RawSource {
  monitoring_source_id: string;
  display_name: string;
  operational_evidence_state: string;
}

interface RawIncident {
  incident_id: string;
  title: string;
  lifecycle_state: string;
  severity_class?: string;
  created_at: string;
}

interface RawRfc {
  rfc_id: string;
  title: string;
  state: string;
  risk?: string;
}

interface Props { tenantId: string }

// ── Helpers ──────────────────────────────────────────────────────────────────
function sevVariant(cls?: string): "danger" | "warning" | "info" | "muted" {
  if (cls === "critical") return "danger";
  if (cls === "degraded" || cls === "warning") return "warning";
  if (cls === "informational") return "info";
  return "muted";
}

function sevLabel(cls?: string) { return cls?.toUpperCase() ?? "UNKNOWN"; }

function alertTitle(a: RawAlert): string {
  const ev = a.source_evidence_summary;
  if (ev?.problem_id) return ev.problem_id;
  if (ev?.health_classes?.length) return ev.health_classes.join(", ");
  return a.monitoring_resource_id || a.source_kind;
}

function healthVariant(state: string): "success" | "warning" | "danger" | "muted" {
  if (state === "current") return "success";
  if (state === "stale" || state === "incomplete" || state === "reconciliation_required") return "warning";
  if (state === "unavailable") return "danger";
  return "muted";
}

function LiveDot({ connected }: { connected: boolean }) {
  return (
    <span className="flex items-center gap-1.5 text-xs text-[var(--text-muted)]">
      <span className={[
        "inline-block w-1.5 h-1.5 rounded-full",
        connected
          ? "bg-[var(--green)] shadow-[0_0_4px_var(--green)] animate-pulse"
          : "bg-[var(--text-muted)]",
      ].join(" ")} />
      {connected ? "live" : "reconectando…"}
    </span>
  );
}

// ── Widget config ─────────────────────────────────────────────────────────────
const STAT_KEYS = ["stat_alerts", "stat_critical", "stat_degraded", "stat_sources"] as const;
const PANEL_KEYS = ["alerts", "sources", "incidents", "changes"] as const;
type StatKey = typeof STAT_KEYS[number];
type PanelKey = typeof PANEL_KEYS[number];
type WidgetKey = StatKey | PanelKey;

interface WidgetConfig {
  visible: Record<WidgetKey, boolean>;
  order: PanelKey[];
}

const DEFAULT_CONFIG: WidgetConfig = {
  visible: {
    stat_alerts: true,
    stat_critical: true,
    stat_degraded: true,
    stat_sources: true,
    alerts: true,
    sources: true,
    incidents: false,
    changes: false,
  },
  order: ["alerts", "sources", "incidents", "changes"],
};

const TEMPLATE_KEY = (tid: string) => `jlm_noc_template_${tid}`;
const USER_KEY = (tid: string) => `jlm_noc_v2_${tid}`;

function parseWidgetConfig(raw: string): WidgetConfig {
  const parsed = JSON.parse(raw) as Partial<WidgetConfig>;
  return { visible: { ...DEFAULT_CONFIG.visible, ...(parsed.visible ?? {}) }, order: parsed.order ?? DEFAULT_CONFIG.order };
}

function loadConfigWithSource(tenantId: string): [WidgetConfig, "user" | "template" | "default"] {
  try {
    const raw = localStorage.getItem(USER_KEY(tenantId));
    if (raw) return [parseWidgetConfig(raw), "user"];
  } catch { /* */ }
  try {
    const raw = localStorage.getItem(TEMPLATE_KEY(tenantId));
    if (raw) return [parseWidgetConfig(raw), "template"];
  } catch { /* */ }
  return [DEFAULT_CONFIG, "default"];
}

function saveUserConfig(tenantId: string, cfg: WidgetConfig) {
  try { localStorage.setItem(USER_KEY(tenantId), JSON.stringify(cfg)); } catch { /* */ }
}

function saveTemplate(tenantId: string, cfg: WidgetConfig) {
  try { localStorage.setItem(TEMPLATE_KEY(tenantId), JSON.stringify(cfg)); } catch { /* */ }
}

function loadTemplate(tenantId: string): WidgetConfig | null {
  try {
    const raw = localStorage.getItem(TEMPLATE_KEY(tenantId));
    if (!raw) return null;
    return parseWidgetConfig(raw);
  } catch { return null; }
}

// defined inside component — requires t() from React context

// ── Component ─────────────────────────────────────────────────────────────────
export function NOCDashboard({ tenantId }: Props) {
  const { t } = useTranslation();
  const fmt = useFmt();

  const WIDGET_LABELS: Record<WidgetKey, string> = {
    stat_alerts:  t("noc.widgetLabels.activeAlerts",  "Contador: alertas ativos"),
    stat_critical: t("noc.widgetLabels.critical",     "Contador: críticos"),
    stat_degraded: t("noc.widgetLabels.degraded",     "Contador: degradados"),
    stat_sources:  t("noc.widgetLabels.activeSources","Contador: fontes ativas"),
    alerts:    t("noc.widgetLabels.alertsPanel",   "Painel de alertas"),
    sources:   t("noc.widgetLabels.sourcesPanel",  "Fontes de monitoramento"),
    incidents: t("noc.widgetLabels.incidentsPanel","Incidentes abertos"),
    changes:   t("noc.widgetLabels.changesPanel",  "Mudanças em andamento"),
  };
  const [alerts, setAlerts] = useState<RawAlert[]>([]);
  const [sources, setSources] = useState<RawSource[]>([]);
  const [connected, setConnected] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(false);
  const [cfg, setCfg] = useState<WidgetConfig>(() => loadConfigWithSource(tenantId)[0]);
  const [configSource, setConfigSource] = useState<"user" | "template" | "default">(() => loadConfigWithSource(tenantId)[1]);
  const [templateSaved, setTemplateSaved] = useState(false);
  const [templateExists, setTemplateExists] = useState(() => loadTemplate(tenantId) !== null);
  const [showCustomize, setShowCustomize] = useState(false);
  const dropdownRef = useRef<HTMLDivElement>(null);
  const navigate = useNavigate();
  const { data: session } = useSession();
  const isAdmin = session?.tenant?.role === "admin" || session?.is_platform_admin === true;

  const updateCfg = (next: WidgetConfig) => {
    setCfg(next);
    saveUserConfig(tenantId, next);
    setConfigSource("user");
  };

  function handleSaveTemplate() {
    saveTemplate(tenantId, cfg);
    setTemplateExists(true);
    setTemplateSaved(true);
    // Publish to backend so all TV displays receive it (F2-02)
    void api.post("/api/v1/layout/default?view_type=tv_mode", { layout: cfg })
      .catch(() => { /* localStorage fallback already saved */ });
    setTimeout(() => setTemplateSaved(false), 2000);
  }

  function handleRestoreTemplate() {
    const tpl = loadTemplate(tenantId);
    if (!tpl) return;
    try { localStorage.removeItem(USER_KEY(tenantId)); } catch { /* */ }
    setCfg(tpl);
    setConfigSource("template");
  }

  const toggleVisible = (key: WidgetKey) => {
    updateCfg({ ...cfg, visible: { ...cfg.visible, [key]: !cfg.visible[key] } });
  };

  const movePanel = (key: PanelKey, dir: -1 | 1) => {
    const order = [...cfg.order];
    const idx = order.indexOf(key);
    const next = idx + dir;
    if (next < 0 || next >= order.length) return;
    [order[idx], order[next]] = [order[next], order[idx]];
    updateCfg({ ...cfg, order });
  };

  useEffect(() => {
    if (!showCustomize) return;
    function handleOutside(e: MouseEvent) {
      if (dropdownRef.current && !dropdownRef.current.contains(e.target as Node))
        setShowCustomize(false);
    }
    function handleKey(e: KeyboardEvent) { if (e.key === "Escape") setShowCustomize(false); }
    document.addEventListener("mousedown", handleOutside);
    document.addEventListener("keydown", handleKey);
    return () => {
      document.removeEventListener("mousedown", handleOutside);
      document.removeEventListener("keydown", handleKey);
    };
  }, [showCustomize]);

  // Maintenance windows
  const { data: maintenanceWindows = [] } = useQuery<
    { window_id: string; source_ids: string[] | null; active: boolean }[]
  >({
    queryKey: ["maintenance-windows", tenantId],
    queryFn: () => api.get<{ window_id: string; source_ids: string[] | null; active: boolean }[]>(`/api/v1/maintenance/windows`),
    refetchInterval: 60_000,
  });
  const maintenanceSources = new Set<string>(
    maintenanceWindows.filter((w) => w.active).flatMap((w) => w.source_ids ?? [])
  );
  const allSourcesMaintenance = maintenanceWindows.some((w) => w.active && w.source_ids === null);

  // Incidents widget data
  const incidentsQ = useQuery<RawIncident[]>({
    queryKey: ["noc-incidents", tenantId],
    queryFn: () => api.get<RawIncident[]>("/api/v1/alerting/incidents?limit=20"),
    enabled: cfg.visible.incidents,
    refetchInterval: 30_000,
  });

  // Changes widget data
  const changesQ = useQuery<RawRfc[]>({
    queryKey: ["noc-changes", tenantId],
    queryFn: () => api.get<RawRfc[]>("/api/v1/itsm/changes?limit=10"),
    enabled: cfg.visible.changes,
    refetchInterval: 30_000,
  });

  const activeRfcs = (changesQ.data ?? []).filter(
    (r) => !["complete", "cancelled"].includes(r.state)
  );

  // Poll for alerts/sources every 15s — replaces SSE which cannot carry mTLS client certs
  useEffect(() => {
    let cancelled = false;
    const poll = () => {
      void api.get<RawAlert[]>("/api/v1/alerting/alerts?lifecycle_state=active&limit=50")
        .then((data) => { if (!cancelled) { setAlerts(data); setConnected(true); setError(false); setLoading(false); } })
        .catch(() => { if (!cancelled) { setConnected(false); setError(true); setLoading(false); } });
      void api.get<RawSource[]>("/api/v1/monitoring/sources")
        .then((data) => { if (!cancelled) setSources(data); })
        .catch(() => null);
    };
    poll();
    const timer = setInterval(poll, 15_000);
    return () => { cancelled = true; clearInterval(timer); };
  }, [tenantId]);

  const criticalCount = alerts.filter((a) => a.source_evidence_summary?.severity_class === "critical").length;
  const degradedCount = alerts.filter((a) => {
    const s = a.source_evidence_summary?.severity_class;
    return s === "degraded" || s === "warning";
  }).length;
  const sourcesOk = sources.filter((s) => healthVariant(s.operational_evidence_state) === "success").length;

  const openIncidents = (incidentsQ.data ?? []).filter((i) => ["open", "in_progress"].includes(i.lifecycle_state));

  const anyVisible = Object.values(cfg.visible).some(Boolean);

  // ── Panels ──────────────────────────────────────────────────────────────────
  function renderPanel(key: PanelKey) {
    if (!cfg.visible[key]) return null;

    if (key === "alerts") return (
      <Card key="alerts">
        <CardHeader>
          <span className="text-sm font-medium">{t("noc.statLabels.activeAlerts","Alertas ativos")}</span>
          {!connected && !loading && <Spinner className="w-3 h-3" />}
        </CardHeader>
        {loading ? (
          <div className="flex justify-center py-6"><Spinner /></div>
        ) : error ? (
          <p className="text-xs text-[var(--red)]">{t("noc.loadAlertsError","Falha ao carregar alertas.")}</p>
        ) : alerts.length === 0 ? (
          <p className="text-xs text-[var(--text-muted)] py-2">{t("noc.noActiveAlerts","Nenhum alerta ativo.")}</p>
        ) : (
          <table className="w-full text-xs">
            <thead>
              <tr className="text-left text-[var(--text-muted)] uppercase tracking-wider text-[10px]">
                <th className="pb-2 pr-3 font-medium">{t("noc.tableHeaders.severity","Severidade")}</th>
                <th className="pb-2 pr-3 font-medium">{t("noc.tableHeaders.event","Evento / Recurso")}</th>
                <th className="pb-2 pr-3 font-medium">{t("noc.tableHeaders.source","Fonte")}</th>
                <th className="pb-2 font-medium">{t("noc.tableHeaders.opened","Aberto em")}</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[var(--border)]">
              {alerts.map((a) => (
                <tr key={a.alert_id}
                  className="cursor-pointer hover:bg-[var(--surface-2)] transition-colors"
                  onClick={() => navigate(`/alerts?highlight=${a.alert_id}`)}>
                  <td className="py-1.5 pr-3">
                    <Badge variant={sevVariant(a.source_evidence_summary?.severity_class)}>
                      {sevLabel(a.source_evidence_summary?.severity_class)}
                    </Badge>
                  </td>
                  <td className="py-1.5 pr-3 text-[var(--text)] max-w-[200px] truncate font-mono text-[10px]">
                    {alertTitle(a)}
                  </td>
                  <td className="py-1.5 pr-3 text-[var(--text-muted)] max-w-[120px] truncate font-mono text-[10px]">
                    {a.monitoring_source_id}
                  </td>
                  <td className="py-1.5 text-[var(--text-muted)] whitespace-nowrap">{fmt.dt(a.opened_at)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </Card>
    );

    if (key === "sources") return (
      <Card key="sources">
        <CardHeader>
          <span className="text-sm font-medium">{t("noc.widgetLabels.sourcesPanel","Fontes de monitoramento")}</span>
        </CardHeader>
        {loading ? (
          <div className="flex justify-center py-6"><Spinner /></div>
        ) : sources.length === 0 ? (
          <div className="py-3 flex items-center justify-between">
            <p className="text-xs text-[var(--text-muted)]">{t("noc.noSources","Nenhuma fonte configurada.")}</p>
            <Link to="/monitoring" className="text-xs" style={{ color: "var(--brand)", textDecoration: "none" }}>
              {t("noc.addSource","Adicionar fonte →")}
            </Link>
          </div>
        ) : (
          <div className="grid grid-cols-2 sm:grid-cols-3 gap-2">
            {sources.map((s) => {
              const inMaintenance = allSourcesMaintenance || maintenanceSources.has(s.monitoring_source_id);
              return (
                <div key={s.monitoring_source_id}
                  className="bg-[var(--surface-2)] border border-[var(--border)] rounded-lg p-3 cursor-pointer hover:border-[var(--brand)] transition-colors"
                  onClick={() => navigate("/monitoring")} role="button" tabIndex={0}
                  onKeyDown={(e) => { if (e.key === "Enter" || e.key === " ") navigate("/monitoring"); }}>
                  <div className="flex items-center justify-between mb-1 gap-1 flex-wrap">
                    <span className="text-sm font-medium truncate">{s.display_name}</span>
                    <div className="flex gap-1 flex-shrink-0">
                      {inMaintenance && <Badge variant="warning">{t("noc.statLabels.maintenance","manutenção")}</Badge>}
                      <Badge variant={healthVariant(s.operational_evidence_state)}>
                        {s.operational_evidence_state}
                      </Badge>
                    </div>
                  </div>
                  <p className="text-[10px] text-[var(--text-muted)] font-mono truncate">{s.monitoring_source_id}</p>
                </div>
              );
            })}
          </div>
        )}
      </Card>
    );

    if (key === "incidents") return (
      <Card key="incidents">
        <CardHeader>
          <span className="text-sm font-medium">{t("noc.widgetLabels.incidentsPanel","Incidentes abertos")}</span>
          {incidentsQ.isFetching && <Spinner className="w-3 h-3" />}
          <Link to="/incidents" className="text-xs ml-auto" style={{ color: "var(--brand)", textDecoration: "none" }}>
            {t("noc.viewAll","Ver todos →")}
          </Link>
        </CardHeader>
        {incidentsQ.isLoading ? (
          <div className="flex justify-center py-6"><Spinner /></div>
        ) : openIncidents.length === 0 ? (
          <p className="text-xs text-[var(--text-muted)] py-2">{t("noc.noOpenIncidents","Nenhum incidente aberto.")}</p>
        ) : (
          <table className="w-full text-xs">
            <thead>
              <tr className="text-left text-[var(--text-muted)] uppercase tracking-wider text-[10px]">
                <th className="pb-2 pr-3 font-medium">{t("noc.tableHeaders.state","Estado")}</th>
                <th className="pb-2 pr-3 font-medium">{t("noc.tableHeaders.title","Título")}</th>
                <th className="pb-2 font-medium">{t("noc.tableHeaders.opened","Aberto em")}</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[var(--border)]">
              {openIncidents.map((i) => (
                <tr key={i.incident_id}
                  className="cursor-pointer hover:bg-[var(--surface-2)] transition-colors"
                  onClick={() => navigate(`/incidents`)}>
                  <td className="py-1.5 pr-3">
                    <Badge variant={i.lifecycle_state === "in_progress" ? "warning" : "info"}>
                      {i.lifecycle_state === "in_progress" ? t("noc.incidentState.inProgress","em andamento") : t("noc.incidentState.open","aberto")}
                    </Badge>
                  </td>
                  <td className="py-1.5 pr-3 text-[var(--text)] max-w-[260px] truncate">{i.title}</td>
                  <td className="py-1.5 text-[var(--text-muted)] whitespace-nowrap">{fmt.dt(i.created_at)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </Card>
    );

    if (key === "changes") return (
      <Card key="changes">
        <CardHeader>
          <span className="text-sm font-medium">{t("noc.widgetLabels.changesPanel","Mudanças em andamento")}</span>
          {changesQ.isFetching && <Spinner className="w-3 h-3" />}
          <Link to="/changes" className="text-xs ml-auto" style={{ color: "var(--brand)", textDecoration: "none" }}>
            {t("noc.viewAllChanges","Ver todas →")}
          </Link>
        </CardHeader>
        {changesQ.isLoading ? (
          <div className="flex justify-center py-6"><Spinner /></div>
        ) : activeRfcs.length === 0 ? (
          <p className="text-xs text-[var(--text-muted)] py-2">{t("noc.noChanges","Nenhuma mudança em andamento.")}</p>
        ) : (
          <table className="w-full text-xs">
            <thead>
              <tr className="text-left text-[var(--text-muted)] uppercase tracking-wider text-[10px]">
                <th className="pb-2 pr-3 font-medium">{t("noc.tableHeaders.state","Estado")}</th>
                <th className="pb-2 pr-3 font-medium">{t("noc.tableHeaders.title","Título")}</th>
                <th className="pb-2 font-medium">{t("noc.tableHeaders.risk","Risco")}</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[var(--border)]">
              {activeRfcs.map((r) => (
                <tr key={r.rfc_id}
                  className="cursor-pointer hover:bg-[var(--surface-2)] transition-colors"
                  onClick={() => navigate(`/changes`)}>
                  <td className="py-1.5 pr-3">
                    <Badge variant={r.state === "implementing" ? "warning" : r.state === "approved" ? "success" : "muted"}>
                      {r.state === "implementing" ? t("noc.rfcState.implementing","implementando")
                        : r.state === "review" ? t("noc.rfcState.review","em revisão")
                        : r.state === "approved" ? t("noc.rfcState.approved","aprovado")
                        : r.state === "scheduled" ? t("noc.rfcState.scheduled","agendado")
                        : r.state}
                    </Badge>
                  </td>
                  <td className="py-1.5 pr-3 text-[var(--text)] max-w-[260px] truncate">{r.title}</td>
                  <td className="py-1.5">
                    <Badge variant={r.risk === "critical" ? "danger" : r.risk === "high" ? "warning" : "muted"}>
                      {r.risk ?? "—"}
                    </Badge>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </Card>
    );

    return null;
  }

  const tenantName = session?.tenant?.display_name ?? session?.tenant_id;
  const hasMultipleTenants = (session?.memberships?.length ?? 0) > 1;

  return (
    <div className="space-y-4">
      {/* Header */}
      <PageHeader
        title="NOC Overview"
        description={hasMultipleTenants && tenantName ? tenantName : undefined}
        badge={<LiveDot connected={connected} />}
        actions={
          <div className="relative" ref={dropdownRef}>
            <button
              onClick={() => setShowCustomize((v) => !v)}
              className="text-xs text-[var(--text-muted)] hover:text-[var(--text)] flex items-center gap-1 px-2 py-1 rounded border border-[var(--border)] bg-[var(--surface-2)] transition-colors"
            >
              <GripVertical className="w-3 h-3" />
              {t("noc.customize","Personalizar")}
            </button>

          {showCustomize && (
            <div className="absolute right-0 top-8 z-20 bg-[var(--surface)] border border-[var(--border)] rounded-xl shadow-lg p-4 w-72">
              {/* Stat counters */}
              <div className="text-[10px] font-semibold text-[var(--text-muted)] uppercase tracking-wider mb-2">
                {t("noc.counters","Contadores")}
              </div>
              <div className="grid grid-cols-2 gap-1 mb-3">
                {STAT_KEYS.map((key) => (
                  <label key={key} className="flex items-center gap-1.5 py-1 cursor-pointer select-none text-xs">
                    <input type="checkbox" checked={cfg.visible[key]} onChange={() => toggleVisible(key)}
                      className="accent-[var(--brand)] w-3 h-3" />
                    {WIDGET_LABELS[key].replace("Contador: ", "")}
                  </label>
                ))}
              </div>

              {/* Panels */}
              <div className="text-[10px] font-semibold text-[var(--text-muted)] uppercase tracking-wider mb-2">
                {t("noc.panels","Painéis — ordem")}
              </div>
              <div className="space-y-1">
                {cfg.order.map((key, idx) => (
                  <div key={key} className="flex items-center gap-2 py-1 px-1 rounded hover:bg-[var(--surface-2)]">
                    <input type="checkbox" checked={cfg.visible[key]} onChange={() => toggleVisible(key)}
                      className="accent-[var(--brand)] w-3 h-3 flex-shrink-0" />
                    <span className="text-xs flex-1 truncate">{WIDGET_LABELS[key]}</span>
                    <div className="flex gap-0.5 flex-shrink-0">
                      <button onClick={() => movePanel(key, -1)} disabled={idx === 0}
                        className="p-0.5 rounded hover:bg-[var(--border)] disabled:opacity-30 transition-colors">
                        <ChevronUp className="w-3 h-3" />
                      </button>
                      <button onClick={() => movePanel(key, 1)} disabled={idx === cfg.order.length - 1}
                        className="p-0.5 rounded hover:bg-[var(--border)] disabled:opacity-30 transition-colors">
                        <ChevronDown className="w-3 h-3" />
                      </button>
                    </div>
                  </div>
                ))}
              </div>

              {/* Template section */}
              <div className="mt-3 pt-3 border-t border-[var(--border)]">
                {isAdmin ? (
                  <>
                    <div className="text-[10px] font-semibold text-[var(--text-muted)] uppercase tracking-wider mb-2">
                      {t("noc.tenantTemplate","Template do tenant")}
                    </div>
                    <button
                      onClick={handleSaveTemplate}
                      className="w-full text-xs py-1.5 px-3 rounded-lg border border-[var(--brand)] text-[var(--brand)] hover:bg-[color-mix(in_srgb,var(--brand)_10%,transparent)] transition-colors text-left"
                    >
                      {templateSaved ? t("noc.templateSaved","✓ Template salvo!") : t("noc.setTemplate","Definir como template para todos")}
                    </button>
                    {templateExists && (
                      <p className="text-[10px] text-[var(--text-muted)] mt-1.5">
                        {t("noc.tvModeNote","TV Mode e novos usuários seguirão este template.")}
                      </p>
                    )}
                  </>
                ) : configSource === "template" ? (
                  <span className="text-[10px] text-[var(--brand)] flex items-center gap-1.5">
                    <span className="w-1.5 h-1.5 rounded-full bg-[var(--brand)] inline-block flex-shrink-0" />
                    {t("noc.followingTemplate","Seguindo template do administrador")}
                  </span>
                ) : templateExists ? (
                  <button
                    onClick={handleRestoreTemplate}
                    className="text-[10px] text-[var(--text-muted)] hover:text-[var(--text)] underline text-left w-full"
                  >
                    {t("noc.restoreTemplate","Restaurar template do administrador")}
                  </button>
                ) : null}
              </div>

              <button onClick={() => setShowCustomize(false)}
                className="mt-3 w-full text-xs text-[var(--text-muted)] hover:text-[var(--text)] text-center py-1">
                {t("common.close","Fechar")}
              </button>
            </div>
          )}
        </div>
        }
      />

      {/* Stat tiles */}
      {STAT_KEYS.some((k) => cfg.visible[k]) && (
        <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
          {cfg.visible.stat_alerts && (
            <StatCard label={t("noc.statLabels.activeAlerts","Alertas ativos")} value={alerts.length}
              color={alerts.length > 0 ? "var(--yellow)" : "var(--green)"} />
          )}
          {cfg.visible.stat_critical && (
            <StatCard label={t("noc.statLabels.critical","Críticos")} value={criticalCount}
              color={criticalCount > 0 ? "var(--red)" : "var(--text-muted)"} />
          )}
          {cfg.visible.stat_degraded && (
            <StatCard label={t("noc.statLabels.degraded","Degradados")} value={degradedCount}
              color={degradedCount > 0 ? "var(--yellow)" : "var(--text-muted)"} />
          )}
          {cfg.visible.stat_sources && (
            <StatCard label={t("noc.statLabels.activeSources","Fontes ativas")} value={`${sourcesOk}/${sources.length}`}
              color="var(--text-muted)" />
          )}
        </div>
      )}

      {/* Setup wizard — shows until completed */}
      {!loading && <SetupWizard tenantId={tenantId} hasSources={sources.length > 0} />}

      {/* Ordered panels */}
      {cfg.order.map((key) => renderPanel(key))}

      {!anyVisible && (
        <div className="text-center py-16 text-[var(--text-muted)] text-sm">
          {t("noc.noVisibleWidgets","Nenhum widget visível. Clique em Personalizar para reativar.")}
        </div>
      )}
    </div>
  );
}

function StatCard({ label, value, color }: { label: string; value: number | string; color: string }) {
  return (
    <div style={{
      background: "var(--card-gradient)",
      border: "1px solid var(--border)",
      borderRadius: "var(--radius-lg)",
      padding: "16px",
      borderTop: `2px solid ${color}`,
      paddingTop: "14px",
    }}>
      <div className="metric-number" style={{ color }}>{value}</div>
      <div style={{ fontSize: 11, color: "var(--text-muted)", marginTop: 6, fontWeight: 500, letterSpacing: "0.04em", textTransform: "uppercase" }}>{label}</div>
    </div>
  );
}
