"""Runtime configuration for SaaS cloud and on-premise Helmet deployments."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path


HELMET_MUNICIPALITIES: tuple[str, ...] = (
    "Helsinki",
    "Espoo",
    "Vantaa",
    "Kauniainen",
)

DEFAULT_BRANCHES: tuple[dict[str, str], ...] = (
    {"code": "HEL-OODI", "name": "Helsinki Central Library Oodi", "city": "Helsinki"},
    {"code": "HEL-PASILA", "name": "Pasila Library", "city": "Helsinki"},
    {"code": "ESP-OMENA", "name": "Iso Omena Library", "city": "Espoo"},
    {"code": "ESP-SELLO", "name": "Sello Library", "city": "Espoo"},
    {"code": "VAN-TIKK", "name": "Tikkurila Library", "city": "Vantaa"},
    {"code": "VAN-MYYR", "name": "Myyrmaki Library", "city": "Vantaa"},
    {"code": "KAU-MAIN", "name": "Kauniainen City Library", "city": "Kauniainen"},
)


@dataclass(frozen=True)
class AppConfig:
    """12-factor configuration supporting SaaS cloud and on-premise modes."""

    deploy_mode: str = "saas"
    db_path: str = "helmet_library.db"
    host: str = "127.0.0.1"
    port: int = 8080
    consortium_name: str = "Helmet Consortium"
    procurement_ref: str = "TED 896961-2026 / Hilma 2026-201805"
    internal_ref: str = "537801 HEL 2024-013929"
    default_loan_days: int = 28
    magazine_loan_days: int = 14
    max_loans_per_patron: int = 100
    max_renewals_per_loan: int = 5
    allowed_cities: tuple[str, ...] = field(default_factory=lambda: HELMET_MUNICIPALITIES)

    @classmethod
    def from_env(cls) -> "AppConfig":
        """Build configuration from environment variables with validation."""
        deploy_mode = os.getenv("HELMET_DEPLOY_MODE", "saas").strip().lower()
        if deploy_mode not in {"saas", "on-premise"}:
            raise ValueError(
                f"Invalid HELMET_DEPLOY_MODE={deploy_mode!r}; expected 'saas' or 'on-premise'."
            )
        port_raw = (os.getenv("HELMET_PORT") or os.getenv("PORT") or "8080").strip()
        try:
            port = int(port_raw)
        except ValueError as exc:
            raise ValueError(f"Invalid HELMET_PORT={port_raw!r}: must be integer.") from exc
        if not (0 <= port <= 65535):
            raise ValueError(f"Invalid HELMET_PORT={port}: must be between 0 and 65535.")

        default_db = str(Path(__file__).resolve().parent.parent / "helmet_library.db")
        db_path = os.getenv("HELMET_DB_PATH", default_db).strip()
        default_host = "0.0.0.0" if (os.getenv("PORT") or os.getenv("RENDER")) else "127.0.0.1"
        host = os.getenv("HELMET_HOST", default_host).strip()
        return cls(deploy_mode=deploy_mode, db_path=db_path, host=host, port=port)
