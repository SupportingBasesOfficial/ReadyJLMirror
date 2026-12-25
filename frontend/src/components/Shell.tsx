import { useEffect } from "react";
import { useLocation, useNavigate } from "react-router-dom";
import { ErrorBoundary } from "@/components/ErrorBoundary";
import { useSession } from "@/hooks/useSession";
import { useQuery } from "@tanstack/react-query";
import { Button } from "@/components/ui/button";
import { FullPageSpinner } from "@/components/ui/spinner";
import {
  LayoutDashboard, Bell, Siren, Shield,
  GitMerge, Clock, Zap, BarChart2,
  Brain, DollarSign, Activity, Package,
  Webhook, Server, Wrench, Settings2,
  MessageSquare, PhoneCall, Users, UserPlus, KeyRound,
  ScrollText, BookOpen, ChevronLeft, ChevronRight,
  ChevronDown, LogOut, Building2, ShieldCheck, Network, Radio, CalendarClock,
  LayoutGrid, Globe, Bug, TrendingUp, GitCompare, GitBranch, ToggleLeft, Gauge, ShieldAlert, FileText, HardDrive, ArrowLeftRight, Terminal, Hash, PackageCheck, ShoppingBag,
} from "lucide-react";
import { api, logout } from "@/api/client";
import { ImpersonationBanner } from "@/components/ImpersonationBanner";
const AlertsPage = lazy(() => import("@/pages/AlertsPage").then(m => ({ default: m.AlertsPage })));
const MonitoringPage = lazy(() => import("@/pages/MonitoringPage").then(m => ({ default: m.MonitoringPage })));
const InventoryPage = lazy(() => import("@/pages/InventoryPage").then(m => ({ default: m.InventoryPage })));
const NOCDashboard = lazy(() => import("@/pages/NOCDashboard").then(m => ({ default: m.NOCDashboard })));
const AIOpsPage = lazy(() => import("@/pages/AIOpsPage").then(m => ({ default: m.AIOpsPage })));
const FinOpsPage = lazy(() => import("@/pages/FinOpsPage").then(m => ({ default: m.FinOpsPage })));
const ExecutiveDashboardPage = lazy(() => import("@/pages/ExecutiveDashboardPage").then(m => ({ default: m.ExecutiveDashboardPage })));
const PlatformPage = lazy(() => import("@/pages/PlatformPage").then(m => ({ default: m.PlatformPage })));
const AuditPage = lazy(() => import("@/pages/AuditPage").then(m => ({ default: m.AuditPage })));
const AlertPoliciesPage = lazy(() => import("@/pages/AlertPoliciesPage").then(m => ({ default: m.AlertPoliciesPage })));
const TeamPage = lazy(() => import("@/pages/TeamPage").then(m => ({ default: m.TeamPage })));
const MaintenancePage = lazy(() => import("@/pages/MaintenancePage").then(m => ({ default: m.MaintenancePage })));
const NotificationChannelsPage = lazy(() => import("@/pages/NotificationChannelsPage").then(m => ({ default: m.NotificationChannelsPage })));
const EscalationPage = lazy(() => import("@/pages/EscalationPage").then(m => ({ default: m.EscalationPage })));
const SyntheticPage = lazy(() => import("@/pages/SyntheticPage").then(m => ({ default: m.SyntheticPage })));
const OncallPage = lazy(() => import("@/pages/OncallPage").then(m => ({ default: m.OncallPage })));
const CustomDashboardPage = lazy(() => import("@/pages/CustomDashboardPage").then(m => ({ default: m.CustomDashboardPage })));
const OnboardingPage = lazy(() => import("@/pages/OnboardingPage").then(m => ({ default: m.OnboardingPage })));
const ApiKeysPage = lazy(() => import("@/pages/ApiKeysPage").then(m => ({ default: m.ApiKeysPage })));
const ITSMPage = lazy(() => import("@/pages/ITSMPage").then(m => ({ default: m.ITSMPage })));
const IncidentResponsePage = lazy(() => import("@/pages/IncidentResponsePage").then(m => ({ default: m.IncidentResponsePage })));
const SLAPage = lazy(() => import("@/pages/SLAPage").then(m => ({ default: m.SLAPage })));
const AutomationPage = lazy(() => import("@/pages/AutomationPage").then(m => ({ default: m.AutomationPage })));
const ReportsPage = lazy(() => import("@/pages/ReportsPage").then(m => ({ default: m.ReportsPage })));
const AlertmanagerPage = lazy(() => import("@/pages/AlertmanagerPage").then(m => ({ default: m.AlertmanagerPage })));
const InfraPage = lazy(() => import("@/pages/InfraPage").then(m => ({ default: m.InfraPage })));
const KnowledgeBasePage = lazy(() => import("@/pages/KnowledgeBasePage").then(m => ({ default: m.KnowledgeBasePage })));
const IncidentsPage = lazy(() => import("@/pages/IncidentsPage").then(m => ({ default: m.IncidentsPage })));
const MSPOverviewPage = lazy(() => import("@/pages/MSPOverviewPage").then(m => ({ default: m.MSPOverviewPage })));
const UsersAdminPage = lazy(() => import("@/pages/UsersAdminPage").then(m => ({ default: m.UsersAdminPage })));
const TeiaPage = lazy(() => import("@/pages/TeiaPage").then(m => ({ default: m.TeiaPage })));
const StatusPageAdminPage = lazy(() => import("@/pages/StatusPageAdminPage").then(m => ({ default: m.StatusPageAdminPage })));
const BugReportsPage = lazy(() => import("@/pages/BugReportsPage").then(m => ({ default: m.BugReportsPage })));
const ClientCompaniesPage = lazy(() => import("@/pages/ClientCompaniesPage").then(m => ({ default: m.ClientCompaniesPage })));
const PermissionCatalogPage = lazy(() => import("@/pages/PermissionCatalogPage").then(m => ({ default: m.PermissionCatalogPage })));
const AccountSecurityPage = lazy(() => import("@/pages/AccountSecurityPage").then(m => ({ default: m.AccountSecurityPage })));
const ConfigDriftPage = lazy(() => import("@/pages/ConfigDriftPage").then(m => ({ default: m.ConfigDriftPage })));
const FeatureFlagsPage = lazy(() => import("@/pages/FeatureFlagsPage").then(m => ({ default: m.FeatureFlagsPage })));
const TenantSettingsPage = lazy(() => import("@/pages/TenantSettingsPage").then(m => ({ default: m.TenantSettingsPage })));
const APMPage = lazy(() => import("@/pages/APMPage").then(m => ({ default: m.APMPage })));
const SecurityAuditPage = lazy(() => import("@/pages/SecurityAuditPage").then(m => ({ default: m.SecurityAuditPage })));
const LogsPage = lazy(() => import("@/pages/LogsPage").then(m => ({ default: m.LogsPage })));
const WebhooksPage = lazy(() => import("@/pages/WebhooksPage").then(m => ({ default: m.WebhooksPage })));
const ContractsPage = lazy(() => import("@/pages/ContractsPage").then(m => ({ default: m.ContractsPage })));
const CapacityPage = lazy(() => import("@/pages/CapacityPage").then(m => ({ default: m.CapacityPage })));
const BackupPage = lazy(() => import("@/pages/BackupPage").then(m => ({ default: m.BackupPage })));
const FirewallPage = lazy(() => import("@/pages/FirewallPage").then(m => ({ default: m.FirewallPage })));
const K8sPage = lazy(() => import("@/pages/K8sPage").then(m => ({ default: m.K8sPage })));
const CorrelationPage = lazy(() => import("@/pages/CorrelationPage").then(m => ({ default: m.CorrelationPage })));
const DiscoveryPage = lazy(() => import("@/pages/DiscoveryPage").then(m => ({ default: m.DiscoveryPage })));
const DataTransferPage = lazy(() => import("@/pages/DataTransferPage").then(m => ({ default: m.DataTransferPage })));
const SqlConsolePage = lazy(() => import("@/pages/SqlConsolePage").then(m => ({ default: m.SqlConsolePage })));
const ChatOpsPage = lazy(() => import("@/pages/ChatOpsPage").then(m => ({ default: m.ChatOpsPage })));
const PatchesPage = lazy(() => import("@/pages/PatchesPage").then(m => ({ default: m.PatchesPage })));
const AssetsPage = lazy(() => import("@/pages/AssetsPage").then(m => ({ default: m.AssetsPage })));
const WorkflowsPage = lazy(() => import("@/pages/WorkflowsPage").then(m => ({ default: m.WorkflowsPage })));
const MarketplacePage = lazy(() => import("@/pages/MarketplacePage").then(m => ({ default: m.MarketplacePage })));
const ClientPortalPage = lazy(() => import("@/pages/ClientPortalPage").then(m => ({ default: m.ClientPortalPage })));
const HelpDeskPage = lazy(() => import("@/pages/HelpDeskPage").then(m => ({ default: m.HelpDeskPage })));
const BillingPage = lazy(() => import("@/pages/BillingPage").then(m => ({ default: m.BillingPage })));
import { useBranding } from "@/hooks/useBranding";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState, useRef, lazy, Suspense } from "react";
import { BugReportButton } from "@/components/BugReportButton";
import { PageInfoButton } from "@/components/PageInfoButton";
import { LanguageToggle } from "@/components/LanguageToggle";
import { useTranslation } from "react-i18next";

const VIEW_TO_PATH: Record<string, string> = {
  noc: "/",
  alerts: "/alerts",
  incidents: "/incidents",
  policies: "/policies",
  changes: "/changes",
  "incident-response": "/incident-response",
  sla: "/sla",
  automation: "/automation",
  reports: "/reports",
  aiops: "/aiops",
  finops: "/finops",
  executive: "/executive",
  monitoring: "/monitoring",
  inventory: "/inventory",
  alertmanager: "/alertmanager",
  infra: "/infra",
  maintenance: "/maintenance",
  platform: "/platform",
  channels: "/channels",
  escalation: "/escalation",
  team: "/team",
  apikeys: "/api-keys",
  audit: "/audit",
  msp: "/msp",
  kb: "/kb",
  teia: "/teia",
  bugs: "/admin/bugs",
  companies: "/companies",
  users: "/admin/users",
  "platform-admin": "/platform-admin",
  permissions: "/permissions",
  synthetic: "/synthetic",
  oncall: "/oncall",
  custom_dashboard: "/dashboard",
  status_page: "/status-page-admin",
  "account-security": "/account/security",
  "config-drift": "/config-drift",
  "feature-flags": "/feature-flags",
  "tenant-settings": "/settings/tenant",
  apm: "/apm",
  "security-audit": "/security-audit",
  "client-portal": "/portal",
  helpdesk: "/helpdesk",
  billing: "/billing",
  logs: "/logs",
  webhooks: "/webhooks",
  contracts: "/contracts",
  capacity: "/capacity",
  backup: "/backup",
  firewall: "/firewall",
  k8s: "/k8s",
  correlation: "/correlation",
  discovery: "/discovery",
  data_transfer: "/data-transfer",
  sql_console: "/sql-console",
  chatops: "/chatops",
  patches: "/patches",
  assets: "/assets",
  workflows: "/workflows",
  marketplace: "/marketplace",
};

const PATH_TO_VIEW = Object.fromEntries(
  Object.entries(VIEW_TO_PATH).map(([v, p]) => [p, v])
);

type View = keyof typeof VIEW_TO_PATH;

function currentViewFromPath(pathname: string): View {
  return (PATH_TO_VIEW[pathname] ?? "noc") as View;
}

export function Shell() {
  const { t } = useTranslation();
  const { data: session, isLoading } = useSession();
  const qc = useQueryClient();
  const location = useLocation();
  const navigate = useNavigate();

  const [collapsed, setCollapsed] = useState<boolean>(() => {
    try {
      const v = localStorage.getItem("jlm_sidebar_collapsed");
      return v === null ? true : v === "1";
    } catch { return true; }
  });

  const [collapsedGroups, setCollapsedGroups] = useState<Set<string>>(() => {
    try {
      const stored = localStorage.getItem("jlm_collapsed_groups");
      return stored ? new Set(JSON.parse(stored)) : new Set<string>();
    } catch { return new Set<string>(); }
  });

  const [sessionExpired, setSessionExpired] = useState<boolean>(false);
  const [tenantDropdownOpen, setTenantDropdownOpen] = useState(false);
  const tenantDropdownRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!tenantDropdownOpen) return;
    const closeOnOutside = (e: MouseEvent) => {
      if (tenantDropdownRef.current && !tenantDropdownRef.current.contains(e.target as Node))
        setTenantDropdownOpen(false);
    };
    document.addEventListener("mousedown", closeOnOutside);
    return () => document.removeEventListener("mousedown", closeOnOutside);
  }, [tenantDropdownOpen]);

  useEffect(() => {
    const handler = () => setSessionExpired(true);
    window.addEventListener("jlm:session-expired", handler);
    return () => window.removeEventListener("jlm:session-expired", handler);
  }, []);

  const selectTenant = useMutation({
    mutationFn: (tenant_id: string) =>
      api.post("/api/tenant/select", { tenant_id }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["session"] }),
  });

  const handleSelectTenant = (tenant_id: string) => {
    selectTenant.mutate(tenant_id);
    navigate("/");
  };

  const { data: mspData } = useQuery<{ clients: { tenant_id: string }[] }>({
    queryKey: ["msp-clients-check", session?.tenant_id],
    queryFn: () => api.get<{ clients: { tenant_id: string }[] }>("/api/v1/msp/clients"),
    enabled: session?.state === "ready",
    staleTime: 60_000,
  });
  const hasMSPClients = (mspData?.clients?.length ?? 0) > 0;

  const { data: avatarData } = useQuery<{ data_url: string | null }>({
    queryKey: ["my-avatar"],
    queryFn: () => api.get<{ data_url: string | null }>("/api/v1/account/avatar"),
    enabled: session?.state === "ready",
    staleTime: 300_000,
  });
  const avatarUrl = avatarData?.data_url ?? null;

  const { data: activeAlertCount } = useQuery({
    queryKey: ["nav-badge-alerts", session?.tenant_id],
    queryFn: () => api.get<unknown[]>("/api/v1/alerting/alerts?lifecycle_state=active"),
    refetchInterval: 30_000,
    enabled: session?.state === "ready",
    select: (d) => (Array.isArray(d) ? d.length : 0),
  });

  const { data: openIncidentCount } = useQuery({
    queryKey: ["nav-badge-incidents", session?.tenant_id],
    queryFn: () => api.get<unknown[]>("/api/v1/alerting/incidents?state=open"),
    refetchInterval: 60_000,
    enabled: session?.state === "ready",
    select: (d) => (Array.isArray(d) ? d.length : 0),
  });

  const { data: openChangesCount } = useQuery({
    queryKey: ["nav-badge-changes", session?.tenant_id],
    queryFn: () => api.get<{ state?: string }[]>("/api/v1/itsm/changes"),
    refetchInterval: 60_000,
    enabled: session?.state === "ready",
    select: (d) => (Array.isArray(d) ? d.filter((c) => c.state && ["draft", "review", "approved"].includes(c.state)).length : 0),
  });

  const { data: slaBreachCount } = useQuery({
    queryKey: ["nav-badge-sla", session?.tenant_id],
    queryFn: () => api.get<unknown[]>("/api/v1/sla/breaches"),
    refetchInterval: 60_000,
    enabled: session?.state === "ready",
    select: (d) => (Array.isArray(d) ? d.length : 0),
  });

  const { data: unavailableSourceCount } = useQuery({
    queryKey: ["nav-badge-monitoring", session?.tenant_id],
    queryFn: () => api.get<{ operational_evidence_state?: string }[]>("/api/v1/monitoring/sources"),
    refetchInterval: 60_000,
    enabled: session?.state === "ready",
    select: (d) => (Array.isArray(d) ? d.filter((s) => s.operational_evidence_state && !["current"].includes(s.operational_evidence_state)).length : 0),
  });

  const { data: activeMaintenanceCount } = useQuery({
    queryKey: ["nav-badge-maintenance", session?.tenant_id],
    queryFn: () => api.get<{ starts_at: string; ends_at: string }[]>(`/api/v1/maintenance/windows?tenant_id=${session?.tenant_id}`),
    refetchInterval: 60_000,
    enabled: session?.state === "ready",
    select: (d) => {
      const now = Date.now();
      return Array.isArray(d) ? d.filter((w) => new Date(w.starts_at).getTime() <= now && new Date(w.ends_at).getTime() >= now).length : 0;
    },
  });

  const { data: failedNotificationCount } = useQuery({
    queryKey: ["nav-badge-channels", session?.tenant_id],
    queryFn: () => api.get<{ current_state?: string }[]>("/api/v1/alerting/notifications"),
    refetchInterval: 60_000,
    enabled: session?.state === "ready",
    select: (d) => (Array.isArray(d) ? d.filter((n) => n.current_state === "failed" || n.current_state === "permanently_failed").length : 0),
  });

  const { data: criticalAlertCount } = useQuery({
    queryKey: ["nav-badge-critical", session?.tenant_id],
    queryFn: () => api.get<unknown[]>("/api/v1/alerting/alerts?lifecycle_state=active&severity=critical"),
    refetchInterval: 30_000,
    enabled: session?.state === "ready",
    select: (d) => (Array.isArray(d) ? d.length : 0),
  });

  const { data: featureFlags } = useQuery<{ flag_key: string; enabled: boolean }[]>({
    queryKey: ["feature-flags", session?.tenant_id],
    queryFn: () => api.get<{ flag_key: string; enabled: boolean }[]>("/api/v1/feature-flags"),
    enabled: session?.state === "ready",
    staleTime: 300_000,
  });
  const flagEnabled = (key: string): boolean => {
    if (!featureFlags) return true; // optimistic: show while loading
    const flag = featureFlags.find((f) => f.flag_key === key);
    return flag === undefined ? true : flag.enabled; // missing flag = enabled
  };

  // Restore last visited path per tenant on first load
  useEffect(() => {
    if (session?.state !== "ready") return;
    const stored = (() => {
      try { return localStorage.getItem(`jlm_last_path_${session.tenant_id}`) ?? null; } catch { return null; }
    })();
    if (stored && location.pathname === "/" && stored !== "/") {
      navigate(stored, { replace: true });
    }
  }, [session?.state === "ready" ? session.tenant_id : null]); // eslint-disable-line

  const view = currentViewFromPath(location.pathname);
  const s = session;
  const branding = useBranding(s?.state === "ready" ? s.tenant_id : null);

  const goTo = (v: View) => {
    const path = VIEW_TO_PATH[v] ?? "/";
    navigate(path);
    try { localStorage.setItem(`jlm_last_path_${s?.tenant_id}`, path); } catch { /* */ }
  };

  if (isLoading) return <FullPageSpinner />;

  if (!s || s.state === "unavailable") {
    return (
      <div className="flex items-center justify-center min-h-screen">
        <div className="text-[var(--text-muted)] text-sm">{t("common.serviceUnavailable")}</div>
      </div>
    );
  }

  if (s.state === "unauthenticated") {
    // Hard redirect para o BFF iniciar o fluxo OIDC com o Keycloak.
    // <Navigate> do React Router faz navegação SPA (History API) que não
    // dispara um GET ao servidor — o BFF nunca vê a requisição e o fluxo
    // nunca começa, resultando em tela preta em loop.
    window.location.replace("/auth/login");
    return <FullPageSpinner />;
  }

  if (s.state === "forbidden") {
    return (
      <div className="flex items-center justify-center min-h-screen">
        <div className="bg-[var(--surface)] border border-[var(--border)] rounded-xl p-10 min-w-[320px] text-center">
          <p className="text-[var(--red)] mb-4">{t("auth.accessDenied")}</p>
          <Button variant="secondary" onClick={() => logout()}>{t("common.signOut")}</Button>
        </div>
      </div>
    );
  }

  if (s.state === "needs_tenant") {
    const memberships = s.memberships ?? [];
    if (memberships.length === 0) {
      return <OnboardingPage principalId={s.principal_id!} />;
    }

    const roleIcon = (role?: string) => {
      if (!role) return Building2;
      if (role === "platform") return ShieldCheck;
      if (role.includes("msp")) return Network;
      if (role.includes("admin")) return Shield;
      return Building2;
    };

    const roleLabel = (role?: string) => {
      if (!role) return "membro";
      const map: Record<string, string> = {
        platform: "Plataforma",
        msp_admin: "MSP Admin",
        msp_operator: "MSP Operador",
        tenant_admin: "Admin",
        operator: "Operador",
        viewer: "Visualizador",
      };
      return map[role] ?? role;
    };

    const envFromId = (id: string) => {
      if (id.includes("dev") || id.includes("test") || id.includes("ci")) return "dev";
      if (id.includes("staging") || id.includes("hml")) return "hml";
      return "prod";
    };

    const envColor: Record<string, string> = {
      dev:  "#FBBF24",
      hml:  "#60A5FA",
      prod: "#4ADE80",
    };

    const pendingId = selectTenant.isPending ? (selectTenant.variables as string | undefined) : undefined;

    return (
      <div style={{
        minHeight: "100vh",
        display: "flex",
        alignItems: "center",
        justifyContent: "center",
        background: "var(--bg)",
        padding: "24px 16px",
        position: "relative",
        overflow: "hidden",
      }}>
        {/* Grid */}
        <div style={{
          position: "fixed", inset: 0, opacity: 0.025, pointerEvents: "none",
          backgroundImage: "linear-gradient(#1BA898 1px, transparent 1px), linear-gradient(90deg, #1BA898 1px, transparent 1px)",
          backgroundSize: "44px 44px",
        }} />
        {/* Glow */}
        <div style={{
          position: "fixed", inset: 0, pointerEvents: "none",
          background: "radial-gradient(ellipse 60% 70% at 50% 40%, rgba(27,168,152,0.07) 0%, transparent 70%)",
        }} />

        <div style={{
          position: "relative", zIndex: 1,
          width: "100%", maxWidth: 440,
          background: "var(--surface)",
          border: "1px solid var(--border)",
          borderRadius: 16,
          padding: "36px 32px",
          boxShadow: "0 8px 40px rgba(0,0,0,0.6)",
        }}>
          {/* Logo */}
          <div style={{ display: "flex", alignItems: "center", gap: 12, marginBottom: 28, justifyContent: "center" }}>
            <svg viewBox="0 0 100 100" width="36" height="36" style={{ borderRadius: 9, flexShrink: 0 }}>
              <rect width="100" height="100" rx="22" fill="#1b3f82"/>
              <line x1="16" y1="24" x2="44" y2="24" stroke="white" strokeWidth="8.5" strokeLinecap="round"/>
              <path d="M 35,24 L 35,66 Q 35,80 23,80 Q 11,80 11,67" stroke="white" strokeWidth="8.5" strokeLinecap="round" fill="none"/>
              <polyline points="55,24 55,78 83,78" stroke="white" strokeWidth="8.5" strokeLinecap="round" fill="none"/>
            </svg>
            <div style={{ lineHeight: 1 }}>
              <div style={{ fontSize: 18, fontWeight: 700, color: "var(--brand)", letterSpacing: "-0.3px" }}>Argos</div>
              <div style={{ fontSize: 9, color: "var(--text-dim)", letterSpacing: "0.12em", marginTop: 3, textTransform: "uppercase" }}>JL Informática</div>
            </div>
          </div>

          {/* Greeting */}
          {s.display_name && (
            <div style={{ textAlign: "center", marginBottom: 20 }}>
              <div style={{ fontSize: 15, fontWeight: 600, color: "var(--text)" }}>Olá, {s.display_name.split(" ")[0]}</div>
              {s.email && <div style={{ fontSize: 12, color: "var(--text-muted)", marginTop: 3 }}>{s.email}</div>}
            </div>
          )}

          <div style={{ textAlign: "center", marginBottom: 20 }}>
            <div style={{
              fontSize: 13, fontWeight: 600, color: "var(--text)",
              marginBottom: 4,
            }}>
              {memberships.length === 1 ? "1 workspace disponível" : `${memberships.length} workspaces disponíveis`}
            </div>
            <div style={{ fontSize: 12, color: "var(--text-muted)" }}>
              Selecione o ambiente que deseja acessar
            </div>
          </div>

          <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
            {memberships.map((m) => {
              const Icon = roleIcon(m.role);
              const env = envFromId(m.tenant_id);
              const isLoading = pendingId === m.tenant_id;
              const envLabel: Record<string, string> = { dev: "Desenvolvimento", hml: "Homologação", prod: "Produção" };
              return (
                <button
                  key={m.tenant_id}
                  onClick={() => selectTenant.mutate(m.tenant_id)}
                  disabled={selectTenant.isPending}
                  style={{
                    width: "100%",
                    display: "flex",
                    alignItems: "center",
                    gap: 12,
                    padding: "13px 14px",
                    borderRadius: 10,
                    background: "var(--surface-2)",
                    border: `1px solid ${isLoading ? "var(--brand)" : "var(--border)"}`,
                    cursor: selectTenant.isPending ? "wait" : "pointer",
                    textAlign: "left",
                    transition: "border-color 0.15s, background 0.15s",
                    opacity: selectTenant.isPending && !isLoading ? 0.5 : 1,
                  }}
                  onMouseEnter={(e) => {
                    if (!selectTenant.isPending) {
                      (e.currentTarget as HTMLButtonElement).style.borderColor = "var(--brand)";
                      (e.currentTarget as HTMLButtonElement).style.background = "var(--surface-hover, var(--surface-2))";
                    }
                  }}
                  onMouseLeave={(e) => {
                    if (!isLoading) (e.currentTarget as HTMLButtonElement).style.borderColor = "var(--border)";
                    (e.currentTarget as HTMLButtonElement).style.background = "var(--surface-2)";
                  }}
                >
                  {/* Env color stripe */}
                  <div style={{
                    width: 3, height: 36, borderRadius: 2, flexShrink: 0,
                    background: envColor[env], opacity: 0.8,
                  }} />

                  {/* Icon */}
                  <div style={{
                    width: 34, height: 34, borderRadius: 8, flexShrink: 0,
                    background: "var(--border)", display: "flex", alignItems: "center", justifyContent: "center",
                  }}>
                    <Icon size={15} color="var(--brand)" />
                  </div>

                  {/* Text */}
                  <div style={{ flex: 1, minWidth: 0 }}>
                    <div style={{ fontSize: 13, fontWeight: 600, color: "var(--text)", whiteSpace: "nowrap", overflow: "hidden", textOverflow: "ellipsis" }}>
                      {m.display_name ?? m.tenant_id}
                    </div>
                    <div style={{ fontSize: 11, color: "var(--text-muted)", marginTop: 2 }}>
                      {envLabel[env]} · {roleLabel(m.role)}
                    </div>
                  </div>

                  {/* Right side */}
                  <div style={{ display: "flex", alignItems: "center", gap: 8, flexShrink: 0 }}>
                    {isLoading ? (
                      <div style={{
                        width: 14, height: 14, border: "2px solid var(--border)",
                        borderTopColor: "var(--brand)", borderRadius: "50%",
                        animation: "spin 0.7s linear infinite",
                      }} />
                    ) : (
                      <span style={{
                        fontSize: 10, fontWeight: 700,
                        color: envColor[env],
                        background: `${envColor[env]}18`,
                        borderRadius: 4, padding: "3px 7px",
                        letterSpacing: "0.08em", textTransform: "uppercase",
                      }}>
                        {env}
                      </span>
                    )}
                    <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="var(--text-dim)" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                      <polyline points="9 18 15 12 9 6" />
                    </svg>
                  </div>
                </button>
              );
            })}
          </div>

          <div style={{ marginTop: 24, textAlign: "center" }}>
            <button
              onClick={() => logout()}
              style={{ fontSize: 12, color: "var(--text-dim)", background: "none", border: "none", cursor: "pointer" }}
              onMouseEnter={(e) => ((e.target as HTMLButtonElement).style.color = "var(--text-muted)")}
              onMouseLeave={(e) => ((e.target as HTMLButtonElement).style.color = "var(--text-dim)")}
            >
              Sair da conta
            </button>
          </div>
        </div>

        <style>{`@keyframes spin { to { transform: rotate(360deg); } }`}</style>
      </div>
    );
  }

  // state === "ready"
  const perms = s.permissions ?? [];
  const has = (p: string) => perms.includes(p);

  type NavItem = { id: View; label: string; icon: React.ElementType; description?: string };
  type NavGroup = { label: string; items: NavItem[] };

  const badgeCount: Partial<Record<View, number>> = {
    alerts: activeAlertCount ?? 0,
    incidents: openIncidentCount ?? 0,
    changes: openChangesCount ?? 0,
    sla: slaBreachCount ?? 0,
    monitoring: unavailableSourceCount ?? 0,
    maintenance: activeMaintenanceCount ?? 0,
    channels: failedNotificationCount ?? 0,
  };

  const navGroups: NavGroup[] = [
    {
      label: "Operações",
      items: [
        { id: "noc", label: t("nav.noc"), icon: LayoutDashboard, description: "Painel em tempo real" },
        { id: "custom_dashboard" as View, label: t("nav.custom_dashboard"), icon: LayoutGrid, description: "Dashboard personalizado com widgets" },
        { id: "alerts", label: t("nav.alerts"), icon: Bell, description: "Alertas ativos" },
        { id: "incidents", label: t("nav.incidents"), icon: Siren, description: "Gestão de incidentes" },
        { id: "policies", label: t("nav.policies"), icon: Shield, description: "Regras de alerta" },
        { id: "correlation" as View, label: t("nav.correlation", "Correlação"), icon: GitMerge, description: "Agrupamento e correlação de alertas" },
        ...(has("tenant:admin") && flagEnabled("module_executive") ? [
          { id: "executive" as View, label: t("nav.executive"), icon: TrendingUp, description: "KPIs executivos da plataforma" },
        ] : []),
      ],
    },
    ...(has("monitoring:operate") ? [{
      label: "ITSM",
      items: [
        { id: "changes" as View, label: t("nav.changes"), icon: GitMerge, description: "Controle de mudanças" },
        { id: "helpdesk" as View, label: t("nav.helpdesk", "Helpdesk"), icon: Wrench, description: "Chamados de suporte com SLA" },
        { id: "incident-response" as View, label: t("nav.incident_response", "Resposta a Incidentes"), icon: ShieldCheck, description: "Políticas de resposta automática" },
        ...(flagEnabled("module_sla") ? [{ id: "sla" as View, label: t("nav.sla"), icon: Clock, description: "Níveis de serviço" }] : []),
        ...(flagEnabled("module_automation") ? [{ id: "automation" as View, label: t("nav.automation"), icon: Zap, description: "Scripts e tarefas" }] : []),
        ...(flagEnabled("module_reports") ? [{ id: "reports" as View, label: t("nav.reports"), icon: BarChart2, description: "Relatórios periódicos" }] : []),
      ],
    }] : []),
    {
      label: "Inteligência",
      items: [
        ...(flagEnabled("module_aiops") ? [{ id: "aiops" as View, label: t("nav.aiops"), icon: Brain, description: "Correlação por IA" }] : []),
        ...(flagEnabled("module_finops") ? [{ id: "finops" as View, label: t("nav.finops"), icon: DollarSign, description: "Custos de infra" }] : []),
        { id: "apm" as View, label: t("nav.apm"), icon: Gauge, description: "Latência e erros de API" },
        { id: "logs" as View, label: t("nav.logs", "Logs"), icon: FileText, description: "Ingestão e busca de logs" },
        { id: "security-audit" as View, label: t("nav.security_audit", "Auditoria de Segurança"), icon: ShieldAlert, description: "Regras e findings de segurança" },
      ],
    },
    {
      label: "Integrações",
      items: [
        { id: "monitoring" as View, label: t("nav.monitoring"), icon: Activity, description: "Fontes e integrações" },
        { id: "inventory" as View, label: t("nav.inventory"), icon: Package, description: "Hosts e ativos" },
        { id: "teia" as View, label: t("nav.teia"), icon: Network, description: "Mapa relacional do tenant" },
        ...(flagEnabled("module_synthetic") ? [{ id: "synthetic" as View, label: t("nav.synthetic"), icon: Radio, description: "Checks HTTP periódicos" }] : []),
        ...(has("monitoring:operate") ? [{ id: "alertmanager" as View, label: t("nav.alertmanager"), icon: Webhook, description: "Regras Prometheus" }] : []),
        ...(has("monitoring:operate") ? [{ id: "webhooks" as View, label: t("nav.webhooks", "Webhooks"), icon: Webhook, description: "Webhooks de saída HMAC-SHA256" }] : []),
      ],
    },
    {
      label: "Infraestrutura",
      items: [
        ...(has("monitoring:operate") ? [
          { id: "infra" as View, label: t("nav.infra"), icon: Server, description: "Servidores e redes" },
          ...(flagEnabled("module_maintenance") ? [{ id: "maintenance" as View, label: t("nav.maintenance"), icon: Wrench, description: "Janelas de manutenção" }] : []),
        ] : []),
        { id: "platform" as View, label: t("nav.platform"), icon: Settings2, description: "Configurações gerais" },
        ...(flagEnabled("module_drift") ? [{ id: "config-drift" as View, label: t("nav.config_drift"), icon: GitCompare, description: "Desvio de configuração" }] : []),
        { id: "capacity" as View, label: t("nav.capacity", "Capacidade"), icon: Gauge, description: "Utilização, thresholds e forecast" },
        ...(has("monitoring:operate") ? [{ id: "backup" as View, label: t("nav.backup", "Backup"), icon: HardDrive, description: "Jobs de backup e snapshots" }] : []),
        ...(has("monitoring:operate") ? [{ id: "firewall" as View, label: t("nav.firewall", "Firewall"), icon: ShieldCheck, description: "Regras, deploy SSH e versionamento" }] : []),
        ...(has("monitoring:operate") ? [{ id: "k8s" as View, label: t("nav.k8s", "Kubernetes"), icon: Network, description: "Clusters, recursos e sync" }] : []),
        ...(has("monitoring:operate") ? [{ id: "discovery" as View, label: t("nav.discovery", "Discovery"), icon: Radio, description: "Auto-discovery SNMP e ping" }] : []),
        { id: "data_transfer" as View, label: t("nav.data_transfer", "Transferência de Dados"), icon: ArrowLeftRight, description: "Export, import e templates CSV/XLSX/JSON" },
        { id: "patches" as View, label: t("nav.patches", "Patches"), icon: PackageCheck, description: "Gestão de patches: scan, aprovação, instalação" },
        { id: "assets" as View, label: t("nav.assets", "Ativos"), icon: Package, description: "Inventário de hardware, software e licenças" },
        { id: "workflows" as View, label: t("nav.workflows", "Workflows"), icon: GitBranch, description: "Fluxos sequenciais com aprovação por etapa" },
        { id: "marketplace" as View, label: t("nav.marketplace", "Marketplace"), icon: ShoppingBag, description: "Catálogo de integrações — instale conectores para Slack, Jira, PagerDuty e mais" },
        { id: "status_page" as View, label: t("nav.status_page"), icon: Globe, description: "Status público do tenant" },
      ],
    },
    ...(has("monitoring:operate") ? [{
      label: "Notificações",
      items: [
        { id: "channels" as View, label: t("nav.channels"), icon: MessageSquare, description: "Canais de notificação" },
        { id: "escalation" as View, label: t("nav.escalation"), icon: PhoneCall, description: "Políticas de escalonamento" },
        ...(flagEnabled("module_oncall") ? [{ id: "oncall" as View, label: t("nav.oncall"), icon: CalendarClock, description: "Escalas de on-call" }] : []),
        { id: "chatops" as View, label: t("nav.chatops", "ChatOps"), icon: Hash, description: "Slack/Teams — workspaces, canais e comandos" },
      ],
    }] : []),
    ...((has("tenant:admin") || has("audit:read")) ? [{
      label: "Equipe & Acesso",
      items: [
        ...(has("tenant:admin") ? [
          { id: "users" as View, label: t("nav.users"), icon: UserPlus, description: "Convidar e gerir usuários" },
          { id: "team" as View, label: t("nav.team"), icon: Users, description: "Membros e funções" },
          { id: "apikeys" as View, label: t("nav.apikeys"), icon: KeyRound, description: "Chaves de integração" },
          { id: "bugs" as View, label: t("nav.bugs"), icon: Bug, description: "Bugs reportados pelos usuários" },
          { id: "billing" as View, label: t("nav.billing", "Faturamento"), icon: DollarSign, description: "Faturas e uso do período atual" },
          { id: "sql_console" as View, label: t("nav.sql_console", "SQL Console"), icon: Terminal, description: "Consultas ad-hoc — apenas SELECT" },
        ] : []),
        ...(has("audit:read") ? [{ id: "audit" as View, label: t("nav.audit"), icon: ScrollText, description: "Logs de auditoria" }] : []),
      ],
    }] : []),
    ...(hasMSPClients || has("tenant:admin") ? [{
      label: "MSP",
      items: [
        { id: "companies" as View, label: t("nav.companies"), icon: Building2, description: "Empresas e carteira de clientes" },
        ...(hasMSPClients ? [{ id: "msp" as View, label: t("nav.msp"), icon: Building2, description: "Clientes MSP" }] : []),
        ...(has("monitoring:operate") ? [{ id: "contracts" as View, label: t("nav.contracts", "Contratos"), icon: FileText, description: "Contratos, banco de horas e fechamento" }] : []),
        ...(flagEnabled("module_client_portal") ? [{ id: "client-portal" as View, label: t("nav.client_portal", "Portal do Cliente"), icon: Globe, description: "Visão simplificada para clientes finais" }] : []),
      ],
    }] : []),
    ...(has("tenant:admin") ? [{
      label: "Plataforma",
      items: [
        {
          id: "permissions" as View,
          label: t("nav.permissions", "Permissões"),
          icon: ScrollText,
          description: "Catálogo de acesso por papel",
        },
        {
          id: "feature-flags" as View,
          label: t("nav.feature_flags"),
          icon: ToggleLeft,
          description: "Módulos ativos do tenant",
        },
        {
          id: "tenant-settings" as View,
          label: t("nav.tenant_settings"),
          icon: Settings2,
          description: "SMTP, branding e configurações avançadas",
        },
      ],
    }] : []),
  ];

  const toggleCollapsed = () => {
    setCollapsed((v) => {
      const next = !v;
      try { localStorage.setItem("jlm_sidebar_collapsed", next ? "1" : "0"); } catch { /* */ }
      return next;
    });
  };

  const toggleGroup = (label: string) => {
    setCollapsedGroups((prev) => {
      const next = new Set(prev);
      if (next.has(label)) next.delete(label); else next.add(label);
      try { localStorage.setItem("jlm_collapsed_groups", JSON.stringify([...next])); } catch {}
      return next;
    });
  };

  const displayName = s.display_name ?? s.principal_id ?? "";
  const initials = displayName.split(" ").map((w: string) => w[0]).join("").slice(0, 2).toUpperCase();
  const currentLabel = navGroups.flatMap((g) => g.items).find((i) => i.id === view)?.label ?? "";

  return (
    <div className="flex min-h-screen bg-[var(--bg)]">
      <style>{`@media (max-width: 767px) { .jlm-desktop-only { display: none !important; } }`}</style>
      {sessionExpired && (
        <div
          style={{
            position: "fixed", inset: 0, zIndex: 9999,
            background: "rgba(0,0,0,0.55)",
            display: "flex", alignItems: "center", justifyContent: "center",
          }}
        >
          <div className="bg-[var(--surface)] border border-[var(--border)] rounded-xl p-10 min-w-[320px] max-w-md text-center shadow-2xl">
            <p className="text-sm font-medium mb-5" style={{ color: "var(--text)" }}>
              {t("common.sessionExpired")}
            </p>
            <Button onClick={() => logout()}>{t("common.loginAgain")}</Button>
          </div>
        </div>
      )}
      {/* Sidebar */}
      <aside
        style={{ width: collapsed ? 52 : 220, transition: "width 0.22s cubic-bezier(0.4,0,0.2,1)" }}
        className="flex-shrink-0 flex flex-col bg-[var(--surface)] border-r border-[var(--border)] h-screen sticky top-0 overflow-hidden z-20"
      >
        {/* Logo + collapse toggle */}
        <div className={[
          "flex items-center border-b border-[var(--border)] flex-shrink-0",
          collapsed ? "h-[52px] justify-center px-0" : "h-[52px] px-3 gap-2",
        ].join(" ")}>
          {collapsed ? (
            <button
              onClick={toggleCollapsed}
              title={t("sidebar.expandMenu")}
              className="flex flex-col items-center justify-center gap-0.5 rounded-lg hover:bg-[var(--surface-2)] transition-colors"
              style={{ background: "none", border: "none", cursor: "pointer", padding: "6px 4px", width: 44 }}
            >
              <svg viewBox="0 0 100 100" width={22} height={22} xmlns="http://www.w3.org/2000/svg" aria-hidden="true">
                <ellipse cx="50" cy="50" rx="17" ry="36" fill="#9FE1CB" transform="rotate(0 50 50)"/>
                <ellipse cx="50" cy="50" rx="17" ry="36" fill="#1BA898" transform="rotate(45 50 50)"/>
                <ellipse cx="50" cy="50" rx="17" ry="36" fill="#0D6258" transform="rotate(90 50 50)"/>
                <ellipse cx="50" cy="50" rx="17" ry="36" fill="#075044" transform="rotate(135 50 50)"/>
                <circle cx="50" cy="50" r="11" fill="#052A24"/>
              </svg>
              <ChevronRight size={10} style={{ color: "var(--text-muted)", opacity: 0.6 }} />
            </button>
          ) : (
            <>
              <svg viewBox="0 0 100 100" width={24} height={24} xmlns="http://www.w3.org/2000/svg" aria-hidden="true" style={{ flexShrink: 0 }}>
                <ellipse cx="50" cy="50" rx="17" ry="36" fill="#9FE1CB" transform="rotate(0 50 50)"/>
                <ellipse cx="50" cy="50" rx="17" ry="36" fill="#1BA898" transform="rotate(45 50 50)"/>
                <ellipse cx="50" cy="50" rx="17" ry="36" fill="#0D6258" transform="rotate(90 50 50)"/>
                <ellipse cx="50" cy="50" rx="17" ry="36" fill="#075044" transform="rotate(135 50 50)"/>
                <circle cx="50" cy="50" r="11" fill="#052A24"/>
              </svg>
              <span className="text-sm font-semibold tracking-tight flex-1 min-w-0 truncate" style={{ color: "var(--brand)" }}>
                {branding?.configured && branding.brand_name ? branding.brand_name : "argos"}
              </span>
              <button
                onClick={toggleCollapsed}
                title={t("sidebar.collapseMenu")}
                className="flex items-center justify-center rounded-lg hover:bg-[var(--surface-2)] transition-colors"
                style={{ background: "none", border: "none", cursor: "pointer", color: "var(--text-muted)", padding: 5, flexShrink: 0 }}
              >
                <ChevronLeft size={13} />
              </button>
            </>
          )}
        </div>

        {/* Nav groups */}
        <nav className="flex-1 overflow-y-auto overflow-x-hidden py-2 [&::-webkit-scrollbar]:hidden [scrollbar-width:none]">
          {navGroups.map((group, gi) => {
            const isGroupCollapsed = !collapsed && collapsedGroups.has(group.label);
            return (
              <div key={group.label} className={gi > 0 ? "mt-1" : ""}>
                {!collapsed ? (
                  <button
                    onClick={() => toggleGroup(group.label)}
                    className="w-full flex items-center justify-between px-3 pt-3 pb-1 group/grp"
                  >
                    <span
                      className="text-[9px] font-bold uppercase tracking-[0.12em] select-none transition-colors group-hover/grp:text-[var(--text-muted)]"
                      style={{ color: "var(--text-dim)" }}
                    >
                      {group.label}
                    </span>
                    <ChevronDown
                      size={9}
                      style={{
                        color: "var(--text-dim)",
                        transform: isGroupCollapsed ? "rotate(-90deg)" : "rotate(0deg)",
                        transition: "transform 0.18s ease",
                        flexShrink: 0,
                        opacity: 0.6,
                      }}
                    />
                  </button>
                ) : (
                  gi > 0 && <div className="mx-3.5 my-2 border-t border-[var(--border)] opacity-50" />
                )}
                {!isGroupCollapsed && (
                  <div className="px-2 space-y-0.5">
                    {group.items.map((item) => {
                      const Icon = item.icon;
                      const active = view === item.id;
                      const badge = badgeCount[item.id];
                      return (
                        <button
                          key={item.id}
                          onClick={() => goTo(item.id)}
                          title={collapsed ? item.label : item.description}
                          className={[
                            "w-full flex items-center cursor-pointer outline-none transition-all duration-150",
                            collapsed ? "justify-center h-8 w-8 mx-auto rounded-lg" : "gap-2.5 px-2.5 py-[5px] rounded-lg",
                          ].join(" ")}
                          style={active ? {
                            background: "color-mix(in srgb, var(--brand) 12%, transparent)",
                            color: "var(--brand)",
                            boxShadow: collapsed ? "0 0 0 1.5px var(--brand)" : "inset 2px 0 0 var(--brand)",
                          } : {
                            color: "var(--text-muted)",
                          }}
                          onMouseEnter={e => { if (!active) (e.currentTarget as HTMLElement).style.background = "var(--surface-2)"; (e.currentTarget as HTMLElement).style.color = "var(--text)"; }}
                          onMouseLeave={e => { if (!active) { (e.currentTarget as HTMLElement).style.background = ""; (e.currentTarget as HTMLElement).style.color = "var(--text-muted)"; } }}
                        >
                          <div className="relative flex-shrink-0">
                            <Icon size={14} strokeWidth={active ? 2.3 : 1.8} />
                            {!!badge && badge > 0 && (
                              <span style={{
                                position: "absolute", top: -5, right: -6,
                                background: "var(--red, #ef4444)", color: "#fff",
                                borderRadius: 999, fontSize: 9, fontWeight: 700,
                                minWidth: 14, height: 14,
                                display: "flex", alignItems: "center", justifyContent: "center",
                                padding: "0 3px", lineHeight: 1,
                              }}>
                                {badge > 99 ? "99+" : badge}
                              </span>
                            )}
                          </div>
                          {!collapsed && (
                            <span className="truncate text-[13px] leading-none flex-1 min-w-0 text-left"
                              style={{ fontWeight: active ? 600 : 400 }}>
                              {item.label}
                            </span>
                          )}
                        </button>
                      );
                    })}
                  </div>
                )}
              </div>
            );
          })}
        </nav>

        {/* Knowledge base — fixed utility link */}
        <div className="flex-shrink-0 border-t border-[var(--border)] px-2 py-1.5"
          style={flagEnabled("module_kb") ? undefined : { display: "none" }}>
          <button
            onClick={() => goTo("kb")}
            title={collapsed ? t("nav.kb") : "Documentação e runbooks"}
            className={[
              "w-full flex items-center cursor-pointer outline-none transition-all duration-150",
              collapsed ? "justify-center h-8 w-8 mx-auto rounded-lg" : "gap-2.5 px-2.5 py-[5px] rounded-lg",
            ].join(" ")}
            style={view === "kb" ? {
              background: "color-mix(in srgb, var(--brand) 12%, transparent)",
              color: "var(--brand)",
              boxShadow: collapsed ? undefined : "inset 2px 0 0 var(--brand)",
            } : { color: "var(--text-muted)" }}
            onMouseEnter={e => { if (view !== "kb") { (e.currentTarget as HTMLElement).style.background = "var(--surface-2)"; (e.currentTarget as HTMLElement).style.color = "var(--text)"; } }}
            onMouseLeave={e => { if (view !== "kb") { (e.currentTarget as HTMLElement).style.background = ""; (e.currentTarget as HTMLElement).style.color = "var(--text-muted)"; } }}
          >
            <BookOpen size={14} strokeWidth={view === "kb" ? 2.3 : 1.8} className="flex-shrink-0" />
            {!collapsed && (
              <span className="truncate text-[13px] leading-none flex-1 min-w-0 text-left"
                style={{ fontWeight: view === "kb" ? 600 : 400 }}>
                {t("nav.kb")}
              </span>
            )}
          </button>
        </div>

        {/* Bottom: user + collapse */}
        <div className="flex-shrink-0 border-t border-[var(--border)] p-2 space-y-1">
          <div className={[
            "flex items-center rounded-lg px-2 py-1.5 gap-2 min-w-0",
            collapsed ? "justify-center" : "",
          ].join(" ")}>
            <div
              className="w-6 h-6 rounded-full flex items-center justify-center flex-shrink-0 text-[10px] font-bold relative overflow-hidden"
              style={{ background: "color-mix(in srgb, var(--brand) 20%, var(--surface-2))", color: "var(--brand)" }}
            >
              {avatarUrl
                ? <img src={avatarUrl} alt="avatar" style={{ width: "100%", height: "100%", objectFit: "cover" }} />
                : (initials || "?")
              }
            </div>
            {!collapsed && (
              <div className="flex-1 min-w-0">
                <div className="text-xs font-medium truncate leading-tight" style={{ color: "var(--text)" }}>
                  {s.display_name || displayName}
                </div>
                <div className="text-[10px] truncate leading-tight" style={{ color: "var(--text-dim)" }}>
                  {s.email || s.tenant_id}
                </div>
              </div>
            )}
            {!collapsed && (
              <button
                type="button"
                title={t("accountSecurity.title")}
                onClick={() => goTo("account-security")}
                className="p-1 rounded-md hover:bg-[var(--surface-2)] transition-colors"
                style={{ color: "var(--text-muted)" }}
              >
                <ShieldCheck size={13} />
              </button>
            )}
            <button
              type="button"
              title="Sair"
              onClick={() => logout()}
              className="p-1 rounded-md hover:bg-[var(--surface-2)] transition-colors flex-shrink-0"
              style={{ color: "var(--text-muted)" }}
            >
              <LogOut size={13} />
            </button>
          </div>

        </div>
      </aside>

      {/* Main area */}
      <div className="flex flex-col flex-1 min-w-0">
        {/* Topbar */}
        <header className="flex items-center justify-between px-5 py-2.5 sticky top-0 z-10 h-[52px]"
          style={{
            background: "linear-gradient(180deg, var(--surface) 0%, color-mix(in srgb, var(--surface) 95%, var(--bg)) 100%)",
            borderBottom: "1px solid var(--border)",
            boxShadow: "0 1px 0 color-mix(in srgb, var(--brand) 8%, transparent)",
          }}>
          <h1 className="text-sm font-semibold truncate flex-1 min-w-0 mr-2" style={{ color: "var(--text)", letterSpacing: "-0.01em" }}>
            {currentLabel}
          </h1>
          <div className="flex items-center gap-1.5 flex-shrink-0">
            <div className="jlm-desktop-only"><LanguageToggle /></div>
            <div className="jlm-desktop-only"><PageInfoButton screenId={view} /></div>
            <div className="jlm-desktop-only"><BugReportButton screenId={view} /></div>
            <button
              onClick={() => goTo("alerts")}
              title={t("topbar.criticalAlerts")}
              className="relative p-1.5 rounded-lg hover:bg-[var(--surface-2)] transition-colors"
              style={{ color: "var(--text-muted)" }}
            >
              <Bell size={15} strokeWidth={1.8} />
              {!!criticalAlertCount && criticalAlertCount > 0 && (
                <span style={{
                  position: "absolute", top: 2, right: 2,
                  background: "var(--red, #ef4444)", color: "#fff",
                  borderRadius: 999, fontSize: 9, fontWeight: 700,
                  minWidth: 14, height: 14,
                  display: "flex", alignItems: "center", justifyContent: "center",
                  padding: "0 3px", lineHeight: 1,
                }}>
                  {criticalAlertCount > 99 ? "99+" : criticalAlertCount}
                </span>
              )}
            </button>
            {(s.memberships ?? []).length > 1 ? (
              <div ref={tenantDropdownRef} className="relative">
                <button
                  onClick={() => setTenantDropdownOpen((v) => !v)}
                  title={s.tenant_id}
                  className="text-xs px-2 py-0.5 rounded-full border flex items-center gap-1 cursor-pointer transition-colors hover:border-[var(--brand)]"
                  style={{ color: "var(--text-muted)", borderColor: "var(--border)", background: "var(--surface-2)" }}
                >
                  <Building2 size={10} />
                  <span className="max-w-[120px] truncate">{s.tenant?.display_name ?? s.tenant_id}</span>
                  <ChevronDown size={10} style={{ opacity: 0.6 }} />
                </button>
                {tenantDropdownOpen && (
                  <div className="absolute right-0 top-full mt-1 w-60 bg-[var(--surface)] border border-[var(--border)] rounded-lg shadow-lg z-50 py-1 overflow-hidden">
                    <div className="px-3 py-1.5 text-[10px] font-bold uppercase tracking-wider" style={{ color: "var(--text-dim)" }}>
                      {t("topbar.switchContext", "Mudar contexto")}
                    </div>
                    {(s.memberships ?? []).map((m) => (
                      <button
                        key={m.tenant_id}
                        onClick={() => { handleSelectTenant(m.tenant_id); setTenantDropdownOpen(false); }}
                        className="w-full flex items-center gap-2 px-3 py-2 text-sm hover:bg-[var(--surface-2)] transition-colors text-left"
                        style={{ color: m.tenant_id === s.tenant_id ? "var(--brand)" : "var(--text)" }}
                      >
                        <Building2 size={12} style={{ flexShrink: 0 }} />
                        <span className="flex-1 truncate text-[13px]">{m.display_name ?? m.tenant_id}</span>
                        {m.role && <span className="text-[10px] text-[var(--text-dim)] truncate">{m.role}</span>}
                        {m.tenant_id === s.tenant_id && (
                          <span className="text-[10px] font-bold flex-shrink-0" style={{ color: "var(--brand)" }}>✓</span>
                        )}
                      </button>
                    ))}
                  </div>
                )}
              </div>
            ) : (
              <span className="text-xs px-2 py-0.5 rounded-full border"
                title={s.tenant_id}
                style={{ color: "var(--text-muted)", borderColor: "var(--border)", background: "var(--surface-2)", cursor: "default" }}>
                {s.tenant?.display_name ?? s.tenant_id}
              </span>
            )}
          </div>
        </header>

        {/* MSP shortcut banner — shown on MSP's own tenant when not on the MSP overview */}
        {hasMSPClients && view !== "msp" && (
          <div className="flex items-center gap-2 px-4 py-1.5 bg-[var(--surface-2)] border-b border-[var(--border)] text-xs text-[var(--text-muted)]">
            <span>{t("msp.managedClient", { count: mspData?.clients?.length ?? 0 })}</span>
            <button
              onClick={() => goTo("msp")}
              className="text-[var(--brand)] hover:underline cursor-pointer font-medium"
            >
              {t("msp.viewPortfolio")}
            </button>
          </div>
        )}

        {/* Main content */}
        <main className="flex-1 flex flex-col overflow-auto min-w-0">
          {s.impersonation && (
            <ImpersonationBanner
              displayName={s.impersonation.display_name}
              tenantName={s.impersonation.tenant_name}
            />
          )}
          <div className="flex-1 p-5">
          <div className="max-w-[1440px] mx-auto w-full min-h-full">
          {/* key=tenant_id forces full remount on tenant switch — prevents stale data flash */}
          {/* ErrorBoundary key includes view so switching tabs resets any error state */}
          <ErrorBoundary key={`${s.tenant_id}:${view}`} compact>
          <Suspense fallback={<FullPageSpinner />}>
          <div key={s.tenant_id} className="contents">
          {view === "noc" && <NOCDashboard tenantId={s.tenant_id!} />}
          {view === "alerts" && <AlertsPage tenantId={s.tenant_id!} />}
          {view === "monitoring" && <MonitoringPage tenantId={s.tenant_id!} />}
          {view === "inventory" && <InventoryPage tenantId={s.tenant_id!} />}
          {view === "aiops" && <AIOpsPage tenantId={s.tenant_id!} />}
          {view === "finops" && <FinOpsPage tenantId={s.tenant_id!} />}
          {view === "executive" && <ExecutiveDashboardPage tenantId={s.tenant_id!} />}
          {view === "platform" && <PlatformPage tenantId={s.tenant_id!} />}
          {view === "audit" && <AuditPage tenantId={s.tenant_id!} />}
          {view === "policies" && <AlertPoliciesPage tenantId={s.tenant_id!} />}
          {view === "team" && <TeamPage tenantId={s.tenant_id!} />}
          {view === "maintenance" && <MaintenancePage tenantId={s.tenant_id!} />}
          {view === "channels" && <NotificationChannelsPage tenantId={s.tenant_id!} />}
          {view === "escalation" && <EscalationPage tenantId={s.tenant_id!} />}
          {view === "synthetic" && <SyntheticPage tenantId={s.tenant_id!} />}
          {view === "oncall" && <OncallPage tenantId={s.tenant_id!} />}
          {view === "custom_dashboard" && <CustomDashboardPage tenantId={s.tenant_id!} />}
          {view === "apikeys" && <ApiKeysPage tenantId={s.tenant_id!} />}
          {view === "changes" && <ITSMPage tenantId={s.tenant_id!} />}
          {view === "helpdesk" && <HelpDeskPage tenantId={s.tenant_id!} permissions={s.permissions ?? []} />}
          {view === "billing" && <BillingPage tenantId={s.tenant_id!} permissions={s.permissions ?? []} />}
          {view === "incident-response" && <IncidentResponsePage tenantId={s.tenant_id!} />}
          {view === "sla" && <SLAPage tenantId={s.tenant_id!} />}
          {view === "automation" && <AutomationPage tenantId={s.tenant_id!} />}
          {view === "reports" && <ReportsPage tenantId={s.tenant_id!} />}
          {view === "alertmanager" && <AlertmanagerPage tenantId={s.tenant_id!} />}
          {view === "infra" && <InfraPage tenantId={s.tenant_id!} />}
          {view === "status_page" && <StatusPageAdminPage tenantId={s.tenant_id!} />}
          {view === "kb" && <KnowledgeBasePage tenantId={s.tenant_id!} />}
          {view === "incidents" && <IncidentsPage tenantId={s.tenant_id!} />}
          {view === "msp" && <MSPOverviewPage tenantId={s.tenant_id!} onSelectTenant={handleSelectTenant} />}
          {view === "users" && <UsersAdminPage tenantId={s.tenant_id!} />}
          {view === "bugs" && <BugReportsPage tenantId={s.tenant_id!} />}
          {view === "teia" && <TeiaPage tenantId={s.tenant_id!} />}
          {view === "companies" && <ClientCompaniesPage tenantId={s.tenant_id!} />}
          {view === "permissions" && <PermissionCatalogPage tenantId={s.tenant_id!} />}
          {view === "account-security" && <AccountSecurityPage tenantId={s.tenant_id!} />}
          {view === "config-drift" && <ConfigDriftPage tenantId={s.tenant_id!} />}
          {view === "feature-flags" && <FeatureFlagsPage tenantId={s.tenant_id!} />}
          {view === "tenant-settings" && <TenantSettingsPage tenantId={s.tenant_id!} />}
          {view === "apm" && <APMPage tenantId={s.tenant_id!} />}
          {view === "security-audit" && <SecurityAuditPage tenantId={s.tenant_id!} />}
          {view === "logs" && <LogsPage tenantId={s.tenant_id!} />}
          {view === "webhooks" && <WebhooksPage tenantId={s.tenant_id!} />}
          {view === "contracts" && <ContractsPage tenantId={s.tenant_id!} />}
          {view === "capacity" && <CapacityPage tenantId={s.tenant_id!} />}
          {view === "backup" && <BackupPage tenantId={s.tenant_id!} />}
          {view === "firewall" && <FirewallPage tenantId={s.tenant_id!} />}
          {view === "k8s" && <K8sPage tenantId={s.tenant_id!} />}
          {view === "correlation" && <CorrelationPage tenantId={s.tenant_id!} />}
          {view === "discovery" && <DiscoveryPage tenantId={s.tenant_id!} />}
          {view === "data_transfer" && <DataTransferPage tenantId={s.tenant_id!} />}
          {view === "sql_console" && <SqlConsolePage tenantId={s.tenant_id!} />}
          {view === "chatops" && <ChatOpsPage tenantId={s.tenant_id!} />}
          {view === "patches" && <PatchesPage tenantId={s.tenant_id!} />}
          {view === "assets" && <AssetsPage tenantId={s.tenant_id!} />}
          {view === "workflows" && <WorkflowsPage tenantId={s.tenant_id!} />}
          {view === "marketplace" && <MarketplacePage tenantId={s.tenant_id!} />}
          {view === "client-portal" && <ClientPortalPage />}
          </div>
          </Suspense>
          </ErrorBoundary>
          </div>
          </div>
        </main>
      </div>
    </div>
  );
}
