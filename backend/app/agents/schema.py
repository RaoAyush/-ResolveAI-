from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

Intent = StrEnum(
    "Intent",
    {
        i: i
        for i in [
            "FAQ",
            "POLICY_QUESTION",
            "ORDER_STATUS",
            "ORDER_DETAILS",
            "UPDATE_DELIVERY_NOTE",
            "CHANGE_CONTACT_PREFERENCE",
            "CHANGE_ADDRESS",
            "CANCEL_ORDER",
            "RETURN_REQUEST",
            "REFUND_REQUEST",
            "PAYMENT_ISSUE",
            "ACCOUNT_SECURITY",
            "COMPLAINT",
            "HUMAN_REQUEST",
            "GENERAL_CHAT",
            "UNSUPPORTED",
        ]
    },
)


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Entities(Strict):
    order_reference: str | None = Field(None, pattern="^NC-[0-9]{4,12}$")
    requested_field: str | None = None
    requested_value: str | None = None


class Classification(Strict):
    intents: list[Intent] = Field(min_length=1, max_length=3)
    language: Literal["en", "hi", "hinglish", "other", "unknown"]
    urgency: Literal["LOW", "NORMAL", "HIGH", "URGENT"]
    entities: Entities
    requires_clarification: bool
    clarification_question: str | None
    risk_hint: Literal["READ_ONLY", "LOW", "HIGH", "UNKNOWN"]
    classification_status: Literal["OK", "FAILED"]
