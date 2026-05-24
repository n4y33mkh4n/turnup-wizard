"""Orchestrator: build a turn-up Plan, optionally execute it.

The plan() function is the source of truth — it lists exactly what will be
done across Netbox, the OLT, the PoP switch, and the edge router for a given
TurnupRequest. execute() walks the plan and applies it. When EXECUTE_ENABLED
is False (the default) we run plan() only — the wizard shows the operator
exactly what *would* happen without touching production.

Device-execution sites are marked `# TODO: wire actual commands` so you can
plug in real pybdcom/pyvsol/librouteros calls once you have read-write access.
"""

from __future__ import annotations

import json
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pynetbox

from app.config import settings
from app.models import PLANS, POPS, StepStatus, TurnupPlan, TurnupRequest


# --- Plan construction --------------------------------------------------------


def build_plan(req: TurnupRequest) -> TurnupPlan:
    """Return a TurnupPlan describing every step that will be taken.

    Pure function — no side effects. Safe to call repeatedly from the form
    so the operator can preview changes before clicking Execute.
    """
    pop = POPS[req.pop_slug]
    plan_def = PLANS[req.plan_id]
    rate_limit = plan_def["rate_limit"]

    steps: list[StepStatus] = [
        StepStatus(
            name="netbox.device",
            target=f"netbox @ {settings.netbox_url}",
            action="Create or update customer ONU device",
            details={
                "name":          f"onu-{req.customer_id}",
                "role":          "ONU",
                "site":          pop.name,
                "manufacturer":  "VSOL",
                "custom.onu_serial":        req.onu_serial,
                "custom.olt_pon_port":      f"{req.olt}:{req.pon_port}",
                "custom.bandwidth_profile": plan_def["rate_limit"],
                "custom.customer_id":       req.customer_id,
            },
        ),
        StepStatus(
            name="netbox.ip",
            target=f"netbox @ {settings.netbox_url}",
            action="Reserve an IP from PoP customer subnet",
            details={"subnet": pop.customer_subnet, "purpose": req.customer_id},
        ),
        StepStatus(
            name="olt.register_onu",
            target=f"olt:{req.olt}",
            action="Register ONU on PON port with bandwidth profile + VLAN",
            details={
                "pon_port":   req.pon_port,
                "onu_serial": req.onu_serial,
                "vlan":       str(req.vlan_id),
                "profile":    rate_limit,
            },
        ),
        StepStatus(
            name="switch.add_vlan_to_uplink",
            target=f"switch:{pop.pop_switches[0]}",
            action="Ensure customer VLAN is allowed on OLT-uplink trunk",
            details={"vlan": str(req.vlan_id), "uplink_hint": "auto-detect or fixed"},
        ),
        StepStatus(
            name="router.create_pppoe_secret",
            target=f"router:{pop.edge_routers[0]}",
            action="Create PPPoE secret with plan rate-limit",
            details={
                "username":   req.pppoe_username,
                "service":    "pppoe",
                "profile":    f"plan-{req.plan_id}",
                "rate_limit": rate_limit,
            },
        ),
    ]

    return TurnupPlan(request=req, steps=steps, is_dry_run=True)


# --- Execution -----------------------------------------------------------------


def execute_plan(plan: TurnupPlan) -> TurnupPlan:
    """Run each step in order, mutating its state. Stops on first failure."""
    plan.is_dry_run = False

    for step in plan.steps:
        try:
            handler = _STEP_HANDLERS.get(step.name)
            if handler is None:
                step.state = "skipped"
                step.message = f"no handler for {step.name}"
                continue
            handler(plan.request, step)
            if step.state == "planned":
                step.state = "ok"
        except Exception as e:
            step.state = "failed"
            step.message = f"{type(e).__name__}: {e}"
            break

    _audit(plan)
    return plan


# --- Step handlers -------------------------------------------------------------


def _step_netbox_device(req: TurnupRequest, step: StepStatus) -> None:
    nb = pynetbox.api(settings.netbox_url, token=settings.netbox_token)
    pop = POPS[req.pop_slug]

    site = nb.dcim.sites.get(name=pop.name)
    if not site:
        raise RuntimeError(f"site '{pop.name}' missing in Netbox; add it first")

    role = nb.dcim.device_roles.get(slug="onu")
    if not role:
        raise RuntimeError("device-role 'ONU' missing in Netbox; re-run seed.py")

    # Idempotent: get-or-create
    name = f"onu-{req.customer_id}"
    dev = nb.dcim.devices.get(name=name)
    body = {
        "name": name,
        "role": role.id,
        "site": site.id,
        "status": "active",
        "custom_fields": {
            "onu_serial":        req.onu_serial,
            "olt_pon_port":      f"{req.olt}:{req.pon_port}",
            "bandwidth_profile": PLANS[req.plan_id]["rate_limit"],
            "customer_id":       req.customer_id,
        },
    }
    if dev:
        dev.update(body)
        step.message = f"updated existing device {name} (id={dev.id})"
    else:
        # device_type is required by Netbox; we'd need a real type slug here.
        # For MVP we assume an "onu-generic" device_type exists.
        dt = nb.dcim.device_types.get(slug="onu-generic")
        if not dt:
            raise RuntimeError("device-type 'onu-generic' missing — add via Netbox UI once")
        body["device_type"] = dt.id
        dev = nb.dcim.devices.create(body)
        step.message = f"created device {name} (id={dev.id})"


def _step_netbox_ip(req: TurnupRequest, step: StepStatus) -> None:
    nb = pynetbox.api(settings.netbox_url, token=settings.netbox_token)
    pop = POPS[req.pop_slug]
    prefix = nb.ipam.prefixes.get(prefix=pop.customer_subnet)
    if not prefix:
        raise RuntimeError(f"prefix {pop.customer_subnet} not in Netbox; add it once")
    available = prefix.available_ips.list()
    if not available:
        raise RuntimeError(f"no free IPs in {pop.customer_subnet}")
    ip = nb.ipam.ip_addresses.create(
        {
            "address": available[0].address,
            "description": f"customer {req.customer_id} ({req.customer_name})",
            "status": "active",
        }
    )
    step.message = f"reserved {ip.address}"


def _step_olt_register_onu(req: TurnupRequest, step: StepStatus) -> None:
    if not settings.execute_enabled:
        step.state = "skipped"
        step.message = "EXECUTE_ENABLED=false; would push to OLT"
        return
    # TODO: wire actual commands via pyvsol once you have read-write OLT creds.
    # Example sketch:
    #   from pyvsol import VSOL
    #   with VSOL(host=req.olt, username=settings.device_username,
    #             password=settings.device_password) as olt:
    #       olt.send("configure terminal")
    #       olt.send(f"interface {req.pon_port}")
    #       olt.send(f"onu add ... sn {req.onu_serial} vlan {req.vlan_id} ...")
    #       olt.send("write")
    step.state = "skipped"
    step.message = "OLT command wiring not yet implemented"


def _step_switch_vlan_uplink(req: TurnupRequest, step: StepStatus) -> None:
    if not settings.execute_enabled:
        step.state = "skipped"
        step.message = "EXECUTE_ENABLED=false; would push to PoP switch"
        return
    # TODO: wire pybdcom config push:
    #   from pybdcom import BDCOM
    #   with BDCOM(host=switch_host, ...) as sw:
    #       sw.send_config_set([
    #           f"interface {uplink_if}",
    #           f"switchport trunk allowed vlan add {req.vlan_id}",
    #       ])
    #       sw.send("write memory")
    step.state = "skipped"
    step.message = "switch command wiring not yet implemented"


def _step_router_pppoe(req: TurnupRequest, step: StepStatus) -> None:
    if not settings.execute_enabled:
        step.state = "skipped"
        step.message = "EXECUTE_ENABLED=false; would push to MikroTik"
        return
    # TODO: wire librouteros for MikroTik PPPoE secret:
    #   from librouteros import connect
    #   api = connect(host=router_host, username=settings.device_username,
    #                 password=settings.device_password, port=8728)
    #   api.path("/ppp/secret").add(
    #       name=req.pppoe_username,
    #       password=req.pppoe_password,
    #       service="pppoe",
    #       profile=f"plan-{req.plan_id}",
    #   )
    step.state = "skipped"
    step.message = "router command wiring not yet implemented"


_STEP_HANDLERS = {
    "netbox.device":              _step_netbox_device,
    "netbox.ip":                  _step_netbox_ip,
    "olt.register_onu":           _step_olt_register_onu,
    "switch.add_vlan_to_uplink":  _step_switch_vlan_uplink,
    "router.create_pppoe_secret": _step_router_pppoe,
}


# --- Audit log -----------------------------------------------------------------


def _audit(plan: TurnupPlan) -> None:
    record: dict[str, Any] = {
        "timestamp":   datetime.now(timezone.utc).isoformat(),
        "customer_id": plan.request.customer_id,
        "operator":    settings.operator_username,
        "is_dry_run":  plan.is_dry_run,
        "steps": [
            {"name": s.name, "target": s.target, "state": s.state, "message": s.message}
            for s in plan.steps
        ],
    }
    Path(settings.audit_log_path).write_text(
        Path(settings.audit_log_path).read_text() + json.dumps(record) + "\n"
        if Path(settings.audit_log_path).exists()
        else json.dumps(record) + "\n"
    )
