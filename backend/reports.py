"""Response contracts shared by the HTTP routes and the local OpenAPI reference."""

from .contracts import Model


class Health(Model):
    status: str
    version: str
    schema_version: int


class Saved(Model):
    id: str


class CostSaved(Model):
    job: str
    version: int


class LotCost(Model):
    receipt_id: str
    order_id: str
    sku: str
    units: int
    price: int
    value: int


class CostRecord(Model):
    version: int
    labour: int
    overhead: int
    login: str
    note: str
    stamp: str


class Batch(Model):
    id: str
    model: str
    revision: str
    quantity: int
    state: str
    updated_at: str


class ValuedBatch(Batch):
    materials: int
    labour: int
    overhead: int
    version: int
    total: int
    unit_cost: int
    lots: list[LotCost]
    history: list[CostRecord]


class Register(Model):
    units: int
    batches: list[Batch]


class ValuedRegister(Model):
    units: int
    batches: list[ValuedBatch]
    materials: int
    labour: int
    overhead: int
    total: int
    pending: int


class Lot(Model):
    receipt_id: str
    order_id: str
    sku: str
    remaining: int
    limit: int
    supplier: str


class ValuedLot(Lot):
    price: int


class ReturnRecord(Model):
    id: str
    receipt_id: str
    sku: str
    units: int
    reason: str
    login: str
    stamp: str
    voided_at: str | None
    voided_by: str | None
    void_reason: str | None
    order_id: str
    supplier: str


class CreditRecord(Model):
    id: str
    amount: int
    invoice: str
    stamp: str
    login: str
    reversed_at: str | None
    reversed_by: str | None
    reason: str | None


class ValuedReturn(ReturnRecord):
    price: int
    amount: int
    invoice: str | None
    credit: str | None
    history: list[CreditRecord]


class Returns(Model):
    items: list[ReturnRecord]
    lots: list[Lot]


class ValuedReturns(Model):
    items: list[ValuedReturn]
    lots: list[ValuedLot]


class Difference(Model):
    id: str
    supplier: str
    invoice: str | None
    received: int
    returned: int
    net: int
    posted: int
    pending_credit: int
    gap: int
    issues: list[str]


class Reconciliation(Model):
    lines: list[Difference]
    opening: int
    components: int
    materials: int
    conversion: int
    adjustments: int
    physical_gap: int
    expected: int
    posted: int
    gap: int
    unmatched: int
    absolute_gap: int
    pending_credit: int
