import { useState } from "react";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { useFmt } from "@/hooks/usePreferences";
import { SearchInput, useSearch } from "@/components/ui/search-input";
import { api } from "@/api/client";
import { Card, CardHeader } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Spinner } from "@/components/ui/spinner";
import { useToast } from "@/components/ui/toast";
import { useTranslation } from "react-i18next";

interface Member {
  membership_id: string;
  principal_id: string;
  role: string;
  state: string;
  created_at: string;
}

interface TenantRole {
  role_name: string;
  permissions: string[];
  state: string;
  created_by: string | null;
  created_at: string;
}

interface ProvisionResult {
  principal_id: string;
  email: string;
  tenant_id: string;
  role: string;
  membership_id: string;
  temp_password: string;
  must_change_password: boolean;
}

const BUILTIN_ROLES = ["admin", "operator", "viewer", "auditor"];
const ALL_PERMISSIONS = [
  "tenant:read",
  "tenant:admin",
  "monitoring:read",
  "monitoring:operate",
  "alerting:read",
  "alerting:operate",
  "observability:read",
  "audit:read",
];

function roleVariant(role: string): "success" | "warning" | "muted" {
  if (role === "admin" || role === "tenant_admin") return "warning";
  if (role === "operator") return "success";
  return "muted";
}

// ---------------------------------------------------------------------------
// Credential display shown once after user creation
// ---------------------------------------------------------------------------
function CredentialCard({
  result,
  onClose,
}: {
  result: ProvisionResult;
  onClose: () => void;
}) {
  const { t: tCred } = useTranslation();
  const [copied, setCopied] = useState(false);

  function copyAll() {
    const text = `Email: ${result.email}\nSenha temporária: ${result.temp_password}\nURL: ${window.location.origin}`;
    navigator.clipboard.writeText(text).catch(() => {});
    setCopied(true);
    setTimeout(() => setCopied(false), 2000);
  }

  return (
    <div className="border border-[var(--green)] bg-[var(--green)]/10 rounded-lg p-4 space-y-3">
      <div className="flex items-center justify-between">
        <span className="text-sm font-semibold text-[var(--green)]">
          {tCred("team.credCard.title", "Usuário criado com sucesso")}
        </span>
        <button
          onClick={onClose}
          className="text-[var(--text-muted)] hover:text-[var(--text)] cursor-pointer text-xs"
        >
          {tCred("team.credCard.close", "✕ Fechar")}
        </button>
      </div>
      <p className="text-xs text-[var(--text-muted)]">
        {tCred("team.credCard.notice1", "Anote as credenciais abaixo — a senha temporária")}{" "}
        <strong>{tCred("team.credCard.notice2", "não será exibida novamente")}</strong>. {tCred("team.credCard.notice3", "O usuário deve trocá-la no primeiro acesso.")}
      </p>
      <div className="font-mono text-xs space-y-1.5 bg-[var(--surface-2)] rounded p-3 border border-[var(--border)]">
        <div className="flex gap-2">
          <span className="text-[var(--text-muted)] w-32 shrink-0">{tCred("team.credCard.email", "Email")}</span>
          <span className="text-[var(--text)] break-all">{result.email}</span>
        </div>
        <div className="flex gap-2">
          <span className="text-[var(--text-muted)] w-32 shrink-0">
            {tCred("team.credCard.tempPwd", "Senha temporária")}
          </span>
          <span className="text-[var(--text)] break-all">
            {result.temp_password}
          </span>
        </div>
        <div className="flex gap-2">
          <span className="text-[var(--text-muted)] w-32 shrink-0">{tCred("team.credCard.role", "Função")}</span>
          <Badge variant={roleVariant(result.role)}>{result.role}</Badge>
        </div>
        <div className="flex gap-2">
          <span className="text-[var(--text-muted)] w-32 shrink-0">{tCred("team.credCard.url", "URL")}</span>
          <span className="text-[var(--text)]">{window.location.origin}</span>
        </div>
      </div>
      <Button size="sm" onClick={copyAll}>
        {copied ? tCred("team.credCard.copied", "Copiado!") : tCred("team.credCard.copyBtn", "Copiar credenciais")}
      </Button>
    </div>
  );
}

// ---------------------------------------------------------------------------
// Create-user modal
// ---------------------------------------------------------------------------
function CreateUserModal({
  tenantId,
  onClose,
}: {
  tenantId: string;
  onClose: () => void;
}) {
  const [email, setEmail] = useState("");
  const [firstName, setFirstName] = useState("");
  const [lastName, setLastName] = useState("");
  const [role, setRole] = useState("viewer");
  const { t: tCu } = useTranslation();
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<ProvisionResult | null>(null);
  const qc = useQueryClient();

  const provision = useMutation({
    mutationFn: () =>
      api.post<ProvisionResult>("/api/v1/platform/users", {
        email: email.trim(),
        first_name: firstName.trim(),
        last_name: lastName.trim(),
        tenant_id: tenantId,
        role,
      }),
    onSuccess: (data) => {
      setResult(data);
      setError(null);
      qc.invalidateQueries({ queryKey: ["team-members"] });
    },
    onError: (e: Error) => setError(e.message),
  });

  if (result) {
    return (
      <div className="border border-[var(--border)] rounded-lg p-4">
        <CredentialCard
          result={result}
          onClose={() => {
            setResult(null);
            onClose();
          }}
        />
      </div>
    );
  }

  return (
    <div className="border border-[var(--border)] rounded-lg p-4 space-y-4">
      <div className="flex items-center justify-between">
        <span className="text-sm font-semibold">{tCu("team.createUser.title", "Criar novo usuário")}</span>
        <button
          onClick={onClose}
          className="text-[var(--text-muted)] hover:text-[var(--text)] cursor-pointer text-xs"
        >
          ✕
        </button>
      </div>

      <div className="grid grid-cols-2 gap-3">
        <div>
          <label className="block text-xs text-[var(--text-muted)] mb-1">
            {tCu("team.createUser.firstName", "Nome")}
          </label>
          <input
            value={firstName}
            onChange={(e) => setFirstName(e.target.value)}
            placeholder="João"
            className="w-full px-2 py-1.5 rounded border border-[var(--border)]
              bg-[var(--surface-2)] text-[var(--text)] text-xs"
          />
        </div>
        <div>
          <label className="block text-xs text-[var(--text-muted)] mb-1">
            {tCu("team.createUser.lastName", "Sobrenome")}
          </label>
          <input
            value={lastName}
            onChange={(e) => setLastName(e.target.value)}
            placeholder="Silva"
            className="w-full px-2 py-1.5 rounded border border-[var(--border)]
              bg-[var(--surface-2)] text-[var(--text)] text-xs"
          />
        </div>
      </div>

      <div>
        <label className="block text-xs text-[var(--text-muted)] mb-1">
          {tCu("team.createUser.email", "E-mail (será o login)")}
        </label>
        <input
          type="email"
          value={email}
          onChange={(e) => setEmail(e.target.value)}
          placeholder="joao@empresa.com"
          className="w-full px-2 py-1.5 rounded border border-[var(--border)]
            bg-[var(--surface-2)] text-[var(--text)] text-xs"
        />
      </div>

      <div>
        <label className="block text-xs text-[var(--text-muted)] mb-1">
          {tCu("team.createUser.role", "Função")}
        </label>
        <select
          value={role}
          onChange={(e) => setRole(e.target.value)}
          className="w-full px-2 py-1.5 rounded border border-[var(--border)]
            bg-[var(--surface-2)] text-[var(--text)] text-xs cursor-pointer"
        >
          <option value="viewer">{tCu("team.createUser.roleViewer", "viewer — somente leitura (TV, monitor, stakeholder)")}</option>
          <option value="operator">{tCu("team.createUser.roleOperator", "operator — operações (ack, assign, notas)")}</option>
          <option value="admin">{tCu("team.createUser.roleAdmin", "admin — administrador do tenant")}</option>
          <option value="auditor">{tCu("team.createUser.roleAuditor", "auditor — leitura + trilha de auditoria")}</option>
        </select>
      </div>

      {error && <p className="text-xs text-[var(--red)]">{error}</p>}

      <div className="flex gap-2">
        <Button
          size="sm"
          onClick={() => provision.mutate()}
          disabled={
            !email.trim() ||
            !firstName.trim() ||
            !lastName.trim() ||
            provision.isPending
          }
        >
          {provision.isPending ? <Spinner className="w-3 h-3" /> : tCu("team.createUser.createBtn", "Criar usuário")}
        </Button>
        <Button size="sm" variant="ghost" onClick={onClose}>
          {tCu("team.createUser.cancelBtn", "Cancelar")}
        </Button>
      </div>
    </div>
  );
}

// ---------------------------------------------------------------------------
// Members section
// ---------------------------------------------------------------------------
function MembersSection({ tenantId }: { tenantId: string }) {
  const { t: tM } = useTranslation();
  const fmt = useFmt();
  const qc = useQueryClient();
  const { toast } = useToast();
  const [showCreate, setShowCreate] = useState(false);
  const [editingRoleId, setEditingRoleId] = useState<string | null>(null);
  const [editingRoleValue, setEditingRoleValue] = useState("");

  const q = useQuery({
    queryKey: ["team-members"],
    queryFn: () => api.get<Member[]>("/api/v1/tenant/members"),
    refetchInterval: 60_000,
  });

  const revoke = useMutation({
    mutationFn: (membership_id: string) =>
      api.post(`/api/v1/tenant/members/${membership_id}/revoke`, {}),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["team-members"] });
      toast(tM("team.members.revokedToast", "Acesso revogado"), "success");
    },
    onError: () => tM("team.members.revokeError", "Erro ao revogar acesso"),
  });

  const changeRole = useMutation({
    mutationFn: ({
      membership_id,
      role,
    }: {
      membership_id: string;
      role: string;
    }) => api.patch(`/api/v1/tenant/members/${membership_id}`, { role }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["team-members"] });
      setEditingRoleId(null);
      toast(tM("team.members.roleUpdated", "Função atualizada"), "success");
    },
    onError: () => tM("team.members.roleUpdateError", "Erro ao atualizar função"),
  });

  const { search, setSearch, deferred: q_lower } = useSearch();
  const members = q.data ?? [];
  const matches = (m: Member) =>
    !q_lower ||
    m.principal_id.toLowerCase().includes(q_lower) ||
    m.role.toLowerCase().includes(q_lower);
  const active = members.filter((m) => m.state !== "revoked" && matches(m));
  const revoked = members.filter((m) => m.state === "revoked" && matches(m));

  return (
    <Card className="flex flex-col gap-4">
      <div className="flex items-center justify-between gap-2 flex-wrap">
        <CardHeader>
          <span className="text-sm font-semibold">{tM("team.members.heading", "Membros")}</span>
          <span className="text-xs text-[var(--text-muted)]">
{tM("team.members.activeCount","{{n}} ativo{{s}}").replace("{{n}}",String(active.length)).replace("{{s}}",active.length!==1?"s":"")}
          </span>
        </CardHeader>
        <div className="flex items-center gap-2">
          <SearchInput
            value={search}
            onChange={setSearch}
            placeholder={tM("team.members.searchPlaceholder", "Buscar membro…")}
            className="w-48"
          />
          {q.isFetching && <Spinner className="w-3 h-3" />}
          <Button
            size="sm"
            onClick={() => setShowCreate((v) => !v)}
          >
            {showCreate ? tM("team.createUser.cancelBtn", "Cancelar") : tM("team.createUser.createBtn", "Criar usuário")}
          </Button>
        </div>
      </div>

      {showCreate && (
        <CreateUserModal
          tenantId={tenantId}
          onClose={() => setShowCreate(false)}
        />
      )}

      {q.isLoading ? (
        <Spinner className="w-5 h-5" />
      ) : q.isError ? (
        <p className="text-xs text-[var(--red)]">
          {tM("team.members.loadError", "Não foi possível carregar membros.")}
        </p>
      ) : active.length === 0 ? (
        <p className="text-xs text-[var(--text-muted)]">{tM("team.members.empty", "Nenhum membro ativo.")}</p>
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full text-xs min-w-[480px]">
            <thead>
              <tr className="border-b border-[var(--border)] text-[var(--text-muted)]">
                <th className="text-left px-2 py-1.5 font-medium">{tM("team.members.colUser", "Usuário")}</th>
                <th className="text-left px-2 py-1.5 font-medium">{tM("team.members.colRole", "Função")}</th>
                <th className="text-left px-2 py-1.5 font-medium">{tM("team.members.colSince", "Desde")}</th>
                <th className="px-2 py-1.5" />
              </tr>
            </thead>
            <tbody>
              {active.map((m) => (
                <tr
                  key={m.membership_id}
                  className="border-b border-[var(--border)]"
                >
                  <td className="px-2 py-2 font-mono text-[var(--text)] truncate max-w-[240px]">
                    {m.principal_id}
                  </td>
                  <td className="px-2 py-2">
                    {editingRoleId === m.membership_id ? (
                      <div className="flex items-center gap-1.5">
                        <select
                          autoFocus
                          value={editingRoleValue}
                          onChange={(e) => setEditingRoleValue(e.target.value)}
                          className="px-1 py-0.5 rounded border border-[var(--border)]
                            bg-[var(--surface-2)] text-[var(--text)] text-xs cursor-pointer"
                        >
                          {BUILTIN_ROLES.map((r) => (
                            <option key={r} value={r}>
                              {r}
                            </option>
                          ))}
                        </select>
                        <button
                          onClick={() =>
                            changeRole.mutate({
                              membership_id: m.membership_id,
                              role: editingRoleValue,
                            })
                          }
                          disabled={
                            changeRole.isPending ||
                            editingRoleValue === m.role
                          }
                          className="text-[10px] text-[var(--brand)] hover:underline
                            cursor-pointer disabled:opacity-50"
                        >
                          {changeRole.isPending ? (
                            <Spinner className="w-3 h-3" />
                          ) : (
                            tM("common.save", "Salvar")
                          )}
                        </button>
                        <button
                          onClick={() => setEditingRoleId(null)}
                          className="text-[10px] text-[var(--text-muted)]
                            hover:text-[var(--text)] cursor-pointer"
                        >
                          ✕
                        </button>
                      </div>
                    ) : (
                      <div className="flex items-center gap-1.5">
                        <Badge variant={roleVariant(m.role)}>{m.role}</Badge>
                        <button
                          onClick={() => {
                            setEditingRoleId(m.membership_id);
                            setEditingRoleValue(m.role);
                          }}
                          className="text-[10px] text-[var(--text-muted)]
                            hover:text-[var(--brand)] cursor-pointer underline"
                        >
                          {tM("team.members.changeRole", "Alterar")}
                        </button>
                      </div>
                    )}
                  </td>
                  <td className="px-2 py-2 text-[var(--text-muted)]">
                    {fmt.d(m.created_at)}
                  </td>
                  <td className="px-2 py-2 text-right">
                    <button
                      onClick={() => revoke.mutate(m.membership_id)}
                      disabled={revoke.isPending}
                      className="text-[var(--red)] hover:underline text-xs
                        cursor-pointer disabled:opacity-50"
                    >
                      {tM("team.members.revoke", "Revogar")}
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {revoked.length > 0 && (
        <details className="text-xs">
          <summary className="text-[var(--text-muted)] cursor-pointer select-none">
{tM("team.members.revokedCount","{{n}} revogado{{s}}").replace("{{n}}",String(revoked.length)).replace("{{s}}",revoked.length!==1?"s":"")}
          </summary>
          <div className="mt-1 space-y-0.5 pl-2">
            {revoked.map((m) => (
              <p
                key={m.membership_id}
                className="text-[var(--text-muted)] font-mono truncate"
              >
                {m.principal_id}{" "}
                <span className="not-italic">·</span> {m.role}
              </p>
            ))}
          </div>
        </details>
      )}
    </Card>
  );
}

// ---------------------------------------------------------------------------
// Custom roles section
// ---------------------------------------------------------------------------
function RolesSection() {
  const { t: tR } = useTranslation();
  const qc = useQueryClient();
  const [showCreate, setShowCreate] = useState(false);
  const [roleName, setRoleName] = useState("");
  const [selectedPerms, setSelectedPerms] = useState<string[]>([]);
  const [createError, setCreateError] = useState<string | null>(null);

  const q = useQuery({
    queryKey: ["tenant-roles"],
    queryFn: () => api.get<TenantRole[]>("/api/v1/tenant/roles"),
    refetchInterval: 60_000,
  });

  const create = useMutation({
    mutationFn: () =>
      api.post("/api/v1/tenant/roles", {
        name: roleName.trim(),
        permissions: selectedPerms,
      }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["tenant-roles"] });
      setRoleName("");
      setSelectedPerms([]);
      setShowCreate(false);
      setCreateError(null);
    },
    onError: (e: Error) => setCreateError(e.message),
  });

  const retire = useMutation({
    mutationFn: (role_name: string) =>
      api.post(`/api/v1/tenant/roles/${role_name}/retire`, {}),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["tenant-roles"] }),
  });

  const togglePerm = (p: string) =>
    setSelectedPerms((ps) =>
      ps.includes(p) ? ps.filter((x) => x !== p) : [...ps, p]
    );

  const customRoles = (q.data ?? []).filter((r) => r.state !== "retired");
  const retiredRoles = (q.data ?? []).filter((r) => r.state === "retired");

  return (
    <Card className="flex flex-col gap-4">
      <div className="flex items-center justify-between">
        <CardHeader>
          <span className="text-sm font-semibold">{tR("team.roles.heading", "Funções personalizadas")}</span>
          <span className="text-xs text-[var(--text-muted)]">
{tR("team.roles.activeCount","{{n}} ativa{{s}}").replace("{{n}}",String(customRoles.length)).replace("{{s}}",customRoles.length!==1?"s":"")}
          </span>
        </CardHeader>
        <div className="flex items-center gap-2">
          {q.isFetching && <Spinner className="w-3 h-3" />}
          <Button size="sm" onClick={() => setShowCreate((v) => !v)}>
            {showCreate ? tR("team.createUser.cancelBtn", "Cancelar") : tR("team.roles.createBtn", "Criar função")}
          </Button>
        </div>
      </div>

      {showCreate && (
        <div className="border border-[var(--border)] rounded-lg p-3 space-y-3">
          <div>
            <label className="block text-xs text-[var(--text-muted)] mb-1">
              {tR("team.roles.nameLabel", "Nome da função (slug)")}
            </label>
            <input
              value={roleName}
              onChange={(e) => setRoleName(e.target.value)}
              placeholder="ex: readonly-ops"
              className="w-full px-2 py-1.5 rounded border border-[var(--border)]
                bg-[var(--surface-2)] text-[var(--text)] font-mono text-xs"
            />
          </div>
          <div>
            <label className="block text-xs text-[var(--text-muted)] mb-2">
              {tR("team.roles.permsLabel", "Permissões")}
            </label>
            <div className="grid grid-cols-2 gap-1.5">
              {ALL_PERMISSIONS.map((p) => (
                <label
                  key={p}
                  className="flex items-center gap-1.5 cursor-pointer text-xs"
                >
                  <input
                    type="checkbox"
                    checked={selectedPerms.includes(p)}
                    onChange={() => togglePerm(p)}
                  />
                  <span className="font-mono">{p}</span>
                </label>
              ))}
            </div>
          </div>
          {createError && (
            <p className="text-xs text-[var(--red)]">{createError}</p>
          )}
          <Button
            size="sm"
            onClick={() => create.mutate()}
            disabled={
              !roleName.trim() ||
              selectedPerms.length === 0 ||
              create.isPending
            }
          >
            {create.isPending ? <Spinner className="w-3 h-3" /> : tR("team.roles.createRoleBtn", "Criar")}
          </Button>
        </div>
      )}

      <div className="text-xs">
        <p className="text-[var(--text-muted)] mb-2">{tR("team.roles.builtinLabel", "Funções padrão")}</p>
        <div className="flex gap-2 flex-wrap mb-4">
          {BUILTIN_ROLES.map((r) => (
            <Badge key={r} variant={roleVariant(r)}>
              {r}
            </Badge>
          ))}
        </div>

        {q.isLoading ? (
          <Spinner className="w-4 h-4" />
        ) : customRoles.length > 0 ? (
          <>
            <p className="text-[var(--text-muted)] mb-2">{tR("team.roles.customLabel", "Personalizadas")}</p>
            <div className="space-y-2">
              {customRoles.map((r) => (
                <div
                  key={r.role_name}
                  className="flex items-start justify-between gap-3 p-2 rounded
                    bg-[var(--surface-2)] border border-[var(--border)]"
                >
                  <div className="space-y-1">
                    <span className="font-mono text-[var(--brand)]">
                      custom:{r.role_name}
                    </span>
                    <div className="flex gap-1 flex-wrap">
                      {r.permissions.map((p) => (
                        <Badge key={p} variant="muted">
                          {p}
                        </Badge>
                      ))}
                    </div>
                  </div>
                  <button
                    onClick={() => retire.mutate(r.role_name)}
                    disabled={retire.isPending}
                    className="text-[var(--text-muted)] hover:text-[var(--red)]
                      text-xs cursor-pointer disabled:opacity-50 whitespace-nowrap"
                  >
                    {tR("team.roles.retire", "Aposentar")}
                  </button>
                </div>
              ))}
            </div>
          </>
        ) : (
          <p className="text-[var(--text-muted)]">
            {tR("team.roles.empty", "Nenhuma função personalizada definida.")}
          </p>
        )}

        {retiredRoles.length > 0 && (
          <details className="mt-3">
            <summary className="text-[var(--text-muted)] cursor-pointer select-none">
  {tR("team.roles.retiredCount","{{n}} aposentada{{s}}").replace("{{n}}",String(retiredRoles.length)).replace("{{s}}",retiredRoles.length!==1?"s":"")}
            </summary>
            <div className="mt-1 pl-2 space-y-0.5">
              {retiredRoles.map((r) => (
                <p key={r.role_name} className="text-[var(--text-muted)] font-mono">
                  custom:{r.role_name}
                </p>
              ))}
            </div>
          </details>
        )}
      </div>
    </Card>
  );
}

// ---------------------------------------------------------------------------
// Page root
// ---------------------------------------------------------------------------
export function TeamPage({ tenantId }: { tenantId: string }) {
  const { t } = useTranslation();
  return (
    <div className="space-y-5">
      <div>
        <h2 className="text-base font-semibold">{t("nav.team", "Equipe")}</h2>
        <p className="text-[10px] text-[var(--text-muted)] mt-0.5">
          {t("team.subtitle", "Escopo do tenant · requer tenant:admin")}
        </p>
      </div>
      <MembersSection tenantId={tenantId} />
      <RolesSection />
    </div>
  );
}
