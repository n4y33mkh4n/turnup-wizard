# turnup-wizard

Single-page operator tool that provisions a new FTTH customer across **OLT, PoP switch, edge router, and Netbox** in one form submission.

Built on FastAPI + Jinja2 + HTMX + Tailwind (CDN). Ships as a single Python process; no Node build step.

## Why this exists

Today, turning up a new customer at the ISP is:

1. Operator looks up the next free customer ID in a spreadsheet
2. Logs into Netbox to reserve an IP
3. Logs into the VSOL OLT (CLI) to register the ONU + bandwidth profile + VLAN
4. Logs into the BDCOM PoP switch to ensure the customer VLAN is trunked
5. Logs into the MikroTik PPPoE concentrator to add a `/ppp/secret`
6. Pastes credentials into a Word doc to hand to the installer

That's 6 systems, ~20 minutes per customer, error-prone. The wizard collapses it to one form + a dry-run review + one click.

## How it works

```
┌─────────────────────────────────────┐
│  /turnup form (HTMX)                │
│  - Customer info                    │
│  - Plan (50/50M, 100/100M, ...)     │
│  - PoP, OLT, PON port, ONU SN       │
│  - VLAN (auto-suggested)            │
│  - PPPoE creds (auto-generated)     │
└──────────────┬──────────────────────┘
               │ POST /api/plan
               ▼
┌─────────────────────────────────────┐
│  Orchestrator (dry-run)             │
│  Returns list of Steps with the     │
│  exact commands/API calls that      │
│  would be made against each device. │
└──────────────┬──────────────────────┘
               │ operator reviews
               │ POST /api/execute
               ▼
┌─────────────────────────────────────┐
│  Orchestrator (execute)             │
│  - Netbox: create device + IP       │
│  - VSOL OLT (pyvsol): register ONU  │
│  - BDCOM switch (pybdcom): VLAN     │
│  - MikroTik (librouteros): PPPoE    │
│  Returns per-step success/failure.  │
└──────────────┬──────────────────────┘
               │
               ▼
       Customer handoff PDF
```

## Safety model

- **Dry-run is mandatory.** The form button is `Plan`, not `Execute`. After reviewing, a separate confirm step actually applies changes.
- **Idempotent.** Re-running the same customer ID is a no-op if already provisioned; partial failure resumes from the failed step.
- **Audit log.** Every plan + execute is written to `audit.jsonl` with operator, timestamp, customer ID, per-step result.

## Install + run (dev)

```bash
cd /home/nayeem/turnup-wizard
python -m venv .venv && source .venv/bin/activate
pip install -e .

# install the device drivers as editable local installs
pip install -e ../pybdcom -e ../pyvsol

cp .env.example .env
# edit .env: NETBOX_URL, NETBOX_TOKEN, OPERATOR_PASSWORD, device creds

uvicorn app.main:app --reload --host 0.0.0.0 --port 8080
```

Open http://localhost:8080 — sign in with `OPERATOR_PASSWORD` from `.env`.

## Production deploy

`docker-compose up -d` next to your Netbox stack on the droplet. Reverse-proxy through Caddy/nginx for TLS.

## Status

- [x] Form UI + HTMX live validation
- [x] Orchestrator plan/dry-run pipeline (Netbox + OLT + Switch + Router stages)
- [x] Audit log (JSONL)
- [ ] **TODO**: real device execution — the device-driver call sites have `# TODO: wire actual commands` markers. Plug in real CLI/API calls when you have read-write access; until then, dry-run is fully functional.
- [ ] Customer handoff PDF generation
- [ ] Resume-from-failure on partial executes
