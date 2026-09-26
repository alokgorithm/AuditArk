"""Service for managing export templates and variables interpolation."""

import re
import json
from typing import Optional, List, Dict, Any

def get_template(conn, template_id: int) -> Optional[Dict[str, Any]]:
    """Fetch a single template by ID."""
    row = conn.execute("SELECT * FROM export_templates WHERE id = ?", (template_id,)).fetchone()
    if not row:
        return None
    return dict(row)

def list_templates(conn) -> List[Dict[str, Any]]:
    """List all templates ordered by system templates first, then creation date."""
    rows = conn.execute(
        "SELECT * FROM export_templates ORDER BY is_system DESC, created_at DESC"
    ).fetchall()
    return [dict(row) for row in rows]

def create_template(conn, data: Dict[str, Any]) -> Dict[str, Any]:
    """Create a new template."""
    # Handle is_default logic
    is_default = int(data.get("is_default", 0))
    if is_default == 1:
        conn.execute("UPDATE export_templates SET is_default = 0")

    query = """
        INSERT INTO export_templates (
            template_name, template_type, logo_path, logo_position,
            header_text, sub_header, header_alignment, header_height, header_show_line,
            watermark_type, watermark_text, watermark_image_path, watermark_opacity, watermark_rotation,
            certification_text, certification_position,
            footer_text, footer_page_numbers, footer_alignment, footer_height,
            table_columns_json, show_row_numbers, signatures_json,
            primary_color, font_family, font_size, is_default, is_system,
            logo_layout, logo_width, is_double_page, layout, voucher_json, category, source_file
        ) VALUES (
            ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?
        )
    """
    cursor = conn.execute(
        query,
        (
            data["template_name"],
            data.get("template_type", "both"),
            data.get("logo_path"),
            data.get("logo_position", "top-left"),
            data.get("header_text"),
            data.get("sub_header"),
            data.get("header_alignment", "center"),
            data.get("header_height", 60),
            data.get("header_show_line", 1),
            data.get("watermark_type", "none"),
            data.get("watermark_text"),
            data.get("watermark_image_path"),
            data.get("watermark_opacity", 0.15),
            data.get("watermark_rotation", 45),
            data.get("certification_text"),
            data.get("certification_position", "before_table"),
            data.get("footer_text"),
            data.get("footer_page_numbers", 1),
            data.get("footer_alignment", "center"),
            data.get("footer_height", 40),
            data["table_columns_json"],
            data.get("show_row_numbers", 1),
            data.get("signatures_json", "[]"),
            data.get("primary_color", "#1F4E79"),
            data.get("font_family", "Helvetica"),
            data.get("font_size", 11),
            is_default,
            int(data.get("is_system", 0)),
            data.get("logo_layout", "stacked"),
            data.get("logo_width", 80),
            int(data.get("is_double_page", 0)),
            data.get("layout") or "table",
            data.get("voucher_json"),
            data.get("category") or ("vouchers" if data.get("layout") == "voucher" else "statements"),
            data.get("source_file"),
        )
    )
    conn.commit()
    return get_template(conn, cursor.lastrowid)

def update_template(conn, template_id: int, data: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Update a template."""
    existing = get_template(conn, template_id)
    if not existing:
        return None

    # Prevent editing system templates directly (clone them instead)
    if existing["is_system"] == 1:
        raise ValueError("Cannot edit built-in system templates. Duplicate them to make changes.")

    is_default = data.get("is_default")
    if is_default is not None:
        is_default = int(is_default)
        if is_default == 1:
            conn.execute("UPDATE export_templates SET is_default = 0")

    # Dynamically build UPDATE query
    fields = []
    values = []

    # Exclude id, created_at, updated_at from direct update payload
    updatable_fields = [
        "template_name", "template_type", "logo_path", "logo_position",
        "header_text", "sub_header", "header_alignment", "header_height", "header_show_line",
        "watermark_type", "watermark_text", "watermark_image_path", "watermark_opacity", "watermark_rotation",
        "certification_text", "certification_position",
        "footer_text", "footer_page_numbers", "footer_alignment", "footer_height",
        "table_columns_json", "show_row_numbers", "signatures_json",
        "primary_color", "font_family", "font_size", "is_default",
        "logo_layout", "logo_width", "is_double_page", "layout", "voucher_json", "category", "source_file"
    ]

    for f in updatable_fields:
        if f in data:
            fields.append(f"{f} = ?")
            if f == "is_default" and is_default is not None:
                values.append(is_default)
            else:
                values.append(data[f])

    if not fields:
        return existing

    fields.append("updated_at = CURRENT_TIMESTAMP")
    values.append(template_id)

    query = f"UPDATE export_templates SET {', '.join(fields)} WHERE id = ?"
    conn.execute(query, tuple(values))
    conn.commit()
    return get_template(conn, template_id)

def delete_template(conn, template_id: int) -> bool:
    """Delete a template (blocks system template deletion)."""
    existing = get_template(conn, template_id)
    if not existing:
        return False

    if existing["is_system"] == 1:
        raise ValueError("Cannot delete built-in system templates.")

    conn.execute("DELETE FROM export_templates WHERE id = ?", (template_id,))

    # If the deleted template was default, mark another one as default
    if existing["is_default"] == 1:
        next_tpl = conn.execute("SELECT id FROM export_templates LIMIT 1").fetchone()
        if next_tpl:
            conn.execute("UPDATE export_templates SET is_default = 1 WHERE id = ?", (next_tpl[0],))

    conn.commit()
    return True

def duplicate_template(conn, template_id: int) -> Optional[Dict[str, Any]]:
    """Clone an existing template."""
    existing = get_template(conn, template_id)
    if not existing:
        return None

    clone_data = dict(existing)
    clone_data["template_name"] = f"Copy of {existing['template_name']}"
    clone_data["is_system"] = 0
    clone_data["is_default"] = 0

    return create_template(conn, clone_data)

def set_default_template(conn, template_id: int) -> Optional[Dict[str, Any]]:
    """Set a template as default, unsetting all others."""
    conn.execute("UPDATE export_templates SET is_default = 0")
    conn.execute("UPDATE export_templates SET is_default = 1 WHERE id = ?", (template_id,))
    conn.commit()
    return get_template(conn, template_id)

def get_default_template(conn) -> Optional[Dict[str, Any]]:
    """Get the default template, falling back to the first available template."""
    row = conn.execute("SELECT * FROM export_templates WHERE is_default = 1").fetchone()
    if not row:
        row = conn.execute("SELECT * FROM export_templates ORDER BY is_system DESC, id ASC LIMIT 1").fetchone()
    return dict(row) if row else None

def interpolate_variables(text: Optional[str], context: Dict[str, Any]) -> str:
    """Interpolate variables matching {{variable_name}} inside text."""
    if not text:
        return ""

    def replace_var(match):
        var_name = match.group(1).strip()
        val = context.get(var_name, "")
        if val is None:
            return ""
        # Format floating values nicely if they represent currency
        if isinstance(val, float) and ("amount" in var_name or "tax" in var_name or "total" in var_name):
            from services.template_pdf_renderer import _inr
            return _inr(val)
        return str(val)

    return re.sub(r"\{\{([^}]+)\}\}", replace_var, text)
