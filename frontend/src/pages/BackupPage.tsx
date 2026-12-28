import { useState } from "react";
import { ConfirmModal } from "@/components/ui/confirm-modal";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { api } from "@/api/client";
import { useFmt } from "@/hooks/usePreferences";
import { useTranslation } from "react-i18next";
import {
  HardDrive, Plus, Play, Trash2, ChevronDown, ChevronRight,
  CheckCircle, XCircle, Clock, AlertCircle, RefreshCw, Edit2
} from "lucide-react";

interface LastSnapshot {
  snapshot_id: string;
  status: string;
  created_at: string;
  size_bytes: number | null;
  finished_at: string | null;
}

interface BackupJob {
  job_id: string;
  name: string;
  description: string | null;
  schedule_cron: string | null;
  target_type: string;
  target_path: string;
  pre_commands: string[];
  post_commands: string[];
  retention_days: number;
  max_snapshots: number;
  enabled: boolean;
  created_at: string;
  last_snapshot: LastSnapshot | null;
}

interface Snapshot {
  snapshot_id: string;
  job_id: string;
  status: string;
  triggered_by: string;
  started_at: string | null;
  finished_at: string | null;
  size_bytes: number | null;
  checksum_sha256: string | null;
  snapshot_path: string | null;
  error_message: string | null;
  created_at: string;
  duration_s: number | null;
}

interface Stats {
  active_jobs: number;
  snapshots_24h: number;
  success_24h: number;
  failed_24h: number;
  pending_total: number;
  total_bytes_stored: number;
}

const TARGET_TYPES = ["local", "s3", "sftp", "nfs", "rsync"];

function formatBytes(bytes: number | null): string {
  if (bytes === null || bytes === 0) return "—";
  const units = ["B", "KB", "MB", "GB", "TB"];
  let v = bytes;
  let i = 0;
  while (v >= 1024 && i < units.length - 1) { v /= 1024; i++; }
  return `${v.toFixed(1)} ${units[i]}`;
}

function formatDuration(s: number | null): string {
  if (s === null) return "—";
  if (s < 60) return `${s}s`;
  if (s < 3600) return `${Math.floor(s / 60)}m ${s % 60}s`;
  return `${Math.floor(s / 3600)}h ${Math.floor((s % 3600) / 60)}m`;
}

function StatusIcon({ status }: { status: string }) {
  if (status === "success") return <CheckCircle size={14} className="text-green-500" />;
  if (status === "failed") return <XCircle size={14} className="text-red-500" />;
  if (status === "running") return <RefreshCw size={14} className="text-blue-500 animate-spin" />;
  if (status === "pending") return <Clock size={14} className="text-yellow-500" />;
  if (status === "cancelled") return <AlertCircle size={14} className="text-gray-400" />;
  return <Clock size={14} className="text-gray-400" />;
}

function StatusBadge({ status }: { status: string }) {
  const cls: Record<string, string> = {
    success: "bg-green-100 text-green-700 dark:bg-green-900/30 dark:text-green-400",
    failed: "bg-red-100 text-red-700 dark:bg-red-900/30 dark:text-red-400",
    running: "bg-blue-100 text-blue-700 dark:bg-blue-900/30 dark:text-blue-400",
    pending: "bg-yellow-100 text-yellow-700 dark:bg-yellow-900/30 dark:text-yellow-400",
    cancelled: "bg-gray-100 text-gray-500",
  };
  return (
    <span className={`inline-flex items-center gap-1 px-2 py-0.5 rounded text-xs font-medium ${cls[status] || cls.pending}`}>
      <StatusIcon status={status} />
      {status}
    </span>
  );
}

function SnapshotList({ jobId, tenantId }: { jobId: string; tenantId: string }) {
  const { t } = useTranslation();
  const fmt = useFmt();
  const [deleteSnapId, setDeleteSnapId] = useState<string | null>(null);
  const { data: snaps = [], isLoading } = useQuery<Snapshot[]>({
    queryKey: ["backup-snapshots", tenantId, jobId],
    queryFn: () => api.get<Snapshot[]>(`/api/v1/backup/jobs/${jobId}/snapshots`),
  });
  const qc = useQueryClient();
  const del = useMutation({
    mutationFn: (sid: string) => api.delete(`/api/v1/backup/snapshots/${sid}`),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ["backup-snapshots", tenantId, jobId] }); qc.invalidateQueries({ queryKey: ["backup-jobs", tenantId] }); },
  });

  if (isLoading) return <div className="p-4 text-sm text-gray-400">{t("backup.snapshotList.loading","Carregando...")}</div>;
  if (!snaps.length) return <div className="p-4 text-sm text-gray-400">{t("backup.snapshotList.empty","Nenhum snapshot.")}</div>;

  return (
    <div className="border-t border-[var(--border)]">
      <table className="w-full text-xs">
        <thead>
          <tr className="text-gray-500 bg-[var(--surface)]/50">
            <th className="px-3 py-2 text-left font-medium">{t("backup.snapshotList.colStatus","Status")}</th>
            <th className="px-3 py-2 text-left font-medium">{t("backup.snapshotList.colStarted","Iniciado")}</th>
            <th className="px-3 py-2 text-left font-medium">{t("backup.snapshotList.colDuration","Duração")}</th>
            <th className="px-3 py-2 text-left font-medium">{t("backup.snapshotList.colSize","Tamanho")}</th>
            <th className="px-3 py-2 text-left font-medium">{t("backup.snapshotList.colTrigger","Trigger")}</th>
            <th className="px-3 py-2 text-left font-medium">{t("backup.snapshotList.colSha256","SHA256")}</th>
            <th className="px-3 py-2 text-left font-medium">{t("backup.snapshotList.colPath","Caminho")}</th>
            <th className="px-3 py-2"></th>
          </tr>
        </thead>
        <tbody>
          {snaps.map((s) => (
            <tr key={s.snapshot_id} className="border-t border-gray-100">
              <td className="px-3 py-2"><StatusBadge status={s.status} /></td>
              <td className="px-3 py-2 text-[var(--text-muted)]">
                {s.started_at ? fmt.dt(s.started_at) : "—"}
              </td>
              <td className="px-3 py-2 text-[var(--text-muted)]">{formatDuration(s.duration_s)}</td>
              <td className="px-3 py-2 text-[var(--text-muted)]">{formatBytes(s.size_bytes)}</td>
              <td className="px-3 py-2 text-gray-500">{s.triggered_by}</td>
              <td className="px-3 py-2 font-mono text-gray-400 max-w-[120px] truncate" title={s.checksum_sha256 || undefined}>
                {s.checksum_sha256 ? s.checksum_sha256.slice(0, 12) + "…" : "—"}
              </td>
              <td className="px-3 py-2 text-gray-400 max-w-[160px] truncate" title={s.snapshot_path || undefined}>
                {s.snapshot_path || "—"}
              </td>
              <td className="px-3 py-2">
                {s.error_message && (
                  <span className="text-red-500" title={s.error_message}>⚠</span>
                )}
                <button
                  onClick={() => setDeleteSnapId(s.snapshot_id)}
                  className="ml-2 text-gray-400 hover:text-red-500"
                >
                  <Trash2 size={12} />
                </button>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      <ConfirmModal
        open={!!deleteSnapId}
        title={t("backup.snapshotList.deleteTitle","Excluir snapshot")}
        message={t("backup.deleteConfirm","Tem certeza? Esta ação não pode ser desfeita.")}
        confirmLabel={t("common.delete","Excluir")}
        onConfirm={() => { del.mutate(deleteSnapId!); setDeleteSnapId(null); }}
        onCancel={() => setDeleteSnapId(null)}
      />
    </div>
  );
}

function JobModal({
  job,
  onClose,
  tenantId,
}: {
  job?: BackupJob | null;
  onClose: () => void;
  tenantId: string;
}) {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const [form, setForm] = useState({
    name: job?.name ?? "",
    description: job?.description ?? "",
    schedule_cron: job?.schedule_cron ?? "",
    target_type: job?.target_type ?? "local",
    target_path: job?.target_path ?? "",
    pre_commands: (job?.pre_commands ?? []).join("\n"),
    post_commands: (job?.post_commands ?? []).join("\n"),
    retention_days: job?.retention_days ?? 30,
    max_snapshots: job?.max_snapshots ?? 10,
    enabled: job?.enabled ?? true,
  });

  const save = useMutation({
    mutationFn: async () => {
      const payload = {
        ...form,
        pre_commands: form.pre_commands.split("\n").map((s) => s.trim()).filter(Boolean),
        post_commands: form.post_commands.split("\n").map((s) => s.trim()).filter(Boolean),
      };
      if (job) {
        await api.put(`/api/v1/backup/jobs/${job.job_id}`, payload);
      } else {
        await api.post("/api/v1/backup/jobs", payload);
      }
    },
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["backup-jobs", tenantId] });
      onClose();
    },
  });

  const fld = (key: keyof typeof form, label: string, type: string = "text", extra?: React.InputHTMLAttributes<HTMLInputElement>) => (
    <div>
      <label className="block text-xs font-medium text-[var(--text-muted)] mb-1">{label}</label>
      <input
        type={type}
        value={String(form[key])}
        onChange={(e) => setForm((p) => ({ ...p, [key]: type === "number" ? Number(e.target.value) : e.target.value }))}
        className="w-full px-3 py-2 rounded border border-[var(--border)] bg-[var(--surface)] text-sm text-[var(--text)] focus:outline-none focus:ring-2 focus:ring-blue-500"
        {...extra}
      />
    </div>
  );

  return (
    <div className="fixed inset-0 bg-black/50 flex items-center justify-center z-50 p-4">
      <div className="bg-[var(--surface)] rounded-xl shadow-2xl w-full max-w-lg max-h-[90vh] overflow-y-auto">
        <div className="p-5 border-b border-[var(--border)] flex items-center justify-between">
          <h3 className="text-base font-semibold text-[var(--text)]">
{job ? t("backup.jobModal.editTitle","Editar job") : t("backup.jobModal.newTitle","Novo job de backup")}
          </h3>
          <button onClick={onClose} className="text-gray-400 hover:text-gray-600 text-xl leading-none">×</button>
        </div>
        <div className="p-5 flex flex-col gap-4">
          {fld("name", t("backup.jobModal.nameLabel","Nome *"))}
          {fld("description", t("backup.jobModal.descLabel","Descrição"))}
          {fld("schedule_cron", t("backup.jobModal.cronLabel","Agendamento (cron)"), "text", { placeholder: "ex: 0 2 * * *" })}
          <div>
            <label className="block text-xs font-medium text-[var(--text-muted)] mb-1">{t("backup.jobModal.targetTypeLabel","Tipo de destino")}</label>
            <select
              value={form.target_type}
              onChange={(e) => setForm((p) => ({ ...p, target_type: e.target.value }))}
              className="w-full px-3 py-2 rounded border border-[var(--border)] bg-[var(--surface)] text-sm text-[var(--text)] focus:outline-none focus:ring-2 focus:ring-blue-500"
            >
              {TARGET_TYPES.map((t) => <option key={t} value={t}>{t}</option>)}
            </select>
          </div>
          {fld("target_path", t("backup.jobModal.targetPathLabel","Caminho / URL de destino"), "text", { placeholder: "/backups ou s3://bucket/path" })}
          <div className="grid grid-cols-2 gap-3">
            {fld("retention_days", t("backup.jobModal.retentionLabel","Retenção (dias)"), "number")}
            {fld("max_snapshots", t("backup.jobModal.maxSnapshotsLabel","Máx. snapshots"), "number")}
          </div>
          <div>
            <label className="block text-xs font-medium text-[var(--text-muted)] mb-1">{t("backup.jobModal.preCommandsLabel","Comandos pré-backup (um por linha)")}</label>
            <textarea
              value={form.pre_commands}
              onChange={(e) => setForm((p) => ({ ...p, pre_commands: e.target.value }))}
              rows={3}
              className="w-full px-3 py-2 rounded border border-[var(--border)] bg-[var(--surface)] text-sm text-[var(--text)] font-mono focus:outline-none focus:ring-2 focus:ring-blue-500"
              placeholder="pg_dump -U postgres mydb > /tmp/db.sql"
            />
          </div>
          <div>
            <label className="block text-xs font-medium text-[var(--text-muted)] mb-1">{t("backup.jobModal.postCommandsLabel","Comandos pós-backup (um por linha)")}</label>
            <textarea
              value={form.post_commands}
              onChange={(e) => setForm((p) => ({ ...p, post_commands: e.target.value }))}
              rows={2}
              className="w-full px-3 py-2 rounded border border-[var(--border)] bg-[var(--surface)] text-sm text-[var(--text)] font-mono focus:outline-none focus:ring-2 focus:ring-blue-500"
              placeholder="rm /tmp/db.sql"
            />
          </div>
          <label className="flex items-center gap-2 cursor-pointer">
            <input
              type="checkbox"
              checked={form.enabled}
              onChange={(e) => setForm((p) => ({ ...p, enabled: e.target.checked }))}
              className="rounded"
            />
            <span className="text-sm text-[var(--text)]">{t("backup.jobModal.enabled","Habilitado")}</span>
          </label>
          {save.isError && (
            <p className="text-xs text-red-500">{String(save.error)}</p>
          )}
        </div>
        <div className="p-5 border-t border-[var(--border)] flex justify-end gap-2">
          <button onClick={onClose} className="px-4 py-2 rounded-lg text-sm text-[var(--text-muted)] hover:bg-[var(--surface-2)]">
            {t("common.cancel","Cancelar")}
          </button>
          <button
            onClick={() => save.mutate()}
            disabled={save.isPending || !form.name.trim()}
            className="px-4 py-2 rounded-lg text-sm font-medium bg-blue-600 text-white hover:bg-blue-700 disabled:opacity-50"
          >
            {save.isPending ? t("backup.jobModal.saving","Salvando…") : t("common.save","Salvar")}
          </button>
        </div>
      </div>
    </div>
  );
}

export function BackupPage({ tenantId }: { tenantId: string }) {
  const { t } = useTranslation();
  const fmt = useFmt();
  const qc = useQueryClient();
  const [expanded, setExpanded] = useState<Set<string>>(new Set());
  const [modal, setModal] = useState<{ open: boolean; job?: BackupJob | null }>({ open: false });
  const [deleteJobId, setDeleteJobId] = useState<string | null>(null);

  const { data: jobs = [], isLoading } = useQuery<BackupJob[]>({
    queryKey: ["backup-jobs", tenantId],
    queryFn: () => api.get<BackupJob[]>("/api/v1/backup/jobs"),
    refetchInterval: 15000,
  });

  const { data: stats } = useQuery<Stats>({
    queryKey: ["backup-stats", tenantId],
    queryFn: () => api.get<Stats>("/api/v1/backup/stats"),
    refetchInterval: 15000,
  });

  const trigger = useMutation({
    mutationFn: (jobId: string) => api.post(`/api/v1/backup/jobs/${jobId}/trigger`),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ["backup-jobs", tenantId] }); },
  });

  const deleteJob = useMutation({
    mutationFn: (jobId: string) => api.delete(`/api/v1/backup/jobs/${jobId}`),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ["backup-jobs", tenantId] }); },
  });

  const toggleExpand = (id: string) => {
    setExpanded((prev) => {
      const n = new Set(prev);
      n.has(id) ? n.delete(id) : n.add(id);
      return n;
    });
  };

  const statCards = [
    { label: t("backup.stats.activeJobs","Jobs ativos"), value: stats?.active_jobs ?? "—", color: "text-blue-600 dark:text-blue-400" },
    { label: t("backup.stats.snapshots24h","Snapshots 24h"), value: stats?.snapshots_24h ?? "—", color: "text-[var(--text)]" },
    { label: t("backup.stats.success24h","Sucesso 24h"), value: stats?.success_24h ?? "—", color: "text-green-600 dark:text-green-400" },
    { label: t("backup.stats.failed24h","Falhas 24h"), value: stats?.failed_24h ?? "—", color: "text-red-600 dark:text-red-400" },
    { label: t("backup.stats.pending","Pendentes"), value: stats?.pending_total ?? "—", color: "text-yellow-600 dark:text-yellow-400" },
    { label: t("backup.stats.totalStored","Total armazenado"), value: formatBytes(stats?.total_bytes_stored ?? null), color: "text-[var(--text)]" },
  ];

  return (
    <div className="p-6 max-w-6xl mx-auto">
      <div className="flex items-center justify-between mb-6">
        <div className="flex items-center gap-3">
          <HardDrive size={22} className="text-blue-500" />
          <h1 className="text-xl font-semibold text-[var(--text)]">{t("nav.backup", "Backup")}</h1>
        </div>
        <button
          onClick={() => setModal({ open: true, job: null })}
          className="flex items-center gap-2 px-4 py-2 rounded-lg bg-blue-600 text-white text-sm font-medium hover:bg-blue-700"
        >
          <Plus size={15} /> {t("backup.newJob","Novo job")}
        </button>
      </div>

      {/* Stats */}
      <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-3 mb-6">
        {statCards.map((c) => (
          <div key={c.label} className="bg-[var(--surface)] rounded-xl border border-[var(--border)] p-3 text-center">
            <div className={`text-2xl font-bold ${c.color}`}>{c.value}</div>
            <div className="text-xs text-gray-500 mt-0.5">{c.label}</div>
          </div>
        ))}
      </div>

      {/* Job list */}
      {isLoading ? (
        <div className="text-sm text-gray-400">{t("backup.loading","Carregando jobs...")}</div>
      ) : jobs.length === 0 ? (
        <div className="text-center py-16 text-gray-400">
          <HardDrive size={32} className="mx-auto mb-3 opacity-30" />
          <p className="text-sm">{t("backup.empty","Nenhum job de backup configurado.")}</p>
        </div>
      ) : (
        <div className="bg-[var(--surface)] rounded-xl border border-[var(--border)] overflow-hidden">
          {jobs.map((job, idx) => {
            const isOpen = expanded.has(job.job_id);
            return (
              <div key={job.job_id} className={idx > 0 ? "border-t border-gray-100" : ""}>
                {/* Job row */}
                <div className="flex items-center gap-3 px-4 py-3 hover:bg-[var(--surface-2)]/30">
                  <button onClick={() => toggleExpand(job.job_id)} className="text-gray-400 hover:text-gray-600 flex-shrink-0">
                    {isOpen ? <ChevronDown size={16} /> : <ChevronRight size={16} />}
                  </button>
                  <div className="flex-1 min-w-0">
                    <div className="flex items-center gap-2 flex-wrap">
                      <span className="font-medium text-sm text-[var(--text)]">{job.name}</span>
                      <span className="text-xs text-gray-400 bg-[var(--surface-2)] px-1.5 py-0.5 rounded">{job.target_type}</span>
                      {!job.enabled && <span className="text-xs text-gray-400 italic">{t("backup.disabled","desabilitado")}</span>}
                      {job.schedule_cron && (
                        <span className="text-xs text-gray-400 font-mono">{job.schedule_cron}</span>
                      )}
                    </div>
                    {job.description && (
                      <p className="text-xs text-gray-400 mt-0.5 truncate">{job.description}</p>
                    )}
                    <p className="text-xs text-gray-400 mt-0.5 font-mono truncate">{job.target_path || "—"}</p>
                  </div>
                  <div className="flex-shrink-0 text-right">
                    {job.last_snapshot ? (
                      <div className="flex flex-col items-end gap-0.5">
                        <StatusBadge status={job.last_snapshot.status} />
                        <span className="text-xs text-gray-400">
                          {fmt.d(job.last_snapshot.created_at)}
                          {job.last_snapshot.size_bytes ? ` · ${formatBytes(job.last_snapshot.size_bytes)}` : ""}
                        </span>
                      </div>
                    ) : (
                      <span className="text-xs text-gray-400">{t("backup.noSnapshot","sem snapshot")}</span>
                    )}
                  </div>
                  <div className="flex-shrink-0 flex items-center gap-1">
                    <button
                      onClick={() => trigger.mutate(job.job_id)}
                      disabled={trigger.isPending}
                      title={t("backup.runNow","Executar agora")}
                      className="p-1.5 rounded text-gray-400 hover:text-blue-500 hover:bg-blue-50 dark:hover:bg-blue-900/30"
                    >
                      <Play size={14} />
                    </button>
                    <button
                      onClick={() => setModal({ open: true, job })}
                      title={t("common.edit","Editar")}
                      className="p-1.5 rounded text-gray-400 hover:text-gray-600 hover:bg-[var(--surface-2)]"
                    >
                      <Edit2 size={14} />
                    </button>
                    <button
                      onClick={() => setDeleteJobId(job.job_id)}
                      title={t("common.delete","Excluir")}
                      className="p-1.5 rounded text-gray-400 hover:text-red-500 hover:bg-red-50 dark:hover:bg-red-900/30"
                    >
                      <Trash2 size={14} />
                    </button>
                  </div>
                </div>

                {/* Snapshots expandable */}
                {isOpen && <SnapshotList jobId={job.job_id} tenantId={tenantId} />}
              </div>
            );
          })}
        </div>
      )}

      {modal.open && (
        <JobModal job={modal.job} onClose={() => setModal({ open: false })} tenantId={tenantId} />
      )}
      <ConfirmModal
        open={!!deleteJobId}
        title={t("backup.deleteTitle","Excluir job de backup")}
        message={t("backup.deleteConfirm","Tem certeza? Esta ação não pode ser desfeita.")}
        confirmLabel={t("common.delete","Excluir")}
        onConfirm={() => { deleteJob.mutate(deleteJobId!); setDeleteJobId(null); }}
        onCancel={() => setDeleteJobId(null)}
      />
    </div>
  );
}
