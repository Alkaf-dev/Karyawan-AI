"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  BookUser,
  Building2,
  History,
  KeyRound,
  Plug,
  Plus,
  ShieldCheck,
  UserPlus,
  Users,
} from "lucide-react";
import Link from "next/link";
import { useState } from "react";

import { useAuth, useBusiness, useToast } from "@/components/providers";
import {
  Badge,
  Button,
  Card,
  CardHeader,
  EmptyState,
  Field,
  Input,
  LoadingCard,
  Modal,
  PageHeader,
  Select,
  StatusBadge,
} from "@/components/ui";
import { del, get, patch, post } from "@/lib/api";
import type { Role, User } from "@/lib/types";
import { apiErrorMessage, formatDate, initials, timeAgo } from "@/lib/utils";

type Member = {
  id: string;
  business_id: string;
  user_id: string;
  member_role: string;
  created_at: string;
};

type AuditLog = {
  id: string;
  user_id: string | null;
  business_id: string | null;
  action: string;
  entity_type: string;
  entity_id: string;
  details: Record<string, unknown>;
  created_at: string;
};

export default function SettingsPage() {
  const { user, refreshUser } = useAuth();
  const { business, businessId } = useBusiness();
  const { toast } = useToast();
  const queryClient = useQueryClient();
  const [profileName, setProfileName] = useState(user?.full_name ?? "");
  const [passwordOpen, setPasswordOpen] = useState(false);
  const [passwordForm, setPasswordForm] = useState({ current_password: "", new_password: "" });
  const [memberOpen, setMemberOpen] = useState(false);
  const [memberForm, setMemberForm] = useState({ user_id: "", member_role: "viewer" });
  const [userOpen, setUserOpen] = useState(false);
  const [userForm, setUserForm] = useState({
    email: "",
    full_name: "",
    password: "",
    role_names: ["viewer"],
  });

  const members = useQuery({
    queryKey: ["members", businessId],
    queryFn: () => get<Member[]>(`/businesses/${businessId}/members`),
    enabled: Boolean(businessId),
  });
  const users = useQuery({
    queryKey: ["users"],
    queryFn: () => get<User[]>("/users"),
    enabled: Boolean(user?.is_superuser),
  });
  const roles = useQuery({
    queryKey: ["roles"],
    queryFn: () => get<Role[]>("/users/roles"),
  });
  const logs = useQuery({
    queryKey: ["audit-logs", businessId],
    queryFn: () =>
      get<AuditLog[]>(`/audit-logs${businessId ? `?business_id=${businessId}&limit=25` : "?limit=25"}`),
  });

  const saveProfile = useMutation({
    mutationFn: () => patch<User>("/users/me", { full_name: profileName }),
    onSuccess: async () => {
      toast({ title: "Profile updated", tone: "success" });
      await refreshUser();
    },
    onError: (error) =>
      toast({ title: "Update failed", description: apiErrorMessage(error), tone: "error" }),
  });

  const changePassword = useMutation({
    mutationFn: () => post<{ message: string }>("/auth/change-password", passwordForm),
    onSuccess: () => {
      toast({ title: "Password changed", tone: "success" });
      setPasswordOpen(false);
      setPasswordForm({ current_password: "", new_password: "" });
    },
    onError: (error) =>
      toast({ title: "Password change failed", description: apiErrorMessage(error), tone: "error" }),
  });

  const addMember = useMutation({
    mutationFn: () =>
      post<Member>(`/businesses/${businessId}/members`, {
        user_id: memberForm.user_id,
        member_role: memberForm.member_role,
      }),
    onSuccess: async () => {
      toast({ title: "Member added", tone: "success" });
      setMemberOpen(false);
      setMemberForm({ user_id: "", member_role: "viewer" });
      await queryClient.invalidateQueries({ queryKey: ["members", businessId] });
    },
    onError: (error) =>
      toast({ title: "Could not add member", description: apiErrorMessage(error), tone: "error" }),
  });

  const removeMember = useMutation({
    mutationFn: (id: string) => del<{ message: string }>(`/businesses/${businessId}/members/${id}`),
    onSuccess: async () => {
      toast({ title: "Member removed", tone: "success" });
      await queryClient.invalidateQueries({ queryKey: ["members", businessId] });
    },
    onError: (error) =>
      toast({ title: "Could not remove member", description: apiErrorMessage(error), tone: "error" }),
  });

  const createUser = useMutation({
    mutationFn: () => post<User>("/users", userForm),
    onSuccess: async () => {
      toast({ title: "User created", tone: "success" });
      setUserOpen(false);
      setUserForm({ email: "", full_name: "", password: "", role_names: ["viewer"] });
      await queryClient.invalidateQueries({ queryKey: ["users"] });
    },
    onError: (error) =>
      toast({ title: "Could not create user", description: apiErrorMessage(error), tone: "error" }),
  });

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Configuration"
        title="Settings"
        description="Account, business access, and the audit trail. All privileged actions are recorded."
      />

      <div className="grid gap-4 xl:grid-cols-2">
        <Card>
          <CardHeader title="Your account" description="Profile details and credentials." />
          <div className="p-5">
            <div className="flex items-center gap-3">
              <span className="flex size-12 items-center justify-center rounded-full bg-teal-300 text-sm font-bold text-slate-950">
                {initials(user?.full_name || user?.email || "K")}
              </span>
              <div className="min-w-0">
                <p className="text-sm font-semibold text-white">{user?.full_name || "Owner"}</p>
                <p className="truncate text-[11px] text-slate-400">{user?.email}</p>
                <div className="mt-1 flex flex-wrap gap-1">
                  {user?.is_superuser ? <Badge tone="accent">Superuser</Badge> : null}
                  {(user?.roles ?? []).map((role) => (
                    <Badge key={role.id}>{role.name}</Badge>
                  ))}
                </div>
              </div>
            </div>

            <div className="mt-5 space-y-3">
              <Field label="Display name">
                <Input
                  value={profileName}
                  onChange={(event) => setProfileName(event.target.value)}
                  placeholder="Your name"
                />
              </Field>
              <Field label="Email" hint="Email changes are disabled in this build.">
                <Input value={user?.email ?? ""} disabled />
              </Field>
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="text-[10px] text-slate-500">
                  Last login {user?.last_login_at ? timeAgo(user.last_login_at) : "not recorded"}
                </span>
                <div className="flex gap-2">
                  <Button variant="secondary" size="sm" onClick={() => setPasswordOpen(true)}>
                    <KeyRound className="size-3.5" /> Change password
                  </Button>
                  <Button
                    size="sm"
                    onClick={() => saveProfile.mutate()}
                    loading={saveProfile.isPending}
                    disabled={!profileName.trim() || profileName === user?.full_name}
                  >
                    Save profile
                  </Button>
                </div>
              </div>
            </div>
          </div>
        </Card>

        <Card>
          <CardHeader
            title="Active business"
            description="Tenant-scoped configuration and access."
            action={
              <Link href="/businesses" className="text-[11px] text-teal-300">
                Manage businesses
              </Link>
            }
          />
          <div className="p-5 pt-3">
            {business ? (
              <>
                <div className="flex items-center gap-3 rounded-lg border border-white/8 bg-white/[0.02] p-3">
                  <span className="flex size-9 items-center justify-center rounded-lg bg-teal-300/10 text-teal-300">
                    <Building2 className="size-4" />
                  </span>
                  <div className="min-w-0 flex-1">
                    <p className="truncate text-xs font-medium text-white">{business.name}</p>
                    <p className="text-[10px] text-slate-500">
                      {business.niche || "General"} · {business.currency} · {business.timezone}
                    </p>
                  </div>
                  <StatusBadge status={business.status} />
                </div>
                <div className="mt-3 grid grid-cols-2 gap-2 text-[10px]">
                  <div className="rounded-lg bg-black/20 p-2.5">
                    <p className="text-slate-500">Business ID</p>
                    <p className="mt-0.5 truncate font-mono text-slate-400">{business.id}</p>
                  </div>
                  <div className="rounded-lg bg-black/20 p-2.5">
                    <p className="text-slate-500">Created</p>
                    <p className="mt-0.5 text-slate-400">{formatDate(business.created_at)}</p>
                  </div>
                </div>
                <Link
                  href="/settings/integrations"
                  className="mt-3 flex items-center justify-between rounded-lg border border-white/8 px-3 py-2.5 text-[11px] text-slate-300 transition hover:bg-white/5"
                >
                  <span className="flex items-center gap-2">
                    <Plug className="size-3.5 text-teal-300" /> Providers, channels & media toolchain
                  </span>
                  <span className="text-slate-500">→</span>
                </Link>
              </>
            ) : (
              <EmptyState
                icon={<Building2 className="size-5" />}
                title="No active business"
                description="Create a business to configure its integrations and team."
              />
            )}
          </div>
        </Card>
      </div>

      <Card>
        <CardHeader
          title="Team access"
          description={`Members of ${business?.name ?? "the active business"}. Global roles are separate from business membership.`}
          action={
            <Button size="sm" variant="secondary" onClick={() => setMemberOpen(true)} disabled={!businessId}>
              <UserPlus className="size-3.5" /> Add member
            </Button>
          }
        />
        <div className="p-5 pt-3">
          {!businessId ? (
            <p className="text-[11px] text-slate-500">Select a business first.</p>
          ) : members.isPending ? (
            <p className="text-[11px] text-slate-500">Loading members…</p>
          ) : (members.data ?? []).length === 0 ? (
            <EmptyState
              icon={<Users className="size-5" />}
              title="No additional members"
              description="The owner always has access. Add teammates with viewer, manager, or admin roles."
            />
          ) : (
            <div className="divide-y divide-white/5">
              {(members.data ?? []).map((member) => {
                const account = (users.data ?? []).find((item) => item.id === member.user_id);
                return (
                  <div key={member.id} className="flex flex-wrap items-center gap-3 py-2.5">
                    <span className="flex size-7 items-center justify-center rounded-full bg-white/5 text-[9px] font-semibold text-teal-200">
                      {initials(account?.full_name || account?.email || member.user_id.slice(0, 2))}
                    </span>
                    <div className="min-w-0 flex-1">
                      <p className="truncate text-[11px] text-slate-200">
                        {account?.full_name || account?.email || member.user_id}
                      </p>
                      <p className="text-[10px] text-slate-500">
                        Added {timeAgo(member.created_at)}
                      </p>
                    </div>
                    <Badge tone="accent">{member.member_role}</Badge>
                    <Button
                      size="sm"
                      variant="ghost"
                      onClick={() => {
                        if (window.confirm("Remove this member from the business?")) {
                          removeMember.mutate(member.id);
                        }
                      }}
                    >
                      Remove
                    </Button>
                  </div>
                );
              })}
            </div>
          )}
        </div>
      </Card>

      {user?.is_superuser ? (
        <Card>
          <CardHeader
            title="Users"
            description="System-wide accounts. Only superusers can create or modify users."
            action={
              <Button size="sm" onClick={() => setUserOpen(true)}>
                <Plus className="size-3.5" /> New user
              </Button>
            }
          />
          <div className="p-5 pt-3">
            {users.isPending ? (
              <LoadingCard label="Loading users" />
            ) : (
              <div className="divide-y divide-white/5">
                {(users.data ?? []).map((account) => (
                  <div key={account.id} className="flex flex-wrap items-center gap-3 py-2.5">
                    <div className="min-w-0 flex-1">
                      <p className="truncate text-[11px] font-medium text-slate-200">
                        {account.full_name || account.email}
                      </p>
                      <p className="truncate text-[10px] text-slate-500">{account.email}</p>
                    </div>
                    <div className="flex flex-wrap gap-1">
                      {account.is_superuser ? <Badge tone="accent">superuser</Badge> : null}
                      {account.roles.map((role) => (
                        <Badge key={role.id}>{role.name}</Badge>
                      ))}
                    </div>
                    <StatusBadge status={account.is_active ? "active" : "inactive"} />
                  </div>
                ))}
              </div>
            )}
          </div>
        </Card>
      ) : null}

      <Card>
        <CardHeader
          title="Audit trail"
          description="Recorded privileged actions. Immutable records retained for accountability."
          action={
            <Button size="sm" variant="ghost" onClick={() => logs.refetch()}>
              Refresh
            </Button>
          }
        />
        <div className="p-5 pt-3">
          {logs.isPending ? (
            <p className="text-[11px] text-slate-500">Loading audit log…</p>
          ) : (logs.data ?? []).length === 0 ? (
            <EmptyState
              icon={<History className="size-5" />}
              title="No audit records"
              description="Actions appear here as you operate the system."
            />
          ) : (
            <div className="max-h-96 space-y-1 overflow-y-auto">
              {(logs.data ?? []).map((log) => (
                <div
                  key={log.id}
                  className="flex flex-wrap items-center gap-2 rounded-lg border border-white/5 px-3 py-2 text-[10px]"
                >
                  <span className="font-mono text-teal-300/80">{log.action}</span>
                  <span className="text-slate-500">
                    {log.entity_type} {log.entity_id.slice(0, 8)}
                  </span>
                  <span className="ml-auto text-slate-600">{timeAgo(log.created_at)}</span>
                </div>
              ))}
            </div>
          )}
        </div>
      </Card>

      <Modal
        open={passwordOpen}
        onClose={() => setPasswordOpen(false)}
        title="Change password"
        footer={
          <div className="flex justify-end gap-2">
            <Button variant="ghost" onClick={() => setPasswordOpen(false)}>
              Cancel
            </Button>
            <Button
              onClick={() => changePassword.mutate()}
              loading={changePassword.isPending}
              disabled={
                passwordForm.current_password.length < 8 || passwordForm.new_password.length < 8
              }
            >
              Update password
            </Button>
          </div>
        }
      >
        <div className="space-y-4">
          <Field label="Current password">
            <Input
              type="password"
              value={passwordForm.current_password}
              onChange={(event) =>
                setPasswordForm({ ...passwordForm, current_password: event.target.value })
              }
              autoComplete="current-password"
            />
          </Field>
          <Field label="New password" hint="Minimum 8 characters.">
            <Input
              type="password"
              value={passwordForm.new_password}
              onChange={(event) =>
                setPasswordForm({ ...passwordForm, new_password: event.target.value })
              }
              autoComplete="new-password"
            />
          </Field>
        </div>
      </Modal>

      <Modal
        open={memberOpen}
        onClose={() => setMemberOpen(false)}
        title="Add business member"
        description="The user must already have an account. Global roles do not grant business access."
        footer={
          <div className="flex justify-end gap-2">
            <Button variant="ghost" onClick={() => setMemberOpen(false)}>
              Cancel
            </Button>
            <Button
              onClick={() => addMember.mutate()}
              loading={addMember.isPending}
              disabled={!memberForm.user_id}
            >
              Add member
            </Button>
          </div>
        }
      >
        <div className="space-y-4">
          <Field label="User">
            {user?.is_superuser && (users.data ?? []).length > 0 ? (
              <Select
                value={memberForm.user_id}
                onChange={(event) => setMemberForm({ ...memberForm, user_id: event.target.value })}
              >
                <option value="">Select user</option>
                {users.data!.map((account) => (
                  <option key={account.id} value={account.id}>
                    {account.email}
                    {account.full_name ? ` · ${account.full_name}` : ""}
                  </option>
                ))}
              </Select>
            ) : (
              <Input
                value={memberForm.user_id}
                onChange={(event) => setMemberForm({ ...memberForm, user_id: event.target.value })}
                placeholder="User UUID"
              />
            )}
          </Field>
          <Field label="Business role">
            <Select
              value={memberForm.member_role}
              onChange={(event) => setMemberForm({ ...memberForm, member_role: event.target.value })}
            >
              <option value="viewer">Viewer</option>
              <option value="manager">Manager</option>
              <option value="admin">Admin</option>
            </Select>
          </Field>
        </div>
      </Modal>

      <Modal
        open={userOpen}
        onClose={() => setUserOpen(false)}
        title="Create user"
        footer={
          <div className="flex justify-end gap-2">
            <Button variant="ghost" onClick={() => setUserOpen(false)}>
              Cancel
            </Button>
            <Button
              onClick={() => createUser.mutate()}
              loading={createUser.isPending}
              disabled={
                !userForm.email.includes("@") || userForm.password.length < 8
              }
            >
              Create user
            </Button>
          </div>
        }
      >
        <div className="space-y-4">
          <Field label="Email">
            <Input
              type="email"
              value={userForm.email}
              onChange={(event) => setUserForm({ ...userForm, email: event.target.value })}
            />
          </Field>
          <Field label="Full name">
            <Input
              value={userForm.full_name}
              onChange={(event) => setUserForm({ ...userForm, full_name: event.target.value })}
            />
          </Field>
          <Field label="Temporary password" hint="Minimum 8 characters. Share it securely.">
            <Input
              type="password"
              value={userForm.password}
              onChange={(event) => setUserForm({ ...userForm, password: event.target.value })}
              autoComplete="new-password"
            />
          </Field>
          <Field label="System roles">
            <div className="flex flex-wrap gap-2">
              {(roles.data ?? []).map((role) => {
                const checked = userForm.role_names.includes(role.name);
                return (
                  <button
                    key={role.id}
                    type="button"
                    onClick={() =>
                      setUserForm({
                        ...userForm,
                        role_names: checked
                          ? userForm.role_names.filter((name) => name !== role.name)
                          : [...userForm.role_names, role.name],
                      })
                    }
                    className={`rounded-md border px-2.5 py-1 text-[10px] transition ${
                      checked
                        ? "border-teal-300/30 bg-teal-300/10 text-teal-200"
                        : "border-white/10 text-slate-400 hover:bg-white/5"
                    }`}
                  >
                    {role.name}
                  </button>
                );
              })}
            </div>
          </Field>
        </div>
      </Modal>

      <p className="flex items-start gap-2 rounded-lg border border-white/8 bg-white/[0.02] p-3 text-[10px] leading-relaxed text-slate-500">
        <ShieldCheck className="mt-0.5 size-3.5 shrink-0 text-teal-300/60" />
        Credentials are stored hashed (Argon2). Provider and OAuth secrets are encrypted at rest with
        Fernet. Rotate the encryption key only with a migration plan.
      </p>
      <p className="flex items-center gap-2 text-[10px] text-slate-600">
        <BookUser className="size-3" /> Signed in as {user?.email} · system roles gate global features,
        business membership gates tenant actions.
      </p>
    </div>
  );
}
