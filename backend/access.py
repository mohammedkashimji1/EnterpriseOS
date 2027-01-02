"""Local accounts, single-use activations and server-side company sessions."""

import hashlib
import secrets
import time
from collections import defaultdict, deque
from contextlib import contextmanager
from threading import Lock
from typing import Annotated, Literal
from uuid import uuid4

from fastapi import HTTPException, Request, Response
from pydantic import Field, StringConstraints
from sqlalchemy import text

from .contracts import Model, Name
from .db import ROOT, transaction
from .service import Conflict, Missing, Scope, now, rows, run

COOKIE = "enterpriseos_session"
SETUP = ROOT / ".runtime" / "owner-setup.txt"
Login = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True,
        to_lower=True,
        min_length=3,
        max_length=48,
        pattern=r"^[A-Za-z0-9][A-Za-z0-9_.-]*$",
    ),
]
Password = Annotated[str, Field(min_length=12, max_length=160)]
Role = Literal["admin", "warehouse", "accountant", "engineer", "factory", "sales"]
ACCESS = {
    "owner": {
        "manage",
        "company",
        "buy",
        "receive",
        "design",
        "finance",
        "stock",
        "read",
    },
    "admin": {"manage", "buy", "receive", "design", "finance", "stock", "read"},
    "warehouse": {"stock", "receive", "read"},
    "accountant": {"finance", "read"},
    "engineer": {"design", "stock"},
    "factory": {"stock", "read", "design", "receive", "dispatch"},
    "sales": {"sell"},
}
for manager in ("owner", "admin"):
    ACCESS[manager].update({"catalog", "sell", "dispatch"})
ACCESS["warehouse"].add("dispatch")
ACCESS["owner"].add("backup")
for role in ("admin", "owner", "accountant"):
    ACCESS[role].update({"directory", "payroll"})


class Credentials(Model):
    login: Login
    password: Password


class SignIn(Credentials):
    role: Literal[
        "owner", "admin", "accountant", "warehouse", "engineer", "sales", "factory", ""
    ] = ""


class Registration(Credentials):
    name: Name
    company: Name
    code: Name


class Activation(Credentials):
    code: Name


class Invite(Model):
    login: Login
    name: Name
    role: Role


class Modify(Model):
    role: Role
    active: bool = Field(strict=True)
    expected_role: Role | None = None
    expected_active: bool | None = Field(default=None, strict=True)


class Company(Model):
    name: Name


class NewCompany(Company):
    examples: bool = Field(default=False, strict=True)


class Switch(Model):
    id: Name


class Reauthenticate(Model):
    password: Password


class OwnerReset(Credentials):
    code: Name


class Change(Model):
    old: Password
    password: Password


def clock():
    return int(time.time())


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def hashed(password, salt=None):
    salt = salt or secrets.token_hex(16)
    key = hashlib.scrypt(
        password.encode(),
        salt=bytes.fromhex(salt),
        n=2**15,
        r=8,
        p=3,
        maxmem=64 * 1024 * 1024,
    )
    return salt + "." + key.hex()


def matches(password, stored):
    return secrets.compare_digest(
        hashed(password, stored.split(".")[0] if stored else None), stored or ""
    )


def sql(c, stmt, **kw):
    return c.execute(text(stmt), kw)


def unclaimed(c):
    return sql(c, "SELECT 1 FROM users LIMIT 1").first() is None


def initialize(c, setup_key):
    if not unclaimed(c):
        return None
    if setup_key is None:
        SETUP.parent.mkdir(parents=True, exist_ok=True)
        if not SETUP.exists():
            with SETUP.open("x", encoding="ascii") as f:
                f.write(secrets.token_urlsafe(24))
        setup_key = SETUP.read_text(encoding="ascii").strip()
    if len(setup_key) < 16:
        raise RuntimeError("Missing local owner setup key")
    return digest(setup_key)


def event(scope, user, action, subject):
    run(
        scope,
        "INSERT INTO events VALUES (:id,:org,:login,:action,:subject,:stamp)",
        id=uuid4().hex,
        login=user["login"],
        action=action,
        subject=subject,
        stamp=now(),
    )


def issue(c, req, response, login, org):
    token = secrets.token_urlsafe(32)
    sql(
        c,
        "DELETE FROM sessions WHERE expires<=:ts OR token_hash=:prev",
        ts=clock(),
        prev=digest(req.cookies.get(COOKIE, "")),
    )
    sql(
        c,
        "INSERT INTO sessions VALUES (:token,:user,:org,:expires)",
        token=digest(token),
        user=login,
        org=org,
        expires=clock() + 28800,
    )
    response.set_cookie(
        COOKIE,
        token,
        httponly=True,
        samesite="strict",
        secure=req.app.state.hosted or req.url.scheme == "https",
        max_age=28800,
        path="/api",
    )
    return {"ok": True}


def current(c, req, write=False):
    stmt = """SELECT u.login,u.name,m.org,m.role,b.name AS company FROM sessions s
      JOIN membership m ON s.login=m.login AND s.org=m.org
      JOIN users u ON u.login=m.login JOIN companies b ON b.id=m.org
      WHERE s.token_hash=:token AND s.expires>:ts AND m.active=1"""
    if write and c.dialect.name == "postgresql":
        stmt += " FOR UPDATE OF m,s"
    user = (
        sql(c, stmt, token=digest(req.cookies.get(COOKIE, "")), ts=clock())
        .mappings()
        .first()
    )
    if not user:
        raise HTTPException(401, "Sign in to continue.")
    expected = req.headers.get("x-workspace")
    if expected is not None and expected != user["login"] + ":" + user["org"]:
        raise HTTPException(409, "Your active workspace changed. Reload this tab.")
    return dict(user)


@contextmanager
def authorized(req, permission=None, write=False):
    with transaction(req.app.state.db, write=write) as c:
        user = current(c, req, write)
        if permission and permission not in ACCESS[user["role"]]:
            raise HTTPException(403, "Your role does not allow this operation.")
        yield Scope(c, user["org"]), user


def session_info(c, user):
    companies = (
        sql(
            c,
            """SELECT b.id,b.name, EXISTS(
                   SELECT 1 FROM events e WHERE e.org=b.id AND e.action='Training company created'
               ) AS training FROM companies b JOIN membership m ON m.org=b.id
               WHERE m.login=:user AND m.active=1 ORDER BY b.name,b.id""",
            user=user["login"],
        )
        .mappings()
        .all()
    )
    return {
        **user,
        "permissions": sorted(ACCESS[user["role"]]),
        "companies": [dict(row, training=bool(row["training"])) for row in companies],
        "training": any(row["id"] == user["org"] and row["training"] for row in companies),
    }


def manage(scope, actor, role):
    if role == "owner" or (role == "admin" and actor["role"] != "owner"):
        raise HTTPException(
            403, "Only the owner can manage administrators. Owner access is protected."
        )


def managed_member(s, actor, login):
    row = run(
        s,
        "SELECT role,active FROM membership WHERE org=:org AND login=:login"
        + (" FOR UPDATE" if s.dialect.name == "postgresql" else ""),
        login=login,
    ).first()
    if not row:
        raise Missing("No such employee.")
    manage(s, actor, row.role)
    return row


def check_password(s, user, password):
    pw = run(
        s, "SELECT password_hash FROM users WHERE login=:login", login=user["login"]
    ).scalar_one()
    if not matches(password, pw):
        raise HTTPException(400, "Current password is incorrect.")


def install(api):
    failures = defaultdict(deque)
    guard = Lock()

    def limit(login, *, public=False):
        if public and api.state.hosted:
            # Count before authentication in a separate committed transaction.
            # A failed password check rolls back its own transaction.
            timestamp = clock()
            with transaction(api.state.db, write=True) as c:
                sql(c, "DELETE FROM auth_windows WHERE expires<=:ts", ts=timestamp)
                for name, maximum in (("*", 50), (login, 8)):
                    attempts = sql(
                        c, """INSERT INTO auth_windows(bucket,expires,attempts)
                              VALUES(:bucket,:expires,1)
                              ON CONFLICT(bucket) DO UPDATE
                              SET attempts=auth_windows.attempts+1
                              RETURNING attempts""",
                        bucket=digest(name), expires=timestamp+60,
                    ).scalar_one()
                    if attempts > maximum:
                        raise HTTPException(429, "Too many attempts. Try again in a minute.",
                                            headers={"Retry-After": "60"})
            return
        with guard:
            for stale in [k for k, q in failures.items() if not q or q[-1] < clock() - 60]:
                del failures[stale]
            for name in ["*", login]:
                q = failures[name]
                while q and q[0] < clock() - 60:
                    q.popleft()
                if len(q) >= (50 if name == "*" else 8):
                    raise HTTPException(
                        429, "Too many attempts. Try again in a minute."
                    )
                q.append(clock())

    def succeeded(login):
        with guard:
            failures.pop(login, None)

    @api.get("/api/auth/session")
    def session(req: Request):
        with transaction(api.state.db) as c:
            if unclaimed(c):
                if api.state.hosted:
                    return {"setup": True, "user": None, "hosted": True}
                return {"setup": True, "user": None, "challenge": api.state.setup}
            try:
                user = current(c, req)
            except HTTPException as exc:
                if exc.status_code == 401:
                    if api.state.hosted:
                        return {"setup": False, "user": None, "hosted": True}
                    return {"setup": False, "user": None}
                raise
            return {"setup": False, "user": session_info(c, user)}

    @api.post("/api/auth/register", status_code=201)
    def register(doc: Registration, req: Request, response: Response):
        limit(doc.login, public=True)
        with transaction(api.state.db, write=True) as c:
            if c.dialect.name == "postgresql":
                sql(c, "SELECT pg_advisory_xact_lock(7152029)")
            if not unclaimed(c):
                raise Conflict(
                    "This workspace has an owner. Sign in or activate an invitation."
                )
            if not secrets.compare_digest(digest(doc.code), api.state.setup or ""):
                raise HTTPException(
                    403, "Invalid owner setup code." if api.state.hosted else "Use the owner setup code from the local launcher."
                )
            sql(
                c,
                "INSERT INTO users(login,name,password_hash) VALUES (:login,:name,:pw)",
                login=doc.login,
                name=doc.name,
                pw=hashed(doc.password),
            )
            sql(c, "UPDATE companies SET name=:name WHERE id='home'", name=doc.company)
            sql(
                c,
                "INSERT INTO membership VALUES ('home',:login,'owner',1)",
                login=doc.login,
            )
            event(
                Scope(c, "home"), {"login": doc.login}, "Owner registered", doc.company
            )
            result = issue(c, req, response, doc.login, "home")
        if api.state.local_key:
            SETUP.unlink(missing_ok=True)
        return result

    @api.post("/api/auth/login")
    def login(doc: SignIn, req: Request, response: Response):
        limit(doc.login, public=True)
        with transaction(api.state.db, write=True) as c:
            row = sql(
                c,
                """SELECT u.password_hash,m.org,m.role FROM users u JOIN membership m ON m.login=u.login
                WHERE u.login=:login AND m.active=1 ORDER BY CASE WHEN m.org='home' THEN 0 ELSE 1 END,m.org LIMIT 1"""
                + (" FOR UPDATE" if c.dialect.name == "postgresql" else ""),
                login=doc.login,
            ).first()
            if not matches(doc.password, row[0] if row else None) or (
                doc.role and row[2] != doc.role
            ):
                raise HTTPException(
                    401,
                    "Check your username, password and role or contact your administrator.",
                )
            if api.state.hosted:
                sql(c, "DELETE FROM auth_windows WHERE bucket=:bucket", bucket=digest(doc.login))
            succeeded(doc.login)
            return issue(c, req, response, doc.login, row[1])

    @api.post("/api/auth/logout")
    def logout(req: Request, response: Response):
        with transaction(api.state.db, write=True) as c:
            sql(
                c,
                "DELETE FROM sessions WHERE token_hash=:token",
                token=digest(req.cookies.get(COOKIE, "")),
            )
        response.delete_cookie(COOKIE, path="/api", secure=api.state.hosted, httponly=True, samesite="strict")
        return {"ok": True}

    @api.post("/api/auth/owner-code")
    def owner_code(doc: Reauthenticate, req: Request):
        with authorized(req, "company", True) as (s, u):
            limit(u["login"])
            check_password(s, u, doc.password)
            code = secrets.token_urlsafe(32)
            run(
                s,
                """INSERT INTO owner_recovery(login,code_hash,expires) VALUES(:login,:token,:until)
                    ON CONFLICT(login) DO UPDATE SET code_hash=excluded.code_hash,expires=excluded.expires""",
                login=u["login"],
                token=digest(code),
                until=clock() + 90 * 86400,
            )
            event(s, u, "Owner recovery code generated", u["login"])
            succeeded(u["login"])
            return {"code": code}

    @api.post("/api/auth/backup-key")
    def backup_key(doc: Reauthenticate, req: Request):
        with authorized(req, "backup", True) as (s, u):
            limit(u["login"])
            check_password(s, u, doc.password)
            succeeded(u["login"])
            event(s, u, "Backup key viewed", u["login"])
            return {
                "code": run(
                    s, "SELECT encoded FROM backup_key WHERE singleton=1"
                ).scalar_one()
            }

    @api.post("/api/auth/recover-owner")
    def recover_owner(doc: OwnerReset):
        limit(doc.login, public=True)
        with transaction(api.state.db, write=True) as c:
            # Consume the code in the same transaction as revoking every session.
            removed = sql(
                c,
                """DELETE FROM owner_recovery WHERE login=:login
                AND code_hash=:token AND expires>:ts
                AND EXISTS(SELECT 1 FROM membership WHERE login=:login AND org='home'
                           AND active=1 AND role='owner')""",
                login=doc.login,
                token=digest(doc.code),
                ts=clock(),
            )
            if removed.rowcount != 1:
                raise HTTPException(400, "Invalid or expired owner recovery code.")
            sql(
                c,
                "UPDATE users SET password_hash=:pw WHERE login=:login",
                pw=hashed(doc.password),
                login=doc.login,
            )
            sql(c, "DELETE FROM sessions WHERE login=:login", login=doc.login)
            event(
                Scope(c, "home"),
                {"login": doc.login},
                "Owner password recovered",
                doc.login,
            )
        succeeded(doc.login)
        return {"ok": True}

    @api.post("/api/auth/password")
    def password(doc: Change, req: Request, response: Response):
        with authorized(req, write=True) as (s, u):
            limit(u["login"])
            pw = run(
                s,
                "SELECT password_hash FROM users WHERE login=:login",
                login=u["login"],
            ).scalar_one()
            if not matches(doc.old, pw):
                raise HTTPException(400, "Current password is incorrect.")
            run(
                s,
                "UPDATE users SET password_hash=:pw WHERE login=:login",
                pw=hashed(doc.password),
                login=u["login"],
            )
            run(s, "DELETE FROM sessions WHERE login=:login", login=u["login"])
            run(s, "DELETE FROM owner_recovery WHERE login=:login", login=u["login"])
            succeeded(u["login"])
            event(s, u, "Password changed", u["login"])
            return issue(s.conn, req, response, u["login"], s.org)

    @api.post("/api/companies", status_code=201)
    def create(doc: NewCompany, req: Request, response: Response):
        with authorized(req, "company", True) as (s, u):
            if run(
                s,
                "SELECT 1 FROM companies WHERE lower(name)=lower(:name)",
                name=doc.name,
            ).first():
                raise Conflict("Choose a distinct company name.")
            org = uuid4().hex
            run(s, "INSERT INTO companies VALUES (:id,:name)", id=org, name=doc.name)
            run(
                s,
                "INSERT INTO membership VALUES (:id,:login,'owner',1)",
                id=org,
                login=u["login"],
            )
            if doc.examples:
                from .demo import seed

                seed(Scope(s.conn, org))
            event(
                Scope(s.conn, org),
                u,
                "Training company created" if doc.examples else "Company created",
                doc.name,
            )
            return issue(s.conn, req, response, u["login"], org)

    @api.post("/api/companies/switch")
    def switch(doc: Switch, req: Request, response: Response):
        with authorized(req, write=True) as (s, u):
            if not run(
                s,
                "SELECT 1 FROM membership WHERE org=:id AND login=:login AND active=1",
                id=doc.id,
                login=u["login"],
            ).first():
                raise HTTPException(403, "Company access denied.")
            return issue(s.conn, req, response, u["login"], doc.id)

    @api.post("/api/companies/rename")
    def rename(doc: Company, req: Request):
        with authorized(req, "company", True) as (s, u):
            if run(
                s,
                "SELECT 1 FROM companies WHERE lower(name)=lower(:name) AND id<>:org",
                name=doc.name,
            ).first():
                raise Conflict("Choose a distinct company name.")
            run(s, "UPDATE companies SET name=:name WHERE id=:org", name=doc.name)
            event(s, u, "Company renamed", doc.name)
            return {"ok": True}

    @api.get("/api/access-review")
    def review(req: Request):
        with authorized(req, "manage"):
            return {role: sorted(rights) for role, rights in ACCESS.items()}

    @api.get("/api/team")
    def employees(req: Request):
        with authorized(req, "manage") as (s, u):
            return rows(
                s,
                """SELECT u.login,u.name,m.role,m.active,
                (SELECT COUNT(*) FROM sessions s WHERE s.org=m.org AND s.login=m.login
                    AND s.expires>:ts) AS sessions,
                CASE WHEN u.password_hash IS NOT NULL THEN 'Active'
                WHEN u.activation_until<=:ts THEN 'Expired' ELSE 'Pending' END AS state
                FROM users u JOIN membership m ON u.login=m.login WHERE m.org=:org ORDER BY u.name""",
                ts=clock(),
            )

    @api.post("/api/team", status_code=201)
    def invite(doc: Invite, req: Request):
        with authorized(req, "manage", True) as (s, u):
            manage(s, u, doc.role)
            code = secrets.token_urlsafe(18)
            if run(
                s, "SELECT 1 FROM users WHERE login=:login", login=doc.login
            ).first():
                raise Conflict("That username is unavailable.")
            run(
                s,
                "INSERT INTO users VALUES (:login,:name,NULL,:hash,:until)",
                login=doc.login,
                name=doc.name,
                hash=digest(code),
                until=clock() + 86400,
            )
            run(
                s,
                "INSERT INTO membership VALUES (:org,:login,:role,1)",
                login=doc.login,
                role=doc.role,
            )
            event(s, u, "Employee invited", doc.login + " / " + doc.role)
            return {"code": code}

    @api.post("/api/team/{login}/renew")
    def renew(login: str, req: Request):
        with authorized(req, "manage", True) as (s, u):
            role = run(
                s,
                "SELECT role FROM membership WHERE org=:org AND login=:login AND active=1",
                login=login,
            ).scalar()
            if not role:
                raise Missing("No pending employee found.")
            manage(s, u, role)
            code = secrets.token_urlsafe(18)
            if (
                run(
                    s,
                    "UPDATE users SET activation_hash=:hash,activation_until=:until WHERE login=:login AND password_hash IS NULL",
                    login=login,
                    hash=digest(code),
                    until=clock() + 86400,
                ).rowcount
                != 1
            ):
                raise Conflict("Account is already active.")
            event(s, u, "Invitation renewed", login)
            return {"code": code}

    @api.post("/api/auth/activate")
    def activate(doc: Activation, req: Request, response: Response):
        limit(doc.login, public=True)
        with transaction(api.state.db, write=True) as c:
            org = sql(
                c,
                "SELECT org FROM membership WHERE login=:login AND active=1",
                login=doc.login,
            ).scalar()
            if (
                not org
                or sql(
                    c,
                    """UPDATE users SET password_hash=:pw,activation_hash=NULL,activation_until=NULL WHERE
                login=:login AND activation_hash=:hash AND password_hash IS NULL AND activation_until>:ts""",
                    pw=hashed(doc.password),
                    login=doc.login,
                    hash=digest(doc.code),
                    ts=clock(),
                ).rowcount
                != 1
            ):
                raise HTTPException(403, "Invalid or expired activation.")
            event(Scope(c, org), {"login": doc.login}, "Account activated", doc.login)
            return issue(c, req, response, doc.login, org)

    @api.post("/api/team/{login}/sign-out")
    def end_sessions(login: str, req: Request):
        with authorized(req, "manage", True) as (s, u):
            managed_member(s, u, login)
            result = run(s, "DELETE FROM sessions WHERE org=:org AND login=:login", login=login)
            event(s, u, "Employee signed out", login)
            return {"ok": True, "removed": result.rowcount}

    @api.post("/api/team/{login}")
    def modify(login: str, doc: Modify, req: Request):
        with authorized(req, "manage", True) as (s, u):
            existing = managed_member(s, u, login)
            manage(s, u, doc.role)
            if (
                doc.expected_role is not None and existing.role != doc.expected_role
                or doc.expected_active is not None and bool(existing.active) != doc.expected_active
            ):
                raise Conflict("Employee access changed. Refresh the list before saving.")
            run(
                s,
                "UPDATE membership SET role=:role,active=:active WHERE org=:org AND login=:login",
                login=login,
                role=doc.role,
                active=int(doc.active),
            )
            run(s, "DELETE FROM sessions WHERE org=:org AND login=:login", login=login)
            if not doc.active:
                run(
                    s,
                    "UPDATE users SET activation_hash=NULL,activation_until=0 WHERE login=:login",
                    login=login,
                )
            event(
                s,
                u,
                "Access updated" if doc.active else "Access disabled",
                login + " / " + existing.role + " → " + doc.role,
            )
            return {"ok": True}

    @api.get("/api/activity")
    def activity(req: Request):
        with authorized(req, "manage") as (s, u):
            return rows(
                s,
                "SELECT login,action,subject,stamp FROM events WHERE org=:org ORDER BY stamp DESC LIMIT 100",
            )
