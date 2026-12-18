"""Local question matching. No generated SQL, external service or write access."""

import math
import re
from collections import Counter

from fastapi import Request
from pydantic import Field

from . import access, catalog, office, service, valuation
from .contracts import Model

# Example utterances form a small TF-IDF nearest-neighbour training set.
EXAMPLES = {
    "profit": [
        "profit loss monthly income profit margin",
        "how much did we earn",
        "expenses and revenue",
    ],
    "receivables": [
        "unpaid invoices outstanding balances",
        "which customers owe us money",
        "pending customer payments due",
    ],
    "sales": [
        "sales orders booked dispatched shipments",
        "how many orders are awaiting dispatch",
        "what have we sold",
    ],
    "stock": [
        "low stock inventory minimum refill",
        "what needs restocking",
        "which parts are running out",
    ],
    "supply": [
        "late suppliers overdue purchases",
        "which supplier is causing delays",
        "pending deliveries",
    ],
    "build": [
        "production costs completed batches materials labour overhead",
        "how much did manufacturing cost",
    ],
    "capacity": [
        "how many units can we manufacture",
        "what can we build now",
        "production capacity",
    ],
    "pay": ["payroll salary wages payslips", "how much salary is unpaid"],
}
STOP = set(
    "a an are can did do for how i in is much of on our the this to we what which who many us have".split()
)


def tokens(sentence):
    return [t for t in re.findall(r"[a-z0-9]+", sentence.lower()) if t not in STOP]


def intent(sentence):
    corpus = [
        (key, tokens(example))
        for key, examples in EXAMPLES.items()
        for example in examples
    ]
    freq = Counter(t for _, words in corpus for t in set(words))

    def vector(words):
        v = {
            k: n * (1 + math.log((len(corpus) + 1) / (1 + freq[k])))
            for k, n in Counter(words).items()
        }
        norm = math.sqrt(sum(n * n for n in v.values())) or 1
        return {k: x / norm for k, x in v.items()}

    q = vector(tokens(sentence))
    score, key = max(
        (sum(q.get(k, 0) * v for k, v in vector(words).items()), key)
        for key, words in corpus
    )
    return key if score >= 0.24 else ""


def rupees(value):
    sign = "−" if value < 0 else ""
    whole, part = divmod(abs(int(value)), 100)
    return f"{sign}₹{whole:,}.{part:02d}"


class Question(Model):
    question: str = Field(min_length=2, max_length=200)
    period: office.Period


def answer(s, u, q):
    rights = access.ACCESS[u["role"]]
    examples = {"stock": "Which items have low stock?"}
    if {"finance", "dispatch", "sell"} & rights:
        examples["sales"] = "How many sales orders are awaiting dispatch?"
    if "read" in rights:
        examples["supply"] = "Which suppliers have overdue deliveries?"
    if "design" in rights:
        examples["capacity"] = "How many units can we build now?"
    if "finance" in rights:
        examples.update(
            profit="What is our profit or loss?",
            receivables="Which invoices are unpaid?",
            build="What are our production costs?",
            pay="How much salary is unpaid?",
        )
    key = intent(q.question)
    result = dict(
        suggestions=list(examples.values()), source="Available topics", lines=[]
    )
    if key not in examples:
        result["lines"] = [
            "I can answer the listed questions for your role. Choose a topic or rephrase your question."
        ]
        return result
    result["source"] = examples[key]
    lines = result["lines"]
    if key == "profit":
        r = office.report(s, q.period)
        lines.extend(
            [
                f"{q.period} · Operating result {rupees(r['net'])}",
                f"Sales {rupees(r['sales'])} less cost of sales {rupees(r['cost'])}, expenses {rupees(r['expenses'])} and payroll {rupees(r['payroll'])}.",
            ]
        )
    elif key == "receivables":
        unpaid = [b for b in office.bills(s) if b["balance"] > 0]
        lines.append(
            f"{len(unpaid)} open invoices · {rupees(sum(b['balance'] for b in unpaid))} due"
        )
        for b in sorted(unpaid, key=lambda x: -x["balance"])[:5]:
            lines.append(
                f"{b['id']} · {b['details']['buyer']['name']} · {rupees(b['balance'])}"
            )
    elif key == "pay":
        due = service.rows(
            s,
            "SELECT net FROM org_payroll WHERE org=:org AND period=:period AND paid IS NULL",
            period=q.period,
        )
        lines.append(
            f"{q.period} · {len(due)} unpaid pay records totalling {rupees(sum(r['net'] for r in due))}."
        )
    elif key == "build":
        g = valuation.register(s, True)
        lines.extend(
            [
                f"{g['units']} completed units · {rupees(g['total'])} recorded cost.",
                f"Materials {rupees(g['materials'])}, labour {rupees(g['labour'])}, overhead {rupees(g['overhead'])}. {g['pending']} batches still need costs.",
            ]
        )
    elif key == "supply":
        late = Counter()
        for o in service.orders(s):
            if str(o["due"]) < service.business_day().isoformat() and any(
                p["units"] > p["received"] for p in o["lines"]
            ):
                late[o["supplier"]] += 1
        lines.append(f"{sum(late.values())} orders past due with open deliveries.")
        lines.extend(f"{name} · {count} overdue" for name, count in late.most_common(5))
    else:
        data = service.workspace(s)
        catalog.enrich(s, u, data)
        if key == "sales":
            states = Counter(o["state"] for o in data["sales"])
            lines.append(
                f"{states['Booked'] + states['Partial']} awaiting dispatch, {states['Dispatched']} dispatched and {states['Cancelled']} cancelled."
            )
            if u["role"] == "sales":
                lines.append("Only your orders are included.")
        elif key == "stock":
            low = [
                p
                for p in data["products"]
                if p["minimum"] and p["available"] <= p["minimum"]
            ]
            lines.append(
                f"{len(low)} items at or below their minimum. Items with alerts turned off are excluded."
            )
            lines.extend(
                f"{p['sku']} · {p['name']} · {p['available']} available, minimum {p['minimum']}"
                for p in low[:8]
            )
        else:
            available = {p["sku"]: p["available"] for p in data["stock"]}
            for d in data["designs"][:8]:
                units = min(available[p["sku"]] // p["units"] for p in d["parts"])
                lines.append(f"{d['model']} · revision {d['revision']} · {units} units")
            lines.append(
                "Each design uses the same available inventory. Capacities cannot be added."
                if lines
                else "No design revisions yet."
            )
    return result


def install(api):
    @api.post("/api/advisor")
    def ask(doc: Question, request: Request):
        with access.authorized(request) as (s, u):
            return answer(s, u, doc)
