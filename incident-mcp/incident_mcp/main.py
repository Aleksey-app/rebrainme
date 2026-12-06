"""Punto de entrada del servidor MCP ``incident-mcp`` sobre FastMCP."""

from __future__ import annotations

import logging
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from fastmcp import FastMCP

from .config import settings
from .db import close_pool, get_pool

logging.basicConfig(
    level=getattr(logging, settings.LOG_LEVEL.upper(), logging.INFO),
    stream=sys.stderr,
    format="%(asctime)s %(levelname)s [incident-mcp] %(name)s: %(message)s",
)
logger = logging.getLogger("incident-mcp")

mcp = FastMCP("incident-mcp")


def _serialize_row(row: Any) -> dict[str, Any]:
    """Convierte un registro asyncpg en un diccionario serializable a JSON."""
    data: dict[str, Any] = dict(row)
    for key, value in data.items():
        if isinstance(value, (datetime, date)):
            data[key] = value.isoformat()
    return data


def _error(message: str) -> dict[str, Any]:
    """Mensaje de error estructurado que no hace caer al servidor."""
    logger.error(message)
    return {"ok": False, "error": message}


@mcp.tool()
async def incident_get(incident_id: str) -> dict[str, Any]:
    """Gets an incident by its identifier.

    When to apply: need the state, service, severity, and summary of a specific
    incident (e.g., INC-003).
    What it does not do: does not search by free text nor return logs or deployments.
    """
    try:
        pool = await get_pool()
        async with pool.acquire() as conn:
            row = await conn.fetchrow(
                "SELECT id, service, severity, status, opened_at, title, summary "
                "FROM incidents WHERE id = $1",
                incident_id,
            )
        if row is None:
            return _error(f"incident {incident_id!r} not found")
        return {"ok": True, "incident": _serialize_row(row)}
    except Exception as exc:
        logger.exception("get_incident failed for %s", incident_id)
        return _error(f"failed to get incident {incident_id!r}: {exc}")


@mcp.tool()
async def incidents_search(
    service: str | None = None,
    status: str | None = None,
    severity: str | None = None,
    limit: int = 10,
) -> dict[str, Any]:
    """Lists incidents with optional filters by service, state, and severity.

    When to apply: review incidents of a service, open ones (status='open') or
    of a specific severity (high/critical).
    ``limit`` caps the number of rows.
    What it does not do: does not return unlimited history nor search by content.
    """
    try:
        conditions: list[str] = []
        params: list[Any] = []
        if service is not None:
            conditions.append(f"service = ${len(params) + 1}")
            params.append(service)
        if status is not None:
            conditions.append(f"status = ${len(params) + 1}")
            params.append(status)
        if severity is not None:
            conditions.append(f"severity = ${len(params) + 1}")
            params.append(severity)
        where = " WHERE " + " AND ".join(conditions) if conditions else ""
        query = (
            "SELECT id, service, severity, status, opened_at, title, summary "
            f"FROM incidents{where} ORDER BY opened_at DESC LIMIT ${len(params) + 1}"
        )
        params.append(min(max(limit, 1), 100))
        pool = await get_pool()
        async with pool.acquire() as conn:
            rows = await conn.fetch(query, *params)
        return {"ok": True, "incidents": [_serialize_row(row) for row in rows]}
    except Exception as exc:
        logger.exception("list_incidents failed")
        return _error(f"failed to list incidents: {exc}")


@mcp.tool()
async def logs_query(
    service: str,
    minutes: int = 30,
    level: str | None = None,
    text: str | None = None,
    limit: int = 50,
) -> dict[str, Any]:
    """Searches application records (app_logs) of a service.

    When to apply: view errors and warnings of a service over the last N minutes;
    filter by level (INFO/WARN/ERROR) or find text in the message.
    What it does not do: does not return request_logs nor execute arbitrary SQL.
    """
    try:
        conditions: list[str] = ["service = $1", "ts > now() - $2::interval"]
        params: list[Any] = [service, timedelta(minutes=minutes)]
        if level is not None:
            conditions.append(f"level ILIKE ${len(params) + 1}")
            params.append(level)
        if text is not None:
            conditions.append(f"message ILIKE ${len(params) + 1}")
            params.append(f"%{text}%")
        where = " AND ".join(conditions)
        query = (
            "SELECT id, ts, service, level, message, request_id "
            f"FROM app_logs WHERE {where} ORDER BY ts DESC LIMIT ${len(params) + 1}"
        )
        params.append(min(max(limit, 1), 200))
        pool = await get_pool()
        async with pool.acquire() as conn:
            rows = await conn.fetch(query, *params)
        return {"ok": True, "logs": [_serialize_row(row) for row in rows]}
    except Exception as exc:
        logger.exception("query_logs failed for %s", service)
        return _error(f"failed to query logs for {service!r}: {exc}")


@mcp.tool()
async def metrics_latency(endpoint: str, minutes: int = 60) -> dict[str, Any]:
    """Endpoint latency grouped by minute.

    When to apply: confirm endpoint latency degradation (step 1 of the payments
    runbook) and distinguish a stable plateau from monotonic growth.
    What it does not do: does not return raw request_logs rows nor traces of a specific request.
    """
    if not endpoint or not endpoint.strip():
        return _error("endpoint must be a non-empty string")
    if not isinstance(minutes, int) or isinstance(minutes, bool) or minutes < 1 or minutes > 1440:
        return _error("minutes must be an integer between 1 and 1440")
    try:
        cutoff = datetime.now(timezone.utc) - timedelta(minutes=minutes)
        query = (
            "SELECT date_trunc('minute', ts) AS minute, "
            "count(*) AS requests, "
            "round(avg(duration_ms)::numeric, 1) AS avg_ms, "
            "round(percentile_cont(0.95) WITHIN GROUP (ORDER BY duration_ms)"
            "::numeric, 1) AS p95_ms "
            "FROM request_logs "
            "WHERE ts >= $1 "
            "AND endpoint = $2 "
            "GROUP BY 1 ORDER BY 1"
        )
        pool = await get_pool()
        async with pool.acquire() as conn:
            rows = await conn.fetch(query, cutoff, endpoint)
        return {
            "ok": True,
            "endpoint": endpoint,
            "minutes": minutes,
            "series": [_serialize_row(row) for row in rows],
        }
    except Exception as exc:
        logger.exception("get_metrics_latency failed for %s", endpoint)
        return _error(f"failed to get latency metrics for {endpoint!r}: {exc}")


@mcp.tool()
async def service_catalog_get(service: str) -> dict[str, Any]:
    """Service card from the services table.

    When to apply: learn the team, on-call, and dependencies of a service before escalation.
    What it does not do: does not return incidents or deployments of the service.
    """
    try:
        pool = await get_pool()
        async with pool.acquire() as conn:
            row = await conn.fetchrow(
                "SELECT name, team, oncall, dependencies, description "
                "FROM services WHERE name = $1",
                service,
            )
        if row is None:
            return _error(f"service {service!r} not found")
        data = _serialize_row(row)
        return {"ok": True, "service": data}
    except Exception as exc:
        logger.exception("get_service failed for %s", service)
        return _error(f"failed to get service {service!r}: {exc}")


@mcp.tool()
async def incident_acknowledge(incident_id: str) -> dict[str, Any]:
    """Marks an incident as acknowledged (status 'acknowledged').

    When to apply: when the team has taken the incident and starts investigating it.
    What it does not do: does not resolve the incident nor assign an owner.
    Modifies database state.
    """
    try:
        pool = await get_pool()
        async with pool.acquire() as conn:
            result = await conn.execute(
                "UPDATE incidents SET status = 'acknowledged' WHERE id = $1",
                incident_id,
            )
        if result == "UPDATE 0":
            return _error(f"incident {incident_id!r} not found")
        return {"ok": True, "incident_id": incident_id, "status": "acknowledged"}
    except Exception as exc:
        logger.exception("acknowledge_incident failed for %s", incident_id)
        return _error(f"failed to acknowledge incident {incident_id!r}: {exc}")


@mcp.tool()
async def incident_create_summary(incident_id: str, summary: str) -> dict[str, Any]:
    """Guarda/actualiza el resumen (summary) de un incidente.

    Cuando aplicar: registrar los hallazgos y conclusión de la
    investigación de un incidente.
    Qué no hace: no crea un incidente nuevo ni cambia su estado.
    Modifies database state.
    """
    try:
        pool = await get_pool()
        async with pool.acquire() as conn:
            result = await conn.execute(
                "UPDATE incidents SET summary = $2 WHERE id = $1",
                incident_id,
                summary,
            )
        if result == "UPDATE 0":
            return _error(f"incident {incident_id!r} not found")
        return {"ok": True, "incident_id": incident_id}
    except Exception as exc:
        logger.exception("create_incident_summary failed for %s", incident_id)
        return _error(f"failed to set summary for incident {incident_id!r}: {exc}")


@mcp.tool()
async def deploys_recent(service: str, limit: int = 5) -> dict[str, Any]:
    """Recent deployments of a service.

    When to apply: compare the start of an incident with the time of the last
    service deployment (step 3 of the payments runbook).
    What it does not do: does not show deployments of dependencies nor roll back deployments.
    """
    try:
        pool = await get_pool()
        async with pool.acquire() as conn:
            rows = await conn.fetch(
                "SELECT id, service, version, deployed_at, author, notes "
                "FROM deploys WHERE service = $1 ORDER BY deployed_at DESC LIMIT $2",
                service,
                min(max(limit, 1), 50),
            )
        return {"ok": True, "deploys": [_serialize_row(row) for row in rows]}
    except Exception as exc:
        logger.exception("recent_deploys failed for %s", service)
        return _error(f"failed to get deploys for {service!r}: {exc}")


@mcp.tool()
async def runbook_get(service: str) -> dict[str, Any]:
    """Reads a service runbook from STAND_RUNBOOKS_DIR.

    When to apply: a step-by-step instruction is needed to investigate a service
    incident (auth, checkout, payments...).
    What it does not do: does not execute runbook actions nor read files outside
    the runbooks directory.
    """
    try:
        runbooks_dir = Path(settings.STAND_RUNBOOKS_DIR).resolve()
        candidates = [runbooks_dir / f"{service}.md", runbooks_dir / f"{service}.txt"]
        for path in candidates:
            resolved = path.resolve()
            if resolved != runbooks_dir and runbooks_dir not in resolved.parents:
                continue
            if resolved.is_file():
                text = resolved.read_text(encoding="utf-8")
                return {"ok": True, "service": service, "runbook": text}
        return _error(f"runbook for service {service!r} not found")
    except Exception as exc:
        logger.exception("get_runbook failed for %s", service)
        return _error(f"failed to read runbook for {service!r}: {exc}")


def main() -> None:
    """Arranca el servidor MCP mediante el transporte stdio.

    Los registros van estrictamente a stderr; stdout queda limpio para el
    protocolo MCP.
    """
    logger.info("starting incident-mcp server")
    try:
        mcp.run(transport="stdio")
    finally:
        import asyncio

        try:
            asyncio.run(close_pool())
        except Exception:
            logger.exception("close_pool failed")
