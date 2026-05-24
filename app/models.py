"""Pydantic models for request/response and orchestration."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


# Service plan definitions (bandwidth profiles)
PLANS: dict[str, dict[str, str]] = {
    "10M":   {"label": "Basic 10/10 Mbps",       "rate_limit": "10M/10M"},
    "50M":   {"label": "Standard 50/50 Mbps",    "rate_limit": "50M/50M"},
    "100M":  {"label": "Premium 100/100 Mbps",   "rate_limit": "100M/100M"},
    "200M":  {"label": "Pro 200/200 Mbps",       "rate_limit": "200M/200M"},
    "1G":    {"label": "Gigabit 1G/1G",          "rate_limit": "1000M/1000M"},
}


# Lookup data (would normally come from Netbox; hardcoded here for MVP)
class Pop(BaseModel):
    slug: str
    name: str
    olts: list[str]
    pop_switches: list[str]
    edge_routers: list[str]
    customer_vlan_range: tuple[int, int]
    customer_subnet: str


POPS: dict[str, Pop] = {
    "housing": Pop(
        slug="housing",
        name="Housing PoP",
        olts=["olt-housing-01"],
        pop_switches=["housing_pop_sw"],
        edge_routers=["Housing_Core_MKT"],
        customer_vlan_range=(100, 999),
        customer_subnet="10.100.0.0/16",
    ),
    "johori": Pop(
        slug="johori",
        name="Johori PoP",
        olts=["olt-johori-01", "olt-johori-02"],
        pop_switches=["Johori_pop_sw"],
        edge_routers=["Johori_Core_MKT"],
        customer_vlan_range=(100, 999),
        customer_subnet="10.101.0.0/16",
    ),
    "saver": Pop(
        slug="saver",
        name="Saver PoP",
        olts=["olt-saver-01"],
        pop_switches=["Saver_POP_SW"],
        edge_routers=["Ali_Saver_Core_MKT", "A-Z_Saver_Core_MKT"],
        customer_vlan_range=(100, 999),
        customer_subnet="10.102.0.0/16",
    ),
}


class TurnupRequest(BaseModel):
    customer_id:      str = Field(min_length=3, max_length=32, pattern=r"^[A-Za-z0-9_-]+$")
    customer_name:    str = Field(min_length=2, max_length=120)
    customer_phone:   str = Field(min_length=6, max_length=20)
    customer_address: str = Field(min_length=4, max_length=200)
    plan_id:          str
    pop_slug:         str
    olt:              str
    pon_port:         str = Field(pattern=r"^(PON\d+|\d+/\d+/\d+)$")
    onu_serial:       str = Field(min_length=4, max_length=32)
    vlan_id:          int = Field(ge=2, le=4094)
    pppoe_username:   str = Field(min_length=4, max_length=32, pattern=r"^[A-Za-z0-9_.-]+$")
    pppoe_password:   str = Field(min_length=8, max_length=64)


class StepStatus(BaseModel):
    name:    str
    target:  str
    action:  str
    details: dict[str, str]
    state:   Literal["planned", "ok", "failed", "skipped"] = "planned"
    message: str = ""


class TurnupPlan(BaseModel):
    request: TurnupRequest
    steps:   list[StepStatus]
    is_dry_run: bool = True
