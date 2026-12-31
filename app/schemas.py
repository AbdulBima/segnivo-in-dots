"""Shapes shared by the API and the model's tools."""
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

City = Literal["Lagos", "Abuja", "Port Harcourt", "Accra", "Nairobi"]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class SegmentRule(Strict):
    cities: list[City] | None = None
    min_orders: int | None = Field(None, ge=0)
    max_orders: int | None = Field(None, ge=0)
    opened_within: int | None = Field(None, ge=0, description="days")
    not_opened_for: int | None = Field(None, ge=0, description="days")
    not_ordered_for: int | None = Field(None, ge=0, description="days")

    def words(self) -> str:
        parts = [
            self.cities and "in " + " or ".join(self.cities),
            self.min_orders is not None and f"ordered {self.min_orders}+ times",
            self.max_orders is not None and ("never ordered" if not self.max_orders else f"ordered {self.max_orders} times at most"),
            self.not_opened_for is not None and f"no opens for {self.not_opened_for} days",
            self.opened_within is not None and f"opened in the last {self.opened_within} days",
            self.not_ordered_for is not None and f"no order for {self.not_ordered_for} days",
        ]
        return ", ".join(p for p in parts if p)


class SearchGuides(Strict):
    query: str = Field(min_length=2, max_length=300)


class GetResults(Strict):
    days: Literal[30, 90] = 30


class GetSchedule(Strict):
    pass


class GetFailures(Strict):
    pass


class GetAdsAndAutomations(Strict):
    pass


class ProposeMove(Strict):
    campaign_id: int
    day: int = Field(ge=0, le=6, description="0 is tomorrow")
    hour: int = Field(ge=0, le=23)


class FindSegment(Strict):
    name: str = Field(max_length=60)
    rule: SegmentRule


class ProposeDraft(Strict):
    brief: str = Field(min_length=3, max_length=300)


class Turn(Strict):
    role: Literal["user", "assistant"]
    content: str = Field(max_length=4000)


class Ask(Strict):
    question: str = Field(min_length=1, max_length=500)
    history: list[Turn] = Field(default_factory=list, max_length=6)


class Move(Strict):
    day: int = Field(ge=0, le=6)
    hour: int = Field(ge=0, le=23)


class NewCampaign(Move):
    name: str = Field(min_length=1, max_length=80)
    size: int = Field(gt=0)


class NewSegment(Strict):
    name: str = Field(min_length=1, max_length=120)
    rule: SegmentRule


class FailureReply(Strict):
    reply: str = Field(min_length=3, max_length=500)


class DraftRequest(Strict):
    brief: str = Field(min_length=3, max_length=300)
    tone: Literal["Warm", "Direct", "Playful"] = "Warm"


class Draft(BaseModel):
    subject: str
    preheader: str
    heading: str
    body: list[str]
    cta: str
