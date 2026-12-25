import { useState } from "react";
import { ConfirmModal } from "@/components/ui/confirm-modal";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { api } from "@/api/client";
import { useFmt } from "@/hooks/usePreferences";
import { useTranslation } from "react-i18next";
import {
  Radar, Plus, Play, RefreshCw, CheckCircle, XCircle,
  Clock, Edit2, Trash2, ChevronDown, ChevronRight,
  Search, Download, Wifi, Server
} from "lucide-react";

interface DiscoverySession {
  session_id: string;
  name: string;
  description: string | null;
  scan_type: string;
  cidr_ranges: string[];
  snmp_version: string;
  snmp_port: number;
  status: string;
  last_scan_at: string | null;
  last_scan_duration_s: number | null;
  discovered_count: number;
  enabled: boolean;
  created_at: string;
  last_scan: LastScanInfo | null;
}

interface LastScanInfo {
  log_id: string;
  log_status: string;
  total_scanned: number | null;
  new_devices: number | null;
  updated_devices: number | null;
  started_at: string;
  finished_at: string | null;
}

interface ScanLog {
  log_id: string;
  status: string;
  triggered_by: string;
  total_scanned: number | null;
  new_devices: number | null;
  updated_devices: number | null;
  error_message: string | null;
  started_at: string;
  finished_at: string | null;
  duration_s: number | null;
}

interface DiscoveryResult {
  result_id: string;
  ip_address: string;
  mac_address: string | null;
  hostname: string | null;
  sys_name: string | null;
  sys_descr: string | null;
  sys_location: string | null;
  device_type: string | null;
  os_hint: string | null;
  open_ports: number[];
  snmp_reachable: boolean;
  ping_rtt_ms: number | null;
  is_new: boolean;
  imported_to_inventory: boolean;
  first_seen_at: string;
  last_seen_at: string;
}

interface Stats {
  active_sessions: number;
  running_scans: number;
  total_discovered: number;
  new_devices: number;
  snmp_devices: number;
  pending_import: number;
}

type PanelView = "results" | "logs";

function StatusIcon({ status }: { status: string }) {
  if (status === "completed") return <CheckCircle size={13} className="text-green-500" />;
  if (status === "failed") return <XCircle size={13} className="text-red-500" />;
  if (status === "running") return <RefreshCw size={13} className="text-blue-500 animate-spin" />;
  return <Clock size={13} className="text-gray-400" />;
}

function StatusBadge({ status }: { status: string }) {
  const cls: Record<string, string> = {
    completed: "bg-green-100 text-green-700 dark:bg-green-900/30 dark:text-green-400",
    failed: "bg-red-100 text-red-700 dark:bg-red-900/30 dark:text-red-400",
    running: "bg-blue-100 text-blue-700 dark:bg-blue-900/30 dark:text-blue-400",
    idle: "bg-gray-100 text-gray-500",
    cancelled: "bg-gray-100 text-gray-500",
  };
  return (
    <span className={`inline-flex items-center gap-1 px-2 py-0.5 rounded text-xs font-medium ${cls[status] || cls.idle}`}>
      <StatusIcon status={status} />
      {status}
    </span>
  );
}

function StatCard({ label, value }: { label: string; value: number }) {
  return (
    <div className="bg-[var(--surface)] rounded-xl border border-[var(--border)] p-4">
      <div className="text-2xl font-bold text-[var(--text)]">{value.toLocaleString()}</div>
      <div className="text-xs font-medium text-gray-500 mt-0.5">{label}</div>
    </div>
  );
}

// ---------------------------------------------------------------------------
// Session modal
// ---------------------------------------------------------------------------
function SessionModal({ session, onClose, tenantId }: { session?: DiscoverySession | null; onClose: () => void; tenantId: string }) {
  const { t: tM } = useTranslation();
  const qc = useQueryClient();
  const [form, setForm] = useState({
    name: session?.name ?? "",
    description: session?.description ?? "",
    scan_type: session?.scan_type ?? "ping+snmp",
    cidr_ranges: (session?.cidr_ranges ?? []).join("\n"),
    snmp_community: "public",
    snmp_version: session?.snmp_version ?? "v2c",
    snmp_port: session?.snmp_port ?? 161,
    snmp_timeout_ms: 2000,
    snmp_retries: 1,
    probe_ports: "",
    enabled: session?.enabled ?? true,
  });

  const save = useMutation({
    mutationFn: async () => {
      const payload = {
        name: form.name,
        description: form.description || null,
        scan_type: form.scan_type,
        cidr_ranges: form.cidr_ranges.split("\n").map(s => s.trim()).filter(Boolean),
        snmp_community: form.snmp_community,
        snmp_version: form.snmp_version,
        snmp_port: Number(form.snmp_port),
        snmp_timeout_ms: Number(form.snmp_timeout_ms),
        snmp_retries: Number(form.snmp_retries),
        probe_ports: form.probe_ports ? form.probe_ports.split(",").map(s => parseInt(s.trim())).filter(n => !isNaN(n)) : [],
        enabled: form.enabled,
      };
      if (session) {
        await api.put(`/api/v1/discovery/sessions/${session.session_id}`, payload);
      } else {
        await api.post("/api/v1/discovery/sessions", payload);
      }
    },
    onSuccess: () => { qc.invalidateQueries({ queryKey: ["disc-sessions", tenantId] }); onClose(); },
  });

  return (
    <div className="fixed inset-0 bg-black/50 flex items-center justify-center z-50 p-4">
      <div className="bg-[var(--surface)] rounded-xl shadow-2xl w-full max-w-md max-h-[90vh] flex flex-col">
        <div className="p-5 border-b border-[var(--border)] flex items-center justify-between">
          <h3 className="text-base font-semibold text-[var(--text)]">{session ? tM("discovery.modal.editTitle","Editar sessão") : tM("discovery.modal.newTitle","Nova sessão de discovery")}</h3>
          <button onClick={onClose} className="text-gray-400 hover:text-gray-600 text-xl">×</button>
        </div>
        <div className="flex-1 overflow-y-auto p-5 flex flex-col gap-3">
          <div>
            <label className="block text-xs font-medium text-[var(--text-muted)] mb-1">{tM("discovery.modal.fieldName","Nome *")}</label>
            <input type="text" value={form.name} onChange={e => setForm(p => ({ ...p, name: e.target.value }))}
              className="w-full px-3 py-2 rounded border border-[var(--border)] bg-[var(--surface)] text-sm text-[var(--text)] focus:outline-none focus:ring-2 focus:ring-blue-500" />
          </div>
          <div>
            <label className="block text-xs font-medium text-[var(--text-muted)] mb-1">{tM("discovery.modal.fieldScanType","Tipo de scan")}</label>
            <select value={form.scan_type} onChange={e => setForm(p => ({ ...p, scan_type: e.target.value }))}
              className="w-full px-3 py-2 rounded border border-[var(--border)] bg-[var(--surface)] text-sm text-[var(--text)] focus:outline-none focus:ring-2 focus:ring-blue-500">
              {["ping", "snmp", "ping+snmp", "port"].map(t => <option key={t} value={t}>{t}</option>)}
            </select>
          </div>
          <div>
            <label className="block text-xs font-medium text-[var(--text-muted)] mb-1">{tM("discovery.modal.fieldCidr","Ranges CIDR (um por linha)")}</label>
            <textarea value={form.cidr_ranges} onChange={e => setForm(p => ({ ...p, cidr_ranges: e.target.value }))} rows={3}
              placeholder="192.168.1.0/24&#10;10.0.0.0/8"
              className="w-full px-3 py-2 rounded border border-[var(--border)] bg-[var(--surface)] text-sm text-[var(--text)] focus:outline-none focus:ring-2 focus:ring-blue-500 font-mono" />
          </div>
          {(form.scan_type === "snmp" || form.scan_type === "ping+snmp") && (
            <>
              <div className="grid grid-cols-2 gap-2">
                <div>
                  <label className="block text-xs font-medium text-[var(--text-muted)] mb-1">Community</label>
                  <input type="text" value={form.snmp_community} onChange={e => setForm(p => ({ ...p, snmp_community: e.target.value }))}
                    className="w-full px-3 py-2 rounded border border-[var(--border)] bg-[var(--surface)] text-sm text-[var(--text)] focus:outline-none focus:ring-2 focus:ring-blue-500" />
                </div>
                <div>
                  <label className="block text-xs font-medium text-[var(--text-muted)] mb-1">{tM("discovery.modal.fieldSnmpVersion","Versão SNMP")}</label>
                  <select value={form.snmp_version} onChange={e => setForm(p => ({ ...p, snmp_version: e.target.value }))}
                    className="w-full px-3 py-2 rounded border border-[var(--border)] bg-[var(--surface)] text-sm text-[var(--text)] focus:outline-none focus:ring-2 focus:ring-blue-500">
                    {["v1", "v2c", "v3"].map(v => <option key={v} value={v}>{v}</option>)}
                  </select>
                </div>
              </div>
              <div className="grid grid-cols-2 gap-2">
                <div>
                  <label className="block text-xs font-medium text-[var(--text-muted)] mb-1">{tM("discovery.modal.fieldSnmpPort","Porta SNMP")}</label>
                  <input type="number" value={form.snmp_port} onChange={e => setForm(p => ({ ...p, snmp_port: Number(e.target.value) }))}
                    className="w-full px-3 py-2 rounded border border-[var(--border)] bg-[var(--surface)] text-sm text-[var(--text)] focus:outline-none focus:ring-2 focus:ring-blue-500" />
                </div>
                <div>
                  <label className="block text-xs font-medium text-[var(--text-muted)] mb-1">{tM("discovery.modal.fieldTimeout","Timeout (ms)")}</label>
                  <input type="number" value={form.snmp_timeout_ms} onChange={e => setForm(p => ({ ...p, snmp_timeout_ms: Number(e.target.value) }))}
                    className="w-full px-3 py-2 rounded border border-[var(--border)] bg-[var(--surface)] text-sm text-[var(--text)] focus:outline-none focus:ring-2 focus:ring-blue-500" />
                </div>
              </div>
            </>
          )}
          {form.scan_type === "port" && (
            <div>
              <label className="block text-xs font-medium text-[var(--text-muted)] mb-1">{tM("discovery.modal.fieldPorts","Portas (vírgula)")}</label>
              <input type="text" value={form.probe_ports} onChange={e => setForm(p => ({ ...p, probe_ports: e.target.value }))}
                placeholder="22,80,443,3389"
                className="w-full px-3 py-2 rounded border border-[var(--border)] bg-[var(--surface)] text-sm text-[var(--text)] focus:outline-none focus:ring-2 focus:ring-blue-500" />
            </div>
          )}
          <label className="flex items-center gap-2 cursor-pointer">
            <input type="checkbox" checked={form.enabled} onChange={e => setForm(p => ({ ...p, enabled: e.target.checked }))} className="rounded" />
            <span className="text-sm text-[var(--text)]">{tM("discovery.modal.enabled","Habilitada")}</span>
          </label>
          {save.isError && <p className="text-xs text-red-500">{String(save.error)}</p>}
        </div>
        <div className="p-5 border-t border-[var(--border)] flex justify-end gap-2">
          <button onClick={onClose} className="px-4 py-2 rounded-lg text-sm text-[var(--text-muted)] hover:bg-[var(--surface-2)]">{tM("common.cancel","Cancelar")}</button>
          <button onClick={() => save.mutate()} disabled={save.isPending || !form.name.trim()} className="px-4 py-2 rounded-lg text-sm font-medium bg-blue-600 text-white hover:bg-blue-700 disabled:opacity-50">
            {save.isPending ? tM("discovery.modal.saving","Salvando…") : tM("common.save","Salvar")}
          </button>
        </div>
      </div>
    </div>
  );
}

// ---------------------------------------------------------------------------
// Session detail (results + logs)
// ---------------------------------------------------------------------------
function SessionDetail({ session, tenantId }: { session: DiscoverySession; tenantId: string }) {
  const { t: tD } = useTranslation();
  const fmt = useFmt();
  const qc = useQueryClient();
  const [panel, setPanel] = useState<PanelView>("results");
  const [search, setSearch] = useState("");
  const [snmpOnly, setSnmpOnly] = useState(false);

  const { data: results = [] } = useQuery<DiscoveryResult[]>({
    queryKey: ["disc-results", session.session_id, search, snmpOnly],
    queryFn: async () => {
      const params = new URLSearchParams({ limit: "200" });
      if (search) params.set("search", search);
      if (snmpOnly) params.set("snmp_only", "true");
      return api.get<DiscoveryResult[]>(`/api/v1/discovery/sessions/${session.session_id}/results?${params}`);
    },
    enabled: panel === "results",
    refetchInterval: session.status === "running" ? 5000 : false,
  });

  const { data: logs = [] } = useQuery<ScanLog[]>({
    queryKey: ["disc-logs", session.session_id],
    queryFn: () => api.get<ScanLog[]>(`/api/v1/discovery/sessions/${session.session_id}/scan-logs`),
    enabled: panel === "logs",
    refetchInterval: session.status === "running" ? 5000 : false,
  });

  const triggerScan = useMutation({
    mutationFn: () => api.post(`/api/v1/discovery/sessions/${session.session_id}/scan`),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["disc-sessions", tenantId] });
      qc.invalidateQueries({ queryKey: ["disc-logs", session.session_id] });
      setPanel("logs");
    },
  });

  const markImport = useMutation({
    mutationFn: (result_id: string) => api.post(`/api/v1/discovery/sessions/${session.session_id}/results/${result_id}/import`),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["disc-results", session.session_id] }),
  });

  return (
    <div className="border-t border-gray-100 bg-gray-50/50">
      <div className="flex items-center gap-0.5 px-3 py-2 border-b border-gray-100 overflow-x-auto">
        {(["results", "logs"] as PanelView[]).map(p => (
          <button key={p} onClick={() => setPanel(p)}
            className={`px-2.5 py-1 text-xs rounded font-medium transition-colors flex-shrink-0 ${panel === p ? "bg-blue-100 text-blue-700 dark:bg-blue-900/40 dark:text-blue-300" : "text-gray-500 hover:text-gray-700"}`}>
            {p === "results" ? tD("discovery.detail.tabDevices","Dispositivos ({{count}})",{count:results.length}).replace("{{count}}",String(results.length)) : "Scan Logs"}
          </button>
        ))}
        {panel === "results" && (
          <>
            <div className="flex items-center gap-1 ml-2">
              <Search size={12} className="text-gray-400" />
              <input type="text" placeholder="IP, hostname..." value={search} onChange={e => setSearch(e.target.value)}
                className="w-28 px-2 py-1 text-xs rounded border border-[var(--border)] bg-[var(--surface)] text-[var(--text)] focus:outline-none focus:ring-1 focus:ring-blue-500" />
            </div>
            <label className="flex items-center gap-1 ml-1 text-xs text-gray-500 cursor-pointer flex-shrink-0">
              <input type="checkbox" checked={snmpOnly} onChange={e => setSnmpOnly(e.target.checked)} className="rounded" />
              SNMP
            </label>
          </>
        )}
        <div className="flex-1" />
        <button
          onClick={() => triggerScan.mutate()}
          disabled={triggerScan.isPending || session.status === "running"}
          className="flex items-center gap-1 px-2.5 py-1 ml-1 rounded text-xs font-medium bg-green-600 text-white hover:bg-green-700 disabled:opacity-50 flex-shrink-0"
        >
          <Play size={11} className={session.status === "running" ? "opacity-50" : ""} />
          {session.status === "running" ? tD("discovery.detail.running","Executando...") : tD("discovery.detail.scan","Scan")}
        </button>
      </div>

      {panel === "results" && (
        results.length === 0 ? (
          <div className="p-4 text-xs text-gray-400 text-center">{tD("discovery.detail.emptyDevices","Nenhum dispositivo descoberto ainda.")}</div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-xs">
              <thead>
                <tr className="text-gray-500 bg-[var(--surface-2)]">
                  {["IP", tD("discovery.detail.colHostname","Hostname/SysName"), tD("discovery.detail.colType","Tipo"), "SNMP", "RTT", tD("discovery.detail.colPorts","Portas"), tD("discovery.detail.colSeenAt","Visto em"), ""].map(h => (
                    <th key={h} className="px-3 py-1.5 text-left font-medium">{h}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {results.map(r => (
                  <tr key={r.result_id} className="border-t border-gray-100">
                    <td className="px-3 py-1.5 font-mono text-[var(--text)]">
                      {r.ip_address}
                      {r.is_new && <span className="ml-1 text-blue-500 font-medium">{tD("discovery.detail.isNew","novo")}</span>}
                    </td>
                    <td className="px-3 py-1.5 text-[var(--text)]">{r.sys_name || r.hostname || "—"}</td>
                    <td className="px-3 py-1.5 text-gray-500">{r.device_type || r.os_hint || "—"}</td>
                    <td className="px-3 py-1.5">
                      {r.snmp_reachable ? <Wifi size={12} className="text-green-500" /> : <span className="text-gray-300">—</span>}
                    </td>
                    <td className="px-3 py-1.5 text-gray-500">{r.ping_rtt_ms != null ? `${r.ping_rtt_ms.toFixed(1)}ms` : "—"}</td>
                    <td className="px-3 py-1.5 text-gray-500">{r.open_ports.length > 0 ? r.open_ports.slice(0, 5).join(", ") : "—"}</td>
                    <td className="px-3 py-1.5 text-gray-400">{fmt.dt(r.last_seen_at)}</td>
                    <td className="px-3 py-1.5">
                      {!r.imported_to_inventory && (
                        <button onClick={() => markImport.mutate(r.result_id)} title={tD("discovery.detail.markImported","Marcar como importado")}
                          className="p-1 rounded text-gray-400 hover:text-blue-500 hover:bg-blue-50 dark:hover:bg-blue-900/30">
                          <Download size={12} />
                        </button>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )
      )}

      {panel === "logs" && (
        logs.length === 0 ? (
          <div className="p-4 text-xs text-gray-400 text-center">{tD("discovery.detail.emptyScanLogs","Nenhum scan realizado.")}</div>
        ) : (
          <table className="w-full text-xs">
            <thead>
              <tr className="text-gray-500 bg-[var(--surface-2)]">
                {["Status", tD("discovery.detail.colStarted","Iniciado"), tD("discovery.detail.colDuration","Duração"), tD("discovery.detail.colScanned","Escaneados"), tD("discovery.detail.colNew","Novos"), tD("discovery.detail.colUpdated","Atualizados"), "Trigger", tD("discovery.detail.colError","Erro")].map(h => (
                  <th key={h} className="px-3 py-1.5 text-left font-medium">{h}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {logs.map(l => (
                <tr key={l.log_id} className="border-t border-gray-100">
                  <td className="px-3 py-1.5"><StatusBadge status={l.status} /></td>
                  <td className="px-3 py-1.5 text-[var(--text-muted)]">{fmt.dt(l.started_at)}</td>
                  <td className="px-3 py-1.5 text-gray-500">{l.duration_s != null ? `${l.duration_s}s` : "—"}</td>
                  <td className="px-3 py-1.5 text-gray-500">{l.total_scanned ?? "—"}</td>
                  <td className="px-3 py-1.5 text-blue-500 font-medium">{l.new_devices ?? "—"}</td>
                  <td className="px-3 py-1.5 text-gray-500">{l.updated_devices ?? "—"}</td>
                  <td className="px-3 py-1.5 text-gray-400">{l.triggered_by}</td>
                  <td className="px-3 py-1.5 text-red-500 max-w-[180px] truncate" title={l.error_message || undefined}>{l.error_message || ""}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )
      )}
    </div>
  );
}

// ---------------------------------------------------------------------------
// Main page
// ---------------------------------------------------------------------------
export function DiscoveryPage({ tenantId }: { tenantId: string }) {
  const { t } = useTranslation();
  const fmt = useFmt();
  const qc = useQueryClient();
  const [expanded, setExpanded] = useState<Set<string>>(new Set());
  const [modal, setModal] = useState<{ open: boolean; session?: DiscoverySession | null }>({ open: false });
  const [deleteSessionId, setDeleteSessionId] = useState<string | null>(null);

  const { data: stats } = useQuery<Stats>({
    queryKey: ["disc-stats", tenantId],
    queryFn: () => api.get<Stats>("/api/v1/discovery/stats"),
    refetchInterval: 15000,
  });

  const { data: sessions = [], isLoading } = useQuery<DiscoverySession[]>({
    queryKey: ["disc-sessions", tenantId],
    queryFn: () => api.get<DiscoverySession[]>("/api/v1/discovery/sessions"),
    refetchInterval: 10000,
  });

  const deleteSession = useMutation({
    mutationFn: (id: string) => api.delete(`/api/v1/discovery/sessions/${id}`),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["disc-sessions", tenantId] }),
  });

  const toggle = (id: string) => setExpanded(prev => {
    const n = new Set(prev); n.has(id) ? n.delete(id) : n.add(id); return n;
  });

  return (
    <div className="p-6 max-w-6xl mx-auto">
      <div className="flex items-center justify-between mb-6">
        <div className="flex items-center gap-3">
          <Radar size={22} className="text-teal-500" />
          <h1 className="text-xl font-semibold text-[var(--text)]">{t("nav.discovery", "Auto-Discovery")}</h1>
        </div>
        <button onClick={() => setModal({ open: true, session: null })}
          className="flex items-center gap-2 px-4 py-2 rounded-lg bg-blue-600 text-white text-sm font-medium hover:bg-blue-700">
          <Plus size={15} /> {t("discovery.newSession","Nova sessão")}
        </button>
      </div>

      {stats && (
        <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-3 mb-6">
          <StatCard label={t("discovery.stats.activeSessions","Sessões ativas")} value={stats.active_sessions} />
          <StatCard label={t("discovery.stats.runningScans","Scans em execução")} value={stats.running_scans} />
          <StatCard label={t("discovery.stats.totalDiscovered","Total descobertos")} value={stats.total_discovered} />
          <StatCard label={t("discovery.stats.newDevices","Novos dispositivos")} value={stats.new_devices} />
          <StatCard label={t("discovery.stats.withSnmp","Com SNMP")} value={stats.snmp_devices} />
          <StatCard label={t("discovery.stats.pendingImport","Aguardando import")} value={stats.pending_import} />
        </div>
      )}

      {isLoading ? (
        <div className="text-sm text-gray-400">{t("discovery.loading","Carregando sessões...")}</div>
      ) : sessions.length === 0 ? (
        <div className="text-center py-16 text-gray-400">
          <Radar size={32} className="mx-auto mb-3 opacity-30" />
          <p className="text-sm">{t("discovery.empty","Nenhuma sessão de discovery configurada.")}</p>
        </div>
      ) : (
        <div className="bg-[var(--surface)] rounded-xl border border-[var(--border)] overflow-hidden">
          {sessions.map((s, idx) => {
            const isOpen = expanded.has(s.session_id);
            return (
              <div key={s.session_id} className={idx > 0 ? "border-t border-gray-100" : ""}>
                <div className="flex items-center gap-3 px-4 py-3 hover:bg-[var(--surface-2)]/30">
                  <button onClick={() => toggle(s.session_id)} className="text-gray-400 hover:text-gray-600 flex-shrink-0">
                    {isOpen ? <ChevronDown size={16} /> : <ChevronRight size={16} />}
                  </button>
                  <div className="flex-1 min-w-0">
                    <div className="flex items-center gap-2 flex-wrap">
                      <span className="font-medium text-sm text-[var(--text)]">{s.name}</span>
                      <span className="text-xs bg-[var(--surface-2)] text-[var(--text-muted)] px-1.5 py-0.5 rounded">{s.scan_type}</span>
                      {!s.enabled && <span className="text-xs text-gray-400 italic">{t("discovery.disabled","desabilitada")}</span>}
                    </div>
                    <div className="flex items-center gap-3 mt-0.5 flex-wrap">
                      <span className="text-xs text-gray-400 font-mono">{s.cidr_ranges.join(", ")}</span>
                      <span className="text-xs text-gray-500">{t(s.discovered_count===1?"discovery.devices":"discovery.devices_plural","{{count}} dispositivos",{count:s.discovered_count}).replace("{{count}}",String(s.discovered_count))}</span>
                    </div>
                  </div>
                  <div className="flex-shrink-0 text-right">
                    <StatusBadge status={s.status} />
                    {s.last_scan_at && (
                      <div className="text-xs text-gray-400 mt-0.5">
                        {fmt.d(s.last_scan_at)}
                        {s.last_scan_duration_s != null ? ` · ${s.last_scan_duration_s}s` : ""}
                      </div>
                    )}
                  </div>
                  <div className="flex-shrink-0 flex items-center gap-1">
                    <button onClick={() => setModal({ open: true, session: s })} title="Editar"
                      className="p-1.5 rounded text-gray-400 hover:text-gray-600 hover:bg-[var(--surface-2)]">
                      <Edit2 size={14} />
                    </button>
                    <button onClick={() => setDeleteSessionId(s.session_id)} title="Excluir"
                      className="p-1.5 rounded text-gray-400 hover:text-red-500 hover:bg-red-50 dark:hover:bg-red-900/30">
                      <Trash2 size={14} />
                    </button>
                  </div>
                </div>
                {isOpen && <SessionDetail session={s} tenantId={tenantId} />}
              </div>
            );
          })}
        </div>
      )}

      {modal.open && (
        <SessionModal session={modal.session} onClose={() => setModal({ open: false })} tenantId={tenantId} />
      )}
      <ConfirmModal
        open={!!deleteSessionId}
        title={t("discovery.deleteTitle","Excluir sessão")}
        message={t("discovery.deleteMessage","Tem certeza? Esta ação não pode ser desfeita.")}
        confirmLabel={t("common.delete","Excluir")}
        onConfirm={() => { deleteSession.mutate(deleteSessionId!); setDeleteSessionId(null); }}
        onCancel={() => setDeleteSessionId(null)}
      />
    </div>
  );
}
