from datetime import date
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, PrivateAttr


class Result(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    review: bool
    evidence_refs: list[str]
    _cache_hit: bool = PrivateAttr(False)
    _spend: Decimal = PrivateAttr(Decimal(0))

    @property
    def spend(self):
        return self._spend

    @property
    def cache_hit(self):
        return self._cache_hit


class Fit(Result):
    fit: bool | None
    score: int | None = Field(ge=0, le=100)
    reason: str | None = Field(min_length=1, max_length=300)


class Opener(Result):
    opener: str | None = Field(min_length=1, max_length=240)


class Triage(Result):
    category: Literal["interested", "not_now", "not_interested", "out_of_office",
                      "unsubscribe", "referral"] | None
    return_date: date | None


class ReplyDraft(Result):
    draft: str | None = Field(min_length=1, max_length=500)


class Summary(Result):
    lines: list[str] = Field(min_length=3, max_length=3)
    _template: bool = PrivateAttr(False)

    @property
    def used_template(self):
        return self._template
