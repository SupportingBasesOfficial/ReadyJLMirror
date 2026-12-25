import { useState, Fragment } from "react";
import { useTranslation } from "react-i18next";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { useFmt } from "@/hooks/usePreferences";
import { api } from "@/api/client";
import { Card, CardHeader } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Spinner } from "@/components/ui/spinner";
import { useToast } from "@/components/ui/toast";
import { UserPlus, Copy, Check, X, ShieldOff, ShieldCheck, Trash2, KeyRound, Pencil, Monitor, Plus, Settings } from "lucide-react";

interface User {
  principal_id: string;
  idp_subject_ref: string;
  active: boolean;
  created_at: string | null;
  role: string;
  membership_state: string;
  email: string;
  first_name: string;
  last_name: string;
  kc_enabled: boolean;
  last_login: string | null;
  mfa_enabled: boolean | null;
}

const ROLES = ["admin", "operator", "viewer", "auditor"] as const;
type Role = typeof ROLES[number];

function roleVariant(role: string): "warning" | "success" | "muted" {
  if (role === "admin" || role === "tenant_admin") return "warning";
  if (role === "operator") return "success";
  return "muted";
}

function fullName(u: User): string {
  return [u.first_name, u.last_name].filter(Boolean).join(" ") || u.email || u.idp_subject_ref;
}

function initials(u: User): string {
  const name = [u.first_name, u.last_name].filter(Boolean).join(" ");
  if (name) return name.split(" ").map((w) => w[0]).join("").slice(0, 2).toUpperCase();
  if (u.email) return u.email[0].toUpperCase();
  return "?";
}

// ── Copy button ─────────────────────────────────────────────────────────────
function CopyButton({ text }: { text: string }) {
  const [copied, setCopied] = useState(false);
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(text);
    } catch {
      const el = document.createElement("textarea");
      el.value = text;
      document.body.appendChild(el);
      el.select();
      document.execCommand("copy");
      document.body.removeChild(el);
    }
    setCopied(true);
    setTimeout(() => setCopied(false), 2000);
  };
  return (
    <button
      onClick={copy}
      className="inline-flex items-center gap-1 px-2 py-1 rounded text-xs
        border border-[var(--border)] bg-[var(--surface-2)]
        text-[var(--text-muted)] hover:text-[var(--text)] cursor-pointer transition-colors"
    >
      {copied ? <Check size={11} /> : <Copy size={11} />}
    </button>
  );
}

// ── Modal overlay ────────────────────────────────────────────────────────────
function Modal({ onClose, children }: { onClose: () => void; children: React.ReactNode }) {
  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/60"
      onClick={(e) => e.target === e.currentTarget && onClose()}
    >
      <div
        className="relative w-full max-w-md rounded-xl border border-[var(--border)]
          bg-[var(--surface)] shadow-2xl p-6"
      >
        <button
          onClick={onClose}
          className="absolute top-3 right-3 text-[var(--text-muted)]
            hover:text-[var(--text)] cursor-pointer"
        >
          <X size={16} />
        </button>
        {children}
      </div>
    </div>
  );
}

// ── Invite modal ─────────────────────────────────────────────────────────────
function InviteModal({
  onClose,
  onCreated,
}: {
  onClose: () => void;
  onCreated: (email: string, pwd: string) => void;
}) {
  const { t } = useTranslation();
  const [email, setEmail] = useState("");
  const [firstName, setFirstName] = useState("");
  const [lastName, setLastName] = useState("");
  const [role, setRole] = useState<Role>("viewer");
  const [error, setError] = useState<string | null>(null);
  const qc = useQueryClient();

  const invite = useMutation({
    mutationFn: () =>
      api.post<{ principal_id: string; temp_password: string }>(
        "/api/v1/admin/users",
        { email: email.trim(), first_name: firstName.trim(), last_name: lastName.trim(), role }
      ),
    onSuccess: (data) => {
      qc.invalidateQueries({ queryKey: ["admin-users"] });
      onCreated(email.trim(), data.temp_password);
    },
    onError: (e: Error) => setError(e.message),
  });

  const inputCls =
    "w-full px-2.5 py-1.5 rounded border border-[var(--border)] " +
    "bg-[var(--surface-2)] text-[var(--text)] text-sm focus:outline-none " +
    "focus:ring-1 focus:ring-[var(--brand)]";

  return (
    <Modal onClose={onClose}>
      <h3 className="text-sm font-semibold mb-4">{t("users.inviteTitle")}</h3>
      <div className="space-y-3">
        <div className="grid grid-cols-2 gap-2">
          <div>
            <label className="block text-xs text-[var(--text-muted)] mb-1">
              {t("users.firstName")} <span className="text-[var(--red)]">*</span>
            </label>
            <input
              className={inputCls}
              value={firstName}
              onChange={(e) => setFirstName(e.target.value)}
              placeholder="Maria"
            />
          </div>
          <div>
            <label className="block text-xs text-[var(--text-muted)] mb-1">
              {t("users.lastName")}
            </label>
            <input
              className={inputCls}
              value={lastName}
              onChange={(e) => setLastName(e.target.value)}
              placeholder="Silva"
            />
          </div>
        </div>
        <div>
          <label className="block text-xs text-[var(--text-muted)] mb-1">
            {t("users.email")} <span className="text-[var(--red)]">*</span>
          </label>
          <input
            type="email"
            className={inputCls}
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            placeholder="maria@empresa.com"
          />
        </div>
        <div>
          <label className="block text-xs text-[var(--text-muted)] mb-1">{t("users.role")}</label>
          <select
            className={inputCls + " cursor-pointer"}
            value={role}
            onChange={(e) => setRole(e.target.value as Role)}
          >
            {ROLES.map((r) => (
              <option key={r} value={r}>{r}</option>
            ))}
          </select>
        </div>
        {error && <p className="text-xs text-[var(--red)]">{error}</p>}
        <div className="flex gap-2 pt-1">
          <Button
            onClick={() => invite.mutate()}
            disabled={!email.trim() || !firstName.trim() || invite.isPending}
            className="flex-1"
          >
            {invite.isPending ? <Spinner className="w-3 h-3" /> : t("users.createUser")}
          </Button>
          <Button variant="ghost" onClick={onClose} className="flex-1">
            {t("common.cancel")}
          </Button>
        </div>
      </div>
    </Modal>
  );
}

// ── Temp password modal ───────────────────────────────────────────────────────
function TempPasswordModal({
  email,
  password,
  onClose,
}: {
  email: string;
  password: string;
  onClose: () => void;
}) {
  const { t } = useTranslation();
  return (
    <Modal onClose={onClose}>
      <div className="flex flex-col items-center gap-4 text-center">
        <div className="w-10 h-10 rounded-full bg-[var(--brand)] flex items-center justify-center">
          <UserPlus size={18} className="text-white" />
        </div>
        <div>
          <h3 className="text-sm font-semibold">{t("users.userCreated")}</h3>
          <p className="text-xs text-[var(--text-muted)] mt-1">
            {t("users.shareCredentials")}
          </p>
        </div>
        <div className="w-full space-y-2 text-left">
          <div>
            <p className="text-xs text-[var(--text-muted)] mb-1">{t("users.accessEmail")}</p>
            <div className="flex items-center gap-2 px-2.5 py-1.5 rounded border border-[var(--border)] bg-[var(--surface-2)]">
              <span className="text-sm flex-1 font-mono">{email}</span>
              <CopyButton text={email} />
            </div>
          </div>
          <div>
            <p className="text-xs text-[var(--text-muted)] mb-1">{t("users.tempPassword")}</p>
            <div className="flex items-center gap-2 px-2.5 py-1.5 rounded border border-[var(--border)] bg-[var(--surface-2)]">
              <span className="text-sm flex-1 font-mono tracking-widest">{password}</span>
              <CopyButton text={password} />
            </div>
          </div>
        </div>
        <p className="text-[10px] text-[var(--text-muted)]">
          {t("users.changePasswordHint")}
        </p>
        <Button onClick={onClose} className="w-full">{t("users.understood")}</Button>
      </div>
    </Modal>
  );
}

// ── Edit user modal ───────────────────────────────────────────────────────────
function EditUserModal({ user, onClose }: { user: User; onClose: () => void }) {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const { toast } = useToast();
  const [firstName, setFirstName] = useState(user.first_name);
  const [lastName, setLastName] = useState(user.last_name);
  const [email, setEmail] = useState(user.email);
  const [emailError, setEmailError] = useState("");

  const update = useMutation({
    mutationFn: () =>
      api.patch(`/api/v1/admin/users/${user.principal_id}`, {
        first_name: firstName.trim() || undefined,
        last_name: lastName.trim() || undefined,
        email: email.trim() !== user.email ? email.trim() : undefined,
      }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["admin-users"] });
      toast("Usuário atualizado", "success");
      onClose();
    },
    onError: (e: Error) => toast(e.message || "Erro ao atualizar", "error"),
  });

  const inputCls =
    "w-full px-2.5 py-1.5 rounded border border-[var(--border)] " +
    "bg-[var(--surface-2)] text-[var(--text)] text-sm focus:outline-none " +
    "focus:ring-1 focus:ring-[var(--brand)]";

  function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    if (email && (!email.includes("@") || email.length < 3)) {
      setEmailError(t("users.invalidEmail"));
      return;
    }
    setEmailError("");
    update.mutate();
  }

  return (
    <Modal onClose={onClose}>
      <h3 className="text-sm font-semibold mb-4">{t("users.editTitle")}</h3>
      <form onSubmit={handleSubmit} className="space-y-3">
        <div className="grid grid-cols-2 gap-2">
          <div>
            <label className="block text-xs text-[var(--text-muted)] mb-1">{t("users.firstName")}</label>
            <input
              className={inputCls}
              value={firstName}
              onChange={(e) => setFirstName(e.target.value)}
              placeholder="Maria"
            />
          </div>
          <div>
            <label className="block text-xs text-[var(--text-muted)] mb-1">{t("users.lastName")}</label>
            <input
              className={inputCls}
              value={lastName}
              onChange={(e) => setLastName(e.target.value)}
              placeholder="Silva"
            />
          </div>
        </div>
        <div>
          <label className="block text-xs text-[var(--text-muted)] mb-1">{t("users.email")}</label>
          <input
            type="email"
            className={inputCls}
            value={email}
            onChange={(e) => { setEmail(e.target.value); setEmailError(""); }}
          />
          {emailError && <p className="text-[11px] text-[var(--red)] mt-1">{emailError}</p>}
        </div>
        <div className="flex gap-2 pt-1">
          <Button type="submit" disabled={update.isPending} className="flex-1">
            {update.isPending ? <Spinner className="w-3 h-3" /> : t("common.save")}
          </Button>
          <Button variant="ghost" type="button" onClick={onClose} className="flex-1">
            {t("common.cancel")}
          </Button>
        </div>
      </form>
    </Modal>
  );
}

// ── Confirm dialog ────────────────────────────────────────────────────────────
function ConfirmModal({
  title,
  message,
  confirmLabel,
  danger,
  isPending,
  onConfirm,
  onClose,
}: {
  title: string;
  message: string;
  confirmLabel: string;
  danger?: boolean;
  isPending?: boolean;
  onConfirm: () => void;
  onClose: () => void;
}) {
  const { t } = useTranslation();
  return (
    <Modal onClose={onClose}>
      <h3 className="text-sm font-semibold mb-2">{title}</h3>
      <p className="text-xs text-[var(--text-muted)] mb-4">{message}</p>
      <div className="flex gap-2">
        <Button
          onClick={onConfirm}
          disabled={isPending}
          className={`flex-1 ${danger ? "bg-[var(--red)] hover:opacity-90" : ""}`}
        >
          {isPending ? <Spinner className="w-3 h-3" /> : confirmLabel}
        </Button>
        <Button variant="ghost" onClick={onClose} className="flex-1">
          {t("common.cancel")}
        </Button>
      </div>
    </Modal>
  );
}

// ── Role cell (inline edit) ───────────────────────────────────────────────────
function RoleCell({ user }: { user: User }) {
  const [editing, setEditing] = useState(false);
  const [role, setRole] = useState(user.role as Role);
  const qc = useQueryClient();

  const update = useMutation({
    mutationFn: (r: Role) =>
      api.patch(`/api/v1/admin/users/${user.principal_id}/role`, { role: r }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["admin-users"] });
      setEditing(false);
    },
  });

  if (!editing) {
    return (
      <button
        onClick={() => setEditing(true)}
        className="cursor-pointer"
      >
        <Badge variant={roleVariant(user.role)}>{user.role}</Badge>
      </button>
    );
  }

  return (
    <div className="flex items-center gap-1">
      <select
        autoFocus
        value={role}
        onChange={(e) => setRole(e.target.value as Role)}
        className="px-1 py-0.5 rounded border border-[var(--border)] bg-[var(--surface-2)]
          text-[var(--text)] text-xs cursor-pointer"
      >
        {ROLES.map((r) => (
          <option key={r} value={r}>{r}</option>
        ))}
      </select>
      <button
        onClick={() => update.mutate(role)}
        disabled={update.isPending}
        className="text-[var(--brand)] cursor-pointer disabled:opacity-50"
      >
        {update.isPending ? <Spinner className="w-3 h-3" /> : <Check size={13} />}
      </button>
      <button
        onClick={() => { setRole(user.role as Role); setEditing(false); }}
        className="text-[var(--text-muted)] cursor-pointer"
      >
        <X size={13} />
      </button>
    </div>
  );
}

// ── TV tokens section ─────────────────────────────────────────────────────────

interface DisplayToken {
  principal_id: string;
  tenant_id: string;
  label: string;
  created_at: string | null;
  expires_at: string | null;
  retired: boolean;
}

function TvTokenNewModal({
  onClose,
  onCreated,
}: {
  onClose: () => void;
  onCreated: (token: string, label: string) => void;
}) {
  const { t: tTN } = useTranslation();
  const [label, setLabel] = useState("");
  const [expiryDays, setExpiryDays] = useState("");
  const [error, setError] = useState<string | null>(null);
  const qc = useQueryClient();

  const create = useMutation({
    mutationFn: () =>
      api.post<{ principal_id: string; token: string; label: string }>(
        "/api/v1/admin/display-tokens",
        {
          label: label.trim(),
          expires_in_days: expiryDays ? parseInt(expiryDays) : undefined,
        }
      ),
    onSuccess: (data) => {
      qc.invalidateQueries({ queryKey: ["display-tokens"] });
      onCreated(data.token, data.label);
    },
    onError: (e: Error) => setError(e.message),
  });

  const inputCls =
    "w-full px-2.5 py-1.5 rounded border border-[var(--border)] " +
    "bg-[var(--surface-2)] text-[var(--text)] text-sm focus:outline-none " +
    "focus:ring-1 focus:ring-[var(--brand)]";

  return (
    <Modal onClose={onClose}>
      <h3 className="text-sm font-semibold mb-4">{tTN("users.tv_token.new_title", "Novo token TV")}</h3>
      <div className="space-y-3">
        <div>
          <label className="block text-xs text-[var(--text-muted)] mb-1">
            Rótulo <span className="text-[var(--red)]">*</span>
          </label>
          <input
            className={inputCls}
            value={label}
            onChange={(e) => setLabel(e.target.value)}
            placeholder="TV Recepção"
          />
        </div>
        <div>
          <label className="block text-xs text-[var(--text-muted)] mb-1">
            Expirar em (dias) — opcional
          </label>
          <input
            type="number"
            min={1}
            className={inputCls}
            value={expiryDays}
            onChange={(e) => setExpiryDays(e.target.value)}
            placeholder="365"
          />
        </div>
        {error && <p className="text-xs text-[var(--red)]">{error}</p>}
        <div className="flex gap-2 pt-1">
          <Button
            onClick={() => create.mutate()}
            disabled={!label.trim() || create.isPending}
            className="flex-1"
          >
            {create.isPending ? <Spinner className="w-3 h-3" /> : "Criar token"}
          </Button>
          <Button variant="ghost" onClick={onClose} className="flex-1">
            Cancelar
          </Button>
        </div>
      </div>
    </Modal>
  );
}

function TvTokenRevealModal({
  token,
  label,
  onClose,
}: {
  token: string;
  label: string;
  onClose: () => void;
}) {
  const { t: tTR } = useTranslation();
  return (
    <Modal onClose={onClose}>
      <div className="flex flex-col items-center gap-4 text-center">
        <div className="w-10 h-10 rounded-full bg-[var(--brand)] flex items-center justify-center">
          <Monitor size={18} className="text-white" />
        </div>
        <div>
          <h3 className="text-sm font-semibold">Token criado: {label}</h3>
          <p className="text-xs text-[var(--text-muted)] mt-1">
            Copie agora — não será exibido novamente.
          </p>
        </div>
        <div className="w-full text-left">
          <p className="text-xs text-[var(--text-muted)] mb-1">{tTR("users.tv_token.token_label", "Token")}</p>
          <div className="flex items-center gap-2 px-2.5 py-1.5 rounded border border-[var(--border)] bg-[var(--surface-2)]">
            <span className="text-xs flex-1 font-mono break-all">{token}</span>
            <CopyButton text={token} />
          </div>
        </div>
        <Button onClick={onClose} className="w-full">{tTR("common.understood", "Entendido")}</Button>
      </div>
    </Modal>
  );
}

interface DeviceConfig {
  principal_id: string;
  brightness: number;
  theme: string;
  rotation: number;
  default_view: string;
  label: string | null;
  updated_at: string | null;
}

function TvDeviceConfigPanel({ principalId, currentLabel, onClose }: {
  principalId: string;
  currentLabel: string;
  onClose: () => void;
}) {
  const fmt = useFmt();
  const qc = useQueryClient();
  const { toast } = useToast();
  const { t: tDC } = useTranslation();

  const q = useQuery<DeviceConfig>({
    queryKey: ["tv-device-config", principalId],
    queryFn: () => api.get<DeviceConfig>(`/api/v1/admin/display-tokens/${principalId}/config`),
  });

  const [label, setLabel] = useState(currentLabel);
  const [brightness, setBrightness] = useState<number | null>(null);
  const [theme, setTheme] = useState<string | null>(null);
  const [rotation, setRotation] = useState<number | null>(null);
  const [defaultView, setDefaultView] = useState<string | null>(null);

  const cfg = q.data;
  const eff = {
    brightness: brightness ?? cfg?.brightness ?? 100,
    theme: theme ?? cfg?.theme ?? "dark",
    rotation: rotation ?? cfg?.rotation ?? 0,
    default_view: defaultView ?? cfg?.default_view ?? "dashboard",
  };

  const mut = useMutation({
    mutationFn: () =>
      api.patch(`/api/v1/admin/display-tokens/${principalId}/config`, {
        label,
        brightness: eff.brightness,
        theme: eff.theme,
        rotation: eff.rotation,
        default_view: eff.default_view,
      }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["display-tokens"] });
      qc.invalidateQueries({ queryKey: ["tv-device-config", principalId] });
      toast("Configuração salva.", "success");
      onClose();
    },
    onError: (e: Error) => toast(e.message || "Erro ao salvar.", "error"),
  });

  const inputCls =
    "w-full text-xs bg-[var(--surface-2)] border border-[var(--border)] rounded px-2 py-1.5 " +
    "text-[var(--text)] focus:outline-none focus:border-[var(--brand)]";

  return (
    <tr>
      <td colSpan={4} className="p-0">
        <div className="px-4 py-3 bg-[var(--surface-2)] border-t border-[var(--border)] space-y-3">
          {q.isLoading ? (
            <Spinner className="w-4 h-4" />
          ) : (
            <>
              <div className="grid grid-cols-2 gap-3 sm:grid-cols-3">
                <div className="space-y-1">
                  <label className="text-[10px] text-[var(--text-muted)]">{tDC("users.tv_token.label_field", "Rótulo")}</label>
                  <input value={label} onChange={e => setLabel(e.target.value)} className={inputCls} />
                </div>
                <div className="space-y-1">
                  <label className="text-[10px] text-[var(--text-muted)]">{tDC("users.tv_token.default_view", "Vista padrão")}</label>
                  <select
                    value={eff.default_view}
                    onChange={e => setDefaultView(e.target.value)}
                    className={inputCls}
                  >
                    {["dashboard", "alerts", "incidents", "monitoring"].map(v => (
                      <option key={v} value={v}>{v}</option>
                    ))}
                  </select>
                </div>
                <div className="space-y-1">
                  <label className="text-[10px] text-[var(--text-muted)]">{tDC("users.tv_token.theme", "Tema")}</label>
                  <select
                    value={eff.theme}
                    onChange={e => setTheme(e.target.value)}
                    className={inputCls}
                  >
                    <option value="dark">Dark</option>
                    <option value="light">Light</option>
                    <option value="auto">Auto</option>
                  </select>
                </div>
                <div className="space-y-1">
                  <label className="text-[10px] text-[var(--text-muted)]">Brilho: {eff.brightness}%</label>
                  <input
                    type="range" min={0} max={100}
                    value={eff.brightness}
                    onChange={e => setBrightness(parseInt(e.target.value))}
                    className="w-full accent-[var(--brand)]"
                  />
                </div>
                <div className="space-y-1">
                  <label className="text-[10px] text-[var(--text-muted)]">{tDC("users.tv_token.rotation", "Rotação")}</label>
                  <select
                    value={eff.rotation}
                    onChange={e => setRotation(parseInt(e.target.value))}
                    className={inputCls}
                  >
                    {[0, 90, 180, 270].map(r => (
                      <option key={r} value={r}>{r}°</option>
                    ))}
                  </select>
                </div>
              </div>
              {cfg?.updated_at && (
                <p className="text-[10px] text-[var(--text-muted)]">
                  Última atualização: {fmt.dt(cfg.updated_at)}
                </p>
              )}
              <div className="flex gap-2">
                <Button size="sm" onClick={() => mut.mutate()} disabled={mut.isPending}>
                  {mut.isPending ? <Spinner className="w-3 h-3 mr-1" /> : null}Salvar
                </Button>
                <Button variant="ghost" size="sm" onClick={onClose}>{tDC("common.cancel", "Cancelar")}</Button>
              </div>
            </>
          )}
        </div>
      </td>
    </tr>
  );
}

function TvTokensSection({ tenantId }: { tenantId: string }) {
  const fmt = useFmt();
  const qc = useQueryClient();
  const { toast } = useToast();
  const { t: tTS } = useTranslation();
  const [showNew, setShowNew] = useState(false);
  const [revealToken, setRevealToken] = useState<{ token: string; label: string } | null>(null);
  const [expandedConfigId, setExpandedConfigId] = useState<string | null>(null);

  const q = useQuery({
    queryKey: ["display-tokens", tenantId],
    queryFn: () => api.get<DisplayToken[]>("/api/v1/admin/display-tokens"),
    refetchInterval: 60_000,
  });

  const retire = useMutation({
    mutationFn: (id: string) => api.post(`/api/v1/admin/display-tokens/${id}/retire`, {}),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["display-tokens"] });
      toast("Token retirado", "success");
    },
    onError: (e: Error) => toast(e.message || "Erro ao retirar token", "error"),
  });

  const tokens = q.data ?? [];
  const active = tokens.filter((t) => !t.retired);
  const retired = tokens.filter((t) => t.retired);

  return (
    <>
      <Card className="flex flex-col gap-4">
        <div className="flex items-center justify-between">
          <CardHeader>
            <span className="text-sm font-semibold flex items-center gap-1.5">
              <Monitor size={14} /> Tokens TV / Display
            </span>
          </CardHeader>
          <div className="flex items-center gap-2">
            {q.isFetching && <Spinner className="w-3 h-3" />}
            <Button size="sm" onClick={() => setShowNew(true)}>
              <Plus size={13} /> Novo token
            </Button>
          </div>
        </div>

        {q.isLoading ? (
          <Spinner className="w-5 h-5" />
        ) : q.isError ? (
          <p className="text-xs text-[var(--red)]">{tTS("users.tv_token.load_error", "Erro ao carregar tokens")}</p>
        ) : active.length === 0 ? (
          <p className="text-xs text-[var(--text-muted)]">{tTS("users.tv_token.none", "Nenhum token ativo.")}</p>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-xs min-w-[480px]">
              <thead>
                <tr className="border-b border-[var(--border)] text-[var(--text-muted)]">
                  <th className="text-left px-2 py-1.5 font-medium">{tTS("users.tv_token.col_label", "Rótulo")}</th>
                  <th className="text-left px-2 py-1.5 font-medium">Criado</th>
                  <th className="text-left px-2 py-1.5 font-medium">Expira</th>
                  <th className="px-2 py-1.5" />
                </tr>
              </thead>
              <tbody>
                {active.map((tk) => (
                  <Fragment key={tk.principal_id}>
                    <tr className="border-b border-[var(--border)] hover:bg-[var(--surface-2)]">
                      <td className="px-2 py-2 font-medium">{tk.label}</td>
                      <td className="px-2 py-2 text-[var(--text-muted)]">{fmt.d(tk.created_at)}</td>
                      <td className="px-2 py-2 text-[var(--text-muted)]">{fmt.d(tk.expires_at)}</td>
                      <td className="px-2 py-2 flex gap-1">
                        <button
                          onClick={() => setExpandedConfigId(
                            expandedConfigId === tk.principal_id ? null : tk.principal_id
                          )}
                          className={`p-1 rounded cursor-pointer transition-colors ${
                            expandedConfigId === tk.principal_id
                              ? "text-[var(--brand)]"
                              : "text-[var(--text-muted)] hover:text-[var(--text)]"
                          }`}
                          title="Configurar dispositivo"
                        >
                          <Settings size={13} />
                        </button>
                        <button
                          onClick={() => retire.mutate(tk.principal_id)}
                          disabled={retire.isPending}
                          className="p-1 rounded text-[var(--text-muted)] hover:text-[var(--red)]
                            cursor-pointer transition-colors"
                          title="Retirar token"
                        >
                          <Trash2 size={13} />
                        </button>
                      </td>
                    </tr>
                    {expandedConfigId === tk.principal_id && (
                      <TvDeviceConfigPanel
                        principalId={tk.principal_id}
                        currentLabel={tk.label}
                        onClose={() => setExpandedConfigId(null)}
                      />
                    )}
                  </Fragment>
                ))}
              </tbody>
            </table>
          </div>
        )}

        {retired.length > 0 && (
          <details className="text-xs">
            <summary className="text-[var(--text-muted)] cursor-pointer select-none">
              {retired.length} token{retired.length > 1 ? "s" : ""} retirado{retired.length > 1 ? "s" : ""}
            </summary>
            <div className="mt-2">
              {retired.map((tk) => (
                <div key={tk.principal_id} className="px-2 py-1 text-[var(--text-muted)]">
                  {tk.label} — retirado
                </div>
              ))}
            </div>
          </details>
        )}
      </Card>

      {showNew && (
        <TvTokenNewModal
          onClose={() => setShowNew(false)}
          onCreated={(token, label) => {
            setShowNew(false);
            setRevealToken({ token, label });
          }}
        />
      )}

      {revealToken && (
        <TvTokenRevealModal
          token={revealToken.token}
          label={revealToken.label}
          onClose={() => setRevealToken(null)}
        />
      )}
    </>
  );
}

// ── Main page ─────────────────────────────────────────────────────────────────
export function UsersAdminPage({ tenantId }: { tenantId: string }) {
  const fmt = useFmt();
  const { t } = useTranslation();
  const qc = useQueryClient();
  const { toast } = useToast();
  const [search, setSearch] = useState("");
  const [showInvite, setShowInvite] = useState(false);
  const [editUser, setEditUser] = useState<User | null>(null);
  const [tempPwd, setTempPwd] = useState<{ email: string; pwd: string } | null>(null);
  const [confirmAction, setConfirmAction] = useState<{
    type: "deactivate" | "reactivate" | "delete";
    user: User;
  } | null>(null);

  const q = useQuery({
    queryKey: ["admin-users", tenantId],
    queryFn: () => api.get<User[]>("/api/v1/admin/users"),
    refetchInterval: 60_000,
  });

  const deactivate = useMutation({
    mutationFn: (id: string) => api.post(`/api/v1/admin/users/${id}/deactivate`, {}),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["admin-users"] });
      setConfirmAction(null);
      toast("Usuário desativado", "success");
    },
    onError: (e: Error) => toast(e.message || "Erro na operação", "error"),
  });

  const reactivate = useMutation({
    mutationFn: (id: string) => api.post(`/api/v1/admin/users/${id}/reactivate`, {}),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["admin-users"] });
      setConfirmAction(null);
      toast("Usuário reativado", "success");
    },
    onError: (e: Error) => toast(e.message || "Erro na operação", "error"),
  });

  const remove = useMutation({
    mutationFn: (id: string) => api.delete(`/api/v1/admin/users/${id}`),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["admin-users"] });
      setConfirmAction(null);
      toast("Usuário removido", "success");
    },
    onError: (e: Error) => toast(e.message || "Erro na operação", "error"),
  });

  const resetPwd = useMutation({
    mutationFn: (u: User) =>
      api.post<{ temp_password: string }>(`/api/v1/admin/users/${u.principal_id}/reset-password`, {}),
    onSuccess: (data, u) => {
      setTempPwd({ email: u.email, pwd: data.temp_password });
      toast("Senha redefinida", "success");
    },
    onError: (e: Error) => toast(e.message || "Erro ao redefinir senha", "error"),
  });

  const users = q.data ?? [];
  const q_lower = search.toLowerCase();
  const matches = (u: User) =>
    !q_lower ||
    fullName(u).toLowerCase().includes(q_lower) ||
    u.email.toLowerCase().includes(q_lower);
  const active = users.filter((u) => u.active && u.membership_state === "active" && matches(u));
  const inactive = users.filter((u) => (!u.active || u.membership_state !== "active") && matches(u));

  const handleConfirm = () => {
    if (!confirmAction) return;
    const id = confirmAction.user.principal_id;
    if (confirmAction.type === "deactivate") deactivate.mutate(id);
    else if (confirmAction.type === "reactivate") reactivate.mutate(id);
    else remove.mutate(id);
  };

  return (
    <div className="space-y-5">
      <div>
        <h2 className="text-base font-semibold">{t("users.title")}</h2>
        <p className="text-[10px] text-[var(--text-muted)] mt-0.5">
          {t("users.subtitle")}
        </p>
      </div>

      <Card className="flex flex-col gap-4">
        <div className="flex items-center justify-between">
          <CardHeader>
            <span className="text-sm font-semibold">{t("users.activeUsers")}</span>
          </CardHeader>
          <div className="flex items-center gap-2">
            {q.isFetching && <Spinner className="w-3 h-3" />}
            <input
              type="search"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder={t("users.search") || "Buscar…"}
              className="text-xs px-2 py-1 rounded border border-[var(--border)]
                bg-[var(--surface-2)] text-[var(--text)] placeholder:text-[var(--text-muted)]
                outline-none focus:ring-1 focus:ring-[var(--brand)] w-40"
            />
            <Button size="sm" onClick={() => setShowInvite(true)}>
              <UserPlus size={13} />
              {t("users.invite")}
            </Button>
          </div>
        </div>

        {q.isLoading ? (
          <Spinner className="w-5 h-5" />
        ) : q.isError ? (
          <p className="text-xs text-[var(--red)]">{t("users.loadError")}</p>
        ) : active.length === 0 ? (
          <p className="text-xs text-[var(--text-muted)]">{t("users.noActiveUsers")}</p>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-xs min-w-[580px]">
              <thead>
                <tr className="border-b border-[var(--border)] text-[var(--text-muted)]">
                  <th className="text-left px-2 py-1.5 font-medium">{t("users.colName")}</th>
                  <th className="text-left px-2 py-1.5 font-medium">{t("users.colEmail")}</th>
                  <th className="text-left px-2 py-1.5 font-medium">{t("users.colRole")}</th>
                  <th className="text-left px-2 py-1.5 font-medium">{t("users.colLastLogin") || "Último Login"}</th>
                  <th className="text-left px-2 py-1.5 font-medium">2FA</th>
                  <th className="px-2 py-1.5" />
                </tr>
              </thead>
              <tbody>
                {active.map((u) => (
                  <tr key={u.principal_id} className="border-b border-[var(--border)] hover:bg-[var(--surface-2)]">
                    <td className="px-2 py-2 font-medium" style={{ color: "var(--text)" }}>
                      <div className="flex items-center gap-2">
                        <div className="w-6 h-6 rounded-full bg-[var(--brand)]/15 flex items-center justify-center text-[10px] font-semibold text-[var(--brand)] flex-shrink-0">
                          {initials(u)}
                        </div>
                        <span>{fullName(u)}</span>
                      </div>
                    </td>
                    <td className="px-2 py-2 text-[var(--text-muted)] truncate max-w-[200px]">
                      {u.email || <span className="italic">{t("users.noEmail")}</span>}
                    </td>
                    <td className="px-2 py-2">
                      <RoleCell user={u} />
                    </td>
                    <td className="px-2 py-2 text-[var(--text-muted)] whitespace-nowrap">
                      {fmt.d(u.last_login)}
                    </td>
                    <td className="px-2 py-2">
                      {u.mfa_enabled === true ? (
                        <Badge variant="success" className="text-[10px]">MFA</Badge>
                      ) : u.mfa_enabled === false ? (
                        <Badge variant="muted" className="text-[10px]">Sem MFA</Badge>
                      ) : (
                        <span className="text-[var(--text-muted)]">—</span>
                      )}
                    </td>
                    <td className="px-2 py-2">
                      <div className="flex items-center gap-1 justify-end">
                        <button
                          onClick={() => setEditUser(u)}
                          className="p-1 rounded text-[var(--text-muted)] hover:text-[var(--brand)]
                            cursor-pointer transition-colors"
                        >
                          <Pencil size={13} />
                        </button>
                        <button
                          onClick={() => resetPwd.mutate(u)}
                          disabled={resetPwd.isPending}
                          className="p-1 rounded text-[var(--text-muted)] hover:text-[var(--brand)]
                            cursor-pointer transition-colors"
                        >
                          <KeyRound size={13} />
                        </button>
                        <button
                          onClick={() => setConfirmAction({ type: "deactivate", user: u })}
                          className="p-1 rounded text-[var(--text-muted)] hover:text-[var(--yellow)]
                            cursor-pointer transition-colors"
                        >
                          <ShieldOff size={13} />
                        </button>
                        <button
                          onClick={() => setConfirmAction({ type: "delete", user: u })}
                          className="p-1 rounded text-[var(--text-muted)] hover:text-[var(--red)]
                            cursor-pointer transition-colors"
                        >
                          <Trash2 size={13} />
                        </button>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}

        {inactive.length > 0 && (
          <details className="text-xs">
            <summary className="text-[var(--text-muted)] cursor-pointer select-none">
              {t("users.deactivated", { count: inactive.length })}
            </summary>
            <div className="mt-2 overflow-x-auto">
              <table className="w-full min-w-[480px]">
                <tbody>
                  {inactive.map((u) => (
                    <tr key={u.principal_id} className="border-b border-[var(--border)]">
                      <td className="px-2 py-1.5 text-[var(--text-muted)]">{fullName(u)}</td>
                      <td className="px-2 py-1.5 text-[var(--text-muted)]">{u.email}</td>
                      <td className="px-2 py-1.5">
                        <Badge variant="muted">{u.role}</Badge>
                      </td>
                      <td className="px-2 py-1.5">
                        <button
                          onClick={() => setConfirmAction({ type: "reactivate", user: u })}
                          className="inline-flex items-center gap-1 text-[var(--brand)]
                            hover:underline cursor-pointer"
                        >
                          <ShieldCheck size={11} /> {t("users.reactivate")}
                        </button>
                      </td>
                      <td className="px-2 py-1.5">
                        <button
                          onClick={() => setConfirmAction({ type: "delete", user: u })}
                          className="text-[var(--text-muted)] hover:text-[var(--red)] cursor-pointer"
                        >
                          <Trash2 size={11} />
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </details>
        )}
      </Card>

      <TvTokensSection tenantId={tenantId} />

      {showInvite && (
        <InviteModal
          onClose={() => setShowInvite(false)}
          onCreated={(email, pwd) => {
            setShowInvite(false);
            setTempPwd({ email, pwd });
          }}
        />
      )}

      {editUser && (
        <EditUserModal user={editUser} onClose={() => setEditUser(null)} />
      )}

      {tempPwd && (
        <TempPasswordModal
          email={tempPwd.email}
          password={tempPwd.pwd}
          onClose={() => setTempPwd(null)}
        />
      )}

      {confirmAction && (
        <ConfirmModal
          title={
            confirmAction.type === "delete"
              ? t("users.confirmDelete")
              : confirmAction.type === "deactivate"
              ? t("users.confirmDeactivate")
              : t("users.confirmReactivate")
          }
          message={
            confirmAction.type === "delete"
              ? t("users.msgDelete", { name: fullName(confirmAction.user) })
              : confirmAction.type === "deactivate"
              ? t("users.msgDeactivate", { name: fullName(confirmAction.user) })
              : t("users.msgReactivate", { name: fullName(confirmAction.user) })
          }
          confirmLabel={
            confirmAction.type === "delete"
              ? t("common.remove")
              : confirmAction.type === "deactivate"
              ? t("common.deactivate")
              : t("common.reactivate")
          }
          danger={confirmAction.type === "delete"}
          isPending={deactivate.isPending || reactivate.isPending || remove.isPending}
          onConfirm={handleConfirm}
          onClose={() => setConfirmAction(null)}
        />
      )}
    </div>
  );
}
