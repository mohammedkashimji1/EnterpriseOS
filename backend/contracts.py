from datetime import date
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

Code = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True, max_length=32, pattern=r"^[A-Z0-9][A-Z0-9_.-]*$"
    ),
]
Name = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)
]
Quantity = Annotated[int, Field(strict=True, gt=0, le=1_000_000)]
Price = Annotated[int, Field(strict=True, gt=0, le=100_000_000)]


class Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Part(Model):
    sku: Code
    units: Quantity


class Priced(Part):
    price: Price  # paise


class Item(Priced):
    name: Name


class Document(Model):
    id: Code
    lines: list[Part] = Field(min_length=1, max_length=50)

    @model_validator(mode="after")
    def distinct_skus(self):
        if len({line.sku for line in self.lines}) != len(self.lines):
            raise ValueError("Combine repeated SKUs on one line.")
        return self


class Order(Document):
    supplier: Name
    due: date
    lines: list[Item] = Field(min_length=1, max_length=50)


class Invoice(Document):
    lines: list[Priced] = Field(min_length=1, max_length=50)


class Recipe(Document):
    # id identifies an immutable engineering revision within each product model.
    model: Name


class Reversal(Model):
    reason: Name


class Receipt(Document):
    delivered_on: date | None = None


class Build(Model):
    id: Code
    model: Name
    revision: Code
    quantity: Quantity


class Confirm(Model):
    pass


class Return(Reversal):
    id: Code
    receipt_id: Code
    sku: Code
    units: Quantity


class Credit(Model):
    id: Code
    amount: int = Field(
        strict=True,
        gt=0,
        le=100_000_000_000_000,
        description="Full expected credit in paise",
    )


class ReverseCredit(Reversal):
    credit: Code


class Conversion(Model):
    version: int = Field(
        strict=True,
        ge=0,
        description="Last seen cost version, zero for the first entry",
    )
    labour: int = Field(
        strict=True, ge=0, le=1_000_000_000_000, description="Batch labour in paise"
    )
    overhead: int = Field(
        strict=True, ge=0, le=1_000_000_000_000, description="Batch overhead in paise"
    )
    note: Name
