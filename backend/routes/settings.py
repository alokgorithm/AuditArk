"""Settings API endpoints — field configuration, presets."""

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from database.connection import get_db
from services.settings_service import (
    get_field_config, set_field_config, get_available_fields, get_presets,
)

router = APIRouter(prefix="/api/settings", tags=["settings"])


class FieldConfigRequest(BaseModel):
    active_fields: list[str]
    table_columns: list[str]
    detail_fields: list[str]
    export_columns: list[str]


@router.get("/fields")
def read_field_config():
    """Return current field configuration."""
    with get_db() as conn:
        return get_field_config(conn)


@router.put("/fields")
def update_field_config(config: FieldConfigRequest):
    """Update field configuration."""
    with get_db() as conn:
        set_field_config(conn, config.model_dump())
    return {"status": "ok", "config": config.model_dump()}


@router.get("/fields/available")
def read_available_fields():
    """Return all available fields with metadata."""
    return get_available_fields()


@router.get("/presets")
def read_presets():
    """Return all available presets."""
    return get_presets()


@router.post("/presets/{preset_name}/apply")
def apply_preset(preset_name: str):
    """Apply a preset configuration."""
    presets = get_presets()
    if preset_name not in presets:
        raise HTTPException(status_code=404, detail=f"Preset '{preset_name}' not found")

    preset = presets[preset_name]
    config = {
        "active_fields": preset["active_fields"],
        "table_columns": preset["table_columns"],
        "detail_fields": preset["detail_fields"],
        "export_columns": preset.get("export_columns", preset["table_columns"]),
    }

    with get_db() as conn:
        set_field_config(conn, config)

    return {"status": "ok", "preset": preset_name, "config": config}
