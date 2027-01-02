"use client";
import {
  useCallback,
  useEffect,
  useState,
  type FormEvent,
  type ReactNode,
} from "react";
import {
  Layers,
  ArrowRight,
  LockKeyhole,
  Building2,
  Users,
  KeyRound,
  LogOut,
  Plus,
  ShieldCheck,
} from "lucide-react";
import { api, scope, type User } from "./data";

export const roles: Record<string, string> = {
  owner: "Owner",
  admin: "Administrator",
  sales: "Salesperson",
  factory: "Factory manager",
  warehouse: "Warehouse manager",
  accountant: "Accountant",
  engineer: "Product engineer",
};
const loginProps = {
  required: true,
  minLength: 3,
  maxLength: 48,
  pattern: "[A-Za-z0-9][A-Za-z0-9_.\\-]*",
  title: "Use letters, numbers, dots, underscores or dashes",
};
const pass = {
  required: true,
  minLength: 12,
  maxLength: 160,
  type: "password",
};
const getFields = (form: HTMLFormElement) =>
  Object.fromEntries(new FormData(form).entries()) as Record<string, string>;
const message = (err: unknown) =>
  err instanceof Error ? err.message : "Something went wrong.";
type Session = { hosted?: boolean; setup: boolean; user: User | null };
export function Gate({ children }: { children: (user: User) => ReactNode }) {
  const [session, set] = useState<Session>(),
    [error, fail] = useState(""),
    [activate, toggle] = useState(false),
    [recover, resetMode] = useState(false),
    [notice, say] = useState(""),
    [busy, wait] = useState(false),
    [key, setKey] = useState("");
  const refresh = useCallback(async () => {
    try {
      const result = await api<Session>("auth/session");
      scope(result.user);
      set(result);
    } catch (e) {
      fail(message(e));
    }
  }, []);
  useEffect(() => {
    const hash = new URLSearchParams(location.hash.slice(1));
    if (hash.has("setup") && ["127.0.0.1", "localhost"].includes(location.hostname)) {
      setKey(hash.get("setup") || "");
      history.replaceState(null, "", location.pathname);
    }
    void refresh();
    const reset = () => {
      scope(null);
      set(undefined);
      fail("");
      void refresh();
    };
    window.addEventListener("session-ended", reset);
    const visible = () => {
      if (document.visibilityState === "visible") void refresh();
    };
    document.addEventListener("visibilitychange", visible);
    const timer = setInterval(visible, 60000);
    return () => {
      window.removeEventListener("session-ended", reset);
      document.removeEventListener("visibilitychange", visible);
      clearInterval(timer);
    };
  }, [refresh]);
  if (!session)
    return (
      <main className="empty">
        {error ? (
          <>
            <p>{error}</p>
            <button onClick={refresh}>Retry</button>
          </>
        ) : (
          "Opening EnterpriseOS…"
        )}
      </main>
    );
  if (session.user)
    return (
      <div key={session.user.login + session.user.org + session.user.role}>
        {children(session.user)}
      </div>
    );
  const setup = session.setup,
    create = activate || setup || recover;
  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    fail("");
    wait(true);
    const fields = getFields(e.currentTarget);
    say("");
    if (setup && key) fields.code = key;
    try {
      await api(
        "auth/" + (setup ? "register" : recover ? "recover-owner" : activate ? "activate" : "login"),
        fields,
      );
      setKey("");
      toggle(false);
      if (recover) {
        resetMode(false);
        say("Password reset. Sign in and create a new recovery code in Workspace.");
      }
      await refresh();
    } catch (err) {
      fail(message(err));
      if (setup) setKey("");
    } finally {
      wait(false);
    }
  }
  return (
    <main className="gate">
      <div className="entry">
        <div className="logo">
          <span>
            <Layers />
          </span>
          EnterpriseOS
        </div>
        <section className="panel">
          <h1>
            {setup
              ? "Create your workspace"
              : recover ? "Recover owner access" : activate
                ? "Activate your account"
                : "Welcome back"}
          </h1>
          <p>
            {setup
              ? "Set up your owner account. New installations start empty. Existing company records are preserved."
              : recover ? "Use the single-use recovery code saved in Workspace. This signs out all owner sessions." : activate
                ? "Use the code from your company administrator."
                : "Sign in to your company workspace."}
          </p>
          <form
            onSubmit={submit}
            key={String(activate) + String(setup) + String(recover)}
            className="stack"
          >
            {setup && (
              <>
                <label>
                  Full name
                  <input
                    name="name"
                    required
                    maxLength={80}
                    autoComplete="name"
                  />
                </label>
                <label>
                  Company name
                  <input
                    required
                    name="company"
                    placeholder="Your company name"
                    maxLength={80}
                  />
                </label>
              </>
            )}
            {!create && <label>
              Sign in as
              <select name="role" defaultValue="">
                <option value="">Use my assigned role</option>
                {Object.entries(roles).map(([value,label]) => <option key={value} value={value}>{label}</option>)}
              </select>
              <small>Your company assigns your access.</small>
            </label>}
            <label>
              Username
              <input
                name="login"
                {...loginProps}
                autoCapitalize="none"
                autoComplete="username"
              />
            </label>
            {create && !(setup && key) && (
              <label>
                {setup ? "Owner setup code" : recover ? "Owner recovery code" : "Activation code"}
                <input
                  name="code"
                  type="password"
                  required
                  autoComplete="one-time-code"
                />
                {setup && (
                  <small>
                    {session.hosted
                      ? "Enter the private setup code configured for this deployment."
                      : "Open Start-EnterpriseOS.cmd to fill this automatically, or use the code in .runtime/owner-setup.txt."}
                  </small>
                )}
              </label>
            )}
            <label>
              {create ? "Choose a password" : "Password"}
              <input
                {...pass}
                name="password"
                autoComplete={create ? "new-password" : "current-password"}
              />
              {create && <small>Use at least 12 characters.</small>}
            </label>
            {notice && <p role="status">{notice}</p>}
            {error && <p role="alert">{error}</p>}
            <button className="primary" disabled={busy}>
              {busy
                ? "Please wait…"
                : setup
                  ? "Create owner account"
                  : recover ? "Reset owner password" : activate
                    ? "Activate account"
                    : "Sign in"}
              <ArrowRight />
            </button>
          </form>
          {!setup && !recover && (
            <button
              className="link"
              onClick={() => {
                toggle(!activate);
                say("");
                fail("");
              }}
            >
              {activate ? "Back to sign in" : "I have an activation code"}
            </button>
          )}
          {!setup && !activate && (
            <button className="link" disabled={busy} onClick={() => {
              resetMode(!recover);
              fail("");
              say("");
            }}>
              {recover ? "Back to sign in" : "Recover owner account"}
            </button>
          )}
        </section>
        <small className="privacy">
          <LockKeyhole />
          {session.hosted ? "Hosted workspace · Private sign-in" : "Local workspace · No external sign-in"}
        </small>
      </div>
    </main>
  );
}

export function Account({ user }: { user: User }) {
  const [status, say] = useState(""),
    [error, fail] = useState(""),
    [busy, wait] = useState(false);
  async function submit(e: FormEvent<HTMLFormElement>, path: string) {
    e.preventDefault();
    const form = e.currentTarget;
    const body = getFields(form);
    wait(true);
    fail("");
    say("");
    try {
      await api(path, path==="companies" ? {...body,examples:body.examples==="yes"} : body);
      if (path === "auth/password") {
        form.reset();
        say("Password changed. Other sessions were signed out.");
      } else location.reload();
    } catch (err) {
      fail(message(err));
    } finally {
      wait(false);
    }
  }
  return (
    <div className="settings">
      <section className="panel stack">
        <h2>
          <Building2 /> Company
        </h2>
        <div>
          {user.company}
          <small>
            {user.name} · {roles[user.role]}
          </small>
        </div>
        {user.companies.length > 1 && (
          <form
            className="inline"
            onSubmit={(e) => submit(e, "companies/switch")}
          >
            <label>
              Active company
              <select name="id" defaultValue={user.org}>
                {user.companies.map((c) => (
                  <option key={c.id} value={c.id}>
                    {c.name}{c.training ? " · Training" : ""}
                  </option>
                ))}
              </select>
            </label>
            <button disabled={busy}>Switch</button>
          </form>
        )}
        {user.role === "owner" && (
          <>
            <form
              className="inline"
              onSubmit={(e) => submit(e, "companies/rename")}
            >
              <label>
                Company name
                <input
                  name="name"
                  defaultValue={user.company}
                  required
                  maxLength={80}
                />
              </label>
              <button disabled={busy}>Rename</button>
            </form>
            <form className="stack" onSubmit={(e) => submit(e, "companies")}>
              <label>
                New company
                <input
                  name="name"
                  placeholder="Company name"
                  required
                  maxLength={80}
                />
              </label>
              <label>Starting records
                <select name="examples" defaultValue="no">
                  <option value="no">Empty · add my own products</option>
                  <option value="yes">Training · include example purchases</option>
                </select>
              </label>
              <small>Creates and opens a separate company. Your current records stay here.</small>
              <button disabled={busy}>
                <Plus />
                Create company
              </button>
            </form>
          </>
        )}
      </section>
      <section className="panel stack">
        <h2>
          <KeyRound /> Account
        </h2>
        <div>
          {user.name}
          <small>@{user.login}</small>
        </div>
        <form className="stack" onSubmit={(e) => submit(e, "auth/password")}>
          <label>
            Current password
            <input name="old" {...pass} autoComplete="current-password" />
          </label>
          <label>
            New password
            <input name="password" {...pass} autoComplete="new-password" />
            <small>Use at least 12 characters.</small>
          </label>
          <button disabled={busy}>Change password</button>
        </form>
        <form onSubmit={(e) => submit(e, "auth/logout")}>
          <button disabled={busy}>
            <LogOut /> Sign out
          </button>
        </form>
      </section>
      {user.role === "owner" && <SecretPanel />}
      {status && <div role="status">{status}</div>}
      {error && <p role="alert">{error}</p>}
    </div>
  );
}

type Member = {
  name: string;
  login: string;
  role: string;
  active: number;
  sessions: number;
  state: string;
};
type EventRow = {
  stamp: string;
  login: string;
  action: string;
  subject: string;
};
const permissions: Record<string, string> = {
  manage: "Manage employees and review activity",
  company: "Manage companies and owner recovery",
  backup: "Back up all companies and access the backup key",
  stock: "View stock and production quantities",
  read: "View purchases, suppliers and returns",
  buy: "Create purchases and check delivery history",
  receive: "Receive and return materials and complete builds",
  design: "Edit designs, plan builds and reserve components",
  finance: "View costs and manage invoices, payments and accounts",
  payroll: "Manage attendance and payroll",
  directory: "Manage customer and supplier contacts",
  sell: "Book sales and view selling prices",
  dispatch: "Dispatch orders, inspect returns and record repairs or disposals",
  catalog: "Manage products and transfer catalogues",
};

function RoleReview({ rights, members }: { rights: Record<string, string[]>; members: Member[] }) {
  const [role, choose] = useState("sales");
  const active = members.filter(m => m.role === role && m.active && m.state === "Active");
  const sessions = active.reduce((n, m) => n + m.sessions, 0);
  return <details className="panel padded role-review">
    <summary>Review role permissions</summary>
    <div className="role-heading">
      <label>Review role
        <select aria-label="Review role" value={role} onChange={e => choose(e.target.value)}>
          {Object.keys(roles).map(r => <option key={r} value={r}>{roles[r]}</option>)}
        </select>
      </label>
      <small>{active.length} active {active.length === 1 ? "account" : "accounts"} · {sessions} open {sessions === 1 ? "session" : "sessions"}</small>
    </div>
    <ul>{(rights[role] ?? []).map(key => <li key={key}>{permissions[key] ?? key}</li>)}</ul>
    {role === "sales" && <p className="hint">Salespeople can see and cancel only their own eligible orders. Component costs stay hidden.</p>}
    {role === "admin" && <p className="hint">Only the owner can manage administrator accounts, create companies or access backups.</p>}
    <small>This selection only changes the review. Use the employee list below to change access.</small>
  </details>;
}

export function Team({ user }: { user: User }) {
  const [members, set] = useState<Member[]>([]),
    [events, log] = useState<EventRow[]>([]),
    [rights, setRights] = useState<Record<string, string[]>>({}),
    [notice, say] = useState(""),
    [error, fail] = useState(""),
    [busy, wait] = useState(false),
    [invite, issue] = useState<{ login: string; code: string }>();
  async function load() {
    try {
      const [people, activity, access] = await Promise.all([
        api<Member[]>("team"),
        api<EventRow[]>("activity"),
        api<Record<string, string[]>>("access-review"),
      ]);
      set(people);
      log(activity);
      setRights(access);
    } catch (err) {
      fail(message(err));
    }
  }
  useEffect(() => {
    void load();
  }, []);
  async function change(
    path: string,
    body: unknown,
    login: string,
    form?: HTMLFormElement,
  ) {
    wait(true);
    fail("");
    issue(undefined);
    say("");
    try {
      const r = await api<{ code?: string }>(path, body);
      if (r.code) issue({ login, code: r.code });
      else say(path.endsWith("/sign-out") ? "Signed out " + login + "." : "Updated access for " + login + ".");
      form?.reset();
      await load();
    } catch (err) {
      fail(message(err));
    } finally {
      wait(false);
    }
  }
  const options = Object.keys(roles)
    .filter((r) => r !== "owner" && (user.role === "owner" || r !== "admin"))
    .map((r) => (
      <option key={r} value={r}>
        {roles[r]}
      </option>
    ));
  return (
    <div className="stack">
      <section className="panel padded">
        <h2>
          <Users /> Add an employee
        </h2>
        <form
          className="inline"
          onSubmit={(e) => {
            e.preventDefault();
            const f = e.currentTarget,
              v = getFields(f);
            void change("team", v, v.login, f);
          }}
        >
          <label>
            Full name
            <input name="name" required maxLength={80} />
          </label>
          <label>
            Username
            <input name="login" {...loginProps} />
          </label>
          <label>
            Role
            <select name="role" defaultValue="warehouse">
              {options}
            </select>
          </label>
          <button className="primary" disabled={busy}>
            Create activation code
          </button>
        </form>
        <p className="hint">
          No email is sent. Share the code privately with the employee who will
          sign in on this installation.
        </p>
        {invite && (
          <div className="warning" role="region">
            <strong>
              One-time code for {invite.login} · valid for 24 hours
            </strong>
            <code>{invite.code}</code>
            <button onClick={() => issue(undefined)}>Hide code</button>
          </div>
        )}
      </section>
      {Object.keys(rights).length > 0 && <RoleReview rights={rights} members={members} />}
      <section className="panel">
        <div className="toolbar"><h2>Team members</h2>
          <button disabled={busy} onClick={() => { fail(""); say(""); void load(); }}>Refresh access</button>
        </div>
        {notice && <p className="padded" role="status">{notice}</p>}
        {error && <p className="padded" role="alert">{error}</p>}
        <div className="scroll">
          <table>
            <thead>
              <tr>
                <th>Employee</th>
                <th>Status</th>
                <th>Role and access</th>
              </tr>
            </thead>
            <tbody>
              {members.map((m) => {
                const path = "team/" + m.login;
                return (
                  <tr key={m.login}>
                    <td>
                      {m.name}
                      <small>@{m.login}</small>
                    </td>
                    <td>{m.active ? m.state : "Disabled"}
                      {!!m.sessions && <small>{m.sessions} open {m.sessions === 1 ? "session" : "sessions"}</small>}
                    </td>
                    <td>
                      {m.role === "owner" ||
                      (m.role === "admin" && user.role !== "owner") ? (
                        roles[m.role]
                      ) : (
                        <form
                          className="actions"
                          key={m.role + m.active}
                          onSubmit={(e) => {
                            e.preventDefault();
                            void change(
                              path,
                              {
                                role: getFields(e.currentTarget).role,
                                active: !!m.active,
                                expected_role: m.role,
                                expected_active: !!m.active,
                              },
                              m.login,
                            );
                          }}
                        >
                          <select
                            aria-label={"Role for " + m.login}
                            name="role"
                            defaultValue={m.role}
                          >
                            {options}
                          </select>
                          <button disabled={busy}>Save</button>
                          <button
                            type="button"
                            disabled={busy}
                            onClick={() => {
                              if (
                                confirm(
                                  (m.active
                                    ? "Disable access and sign out "
                                    : "Restore access for ") +
                                    m.name +
                                    "?",
                                )
                              )
                                void change(
                                  path,
                                  { role: m.role, active: !m.active, expected_role: m.role, expected_active: !!m.active },
                                  m.login,
                                );
                            }}
                          >
                            {m.active ? "Disable" : "Enable"}
                          </button>
                          {!!m.sessions && <button type="button" disabled={busy}
                            onClick={() => {
                              if (confirm("Sign out " + m.name + " from all sessions in this company? They can sign in again."))
                                void change(path + "/sign-out", {}, m.login);
                            }}>End sessions</button>}
                          {!!m.active && m.state !== "Active" && (
                            <button
                              type="button"
                              disabled={busy}
                              onClick={() =>
                                change(path + "/renew", {}, m.login)
                              }
                            >
                              New code
                            </button>
                          )}
                        </form>
                      )}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
        <p className="padded">
          Saving access signs the employee out. Only the owner can manage
          administrators.
        </p>
      </section>
      <section className="panel">
        <h2 className="padded">
          <ShieldCheck /> Recent activity
        </h2>
        <div className="scroll">
          <table>
            <thead>
              <tr>
                <th>Time</th>
                <th>User</th>
                <th>Action</th>
                <th>Record</th>
              </tr>
            </thead>
            <tbody>
              {events.map((row, i) => (
                <tr key={i}>
                  <td>{new Date(row.stamp).toLocaleString()}</td>
                  <td>{row.login}</td>
                  <td>{row.action}</td>
                  <td>{row.subject}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
    </div>
  );
}

export function SecretPanel({ backup = false }: { backup?: boolean }) {
  const [value, set] = useState("");
  const [error, fail] = useState("");
  const [busy, wait] = useState(false);
  useEffect(() => {
    if (!value) return;
    const timer = setTimeout(() => set(""), 60000);
    return () => clearTimeout(timer);
  }, [value]);
  async function reveal(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (busy) return;
    const form = e.currentTarget;
    wait(true);
    fail("");
    try {
      const res = await api<{code: string}>(backup ? "auth/backup-key" : "auth/owner-code", getFields(form));
      set(res.code);
    } catch (err) {
      fail(message(err));
    } finally {
      form.reset();
      wait(false);
    }
  }
  return (
    <section className="panel padded stack protection">
      <h2><ShieldCheck /> {backup ? "Backup key" : "Owner recovery"}</h2>
      <p>{backup
        ? "Save this key in a password manager away from the backups. Without it you cannot open encrypted copies if the original database is lost."
        : "Create a single-use code in case you forget your password. It expires after 90 days. A new code or password change invalidates the previous code."}</p>
      {value ? (
        <>
          <code>{value}</code>
          <small>Save it privately. This view closes in 60 seconds.</small>
          <button onClick={() => set("")}>{backup ? "Hide backup key" : "Hide recovery code"}</button>
        </>
      ) : (
        <form className="stack" onSubmit={reveal}>
          <label>
            {backup ? "Confirm password for backup key" : "Confirm password for recovery"}
            <input name="password" {...pass} autoComplete="current-password" />
          </label>
          {error && <p role="alert">{error}</p>}
          <button disabled={busy}>{busy ? "Checking…" : backup ? "Show backup key" : "Generate recovery code"}</button>
        </form>
      )}
    </section>
  );
}
