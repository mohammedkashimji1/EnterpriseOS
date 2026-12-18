"""Material commitments and lot-level issues in one company transaction."""

from .access import event
from .service import Conflict, Missing, now, plan, rows, run


def lock(s):
    # SQLite writes already use BEGIN IMMEDIATE. Serialize claims per company.
    if s.dialect.name == "postgresql":
        run(s, "SELECT id FROM companies WHERE id=:org FOR NO KEY UPDATE").one()


def jobs(s):
    records = rows(
        s,
        "SELECT id,model,revision,quantity,state,creator,created_at,updated_by,updated_at,reason FROM org_builds WHERE org=:org ORDER BY updated_at DESC,id",
    )
    index = {r["id"]: dict(r, parts=[]) for r in records}
    parts = {}
    for p in rows(
        s,
        """SELECT r.job,r.sku,p.name,r.units FROM org_requirements r
        JOIN org_products p ON p.org=r.org AND p.sku=r.sku WHERE r.org=:org ORDER BY r.sku""",
    ):
        key = p.pop("job")
        p["lots"] = []
        index[key]["parts"].append(p)
        parts[key, p["sku"]] = p
    for row in rows(
        s,
        "SELECT job,sku,receipt_id,units FROM org_issues WHERE org=:org ORDER BY receipt_id",
    ):
        parts[row["job"], row["sku"]]["lots"].append(
            {"id": row["receipt_id"], "units": row["units"]}
        )
    for row in rows(s, "SELECT job,sku,units FROM org_opening_issues WHERE org=:org"):
        parts[row["job"], row["sku"]]["lots"].append(
            {"id": "Opening balance", "units": row["units"]}
        )
    for row in rows(
        s, "SELECT job,sku,units,adjustment FROM org_found_issues WHERE org=:org"
    ):
        parts[row["job"], row["sku"]]["lots"].append(
            {"id": "Count " + row["adjustment"], "units": row["units"]}
        )
    return list(index.values())


def reserve(s, u, build):
    lock(s)
    if run(
        s, "SELECT 1 FROM org_builds WHERE org=:org AND id=:id", id=build.id
    ).first():
        raise Conflict("This production order number is already in use.")
    result = plan(s, build.model, build.revision, build.quantity)
    if result["capacity"] < build.quantity:
        gaps = ", ".join(
            f"{p['sku']} ({p['short']} short)" for p in result["parts"] if p["short"]
        )
        raise Conflict(f"Only {result['capacity']} units available to build. {gaps}.")
    run(
        s,
        """INSERT INTO org_builds VALUES (:org,:id,:model,:revision,:quantity,
        'Reserved',:login,:stamp,:login,:stamp,'')""",
        login=u["login"],
        stamp=now(),
        **build.model_dump(),
    )
    for p in result["parts"]:
        run(
            s,
            "INSERT INTO org_requirements VALUES (:org,:job,:sku,:units)",
            job=build.id,
            sku=p["sku"],
            units=p["required"],
        )
    event(s, u, "Materials reserved", build.id)
    return {"id": build.id, "state": "Reserved"}


def allocate(s, sku, units):
    """Use opening quantities first, then positive lots in recording order."""
    for lot in rows(
        s,
        """SELECT origin,lot,remaining,price FROM stock_lots
               WHERE org=:org AND sku=:sku AND remaining>0
               ORDER BY recorded,origin,lot""",
        sku=sku,
    ):
        take = min(units, int(lot["remaining"]))
        yield lot["origin"], lot["lot"], take, lot["price"]
        units -= take
        if not units:
            return
    raise Conflict("Stock changed. Refresh and check available quantities.")


def issue(s, job):
    requirements = rows(
        s, "SELECT sku,units FROM org_requirements WHERE org=:org AND job=:job", job=job
    )
    if not requirements:
        raise Conflict("No materials to issue.")
    for part in requirements:
        sku = part["sku"]
        for origin, lot, units, _ in allocate(s, sku, part["units"]):
            if origin == "Opening":
                run(
                    s,
                    "INSERT INTO org_opening_issues VALUES(:org,:job,:sku,:units)",
                    sku=sku,
                    job=job,
                    units=units,
                )
            elif origin == "Count":
                run(
                    s,
                    "INSERT INTO org_found_issues VALUES(:org,:job,:sku,:lot,:units)",
                    sku=sku,
                    job=job,
                    lot=lot,
                    units=units,
                )
            else:
                run(
                    s,
                    "INSERT INTO org_issues VALUES(:org,:job,:sku,:lot,:units)",
                    sku=sku,
                    job=job,
                    lot=lot,
                    units=units,
                )


def transition(s, u, job, state, reason=""):
    lock(s)
    previous = run(
        s, "SELECT state FROM org_builds WHERE org=:org AND id=:id", id=job
    ).scalar()
    if not previous:
        raise Missing("Production order not found.")
    expected = "Completed" if state == "Reversed" else "Reserved"
    if previous != expected:
        raise Conflict(f"Order is already {previous.lower()}. Refresh the list.")
    if state == "Completed":
        issue(s, job)
    if (
        state == "Reversed"
        and run(
            s,
            """SELECT 1 FROM org_catalog c JOIN org_builds b
            ON b.org=c.org AND b.model=c.name
            WHERE b.org=:org AND b.id=:job AND c.kind='Finished'
            AND c.opening + COALESCE((SELECT SUM(d.delta) FROM org_counts d
                WHERE d.org=c.org AND d.sku=c.sku),0) + COALESCE((SELECT SUM(x.quantity) FROM org_builds x
                WHERE x.org=c.org AND x.model=c.name AND x.state='Completed' AND x.id<>:job),0)
            < COALESCE((SELECT SUM(a.units-a.restocked) FROM sale_progress a
                WHERE a.org=c.org AND a.sku=c.sku AND a.state<>'Cancelled'),0)""",
            job=job,
        ).first()
    ):
        raise Conflict(
            "Reversal would leave insufficient stock after adjustments or sales."
        )
    run(
        s,
        """UPDATE org_builds SET state=:state,updated_at=:stamp,updated_by=:login,reason=:reason
      WHERE org=:org AND id=:id""",
        id=job,
        state=state,
        login=u["login"],
        stamp=now(),
        reason=reason,
    )
    event(s, u, "Production " + state.lower(), job)
    return {"id": job, "state": state}
