import { Fragment, useState } from "react";
import { useTranslation } from "react-i18next";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { useFmt } from "@/hooks/usePreferences";
import { api } from "@/api/client";
import { Card } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Spinner } from "@/components/ui/spinner";
import { useToast } from "@/components/ui/toast";
import { ConfirmModal } from "@/components/ui/confirm-modal";

interface Template {
  template_id: string;
  name: string;
  report_type: string;
  delivery_email: string;
  enabled: boolean;
  created_at: string;
}

const CRON_PRESETS = [
  { label: "De hora em hora",        value: "0 * * * *" },
  { label: "Todo dia meia-noite",    value: "0 0 * * *" },
  { label: "Todo dia às 8h",         value: "0 8 * * *" },
  { label: "Toda segunda às 8h",     value: "0 8 * * 1" },
  { label: "Primeira do mês",        value: "0 0 1 * *" },
];

interface Schedule {
  report_schedule_id: string;
  template_id: string;
  template_name: string;
  report_type: string;
  delivery_email: string;
  interval_secs?: number | null;
  cron_expression?: string | null;
  timezone?: string;
  last_sent_at?: string;
  next_send_at: string;
  enabled: boolean;
}

interface Delivery {
  delivery_id: string;
  report_type: string;
  recipient: string;
  outcome: string;
  error_detail?: string;
  period_start: string;
  period_end: string;
  row_count?: number;
  delivered_at?: string;
  created_at: string;
}

/** Renders one or more emails from a comma-separated delivery_email string. */
function EmailList({ value }: { value: string }) {
  const { t: tEL } = useTranslation();
  const emails = value ? value.split(",").map(e => e.trim()).filter(Boolean) : [];
  if (emails.length === 0) {
    return <span className="text-[var(--text-muted)]">{tEL("reports.not_configured", "Não configurado")}</span>;
  }
  return (
    <>
      {emails.map(e => (
        <span
          key={e}
          className="inline-block text-[10px] bg-[var(--surface)] border border-[var(--border)] rounded px-1.5 py-0.5 mr-1 mb-0.5 text-[var(--text)]">
          {e}
        </span>
      ))}
    </>
  );
}

const REPORT_TYPES = [
  { value: "alert_summary", label: "Alert Summary" },
  { value: "sla_summary", label: "SLA Breach Summary" },
  { value: "incident_summary", label: "Incident Summary" },
];

const OUTCOME_VARIANTS: Record<string, "muted" | "success" | "danger" | "warning"> = {
  pending: "warning",
  sent: "success",
  failed: "danger",
};


function fmtInterval(s: number) {
  if (s < 7200) return `every ${Math.round(s / 3600)}h`;
  if (s < 86400) return `every ${Math.round(s / 3600)}h`;
  return `every ${Math.round(s / 86400)}d`;
}

function EditTemplateForm({ tenantId, template, onDone }: {
  tenantId: string; template: Template; onDone: () => void;
}) {
  const qc = useQueryClient();
  const { toast } = useToast();
  const { t: tET } = useTranslation();
  const [name, setName] = useState(template.name);
  const [email, setEmail] = useState(template.delivery_email);
  const [enabled, setEnabled] = useState(template.enabled);
  const [err, setErr] = useState<string | null>(null);

  const mut = useMutation({
    mutationFn: () =>
      api.patch(`/api/v1/reports/templates/${template.template_id}`, {
        name, delivery_email: email, enabled,
      }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["report-templates", tenantId] });
      toast("Template atualizado.", "success");
      onDone();
    },
    onError: (e: unknown) => setErr((e as { detail?: string })?.detail ?? "Erro."),
  });

  return (
    <Card className="p-4 space-y-3">
      <h3 className="text-sm font-medium">{tET("reports.edit_template.title", "Editar template")}</h3>
      <div className="flex gap-2">
        <div className="flex-1 space-y-1">
          <label className="text-xs text-[var(--text-muted)]">{tET("reports.form.name", "Nome")} *</label>
          <input value={name} onChange={e => setName(e.target.value)}
            className="w-full text-xs bg-[var(--surface-2)] border border-[var(--border)] rounded px-2 py-1.5 text-[var(--text)] focus:outline-none focus:border-[var(--brand)]" />
        </div>
        <div className="flex-1 space-y-1">
          <label className="text-xs text-[var(--text-muted)]">{tET("reports.form.email", "E-mail")} *</label>
          <input type="email" value={email} onChange={e => setEmail(e.target.value)}
            className="w-full text-xs bg-[var(--surface-2)] border border-[var(--border)] rounded px-2 py-1.5 text-[var(--text)] focus:outline-none focus:border-[var(--brand)]" />
        </div>
      </div>
      <label className="flex items-center gap-2 text-xs text-[var(--text)] cursor-pointer">
        <input type="checkbox" checked={enabled} onChange={e => setEnabled(e.target.checked)} />
        Ativo
      </label>
      {err && <p className="text-xs text-[var(--red)]">{err}</p>}
      <div className="flex gap-2">
        <Button size="sm" onClick={() => { setErr(null); mut.mutate(); }}
          disabled={mut.isPending || !name.trim() || !email.trim()}>
          {mut.isPending ? <Spinner className="w-3 h-3 mr-1" /> : null}Salvar
        </Button>
        <Button variant="secondary" size="sm" onClick={onDone}>{tET("common.cancel", "Cancelar")}</Button>
      </div>
    </Card>
  );
}

function ScheduleModeFields({ mode, intervalHours, setIntervalHours, cronExpr, setCronExpr, timezone, setTimezone }: {
  mode: "interval" | "cron";
  intervalHours: string; setIntervalHours: (v: string) => void;
  cronExpr: string; setCronExpr: (v: string) => void;
  timezone: string; setTimezone: (v: string) => void;
}) {
  const inputCls = "text-xs bg-[var(--surface-2)] border border-[var(--border)] rounded px-2 py-1.5 text-[var(--text)] focus:outline-none focus:border-[var(--brand)]";
  if (mode === "interval") {
    return (
      <div className="space-y-1">
        <label className="text-xs text-[var(--text-muted)]">Intervalo (horas)</label>
        <input type="number" min="1" value={intervalHours}
          onChange={e => setIntervalHours(e.target.value)}
          className={`w-28 ${inputCls}`} />
      </div>
    );
  }
  return (
    <div className="space-y-2">
      <div className="space-y-1">
        <label className="text-xs text-[var(--text-muted)]">Cron expression</label>
        <div className="flex gap-1 items-center">
          <input value={cronExpr} onChange={e => setCronExpr(e.target.value)}
            placeholder="0 8 * * 1"
            className={`flex-1 font-mono ${inputCls}`} />
          <select value="" onChange={e => { if (e.target.value) setCronExpr(e.target.value); }}
            className={`text-xs ${inputCls}`}>
            <option value="">Presets…</option>
            {CRON_PRESETS.map(p => (
              <option key={p.value} value={p.value}>{p.label}</option>
            ))}
          </select>
        </div>
      </div>
      <div className="space-y-1">
        <label className="text-xs text-[var(--text-muted)]">Fuso horário</label>
        <input value={timezone} onChange={e => setTimezone(e.target.value)}
          placeholder="America/Sao_Paulo"
          className={`w-full ${inputCls}`} />
      </div>
    </div>
  );
}

function EditScheduleForm({ tenantId, schedule, onDone }: {
  tenantId: string; schedule: Schedule; onDone: () => void;
}) {
  const qc = useQueryClient();
  const { toast } = useToast();
  const { t: tES } = useTranslation();
  const initMode: "interval" | "cron" = schedule.cron_expression ? "cron" : "interval";
  const [mode, setMode] = useState<"interval" | "cron">(initMode);
  const [intervalHours, setIntervalHours] = useState(
    schedule.interval_secs ? String(Math.round(schedule.interval_secs / 3600)) : "24"
  );
  const [cronExpr, setCronExpr] = useState(schedule.cron_expression ?? "0 8 * * 1");
  const [tz, setTz] = useState(schedule.timezone ?? "UTC");
  const [enabled, setEnabled] = useState(schedule.enabled);
  const [err, setErr] = useState<string | null>(null);

  const mut = useMutation({
    mutationFn: () => {
      const payload: Record<string, unknown> = { enabled };
      if (mode === "interval") {
        payload.interval_secs = parseInt(intervalHours) * 3600;
      } else {
        payload.cron_expression = cronExpr;
        payload.timezone = tz;
      }
      return api.patch(`/api/v1/reports/schedules/${schedule.report_schedule_id}`, payload);
    },
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["report-schedules", tenantId] });
      toast("Agendamento atualizado.", "success");
      onDone();
    },
    onError: (e: unknown) => setErr((e as { detail?: string })?.detail ?? "Erro."),
  });

  return (
    <Card className="p-4 space-y-3">
      <h3 className="text-sm font-medium">{tES("reports.edit_schedule.title", "Editar agendamento")}</h3>
      <div className="flex gap-3">
        {(["interval", "cron"] as const).map(m => (
          <label key={m} className="flex items-center gap-1.5 text-xs cursor-pointer">
            <input type="radio" name="edit-mode" value={m} checked={mode === m}
              onChange={() => setMode(m)} />
            {m === "interval" ? "Intervalo fixo" : "Cron expression"}
          </label>
        ))}
      </div>
      <ScheduleModeFields mode={mode}
        intervalHours={intervalHours} setIntervalHours={setIntervalHours}
        cronExpr={cronExpr} setCronExpr={setCronExpr}
        timezone={tz} setTimezone={setTz} />
      <label className="flex items-center gap-2 text-xs text-[var(--text)] cursor-pointer">
        <input type="checkbox" checked={enabled} onChange={e => setEnabled(e.target.checked)} />
        Ativo
      </label>
      {err && <p className="text-xs text-[var(--red)]">{err}</p>}
      <div className="flex gap-2">
        <Button size="sm" onClick={() => { setErr(null); mut.mutate(); }}
          disabled={mut.isPending || (mode === "interval" ? !intervalHours : !cronExpr)}>
          {mut.isPending ? <Spinner className="w-3 h-3 mr-1" /> : null}Salvar
        </Button>
        <Button variant="secondary" size="sm" onClick={onDone}>{tES("common.cancel", "Cancelar")}</Button>
      </div>
    </Card>
  );
}

function CreateTemplateForm({ tenantId, onDone }: { tenantId: string; onDone: () => void }) {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const [name, setName] = useState("");
  const [type, setType] = useState("alert_summary");
  const [email, setEmail] = useState("");
  const [err, setErr] = useState<string | null>(null);

  const mut = useMutation({
    mutationFn: () =>
      api.post("/api/v1/reports/templates", {
        name, report_type: type, delivery_email: email,
      }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["report-templates", tenantId] });
      onDone();
    },
    onError: (e: unknown) => setErr((e as { detail?: string })?.detail ?? "Failed."),
  });

  return (
    <Card className="p-4 space-y-3">
      <h3 className="text-sm font-medium">{t("reports.newTemplateTitle")}</h3>
      <div className="space-y-1">
        <label className="text-xs text-[var(--text-muted)]">{t("reports.policyName")} *</label>
        <input value={name} onChange={e => setName(e.target.value)}
          placeholder="e.g. Weekly alert digest"
          className="w-full text-xs bg-[var(--surface-2)] border border-[var(--border)] rounded px-2 py-1.5 text-[var(--text)] focus:outline-none focus:border-[var(--brand)]" />
      </div>
      <div className="flex gap-2">
        <div className="flex-1 space-y-1">
          <label className="text-xs text-[var(--text-muted)]">{t("reports.reportType")}</label>
          <select value={type} onChange={e => setType(e.target.value)}
            className="w-full text-xs bg-[var(--surface-2)] border border-[var(--border)] rounded px-2 py-1.5 text-[var(--text)] focus:outline-none focus:border-[var(--brand)]">
            {REPORT_TYPES.map(t => (
              <option key={t.value} value={t.value}>{t.label}</option>
            ))}
          </select>
        </div>
        <div className="flex-1 space-y-1">
          <label className="text-xs text-[var(--text-muted)]">{t("reports.deliveryEmail")} *</label>
          <input type="email" value={email} onChange={e => setEmail(e.target.value)}
            placeholder="ops@example.com"
            className="w-full text-xs bg-[var(--surface-2)] border border-[var(--border)] rounded px-2 py-1.5 text-[var(--text)] focus:outline-none focus:border-[var(--brand)]" />
        </div>
      </div>
      {err && <p className="text-xs text-[var(--red)]">{err}</p>}
      <div className="flex gap-2">
        <Button size="sm" onClick={() => { setErr(null); mut.mutate(); }}
          disabled={mut.isPending || !name.trim() || !email.trim()}>
          {mut.isPending ? <Spinner className="w-3 h-3 mr-1" /> : null}{t("escalation.create")}
        </Button>
        <Button variant="secondary" size="sm" onClick={onDone}>{t("common.cancel")}</Button>
      </div>
    </Card>
  );
}

function AddScheduleForm({ tenantId, templates, onDone }: {
  tenantId: string; templates: Template[]; onDone: () => void;
}) {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const [templateId, setTemplateId] = useState(templates[0]?.template_id ?? "");
  const [mode, setMode] = useState<"interval" | "cron">("interval");
  const [intervalHours, setIntervalHours] = useState("24");
  const [cronExpr, setCronExpr] = useState("0 8 * * 1");
  const [tz, setTz] = useState("UTC");
  const [err, setErr] = useState<string | null>(null);

  const mut = useMutation({
    mutationFn: () => {
      const payload: Record<string, unknown> = { template_id: templateId };
      if (mode === "interval") {
        payload.interval_secs = parseInt(intervalHours) * 3600;
      } else {
        payload.cron_expression = cronExpr;
        payload.timezone = tz;
      }
      return api.post("/api/v1/reports/schedules", payload);
    },
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["report-schedules", tenantId] });
      onDone();
    },
    onError: (e: unknown) => setErr((e as { detail?: string })?.detail ?? "Failed."),
  });

  const inputCls = "w-full text-xs bg-[var(--surface-2)] border border-[var(--border)] rounded px-2 py-1.5 text-[var(--text)] focus:outline-none focus:border-[var(--brand)]";

  return (
    <Card className="p-4 space-y-3">
      <h3 className="text-sm font-medium">{t("reports.scheduleReportTitle")}</h3>
      <div className="space-y-1">
        <label className="text-xs text-[var(--text-muted)]">{t("reports.colTemplate")}</label>
        <select value={templateId} onChange={e => setTemplateId(e.target.value)}
          className={inputCls}>
          {templates.filter(t => t.enabled).map(t => (
            <option key={t.template_id} value={t.template_id}>{t.name}</option>
          ))}
        </select>
      </div>
      <div className="flex gap-3">
        {(["interval", "cron"] as const).map(m => (
          <label key={m} className="flex items-center gap-1.5 text-xs cursor-pointer">
            <input type="radio" name="add-mode" value={m} checked={mode === m}
              onChange={() => setMode(m)} />
            {m === "interval" ? "Intervalo fixo" : "Cron expression"}
          </label>
        ))}
      </div>
      <ScheduleModeFields mode={mode}
        intervalHours={intervalHours} setIntervalHours={setIntervalHours}
        cronExpr={cronExpr} setCronExpr={setCronExpr}
        timezone={tz} setTimezone={setTz} />
      {err && <p className="text-xs text-[var(--red)]">{err}</p>}
      <div className="flex gap-2">
        <Button size="sm" onClick={() => { setErr(null); mut.mutate(); }}
          disabled={mut.isPending || !templateId || (mode === "interval" ? !intervalHours : !cronExpr)}>
          {mut.isPending ? <Spinner className="w-3 h-3 mr-1" /> : null}{t("automation.schedule")}
        </Button>
        <Button variant="secondary" size="sm" onClick={onDone}>{t("common.cancel")}</Button>
      </div>
    </Card>
  );
}

function ScheduleSubscribersPanel({ scheduleId }: { scheduleId: string }) {
  const qc = useQueryClient();
  const { toast } = useToast();
  const { t: tSS } = useTranslation();
  const [newEmail, setNewEmail] = useState("");

  const subscribers = useQuery({
    queryKey: ["schedule-subscribers", scheduleId],
    queryFn: () => api.get<string[]>(`/api/v1/reports/schedules/${scheduleId}/subscribers`),
  });

  const addMut = useMutation({
    mutationFn: (email: string) =>
      api.post(`/api/v1/reports/schedules/${scheduleId}/subscribers`, { email }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["schedule-subscribers", scheduleId] });
      setNewEmail("");
      toast("Assinante adicionado.", "success");
    },
    onError: (e: unknown) =>
      toast((e as { detail?: string })?.detail ?? "Erro ao adicionar assinante.", "error"),
  });

  const removeMut = useMutation({
    mutationFn: (email: string) =>
      api.delete(
        `/api/v1/reports/schedules/${scheduleId}/subscribers/${encodeURIComponent(email)}`
      ),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["schedule-subscribers", scheduleId] });
      toast("Assinante removido.", "success");
    },
    onError: (e: unknown) =>
      toast((e as { detail?: string })?.detail ?? "Erro ao remover assinante.", "error"),
  });

  return (
    <div className="px-4 py-3 bg-[var(--surface-2)] border-t border-[var(--border)] space-y-2">
      <h4 className="text-xs font-medium text-[var(--text)]">{tSS("reports.subscribers.title", "Assinantes")}</h4>

      {subscribers.isLoading ? (
        <Spinner className="w-4 h-4" />
      ) : (
        <div className="flex flex-wrap gap-1.5 min-h-[1.5rem]">
          {(subscribers.data ?? []).length === 0 ? (
            <span className="text-[10px] text-[var(--text-muted)]">{tSS("reports.subscribers.none", "Nenhum assinante.")}</span>
          ) : (
            (subscribers.data ?? []).map(email => (
              <span
                key={email}
                className="flex items-center gap-1 text-[10px] bg-[var(--surface)] border border-[var(--border)] rounded px-1.5 py-0.5 text-[var(--text)]">
                {email}
                <button
                  onClick={() => removeMut.mutate(email)}
                  disabled={removeMut.isPending}
                  title="Remover assinante"
                  className="text-[var(--text-muted)] hover:text-[var(--red)] disabled:opacity-40 leading-none font-medium">
                  ×
                </button>
              </span>
            ))
          )}
        </div>
      )}

      <div className="flex gap-2 items-center pt-1">
        <input
          type="email"
          value={newEmail}
          onChange={e => setNewEmail(e.target.value)}
          onKeyDown={e => {
            if (e.key === "Enter" && newEmail.trim()) {
              addMut.mutate(newEmail.trim());
            }
          }}
          placeholder="cliente@empresa.com"
          className="flex-1 text-xs bg-[var(--surface)] border border-[var(--border)] rounded px-2 py-1.5 text-[var(--text)] focus:outline-none focus:border-[var(--brand)]"
        />
        <Button
          size="sm"
          onClick={() => addMut.mutate(newEmail.trim())}
          disabled={addMut.isPending || !newEmail.trim()}>
          {addMut.isPending ? <Spinner className="w-3 h-3 mr-1" /> : null}
          Adicionar
        </Button>
      </div>
    </div>
  );
}

interface PreviewData {
  report_type: string;
  headers: string[];
  rows: (string | null)[][];
  count: number;
  total: number;
  truncated: boolean;
}

function ReportPreviewModal({
  reportType,
  onClose,
}: {
  reportType: string;
  onClose: () => void;
}) {
  const { t: tRP } = useTranslation();
  const label = REPORT_TYPES.find((r) => r.value === reportType)?.label ?? reportType;
  const q = useQuery<PreviewData>({
    queryKey: ["report-preview", reportType],
    queryFn: () => api.get<PreviewData>(`/api/v1/reports/preview/${reportType}?limit=100`),
  });

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/50"
      onClick={(e) => { if (e.target === e.currentTarget) onClose(); }}
    >
      <div
        className="bg-[var(--surface)] border border-[var(--border)] rounded-lg shadow-xl
                   w-full max-w-4xl mx-4 max-h-[80vh] flex flex-col"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-center justify-between px-4 py-3 border-b border-[var(--border)]">
          <div>
            <h3 className="text-sm font-semibold text-[var(--text)]">Preview — {label}</h3>
            {q.data && (
              <p className="text-[10px] text-[var(--text-muted)] mt-0.5">
                {q.data.count} {q.data.truncated ? `de ${q.data.total}` : ""} linha(s) · últimos 30 dias
                {q.data.truncated && " · truncado em 100"}
              </p>
            )}
          </div>
          <button
            onClick={onClose}
            className="text-[var(--text-muted)] hover:text-[var(--text)] text-lg leading-none px-1"
          >
            ✕
          </button>
        </div>

        <div className="overflow-auto flex-1 p-0">
          {q.isLoading ? (
            <div className="flex justify-center py-10"><Spinner /></div>
          ) : q.isError ? (
            <p className="text-xs text-[var(--red)] p-4">{tRP("reports.preview.load_error", "Erro ao carregar preview.")}</p>
          ) : !q.data || q.data.rows.length === 0 ? (
            <p className="text-xs text-[var(--text-muted)] p-4">{tRP("reports.preview.no_data", "Nenhum dado nos últimos 30 dias.")}</p>
          ) : (
            <table className="w-full text-xs">
              <thead className="bg-[var(--surface-2)] sticky top-0">
                <tr className="text-left text-[var(--text-muted)] text-[10px] uppercase tracking-wider">
                  {q.data.headers.map((h) => (
                    <th key={h} className="px-4 py-2.5 font-medium whitespace-nowrap">{h}</th>
                  ))}
                </tr>
              </thead>
              <tbody className="divide-y divide-[var(--border)]">
                {q.data.rows.map((row, i) => (
                  <tr key={i} className="hover:bg-[var(--surface-2)] transition-colors">
                    {row.map((cell, j) => (
                      <td key={j} className="px-4 py-2 text-[var(--text)] font-mono text-[10px] max-w-[200px] truncate">
                        {cell ?? "—"}
                      </td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </div>

        <div className="px-4 py-3 border-t border-[var(--border)] flex justify-end">
          <Button variant="secondary" size="sm" onClick={onClose}>{tRP("common.close", "Fechar")}</Button>
        </div>
      </div>
    </div>
  );
}

export function ReportsPage({ tenantId }: { tenantId: string }) {
  const fmt = useFmt();
  const { t } = useTranslation();
  const qc = useQueryClient();
  const { toast } = useToast();
  const [tab, setTab] = useState<"templates" | "schedules" | "history">("templates");
  const [creatingTemplate, setCreatingTemplate] = useState(false);
  const [creatingSchedule, setCreatingSchedule] = useState(false);
  const [confirmDeleteTemplateId, setConfirmDeleteTemplateId] = useState<string | null>(null);
  const [confirmDeleteScheduleId, setConfirmDeleteScheduleId] = useState<string | null>(null);
  const [expandedScheduleId, setExpandedScheduleId] = useState<string | null>(null);
  const [previewType, setPreviewType] = useState<string | null>(null);
  const [editingTemplateId, setEditingTemplateId] = useState<string | null>(null);
  const [editingScheduleId, setEditingScheduleId] = useState<string | null>(null);

  const templates = useQuery({
    queryKey: ["report-templates", tenantId],
    queryFn: () => api.get<Template[]>("/api/v1/reports/templates"),
  });
  const schedules = useQuery({
    queryKey: ["report-schedules", tenantId],
    queryFn: () => api.get<Schedule[]>("/api/v1/reports/schedules"),
    enabled: tab === "schedules",
  });
  const deliveries = useQuery({
    queryKey: ["report-deliveries", tenantId],
    queryFn: () => api.get<Delivery[]>("/api/v1/reports/deliveries"),
    enabled: tab === "history",
  });

  const deleteTemplateMut = useMutation({
    mutationFn: (id: string) => api.delete(`/api/v1/reports/templates/${id}`),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["report-templates", tenantId] });
      setConfirmDeleteTemplateId(null);
      toast("Template excluído.", "success");
    },
    onError: () => { setConfirmDeleteTemplateId(null); toast("Erro ao excluir template.", "error"); },
  });

  const deleteScheduleMut = useMutation({
    mutationFn: (id: string) => api.delete(`/api/v1/reports/schedules/${id}`),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["report-schedules", tenantId] });
      setConfirmDeleteScheduleId(null);
      toast("Agendamento excluído.", "success");
    },
    onError: () => { setConfirmDeleteScheduleId(null); toast("Erro ao excluir agendamento.", "error"); },
  });

  const triggerTemplateMut = useMutation({
    mutationFn: (template_id: string) =>
      api.post(`/api/v1/reports/templates/${template_id}/trigger`, {}),
    onSuccess: () => toast("Relatório enviado.", "success"),
    onError: () => toast("Erro ao enviar relatório.", "error"),
  });

  const retryDeliveryMut = useMutation({
    mutationFn: (delivery_id: string) =>
      api.post(`/api/v1/reports/deliveries/${delivery_id}/retry`, {}),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["report-deliveries", tenantId] });
      toast("Reenvio enfileirado.", "success");
    },
    onError: () => toast("Erro ao reenviar.", "error"),
  });

  const tabs = [
    { id: "templates" as const, label: t("reports.tabTemplates") },
    { id: "schedules" as const, label: t("reports.tabSchedules") },
    { id: "history" as const, label: t("reports.tabHistory") },
  ];

  const templateToDelete = (templates.data ?? []).find((t) => t.template_id === confirmDeleteTemplateId);
  const scheduleToDelete = (schedules.data ?? []).find((s) => s.report_schedule_id === confirmDeleteScheduleId);

  return (
    <div className="space-y-4">
      <div className="flex items-center justify-between">
        <div>
          <h2 className="text-base font-semibold">{t("reports.title")}</h2>
          <p className="text-xs text-[var(--text-muted)] mt-0.5">
            {t("reports.subtitle")}
          </p>
        </div>
        {tab === "templates" && !creatingTemplate && (
          <Button size="sm" onClick={() => setCreatingTemplate(true)}>{t("reports.newTemplate")}</Button>
        )}
        {tab === "schedules" && !creatingSchedule && (
          <Button size="sm" onClick={() => setCreatingSchedule(true)}>{t("reports.scheduleReport")}</Button>
        )}
      </div>

      {creatingTemplate && tab === "templates" && (
        <CreateTemplateForm tenantId={tenantId} onDone={() => setCreatingTemplate(false)} />
      )}
      {editingTemplateId && tab === "templates" && (() => {
        const tpl = (templates.data ?? []).find(t => t.template_id === editingTemplateId);
        return tpl ? (
          <EditTemplateForm tenantId={tenantId} template={tpl}
            onDone={() => setEditingTemplateId(null)} />
        ) : null;
      })()}
      {creatingSchedule && tab === "schedules" && (
        <AddScheduleForm
          tenantId={tenantId}
          templates={templates.data ?? []}
          onDone={() => setCreatingSchedule(false)}
        />
      )}
      {editingScheduleId && tab === "schedules" && (() => {
        const sched = (schedules.data ?? []).find(s => s.report_schedule_id === editingScheduleId);
        return sched ? (
          <EditScheduleForm tenantId={tenantId} schedule={sched}
            onDone={() => setEditingScheduleId(null)} />
        ) : null;
      })()}

      <div className="flex gap-1 border-b border-[var(--border)]">
        {tabs.map(tabItem => (
          <button key={tabItem.id} onClick={() => setTab(tabItem.id)}
            className={[
              "px-3 py-1.5 text-xs font-medium rounded-t transition-colors",
              tab === tabItem.id
                ? "bg-[var(--surface-2)] text-[var(--brand)] border-b-2 border-[var(--brand)]"
                : "text-[var(--text-muted)] hover:text-[var(--text)]",
            ].join(" ")}>
            {tabItem.label}
          </button>
        ))}
      </div>

      {tab === "templates" && (
        <Card className="p-0 overflow-hidden">
          {templates.isLoading ? (
            <div className="flex justify-center py-8"><Spinner /></div>
          ) : (templates.data ?? []).length === 0 ? (
            <p className="text-xs text-[var(--text-muted)] p-4">{t("reports.noTemplates")}</p>
          ) : (
            <table className="w-full text-xs">
              <thead className="bg-[var(--surface-2)]">
                <tr className="text-left text-[var(--text-muted)] uppercase tracking-wider text-[10px]">
                  <th className="px-4 py-2.5 font-medium">{t("reports.colName")}</th>
                  <th className="px-4 py-2.5 font-medium">{t("reports.colType")}</th>
                  <th className="px-4 py-2.5 font-medium">{t("reports.colDeliveryEmail")}</th>
                  <th className="px-4 py-2.5 font-medium">{t("common.status")}</th>
                  <th className="px-4 py-2.5 font-medium"></th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[var(--border)]">
                {(templates.data ?? []).map(tpl => (
                  <tr key={tpl.template_id} className="hover:bg-[var(--surface-2)] transition-colors">
                    <td className="px-4 py-2.5 font-medium text-[var(--text)]">{tpl.name}</td>
                    <td className="px-4 py-2.5 text-[var(--text-muted)]">
                      {REPORT_TYPES.find(r => r.value === tpl.report_type)?.label ?? tpl.report_type}
                    </td>
                    <td className="px-4 py-2.5"><EmailList value={tpl.delivery_email} /></td>
                    <td className="px-4 py-2.5">
                      <Badge variant={tpl.enabled ? "success" : "muted"}>
                        {tpl.enabled ? t("common.active") : t("common.disabled")}
                      </Badge>
                    </td>
                    <td className="px-4 py-2.5">
                      <div className="flex items-center gap-3">
                        <button
                          onClick={() => setPreviewType(tpl.report_type)}
                          className="text-[10px] text-[var(--text-muted)] hover:text-[var(--text)] underline">
                          Visualizar
                        </button>
                        <button
                          onClick={() => setEditingTemplateId(
                            editingTemplateId === tpl.template_id ? null : tpl.template_id
                          )}
                          className="text-[10px] text-[var(--brand)] hover:underline">
                          Editar
                        </button>
                        {tpl.enabled && (
                          <button
                            onClick={() => triggerTemplateMut.mutate(tpl.template_id)}
                            disabled={triggerTemplateMut.isPending}
                            className="text-[10px] text-[var(--brand)] hover:underline disabled:opacity-40">
                            Enviar agora
                          </button>
                        )}
                        <button
                          onClick={() => setConfirmDeleteTemplateId(tpl.template_id)}
                          className="text-[10px] text-[var(--text-muted)] hover:text-[var(--red)] underline">
                          Excluir
                        </button>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </Card>
      )}

      {tab === "schedules" && (
        <Card className="p-0 overflow-hidden">
          {schedules.isLoading ? (
            <div className="flex justify-center py-8"><Spinner /></div>
          ) : (schedules.data ?? []).length === 0 ? (
            <p className="text-xs text-[var(--text-muted)] p-4">{t("reports.noSchedules")}</p>
          ) : (
            <table className="w-full text-xs">
              <thead className="bg-[var(--surface-2)]">
                <tr className="text-left text-[var(--text-muted)] uppercase tracking-wider text-[10px]">
                  <th className="px-4 py-2.5 font-medium">{t("reports.colTemplate")}</th>
                  <th className="px-4 py-2.5 font-medium">{t("reports.colDeliveryEmail")}</th>
                  <th className="px-4 py-2.5 font-medium">{t("reports.colInterval")}</th>
                  <th className="px-4 py-2.5 font-medium">{t("reports.colNextSend")}</th>
                  <th className="px-4 py-2.5 font-medium"></th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[var(--border)]">
                {(schedules.data ?? []).map(s => (
                  <Fragment key={s.report_schedule_id}>
                    <tr className="hover:bg-[var(--surface-2)] transition-colors">
                      <td className="px-4 py-2.5 font-medium text-[var(--text)]">{s.template_name}</td>
                      <td className="px-4 py-2.5"><EmailList value={s.delivery_email} /></td>
                      <td className="px-4 py-2.5 text-[var(--text-muted)]">{fmtInterval(s.interval_secs)}</td>
                      <td className="px-4 py-2.5 text-[var(--text-muted)] whitespace-nowrap">
                        {fmt.dt(s.next_send_at)}
                      </td>
                      <td className="px-4 py-2.5">
                        <div className="flex items-center gap-3">
                          <button
                            onClick={() =>
                              setExpandedScheduleId(
                                expandedScheduleId === s.report_schedule_id
                                  ? null
                                  : s.report_schedule_id
                              )
                            }
                            className="text-[10px] text-[var(--brand)] hover:underline">
                            {expandedScheduleId === s.report_schedule_id
                              ? "Fechar"
                              : "Assinantes"}
                          </button>
                          <button
                            onClick={() => setEditingScheduleId(
                              editingScheduleId === s.report_schedule_id ? null : s.report_schedule_id
                            )}
                            className="text-[10px] text-[var(--brand)] hover:underline">
                            Editar
                          </button>
                          <button
                            onClick={() => setConfirmDeleteScheduleId(s.report_schedule_id)}
                            className="text-[10px] text-[var(--text-muted)] hover:text-[var(--red)] underline">
                            Excluir
                          </button>
                        </div>
                      </td>
                    </tr>
                    {expandedScheduleId === s.report_schedule_id && (
                      <tr>
                        <td colSpan={5} className="p-0">
                          <ScheduleSubscribersPanel scheduleId={s.report_schedule_id} />
                        </td>
                      </tr>
                    )}
                  </Fragment>
                ))}
              </tbody>
            </table>
          )}
        </Card>
      )}

      {tab === "history" && (
        <Card className="p-0 overflow-hidden">
          {deliveries.isLoading ? (
            <div className="flex justify-center py-8"><Spinner /></div>
          ) : (deliveries.data ?? []).length === 0 ? (
            <p className="text-xs text-[var(--text-muted)] p-4">{t("reports.noDeliveries")}</p>
          ) : (
            <table className="w-full text-xs">
              <thead className="bg-[var(--surface-2)]">
                <tr className="text-left text-[var(--text-muted)] uppercase tracking-wider text-[10px]">
                  <th className="px-4 py-2.5 font-medium">{t("reports.colOutcome")}</th>
                  <th className="px-4 py-2.5 font-medium">{t("reports.colType")}</th>
                  <th className="px-4 py-2.5 font-medium">{t("reports.colRecipient")}</th>
                  <th className="px-4 py-2.5 font-medium">{t("reports.colPeriod")}</th>
                  <th className="px-4 py-2.5 font-medium">{t("reports.colRows")}</th>
                  <th className="px-4 py-2.5 font-medium">{t("reports.colSentAt")}</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[var(--border)]">
                {(deliveries.data ?? []).map(d => (
                  <tr key={d.delivery_id} className="hover:bg-[var(--surface-2)] transition-colors">
                    <td className="px-4 py-2.5">
                      <div className="flex items-center gap-2">
                        <Badge variant={OUTCOME_VARIANTS[d.outcome] ?? "muted"}>{d.outcome}</Badge>
                        {d.outcome === "failed" && (
                          <button
                            onClick={() => retryDeliveryMut.mutate(d.delivery_id)}
                            disabled={retryDeliveryMut.isPending}
                            title={d.error_detail ?? undefined}
                            className="text-[10px] text-[var(--brand)] hover:underline disabled:opacity-40">
                            Retry
                          </button>
                        )}
                      </div>
                    </td>
                    <td className="px-4 py-2.5 text-[var(--text-muted)]">
                      {REPORT_TYPES.find(r => r.value === d.report_type)?.label ?? d.report_type}
                    </td>
                    <td className="px-4 py-2.5 text-[var(--text-muted)]">{d.recipient}</td>
                    <td className="px-4 py-2.5 text-[var(--text-muted)] whitespace-nowrap text-[10px]">
                      {fmt.d(d.period_start)} → {d.period_end ? fmt.d(d.period_end) : "—"}
                    </td>
                    <td className="px-4 py-2.5 text-[var(--text-muted)]">
                      {d.row_count ?? "—"}
                    </td>
                    <td className="px-4 py-2.5 text-[var(--text-muted)] whitespace-nowrap">
                      {fmt.dt(d.delivered_at)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </Card>
      )}

      {previewType && (
        <ReportPreviewModal
          reportType={previewType}
          onClose={() => setPreviewType(null)}
        />
      )}

      {/* Confirm delete template */}
      {confirmDeleteTemplateId && templateToDelete && (
        <ConfirmModal
          title="Excluir template"
          description={`Excluir permanentemente o template "${templateToDelete.name}"? Agendamentos associados também serão removidos.`}
          confirmLabel="Excluir"
          cancelLabel="Cancelar"
          destructive={true}
          isPending={deleteTemplateMut.isPending}
          onConfirm={() => deleteTemplateMut.mutate(confirmDeleteTemplateId)}
          onCancel={() => setConfirmDeleteTemplateId(null)}
        />
      )}

      {/* Confirm delete schedule */}
      {confirmDeleteScheduleId && scheduleToDelete && (
        <ConfirmModal
          title="Excluir agendamento"
          description={`Excluir permanentemente o agendamento do template "${scheduleToDelete.template_name}"?`}
          confirmLabel="Excluir"
          cancelLabel="Cancelar"
          destructive={true}
          isPending={deleteScheduleMut.isPending}
          onConfirm={() => deleteScheduleMut.mutate(confirmDeleteScheduleId)}
          onCancel={() => setConfirmDeleteScheduleId(null)}
        />
      )}
    </div>
  );
}
