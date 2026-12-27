"""Local delivery analytics. Dates use the business calendar in India."""

from collections import Counter, defaultdict, deque
from datetime import date, timedelta
from statistics import median_low

from .service import business_day


def as_date(value):
    return date.fromisoformat(value) if isinstance(value, str) else value


class DelayModel:
    """Categorical naive Bayes with Laplace smoothing, fitted per company."""

    def __init__(self):
        self.labels = Counter()
        self.suppliers = Counter()
        self.bands = Counter()
        self.counts = Counter()

    def fit_one(self, row):
        label = row["late"]
        self.labels[label] += 1
        self.counts[row["supplier"]] += 1
        self.suppliers[row["supplier"], label] += 1
        self.bands[row["band"], label] += 1

    def predict(self, row):
        n = self.labels.total()
        supplier = row["supplier"]
        if (
            n < 20
            or min(self.labels[True], self.labels[False]) < 3
            or self.counts[supplier] < 3
        ):
            return None

        def likelihood(label):
            count = self.labels[label]
            by_supplier = (self.suppliers[supplier, label] + 1) / (
                count + len(self.counts)
            )
            by_band = (self.bands[row["band"], label] + 1) / (count + 4)
            return (count + 1) * by_supplier * by_band

        positive = likelihood(True)
        return positive / (positive + likelihood(False))


def evaluate(history):
    # Only learn from receipts recorded before the next order's creation day.
    # Backdating a delivery cannot make its outcome available early.
    by_completion = sorted(history, key=lambda r: r["known"])
    past = DelayModel()
    cursor = 0
    errors = []
    for item in sorted(history, key=lambda r: r["opened"]):
        while cursor < len(history) and by_completion[cursor]["known"] < item["opened"]:
            past.fit_one(by_completion[cursor])
            cursor += 1
        score = past.predict(item)
        if score is not None:
            baseline = past.labels[True] / past.labels.total()
            errors.append(((score - item["late"]) ** 2, (baseline - item["late"]) ** 2))
    n = len(errors)
    loss = sum(x for x, _ in errors) / n if n else None
    base = sum(x for _, x in errors) / n if n else None
    return dict(
        training=len(history),
        tested=n,
        brier=loss,
        baseline=base,
        enabled=n >= 5 and loss < base,
    )


def lead_band(days):
    return 0 if days <= 2 else 1 if days <= 7 else 2 if days <= 14 else 3


def outcome(order_id, supplier, opened, due, delivered, known):
    offset = (delivered - due).days
    return dict(
        id=order_id, supplier=supplier, opened=opened, known=known,
        band=lead_band((due - opened).days), late=offset > 0,
        delay=max(0, offset), offset=offset,
    )


def schedule_forecasts(history):
    """Backtest the rolling median delay separately for each supplier."""
    by_supplier = defaultdict(list)
    for item in history:
        by_supplier[item["supplier"]].append(item)
    results = {}
    for name, group in by_supplier.items():
        ordered = sorted(group, key=lambda x: (x["known"], x["id"]))
        window = deque(maxlen=30)
        last_checks = deque(maxlen=10)
        cursor = checks = error = baseline = better = tied = 0
        for item in sorted(group, key=lambda x: (x["opened"], x["id"])):
            while cursor < len(ordered) and ordered[cursor]["known"] < item["opened"]:
                window.append(ordered[cursor]["delay"])
                cursor += 1
            if len(window) >= 5:
                checks += 1
                # Keep buffers non-negative, but score the actual arrival date.
                # A shipment two days early misses the promised date by two days.
                actual = item.get("offset", item["delay"])
                predicted = abs(median_low(window) - actual)
                promised = abs(actual)
                error += predicted
                baseline += promised
                better += int(predicted < promised)
                tied += int(predicted == promised)
                last_checks.append((predicted, promised))
        recent = [item["delay"] for item in ordered[-30:]]
        n = len(last_checks)
        recent_error = sum(a for a, _ in last_checks)
        recent_base = sum(b for _, b in last_checks)
        # Compare totals before rounding. An old advantage can mask a recent
        # change in delivery performance, even when the median is still high.
        buffer = None
        if checks < 5:
            reason = "insufficient"
        elif error >= baseline:
            reason = "no_gain"
        elif recent_error >= recent_base:
            reason = "recent_no_gain"
        else:
            buffer = median_low(recent)
            reason = "improved" if buffer else "on_time"
        results[name] = dict(
            samples=len(recent), checks=checks, reason=reason, buffer=buffer,
            better=better, tied=tied, worse=checks - better - tied,
            error_days=round(error / checks, 2) if checks else None,
            promised_error=round(baseline / checks, 2) if checks else None,
            recent_checks=n,
            recent_error_days=round(recent_error / n, 2) if n else None,
            recent_promised_error=round(recent_base / n, 2) if n else None,
        )
    return results


def collect(orders, today):
    """Use the same completed orders for live estimates and history reviews."""
    history = []
    excluded = dict(open=0, missing_dates=0, invalid_dates=0)
    suppliers = {}
    deliveries = []
    for order in orders:
        name = order["supplier"]
        stats = suppliers.setdefault(
            name,
            dict(supplier=name, completed=0, on_time=0, open=0, overdue=0, late_days=0),
        )
        due = as_date(order["due"])
        opened = business_day(order["created_at"])
        days = (due - opened).days
        band = lead_band(days)
        pending = sum(p["units"] - p["received"] for p in order["lines"])
        item = dict(
            id=order["id"],
            supplier=name,
            due=due,
            opened=opened,
            band=band,
            pending=pending,
            delivered=None,
            estimated=False,
            delay=None,
            risk=None,
            expected=None,
        )
        deliveries.append(item)
        if pending:
            excluded["open"] += 1
            stats["open"] += 1
            if due < today:
                stats["overdue"] += 1
                item["delay"] = (today - due).days
            continue
        receipts = order["receipts"]
        if not receipts:
            excluded["missing_dates"] += 1
            item["estimated"] = True
            continue
        item["estimated"] = any(not r["delivered_on"] for r in receipts)
        delivered = max(
            as_date(r["delivered_on"])
            if r["delivered_on"]
            else business_day(r["created_at"])
            for r in receipts
        )
        item["delivered"] = delivered
        item["delay"] = max(0, (delivered - due).days)
        stats["completed"] += 1
        stats["on_time"] += int(delivered <= due)
        stats["late_days"] += item["delay"]
        if item["estimated"]:
            excluded["missing_dates"] += 1
            continue
        known = max(delivered, max(business_day(r["created_at"]) for r in receipts))
        if days < 0 or delivered < opened or known > today:
            excluded["invalid_dates"] += 1
            continue
        history.append(outcome(item["id"], name, opened, due, delivered, known))
    return suppliers, deliveries, history, excluded


def report(orders, today=None):
    today = today or business_day()
    suppliers, deliveries, history, _ = collect(orders, today)
    schedule = schedule_forecasts(history)
    for name, stats in suppliers.items():
        stats["forecast"] = schedule.get(name)
    evaluation = evaluate(history)
    model = DelayModel()
    for record in history:
        model.fit_one(record)
    for item in deliveries:
        if item["pending"] and not item["delay"] and item["opened"] <= today:
            if evaluation["enabled"]:
                item["risk"] = model.predict(item)
            forecast = schedule.get(item["supplier"])
            if forecast and forecast["buffer"] is not None:
                days = forecast["buffer"]
                if days <= (date.max - item["due"]).days:
                    item["expected"] = item["due"] + timedelta(days=days)
    return dict(
        today=today,
        model=evaluation,
        deliveries=sorted(
            deliveries, key=lambda x: (not x["pending"], x["due"], x["id"])
        ),
        suppliers=sorted(
            suppliers.values(),
            key=lambda x: (-x["overdue"], -x["late_days"], x["supplier"]),
        ),
    )
