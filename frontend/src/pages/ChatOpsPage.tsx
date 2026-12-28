import { useState } from "react";
import { ConfirmModal } from "@/components/ui/confirm-modal";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { api } from "@/api/client";
import { useFmt } from "@/hooks/usePreferences";
import { useTranslation } from "react-i18next";
import {
  Plus, Zap, CheckCircle, XCircle, AlertTriangle, Trash2,
  Edit2, ChevronDown, ChevronRight, MessageSquare, Send,
  Link2, Terminal, Loader2, Clock,
} from "lucide-react";

interface Props { tenantId: string; }

const API = "/api/v1/chatops";

const ENTITY_TYPES = ["alert", "incident", "monitor", "device", "vulnerability", "deployment"];
const EVENT_TYPES = ["created", "resolved", "acknowledged", "escalated", "updated", "closed"];
const PLATFORMS = ["slack", "teams"] as const;
type Platform = typeof PLATFORMS[number];

interface Workspace {
  id: string; name: string; platform: Platform; webhook_url: string | null;
  bot_token_ref: string | null; status: "active" | "inactive" | "error";
  error_message: string | null; last_ping_at: string | null;
  binding_count: number; created_at: string;
}
interface Binding {
  id: string; workspace_id: string; channel_id: string; channel_name: string | null;
  entity_type: string; event_types: string[];
}
interface OutboundMessage {
  id: string; workspace_name: string | null; platform: string | null;
  channel_id: string; entity_type: string | null; event_type: string | null;
  status: "pending" | "sent" | "failed"; error_message: string | null;
  created_at: string; sent_at: string | null;
}
interface CommandLog {
  id: string; workspace_name: string | null; platform: string;
  channel_id: string | null; sender_name: string | null;
  command: string; args: string | null; response: string | null;
  status: "ok" | "error" | "ignored"; received_at: string;
}
interface Stats {
  total_workspaces: number; active_workspaces: number; total_bindings: number;
  messages_sent: number; messages_failed: number; commands_received: number;
}

// ── Platform badge ────────────────────────────────────────────────────────────

const PLATFORM_STYLES: Record<Platform, { cls: string; label: string }> = {
  slack: { cls: "bg-purple-100 text-purple-700 dark:bg-purple-900 dark:text-purple-300", label: "Slack" },
  teams: { cls: "bg-blue-100 text-blue-700 dark:bg-blue-900 dark:text-blue-300", label: "Teams" },
};

function PlatformBadge({ platform }: { platform: Platform }) {
  const { cls, label } = PLATFORM_STYLES[platform] ?? { cls: "bg-gray-100 text-gray-700", label: platform };
  return <span className={`px-2 py-0.5 rounded text-xs font-medium ${cls}`}>{label}</span>;
}

const STATUS_ICON: Record<string, { icon: typeof CheckCircle; cls: string }> = {
  active:   { icon: CheckCircle, cls: "text-green-500" },
  inactive: { icon: Clock, cls: "text-gray-400" },
  error:    { icon: XCircle, cls: "text-red-500" },
};

function StatusIcon({ status }: { status: string }) {
  const { icon: Icon, cls } = STATUS_ICON[status] ?? STATUS_ICON.inactive;
  return <Icon size={14} className={cls} />;
}

function StatCard({ icon: Icon, label, value, color }: {
  icon: typeof MessageSquare; label: string; value: number; color: string;
}) {
  return (
    <div className="bg-[var(--surface)] border border-[var(--border)] rounded-lg p-4 flex items-center gap-3">
      <div className={`p-2 rounded-lg ${color}`}><Icon size={18} /></div>
      <div>
        <p className="text-xs text-[var(--text-muted)]">{label}</p>
        <p className="text-xl font-semibold text-[var(--text)]">{value}</p>
      </div>
    </div>
  );
}

// ── Workspace modal ───────────────────────────────────────────────────────────

function WorkspaceModal({ initial, onClose, onSave }: {
  initial?: Workspace | null;
  onClose: () => void;
  onSave: (data: {
    name: string; platform: string; webhook_url: string;
    bot_token_ref: string; inbound_secret: string;
  }) => void;
}) {
  const { t: tWM } = useTranslation();
  const [name, setName] = useState(initial?.name ?? "");
  const [platform, setPlatform] = useState<Platform>(initial?.platform ?? "slack");
  const [webhookUrl, setWebhookUrl] = useState(initial?.webhook_url ?? "");
  const [botTokenRef, setBotTokenRef] = useState(initial?.bot_token_ref ?? "");
  const [inboundSecret, setInboundSecret] = useState("");

  return (
    <div className="fixed inset-0 bg-black/50 flex items-center justify-center z-50 p-4">
      <div className="bg-[var(--surface)] rounded-xl shadow-xl w-full max-w-lg p-6">
        <h2 className="text-lg font-semibold text-[var(--text)] mb-4">
          {initial ? tWM("chatops.edit_workspace", "Editar workspace") : tWM("chatops.new_workspace", "Novo workspace")}
        </h2>
        <div className="space-y-4">
          <div>
            <label className="block text-sm font-medium text-[var(--text)] mb-1">{tWM("common.name", "Nome")}</label>
            <input value={name} onChange={e => setName(e.target.value)}
              className="w-full border border-[var(--border)] rounded-lg px-3 py-2 bg-[var(--surface-2)] text-[var(--text)] text-sm" />
          </div>
          <div>
            <label className="block text-sm font-medium text-[var(--text)] mb-1">{tWM("chatops.platform", "Plataforma")}</label>
            <div className="flex gap-2">
              {PLATFORMS.map(p => (
                <button key={p} onClick={() => setPlatform(p)}
                  className={`flex-1 py-2 rounded-lg text-sm font-medium border transition-colors
                    ${platform === p
                      ? "bg-blue-600 text-white border-blue-600"
                      : "border-[var(--border)] text-[var(--text)] hover:bg-[var(--surface-2)]"}`}>
                  {PLATFORM_STYLES[p].label}
                </button>
              ))}
            </div>
          </div>
          <div>
            <label className="block text-sm font-medium text-[var(--text)] mb-1">
              Webhook URL {platform === "slack" ? "(Incoming Webhook)" : "(Power Automate / Bot)"}
            </label>
            <input value={webhookUrl} onChange={e => setWebhookUrl(e.target.value)}
              placeholder="https://hooks.slack.com/..." type="url"
              className="w-full border border-[var(--border)] rounded-lg px-3 py-2 bg-[var(--surface-2)] text-[var(--text)] text-sm font-mono" />
          </div>
          <div>
            <label className="block text-sm font-medium text-[var(--text)] mb-1">
              {tWM("chatops.bot_token_ref", "Referência do Bot Token (credential_ref)")}
            </label>
            <input value={botTokenRef} onChange={e => setBotTokenRef(e.target.value)}
              placeholder="cred-slack-bot-1"
              className="w-full border border-[var(--border)] rounded-lg px-3 py-2 bg-[var(--surface-2)] text-[var(--text)] text-sm font-mono" />
          </div>
          <div>
            <label className="block text-sm font-medium text-[var(--text)] mb-1">
              {tWM("chatops.inbound_secret", "Secret do Webhook Inbound (para validar comandos recebidos)")}
            </label>
            <input value={inboundSecret} onChange={e => setInboundSecret(e.target.value)}
              placeholder={initial ? tWM("chatops.keep_current", "Deixe em branco para manter o atual") : tWM("chatops.secret_token", "token secreto")}
              type="password"
              className="w-full border border-[var(--border)] rounded-lg px-3 py-2 bg-[var(--surface-2)] text-[var(--text)] text-sm font-mono" />
          </div>
        </div>
        <div className="flex justify-end gap-2 mt-6">
          <button onClick={onClose} className="px-4 py-2 text-sm text-[var(--text-muted)] hover:text-gray-800">{tWM("common.cancel", "Cancelar")}</button>
          <button onClick={() => onSave({ name, platform, webhook_url: webhookUrl, bot_token_ref: botTokenRef, inbound_secret: inboundSecret })}
            disabled={!name}
            className="px-4 py-2 bg-blue-600 text-white text-sm rounded-lg hover:bg-blue-700 disabled:opacity-50">
            {tWM("common.save", "Salvar")}
          </button>
        </div>
      </div>
    </div>
  );
}

// ── Binding modal ─────────────────────────────────────────────────────────────

function BindingModal({ workspaceId, onClose, onSave }: {
  workspaceId: string;
  onClose: () => void;
  onSave: (data: { channel_id: string; channel_name: string; entity_type: string; event_types: string[] }) => void;
}) {
  const [channelId, setChannelId] = useState("");
  const [channelName, setChannelName] = useState("");
  const [entityType, setEntityType] = useState(ENTITY_TYPES[0]);
  const [selectedEvents, setSelectedEvents] = useState<string[]>(["created", "resolved"]);

  function toggleEvent(e: string) {
    setSelectedEvents(prev => prev.includes(e) ? prev.filter(x => x !== e) : [...prev, e]);
  }

  return (
    <div className="fixed inset-0 bg-black/50 flex items-center justify-center z-50 p-4">
      <div className="bg-[var(--surface)] rounded-xl shadow-xl w-full max-w-md p-6">
        <h2 className="text-lg font-semibold text-[var(--text)] mb-4">Novo canal vinculado</h2>
        <div className="space-y-4">
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="block text-sm font-medium text-[var(--text)] mb-1">Channel ID</label>
              <input value={channelId} onChange={e => setChannelId(e.target.value)}
                placeholder="#general ou C1234567"
                className="w-full border border-[var(--border)] rounded-lg px-3 py-2 bg-[var(--surface-2)] text-[var(--text)] text-sm font-mono" />
            </div>
            <div>
              <label className="block text-sm font-medium text-[var(--text)] mb-1">Nome (exibição)</label>
              <input value={channelName} onChange={e => setChannelName(e.target.value)}
                placeholder="#alertas-prod"
                className="w-full border border-[var(--border)] rounded-lg px-3 py-2 bg-[var(--surface-2)] text-[var(--text)] text-sm" />
            </div>
          </div>
          <div>
            <label className="block text-sm font-medium text-[var(--text)] mb-1">Entidade</label>
            <select value={entityType} onChange={e => setEntityType(e.target.value)}
              className="w-full border border-[var(--border)] rounded-lg px-3 py-2 bg-[var(--surface-2)] text-[var(--text)] text-sm">
              {ENTITY_TYPES.map(e => <option key={e} value={e}>{e}</option>)}
            </select>
          </div>
          <div>
            <label className="block text-sm font-medium text-[var(--text)] mb-2">Eventos</label>
            <div className="flex flex-wrap gap-2">
              {EVENT_TYPES.map(e => (
                <button key={e} onClick={() => toggleEvent(e)}
                  className={`px-2 py-1 rounded text-xs font-medium border transition-colors
                    ${selectedEvents.includes(e)
                      ? "bg-blue-600 text-white border-blue-600"
                      : "border-[var(--border)] text-[var(--text-muted)] hover:bg-[var(--surface-2)]"}`}>
                  {e}
                </button>
              ))}
            </div>
          </div>
        </div>
        <div className="flex justify-end gap-2 mt-6">
          <button onClick={onClose} className="px-4 py-2 text-sm text-[var(--text-muted)] hover:text-gray-800">Cancelar</button>
          <button onClick={() => onSave({ channel_id: channelId, channel_name: channelName, entity_type: entityType, event_types: selectedEvents })}
            disabled={!channelId}
            className="px-4 py-2 bg-blue-600 text-white text-sm rounded-lg hover:bg-blue-700 disabled:opacity-50">
            Vincular canal
          </button>
        </div>
      </div>
    </div>
  );
}

// ── Workspace card ────────────────────────────────────────────────────────────

function WorkspaceCard({ ws, onEdit, onDelete, onPing }: {
  ws: Workspace;
  onEdit: () => void;
  onDelete: () => void;
  onPing: () => void;
}) {
  const { t: tWC } = useTranslation();
  const fmt = useFmt();
  const [expanded, setExpanded] = useState(false);
  const [bindingModal, setBindingModal] = useState(false);
  const qc = useQueryClient();

  const { data: bindings = [] } = useQuery<Binding[]>({
    queryKey: ["chatops-bindings", ws.id],
    queryFn: () => api.get<Binding[]>(`${API}/workspaces/${ws.id}/bindings`),
    enabled: expanded,
  });

  const deleteBinding = useMutation({
    mutationFn: (bindingId: string) => api.delete(`${API}/workspaces/${ws.id}/bindings/${bindingId}`),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["chatops-bindings", ws.id] }),
  });

  const createBinding = useMutation({
    mutationFn: (body: object) => api.post(`${API}/workspaces/${ws.id}/bindings`, body),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ["chatops-bindings", ws.id] }); setBindingModal(false); },
  });

  return (
    <div className="bg-[var(--surface)] border border-[var(--border)] rounded-lg overflow-hidden">
      <div className="flex items-center gap-3 p-4">
        <StatusIcon status={ws.status} />
        <div className="flex-1 min-w-0">
          <div className="flex items-center gap-2 flex-wrap">
            <span className="font-medium text-[var(--text)]">{ws.name}</span>
            <PlatformBadge platform={ws.platform} />
            {ws.status === "error" && ws.error_message && (
              <span className="text-xs text-red-500 truncate max-w-xs">{ws.error_message}</span>
            )}
          </div>
          <p className="text-xs text-gray-500 mt-0.5">
            {ws.binding_count} canal{ws.binding_count !== 1 ? "is" : ""} vinculado{ws.binding_count !== 1 ? "s" : ""}
            {ws.last_ping_at && <> · último ping {fmt.dt(ws.last_ping_at)}</>}
          </p>
        </div>
        <div className="flex items-center gap-1.5 shrink-0">
          <button onClick={onPing} title={tWC("chatops.test_webhook", "Testar webhook")}
            className="p-1.5 text-gray-400 hover:text-blue-600 rounded hover:bg-blue-50 dark:hover:bg-blue-900/20">
            <Zap size={15} />
          </button>
          <button onClick={onEdit}
            className="p-1.5 text-gray-400 hover:text-gray-600 rounded hover:bg-[var(--surface-2)]">
            <Edit2 size={15} />
          </button>
          <button onClick={onDelete}
            className="p-1.5 text-gray-400 hover:text-red-500 rounded hover:bg-red-50 dark:hover:bg-red-900/20">
            <Trash2 size={15} />
          </button>
          <button onClick={() => setExpanded(v => !v)}
            className="p-1.5 text-gray-400 hover:text-gray-600">
            {expanded ? <ChevronDown size={15} /> : <ChevronRight size={15} />}
          </button>
        </div>
      </div>

      {expanded && (
        <div className="border-t border-[var(--border)] p-4">
          <div className="flex items-center justify-between mb-3">
            <h4 className="text-sm font-medium text-[var(--text)]">Canais vinculados</h4>
            <button onClick={() => setBindingModal(true)}
              className="flex items-center gap-1 text-xs text-blue-600 hover:text-blue-800 dark:text-blue-400">
              <Plus size={12} /> Vincular canal
            </button>
          </div>
          {bindings.length === 0 ? (
            <p className="text-xs text-gray-400">{tWC("chatops.no_bindings", "Nenhum canal vinculado ainda.")}</p>
          ) : (
            <div className="space-y-2">
              {bindings.map(b => (
                <div key={b.id} className="flex items-center gap-2 text-sm bg-gray-50 rounded-lg px-3 py-2">
                  <Link2 size={13} className="text-blue-500 shrink-0" />
                  <span className="font-mono text-[var(--text)] text-xs">
                    {b.channel_name || b.channel_id}
                  </span>
                  <span className="text-gray-500 text-xs">→ {b.entity_type}</span>
                  <div className="flex flex-wrap gap-1 ml-auto">
                    {b.event_types.map(e => (
                      <span key={e} className="px-1.5 py-0.5 bg-gray-200 text-[var(--text)] rounded text-xs">{e}</span>
                    ))}
                  </div>
                  <button onClick={() => deleteBinding.mutate(b.id)}
                    className="text-gray-400 hover:text-red-500 ml-1">
                    <Trash2 size={12} />
                  </button>
                </div>
              ))}
            </div>
          )}
        </div>
      )}

      {bindingModal && (
        <BindingModal workspaceId={ws.id} onClose={() => setBindingModal(false)}
          onSave={data => createBinding.mutate(data)} />
      )}
    </div>
  );
}

// ── Main page ─────────────────────────────────────────────────────────────────

type Tab = "workspaces" | "messages" | "commands";

export function ChatOpsPage({ tenantId }: Props) {
  const { t } = useTranslation();
  const fmt = useFmt();
  const qc = useQueryClient();
  const [tab, setTab] = useState<Tab>("workspaces");
  const [modal, setModal] = useState<Workspace | null | "new">(null);
  const [deleteWsId, setDeleteWsId] = useState<string | null>(null);

  const { data: stats } = useQuery<Stats>({
    queryKey: ["chatops-stats", tenantId],
    queryFn: () => api.get<Stats>(`${API}/stats`),
    refetchInterval: 15_000,
  });

  const { data: workspaces = [] } = useQuery<Workspace[]>({
    queryKey: ["chatops-workspaces", tenantId],
    queryFn: () => api.get<Workspace[]>(`${API}/workspaces`),
  });

  const { data: messages = [] } = useQuery<OutboundMessage[]>({
    queryKey: ["chatops-messages", tenantId],
    queryFn: () => api.get<OutboundMessage[]>(`${API}/messages?limit=100`),
    enabled: tab === "messages",
  });

  const { data: commands = [] } = useQuery<CommandLog[]>({
    queryKey: ["chatops-commands", tenantId],
    queryFn: () => api.get<CommandLog[]>(`${API}/commands?limit=100`),
    enabled: tab === "commands",
  });

  const saveWorkspace = useMutation({
    mutationFn: (body: { id?: string } & object) => {
      const { id, ...data } = body as { id?: string } & Record<string, unknown>;
      return id
        ? api.put(`${API}/workspaces/${id}`, data)
        : api.post(`${API}/workspaces`, data);
    },
    onSuccess: () => { qc.invalidateQueries({ queryKey: ["chatops-workspaces"] }); setModal(null); },
  });

  const deleteWorkspace = useMutation({
    mutationFn: (id: string) => api.delete(`${API}/workspaces/${id}`),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["chatops-workspaces"] }),
  });

  const pingWorkspace = useMutation({
    mutationFn: (id: string) => api.post(`${API}/workspaces/${id}/ping`),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["chatops-workspaces"] }),
  });

  const TABS: { id: Tab; label: string }[] = [
    { id: "workspaces", label: "Workspaces" },
    { id: "messages", label: t("chatops.tab_messages", "Mensagens enviadas") },
    { id: "commands", label: t("chatops.tab_commands", "Comandos recebidos") },
  ];

  const MSG_STATUS: Record<string, { cls: string; icon: typeof CheckCircle }> = {
    pending: { cls: "text-gray-500", icon: Clock },
    sent:    { cls: "text-green-500", icon: CheckCircle },
    failed:  { cls: "text-red-500", icon: XCircle },
  };

  return (
    <div className="p-6 space-y-6">
      <div className="flex items-center justify-between">
        <h1 className="text-2xl font-bold text-[var(--text)]">
          {t("nav.chatops", "ChatOps")}
        </h1>
        {tab === "workspaces" && (
          <button onClick={() => setModal("new")}
            className="flex items-center gap-2 px-3 py-2 bg-blue-600 text-white text-sm rounded-lg hover:bg-blue-700">
            <Plus size={16} /> {t("chatops.new_workspace", "Novo workspace")}
          </button>
        )}
      </div>

      {/* Stats */}
      {stats && (
        <div className="grid grid-cols-2 md:grid-cols-3 lg:grid-cols-6 gap-3">
          <StatCard icon={MessageSquare} label="Workspaces" value={stats.total_workspaces} color="bg-blue-100 text-blue-600 dark:bg-blue-900 dark:text-blue-300" />
          <StatCard icon={CheckCircle} label={t("chatops.stat_active", "Ativos")} value={stats.active_workspaces} color="bg-green-100 text-green-600 dark:bg-green-900 dark:text-green-300" />
          <StatCard icon={Link2} label={t("chatops.stat_bindings", "Canais vinculados")} value={stats.total_bindings} color="bg-purple-100 text-purple-600 dark:bg-purple-900 dark:text-purple-300" />
          <StatCard icon={Send} label={t("chatops.tab_messages", "Mensagens enviadas")} value={stats.messages_sent} color="bg-teal-100 text-teal-600 dark:bg-teal-900 dark:text-teal-300" />
          <StatCard icon={AlertTriangle} label={t("chatops.stat_failed", "Mensagens falharam")} value={stats.messages_failed} color="bg-red-100 text-red-600 dark:bg-red-900 dark:text-red-300" />
          <StatCard icon={Terminal} label={t("chatops.tab_commands", "Comandos recebidos")} value={stats.commands_received} color="bg-gray-100 text-gray-600" />
        </div>
      )}

      {/* Tabs */}
      <div className="border-b border-[var(--border)] flex gap-6">
        {TABS.map(tabItem => (
          <button key={tabItem.id} onClick={() => setTab(tabItem.id)}
            className={`pb-3 text-sm font-medium transition-colors
              ${tab === tabItem.id
                ? "border-b-2 border-blue-600 text-blue-600"
                : "text-gray-500 hover:text-gray-700"}`}>
            {tabItem.label}
          </button>
        ))}
      </div>

      {/* Workspaces */}
      {tab === "workspaces" && (
        <div className="space-y-3">
          {workspaces.length === 0 ? (
            <div className="text-center py-16 text-gray-500">
              <MessageSquare size={40} className="mx-auto mb-3 opacity-30" />
              <p>{t("chatops.no_workspaces", "Nenhum workspace configurado")}</p>
              <p className="text-xs mt-1 text-gray-400">{t("chatops.no_workspaces_hint", "Adicione um workspace do Slack ou Microsoft Teams para começar.")}</p>
            </div>
          ) : workspaces.map(ws => (
            <WorkspaceCard key={ws.id} ws={ws}
              onEdit={() => setModal(ws)}
              onDelete={() => setDeleteWsId(ws.id)}
              onPing={() => pingWorkspace.mutate(ws.id)} />
          ))}
        </div>
      )}

      {/* Messages */}
      {tab === "messages" && (
        <div className="bg-[var(--surface)] border border-[var(--border)] rounded-lg overflow-hidden">
          {messages.length === 0 ? (
            <div className="text-center py-16 text-gray-500">
              <Send size={36} className="mx-auto mb-3 opacity-30" />
              <p>{t("chatops.no_messages", "Nenhuma mensagem enviada ainda")}</p>
            </div>
          ) : (
            <table className="w-full text-sm">
              <thead className="bg-[var(--surface)]/50 text-xs text-gray-500">
                <tr>
                  <th className="text-left px-4 py-3 font-medium">Workspace</th>
                  <th className="text-left px-4 py-3 font-medium">Canal</th>
                  <th className="text-left px-4 py-3 font-medium">Entidade</th>
                  <th className="text-left px-4 py-3 font-medium">Evento</th>
                  <th className="text-left px-4 py-3 font-medium">Status</th>
                  <th className="text-left px-4 py-3 font-medium">Enviado</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-gray-100">
                {messages.map(m => {
                  const cfg = MSG_STATUS[m.status] ?? MSG_STATUS.pending;
                  const Icon = cfg.icon;
                  return (
                    <tr key={m.id} className="hover:bg-[var(--surface-2)]/30">
                      <td className="px-4 py-2.5">
                        <div className="flex items-center gap-1.5">
                          {m.platform && <PlatformBadge platform={m.platform as Platform} />}
                          <span className="text-[var(--text)]">{m.workspace_name ?? "—"}</span>
                        </div>
                      </td>
                      <td className="px-4 py-2.5 font-mono text-xs text-[var(--text-muted)]">{m.channel_id}</td>
                      <td className="px-4 py-2.5 text-[var(--text-muted)]">{m.entity_type ?? "—"}</td>
                      <td className="px-4 py-2.5 text-[var(--text-muted)]">{m.event_type ?? "—"}</td>
                      <td className="px-4 py-2.5">
                        <div className="flex items-center gap-1">
                          <Icon size={13} className={cfg.cls} />
                          <span className={`text-xs ${cfg.cls}`}>{m.status}</span>
                        </div>
                      </td>
                      <td className="px-4 py-2.5 text-xs text-gray-500">{fmt.dt(m.sent_at ?? m.created_at)}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          )}
        </div>
      )}

      {/* Commands */}
      {tab === "commands" && (
        <div className="bg-[var(--surface)] border border-[var(--border)] rounded-lg overflow-hidden">
          {commands.length === 0 ? (
            <div className="text-center py-16 text-gray-500">
              <Terminal size={36} className="mx-auto mb-3 opacity-30" />
              <p>{t("chatops.no_commands", "Nenhum comando recebido ainda")}</p>
              <p className="text-xs mt-1 text-gray-400">{t("chatops.no_commands_hint", "Configure o endpoint de webhook inbound no seu app do Slack/Teams.")}</p>
            </div>
          ) : (
            <table className="w-full text-sm">
              <thead className="bg-[var(--surface)]/50 text-xs text-gray-500">
                <tr>
                  <th className="text-left px-4 py-3 font-medium">Recebido</th>
                  <th className="text-left px-4 py-3 font-medium">Workspace</th>
                  <th className="text-left px-4 py-3 font-medium">De</th>
                  <th className="text-left px-4 py-3 font-medium">Comando</th>
                  <th className="text-left px-4 py-3 font-medium">Resposta</th>
                  <th className="text-left px-4 py-3 font-medium">Status</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-gray-100">
                {commands.map(c => (
                  <tr key={c.id} className="hover:bg-[var(--surface-2)]/30">
                    <td className="px-4 py-2.5 text-xs text-gray-500 whitespace-nowrap">{fmt.dt(c.received_at)}</td>
                    <td className="px-4 py-2.5">
                      <div className="flex items-center gap-1.5">
                        <PlatformBadge platform={c.platform as Platform} />
                        <span className="text-xs text-[var(--text-muted)]">{c.workspace_name ?? "—"}</span>
                      </div>
                    </td>
                    <td className="px-4 py-2.5 text-xs text-[var(--text-muted)]">{c.sender_name ?? c.channel_id ?? "—"}</td>
                    <td className="px-4 py-2.5 font-mono text-xs text-[var(--text)]">
                      {c.command}{c.args ? ` ${c.args}` : ""}
                    </td>
                    <td className="px-4 py-2.5 text-xs text-gray-500 max-w-xs truncate">{c.response ?? "—"}</td>
                    <td className="px-4 py-2.5">
                      <span className={`text-xs font-medium ${c.status === "ok" ? "text-green-500" : c.status === "error" ? "text-red-500" : "text-gray-400"}`}>
                        {c.status}
                      </span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </div>
      )}

      {/* Modal */}
      {modal && (
        <WorkspaceModal
          initial={modal === "new" ? null : modal}
          onClose={() => setModal(null)}
          onSave={data => saveWorkspace.mutate(modal === "new" ? data : { ...data, id: (modal as Workspace).id })}
        />
      )}
      <ConfirmModal
        open={!!deleteWsId}
        title={t("chatops.delete_workspace", "Excluir workspace")}
        message={t("common.confirm_irreversible", "Tem certeza? Esta ação não pode ser desfeita.")}
        confirmLabel={t("common.delete", "Excluir")}
        onConfirm={() => { deleteWorkspace.mutate(deleteWsId!); setDeleteWsId(null); }}
        onCancel={() => setDeleteWsId(null)}
      />
    </div>
  );
}
