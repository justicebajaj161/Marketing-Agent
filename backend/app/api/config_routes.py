"""Live config editor — GET/PUT the parsed config.yaml."""

from __future__ import annotations

from fastapi import APIRouter

from app.settings import AppConfig, get_app_config, write_app_config

router = APIRouter(prefix="/api/config", tags=["config"])


@router.get("", response_model=AppConfig)
async def get_config() -> AppConfig:
    return get_app_config()


@router.put("", response_model=AppConfig)
async def put_config(payload: AppConfig) -> AppConfig:
    write_app_config(payload)
    return payload
