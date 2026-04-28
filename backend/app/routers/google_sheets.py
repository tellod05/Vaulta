from __future__ import annotations

import json
import re
import secrets
import time
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request, status
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError
from sqlalchemy.orm import Session

from app.core.audit import write_audit_log
from app.core.auth import get_current_user
from app.core.google import authorized_http, format_google_http_error, get_google_credentials, parse_granted_scope_set
from app.core.ollama import OllamaClient
from app.db.deps import get_db
from app.db.models import GoogleOAuthToken, User

router = APIRouter()

SHEETS_READONLY_SCOPE = "https://www.googleapis.com/auth/spreadsheets.readonly"
SHEETS_RW_SCOPE = "https://www.googleapis.com/auth/spreadsheets"
DRIVE_METADATA_READONLY_SCOPE = "https://www.googleapis.com/auth/drive.metadata.readonly"
NATIVE_SHEET_MIME = "application/vnd.google-apps.spreadsheet"
SHORTCUT_MIME = "application/vnd.google-apps.shortcut"
_MAX_UPDATE_CELLS = 500
_MAX_AGENT_CONTEXT_ROWS = 80
_MAX_AGENT_CONTEXT_COLS = 26
_AGENT_PREVIEW_TTL_SECONDS = 10 * 60

_SHEET_ID_RE = re.compile(r"/spreadsheets/d/([a-zA-Z0-9-_]+)")
_A1_CELL_RE = re.compile(r"^([A-Za-z]+)(\d+)$")
_AGENT_PREVIEWS: dict[str, dict[str, Any]] = {}


def _sheets_http_error_detail(e: HttpError) -> tuple[int, str]:
    """Return (http_status, detail_text) for FastAPI."""
    base = format_google_http_error(e)
    low = base.lower()
    if "not supported for this document" in low or "failed_precondition" in low:
        hint = (
            " This usually means the file is not a native Google Sheet — for example an Excel "
            "file (.xlsx) uploaded to Drive. Fix: open it in Google Sheets → File → Save as Google Sheets "
            "(or create a new Google Sheet and copy the data in), then use the new document’s link/ID."
            " After pulling app updates, disconnect Google and connect again so Drive can verify the file type."
        )
        return (status.HTTP_400_BAD_REQUEST, base + hint)
    return (status.HTTP_502_BAD_GATEWAY, base)


def _extract_sheet_id(url_or_id: str) -> str:
    s = (url_or_id or "").strip()
    if not s:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="sheet_url is required")
    m = _SHEET_ID_RE.search(s)
    if m:
        return m.group(1)
    # allow raw id
    if re.fullmatch(r"[a-zA-Z0-9-_]{10,}", s):
        return s
    raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid Google Sheet URL/ID")


def _column_to_index(col: str) -> int:
    n = 0
    for ch in col.upper():
        if ch < "A" or ch > "Z":
            raise ValueError(f"Invalid column {col!r}")
        n = n * 26 + (ord(ch) - ord("A") + 1)
    return n


def _index_to_column(idx: int) -> str:
    if idx < 1:
        raise ValueError("Column index must be positive")
    out = ""
    n = idx
    while n:
        n, rem = divmod(n - 1, 26)
        out = chr(ord("A") + rem) + out
    return out


def _split_a1_range(a1_range: str) -> tuple[str | None, str]:
    s = (a1_range or "").strip()
    if "!" not in s:
        return None, s
    sheet_name, cells = s.rsplit("!", 1)
    return sheet_name.strip() or None, cells.strip()


def _format_sheet_cell(sheet_name: str | None, row: int, col: int) -> str:
    cell = f"{_index_to_column(col)}{row}"
    if not sheet_name:
        return cell
    return f"{sheet_name}!{cell}"


def _parse_a1_cell(cell_ref: str) -> tuple[str | None, int, int]:
    sheet_name, cell = _split_a1_range(cell_ref)
    m = _A1_CELL_RE.fullmatch(cell.strip())
    if not m:
        raise ValueError(f"Expected a single A1 cell like B2, got {cell_ref!r}")
    col = _column_to_index(m.group(1))
    row = int(m.group(2))
    return sheet_name, row, col


def _range_origin(a1_range: str) -> tuple[str | None, int, int]:
    sheet_name, cells = _split_a1_range(a1_range)
    start = (cells.split(":", 1)[0] or "A1").strip()
    # Support column ranges like A:Z by treating the first row as row 1.
    if re.fullmatch(r"[A-Za-z]+", start):
        return sheet_name, 1, _column_to_index(start)
    _, row, col = _parse_a1_cell(start)
    return sheet_name, row, col


def _range_bounds(a1_range: str) -> tuple[str | None, int, int, int, int]:
    sheet_name, cells = _split_a1_range(a1_range)
    start_row, start_col = _range_origin(a1_range)[1:]
    end = (cells.split(":", 1)[1] if ":" in cells else cells.split(":", 1)[0]).strip()
    m = re.fullmatch(r"([A-Za-z]+)(\d+)?", end)
    if not m:
        return sheet_name, start_row, start_col, start_row + _MAX_AGENT_CONTEXT_ROWS - 1, start_col + _MAX_AGENT_CONTEXT_COLS - 1
    end_col = _column_to_index(m.group(1))
    end_row = int(m.group(2)) if m.group(2) else start_row + _MAX_AGENT_CONTEXT_ROWS - 1
    return (
        sheet_name,
        start_row,
        start_col,
        min(end_row, start_row + _MAX_AGENT_CONTEXT_ROWS - 1),
        min(end_col, start_col + _MAX_AGENT_CONTEXT_COLS - 1),
    )


def _cleanup_agent_previews() -> None:
    now = time.time()
    expired = [k for k, v in _AGENT_PREVIEWS.items() if float(v.get("expires_at", 0)) <= now]
    for k in expired:
        _AGENT_PREVIEWS.pop(k, None)


def _granted_scopes(db: Session, *, user_id: int) -> set[str]:
    row = db.query(GoogleOAuthToken).filter(GoogleOAuthToken.user_id == user_id).one_or_none()
    return parse_granted_scope_set(row.scope_json if row else None)


def _resolve_spreadsheet_id_for_api(http, sheet_id: str) -> str:
    """
    Use Drive metadata so we only call Sheets on a native spreadsheet id.
    Follows Drive shortcuts to the target sheet.
    """
    drive = build("drive", "v3", http=http, cache_discovery=False)
    current = sheet_id.strip()
    visited: set[str] = set()

    for _ in range(10):
        if current in visited:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="This Drive item is part of a shortcut loop. Open the real spreadsheet and copy its URL.",
            )
        visited.add(current)

        try:
            meta = drive.files().get(
                fileId=current,
                fields="id,mimeType,name,shortcutDetails",
                supportsAllDrives=True,
            ).execute()
        except HttpError as e:
            low = format_google_http_error(e).lower()
            if "404" in low or "not found" in low:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail=(
                        f"No Drive file found for spreadsheet id {current!r}. "
                        "Confirm the full URL (id between /d/ and /edit), and that this Google account can open the file."
                    ),
                ) from e
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail=f"Drive API error while verifying the spreadsheet: {format_google_http_error(e)}",
            ) from e

        mt = meta.get("mimeType") or ""
        name = meta.get("name") or "(unnamed)"

        if mt == SHORTCUT_MIME:
            target = (meta.get("shortcutDetails") or {}).get("targetId")
            if not target:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="This Drive item is a shortcut with no target. Open it in Drive and paste the destination sheet’s URL.",
                )
            current = target
            continue

        if mt == NATIVE_SHEET_MIME:
            return str(meta.get("id") or current)

        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                f"The linked Drive file {name!r} is not a native Google Sheet (type {mt!r}). "
                "Open it in the browser → File → Save as Google Sheets, then use the new document’s link here."
            ),
        )

    raise HTTPException(
        status_code=status.HTTP_400_BAD_REQUEST,
        detail="Too many Drive shortcut hops. Paste the URL of the actual spreadsheet.",
    )


def _require_sheets_read(granted: set[str]) -> None:
    if SHEETS_RW_SCOPE not in granted and SHEETS_READONLY_SCOPE not in granted:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="This Google connection does not include Google Sheets access. Disconnect and connect again.",
        )


def _require_sheets_write(granted: set[str]) -> None:
    if SHEETS_RW_SCOPE not in granted:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                "This Google connection cannot edit Sheets (read-only or missing scope). "
                "In backend `.env` use scope https://www.googleapis.com/auth/spreadsheets, "
                "then Integrations → Disconnect Google → Connect again."
            ),
        )


def _coerce_values_2d(raw: object) -> list[list]:
    """Accept [[row1...], ...] or a single row as [a, b, c]."""
    if raw is None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="values is required")
    if not isinstance(raw, list):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="values must be a JSON array")
    if len(raw) == 0:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="values must not be empty")

    def cell(v: object) -> str | int | float | bool:
        if v is None:
            return ""
        if isinstance(v, bool):
            return v
        if isinstance(v, (int, float)) and not isinstance(v, bool):
            return v
        return str(v)

    if all(not isinstance(x, list) for x in raw):
        return [[cell(x) for x in raw]]

    out: list[list] = []
    for i, row in enumerate(raw):
        if not isinstance(row, list):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"values[{i}] must be an array (each row is an array of cells)",
            )
        out.append([cell(x) for x in row])
    return out


def _cell_for_sheets(v: object) -> str | int | float | bool:
    if v is None:
        return ""
    if isinstance(v, bool):
        return v
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        return v
    return str(v)


def _extract_json_object(raw: str) -> dict[str, Any]:
    s = (raw or "").strip()
    try:
        obj = json.loads(s)
    except json.JSONDecodeError:
        m = re.search(r"\{[\s\S]*\}", s)
        if not m:
            raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail="Model did not return JSON")
        try:
            obj = json.loads(m.group())
        except json.JSONDecodeError as e:
            raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=f"Model returned invalid JSON: {e}") from e
    if not isinstance(obj, dict):
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail="Model JSON must be an object")
    return obj


def _build_agent_context(*, requested_range: str, values: list[list]) -> dict[str, Any]:
    sheet_name, start_row, start_col, end_row, end_col = _range_bounds(requested_range)
    row_count = min(len(values), _MAX_AGENT_CONTEXT_ROWS)
    raw_col_count = max((len(r) for r in values[:row_count]), default=0)
    inferred_col_count = max(1, min(end_col - start_col + 1, _MAX_AGENT_CONTEXT_COLS))
    col_count = min(max(raw_col_count, inferred_col_count), _MAX_AGENT_CONTEXT_COLS)
    visible_row_count = max(1, row_count)
    norm = [(r + [""] * (col_count - len(r)))[:col_count] for r in values[:row_count]]
    if not norm:
        norm = [[""] * col_count]

    headers = [str(x).strip() for x in norm[0]] if norm else []
    non_empty_headers = [h for h in headers if h]
    detected_mode = "table" if len(non_empty_headers) >= 2 and len(set(non_empty_headers)) == len(non_empty_headers) else "grid"

    rows: list[dict[str, Any]] = []
    for r_idx, row in enumerate(norm):
        row_number = start_row + r_idx
        cells = []
        for c_idx, value in enumerate(row):
            col_number = start_col + c_idx
            cells.append(
                {
                    "cell": _format_sheet_cell(sheet_name, row_number, col_number),
                    "column": _index_to_column(col_number),
                    "value": value,
                }
            )
        rows.append({"row_number": row_number, "cells": cells})

    return {
        "sheet_name": sheet_name,
        "range": requested_range,
        "start_row": start_row,
        "start_col": start_col,
        "rows_seen": row_count,
        "visible_rows": visible_row_count,
        "columns_seen": col_count,
        "end_row": end_row,
        "end_col": end_col,
        "detected_mode": detected_mode,
        "headers": headers if detected_mode == "table" else [],
        "next_empty_row": start_row + row_count,
        "rows": rows,
    }


def _validate_agent_changes(*, model_obj: dict[str, Any], context: dict[str, Any]) -> tuple[list[dict[str, Any]], list[str]]:
    raw_changes = model_obj.get("changes")
    if not isinstance(raw_changes, list):
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail="Model JSON must include a changes array")
    warnings_raw = model_obj.get("warnings") or []
    warnings = [str(w) for w in warnings_raw] if isinstance(warnings_raw, list) else [str(warnings_raw)]

    start_row = int(context["start_row"])
    start_col = int(context["start_col"])
    max_row = max(int(context["end_row"]), start_row + int(context["rows_seen"]))  # includes range and one append row.
    max_col = int(context["end_col"])
    if context["columns_seen"] == 0:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="The selected range is empty")

    current_by_cell: dict[str, Any] = {}
    for row in context["rows"]:
        for cell in row["cells"]:
            current_by_cell[str(cell["cell"])] = cell.get("value", "")
            # Also allow unqualified cells when the context includes a sheet name.
            _, row_num, col_num = _parse_a1_cell(str(cell["cell"]))
            current_by_cell[_format_sheet_cell(None, row_num, col_num)] = cell.get("value", "")

    changes: list[dict[str, Any]] = []
    seen_ranges: set[str] = set()
    for i, raw in enumerate(raw_changes):
        if not isinstance(raw, dict):
            raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=f"changes[{i}] must be an object")
        cell_ref = str(raw.get("cell") or raw.get("range") or "").strip()
        if not cell_ref:
            raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=f"changes[{i}] is missing cell")
        try:
            sheet_name, row_num, col_num = _parse_a1_cell(cell_ref)
        except ValueError as e:
            raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(e)) from e

        if row_num < start_row or row_num > max_row or col_num < start_col or col_num > max_col:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=(
                    f"Proposed cell {cell_ref} is outside the working range plus one append row. "
                    "Expand the working range if you want to edit that area."
                ),
            )

        canonical = _format_sheet_cell(sheet_name or context.get("sheet_name"), row_num, col_num)
        if canonical in seen_ranges:
            continue
        seen_ranges.add(canonical)
        new_value = _cell_for_sheets(raw.get("new_value", raw.get("value", "")))
        changes.append(
            {
                "range": canonical,
                "current_value": current_by_cell.get(canonical, current_by_cell.get(_format_sheet_cell(None, row_num, col_num), "")),
                "new_value": new_value,
                "reason": str(raw.get("reason") or "Requested by instruction").strip()[:500],
            }
        )

    if not changes:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No safe cell changes were proposed. Try a more specific instruction or range.",
        )
    if len(changes) > _MAX_UPDATE_CELLS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Too many proposed cell changes (max {_MAX_UPDATE_CELLS})",
        )
    return changes, warnings


def _agent_prompt(*, instruction: str, context: dict[str, Any]) -> list[dict[str, Any]]:
    compact_context = {
        "range": context["range"],
        "detected_mode": context["detected_mode"],
        "headers": context["headers"],
        "next_empty_row": context["next_empty_row"],
        "rows": context["rows"],
    }
    return [
        {
            "role": "system",
            "content": (
                "You translate a user's spreadsheet edit request into exact Google Sheets cell changes. "
                "Return ONLY JSON, no markdown. Format: "
                '{"changes":[{"cell":"A1","new_value":"value","reason":"short reason"}],"warnings":[]}. '
                "Use only single-cell A1 refs. For adding a row to a table, write values into next_empty_row. "
                "If the request is ambiguous, return an empty changes array and explain in warnings. "
                "Do not invent data not requested by the user."
            ),
        },
        {
            "role": "user",
            "content": json.dumps(
                {"instruction": instruction, "sheet_context": compact_context},
                ensure_ascii=True,
                separators=(",", ":"),
            ),
        },
    ]


@router.post("/google/sheets/analyze")
def analyze_sheet(
    payload: dict,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    """
    Lightweight analysis of a Google Sheet range.

    Payload:
      - sheet_url: url or spreadsheet id (required)
      - range: A1 range (optional, default 'A:Z')
      - header_rows: int (optional, default 1)
    """
    sheet_id = _extract_sheet_id(str(payload.get("sheet_url") or ""))
    rng = str(payload.get("range") or "A:Z").strip()[:100]
    header_rows = payload.get("header_rows", 1)
    if not isinstance(header_rows, int) or header_rows < 0 or header_rows > 10:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="header_rows must be 0..10")

    granted = _granted_scopes(db, user_id=user.id)
    _require_sheets_read(granted)

    try:
        creds = get_google_credentials(db, user_id=user.id)
        http = authorized_http(creds)
        if DRIVE_METADATA_READONLY_SCOPE in granted:
            sheet_id = _resolve_spreadsheet_id_for_api(http, sheet_id)
        svc = build("sheets", "v4", http=http, cache_discovery=False)

        resp = svc.spreadsheets().values().get(spreadsheetId=sheet_id, range=rng).execute()
        values = resp.get("values") or []
        if not values:
            return {"sheet_id": sheet_id, "range": rng, "rows": 0, "columns": 0, "summary": {}}

        # Normalize rectangular
        cols = max(len(r) for r in values)
        rows = len(values)
        norm = [r + [""] * (cols - len(r)) for r in values]

        # Basic column stats (numeric detection)
        col_summaries = []
        start_row = min(header_rows, rows)
        for c in range(cols):
            col_vals = [norm[r][c] for r in range(start_row, rows)]
            nums = []
            non_empty = 0
            for v in col_vals:
                s = str(v).strip()
                if s == "":
                    continue
                non_empty += 1
                try:
                    nums.append(float(s.replace(",", "")))
                except Exception:
                    pass
            if nums:
                nums_sorted = sorted(nums)
                col_summaries.append(
                    {
                        "col_index": c,
                        "non_empty": non_empty,
                        "numeric_count": len(nums),
                        "min": nums_sorted[0],
                        "max": nums_sorted[-1],
                        "mean": sum(nums) / len(nums),
                    }
                )

        write_audit_log(
            db=db,
            request=request,
            actor_user_id=user.id,
            action="google.sheets.analyze",
            resource_type="google_sheet",
            resource_id=sheet_id,
            outcome="success",
            metadata={"range": rng, "rows": rows, "cols": cols},
        )

        return {
            "sheet_id": sheet_id,
            "range": rng,
            "rows": rows,
            "columns": cols,
            "numeric_columns": col_summaries,
        }
    except HttpError as e:
        code, detail_body = _sheets_http_error_detail(e)
        raise HTTPException(status_code=code, detail=f"Google Sheets API error: {detail_body}") from e


@router.post("/google/sheets/inspect")
def inspect_sheet(
    payload: dict,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    sheet_id = _extract_sheet_id(str(payload.get("sheet_url") or ""))
    granted = _granted_scopes(db, user_id=user.id)
    _require_sheets_read(granted)

    warnings: list[str] = []
    try:
        creds = get_google_credentials(db, user_id=user.id)
        http = authorized_http(creds)
        if DRIVE_METADATA_READONLY_SCOPE in granted:
            sheet_id = _resolve_spreadsheet_id_for_api(http, sheet_id)
        else:
            warnings.append(
                "Drive metadata scope is missing, so the app cannot verify whether the pasted URL is a shortcut or non-native file. Disconnect and reconnect Google."
            )

        svc = build("sheets", "v4", http=http, cache_discovery=False)
        meta = (
            svc.spreadsheets()
            .get(
                spreadsheetId=sheet_id,
                fields="spreadsheetId,properties/title,sheets(properties(sheetId,title,index))",
            )
            .execute()
        )
        tabs = [
            {
                "sheet_id": (s.get("properties") or {}).get("sheetId"),
                "title": (s.get("properties") or {}).get("title"),
                "index": (s.get("properties") or {}).get("index"),
            }
            for s in meta.get("sheets") or []
        ]
        return {
            "ok": True,
            "sheet_id": meta.get("spreadsheetId") or sheet_id,
            "title": (meta.get("properties") or {}).get("title"),
            "tabs": tabs,
            "warnings": warnings,
        }
    except HttpError as e:
        code, detail_body = _sheets_http_error_detail(e)
        low = detail_body.lower()
        if "404" in low or "not found" in low:
            detail_body += (
                " The connected Google account probably cannot access this spreadsheet. "
                "Open Google connection and confirm the connected email, then share the spreadsheet with that exact email as Editor."
            )
        raise HTTPException(status_code=code, detail=f"Google Sheets API error: {detail_body}") from e


@router.post("/google/sheets/update-values")
def update_sheet_values(
    payload: dict,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    """
    Write a rectangular block to a range (A1 notation), same as typing into the sheet.

    Payload:
      - sheet_url: url or spreadsheet id (required)
      - range: A1 range, e.g. "Sheet1!A1:C3" or "A1:B2" (required)
      - values: 2D JSON array, e.g. [["A","B"],[1,2]] or one row ["A","B",1] (required)
      - value_input_option: "USER_ENTERED" (default) or "RAW"
    """
    sheet_id = _extract_sheet_id(str(payload.get("sheet_url") or ""))
    rng = str(payload.get("range") or "").strip()[:200]
    if not rng:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="range is required")

    values_2d = _coerce_values_2d(payload.get("values"))
    n_cells = sum(len(r) for r in values_2d)
    if n_cells == 0:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="values must contain at least one cell")
    if n_cells > _MAX_UPDATE_CELLS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Too many cells to write at once (max {_MAX_UPDATE_CELLS})",
        )

    vio = str(payload.get("value_input_option") or "USER_ENTERED").strip().upper()
    if vio not in ("USER_ENTERED", "RAW"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="value_input_option must be USER_ENTERED or RAW",
        )

    granted = _granted_scopes(db, user_id=user.id)
    _require_sheets_write(granted)

    try:
        creds = get_google_credentials(db, user_id=user.id)
        http = authorized_http(creds)
        if DRIVE_METADATA_READONLY_SCOPE in granted:
            sheet_id = _resolve_spreadsheet_id_for_api(http, sheet_id)
        svc = build("sheets", "v4", http=http, cache_discovery=False)

        body = {"values": values_2d}
        resp = (
            svc.spreadsheets()
            .values()
            .update(
                spreadsheetId=sheet_id,
                range=rng,
                valueInputOption=vio,
                body=body,
            )
            .execute()
        )

        write_audit_log(
            db=db,
            request=request,
            actor_user_id=user.id,
            action="google.sheets.update_values",
            resource_type="google_sheet",
            resource_id=sheet_id,
            outcome="success",
            metadata={"range": rng, "cells": n_cells, "value_input_option": vio},
        )

        return {
            "sheet_id": sheet_id,
            "updatedRange": resp.get("updatedRange"),
            "updatedRows": resp.get("updatedRows"),
            "updatedColumns": resp.get("updatedColumns"),
            "updatedCells": resp.get("updatedCells"),
        }
    except HttpError as e:
        code, detail_body = _sheets_http_error_detail(e)
        raise HTTPException(status_code=code, detail=f"Google Sheets API error: {detail_body}") from e


@router.post("/google/sheets/agent-preview")
async def preview_agent_sheet_edit(
    payload: dict,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    sheet_id = _extract_sheet_id(str(payload.get("sheet_url") or ""))
    rng = str(payload.get("range") or "A1:Z200").strip()[:200] or "A1:Z200"
    instruction = str(payload.get("instruction") or "").strip()
    if not instruction:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="instruction is required")
    if len(instruction) > 2000:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="instruction is too long")

    vio = str(payload.get("value_input_option") or "USER_ENTERED").strip().upper()
    if vio not in ("USER_ENTERED", "RAW"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="value_input_option must be USER_ENTERED or RAW",
        )

    granted = _granted_scopes(db, user_id=user.id)
    _require_sheets_read(granted)
    _require_sheets_write(granted)

    try:
        creds = get_google_credentials(db, user_id=user.id)
        http = authorized_http(creds)
        if DRIVE_METADATA_READONLY_SCOPE in granted:
            sheet_id = _resolve_spreadsheet_id_for_api(http, sheet_id)
        svc = build("sheets", "v4", http=http, cache_discovery=False)
        resp = svc.spreadsheets().values().get(spreadsheetId=sheet_id, range=rng).execute()
    except HttpError as e:
        code, detail_body = _sheets_http_error_detail(e)
        raise HTTPException(status_code=code, detail=f"Google Sheets API error: {detail_body}") from e

    values = resp.get("values") or []
    actual_range = str(resp.get("range") or rng)
    context = _build_agent_context(requested_range=actual_range, values=values)
    if context["rows_seen"] > _MAX_AGENT_CONTEXT_ROWS or context["columns_seen"] > _MAX_AGENT_CONTEXT_COLS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Working range is too large for agent editing; use at most A:Z and 80 rows.",
        )

    try:
        raw = await OllamaClient().chat(
            messages=_agent_prompt(instruction=instruction, context=context),
            options={
                "temperature": 0,
                "num_ctx": 2048,
                "num_predict": 700,
            },
            keep_alive="10m",
        )
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Local model could not prepare sheet edits. Is Ollama running? {e!s}",
        ) from e

    model_obj = _extract_json_object(raw)
    changes, warnings = _validate_agent_changes(model_obj=model_obj, context=context)

    _cleanup_agent_previews()
    preview_id = secrets.token_urlsafe(24)
    _AGENT_PREVIEWS[preview_id] = {
        "user_id": user.id,
        "sheet_id": sheet_id,
        "range": actual_range,
        "instruction": instruction,
        "changes": changes,
        "value_input_option": vio,
        "detected_mode": context["detected_mode"],
        "expires_at": time.time() + _AGENT_PREVIEW_TTL_SECONDS,
    }

    write_audit_log(
        db=db,
        request=request,
        actor_user_id=user.id,
        action="google.sheets.agent_preview",
        resource_type="google_sheet",
        resource_id=sheet_id,
        outcome="success",
        metadata={"range": actual_range, "changes": len(changes), "detected_mode": context["detected_mode"]},
    )

    return {
        "preview_id": preview_id,
        "sheet_id": sheet_id,
        "range": actual_range,
        "detected_mode": context["detected_mode"],
        "changes": changes,
        "warnings": warnings,
        "expires_in_seconds": _AGENT_PREVIEW_TTL_SECONDS,
    }


@router.post("/google/sheets/agent-apply")
def apply_agent_sheet_edit(
    payload: dict,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    preview_id = str(payload.get("preview_id") or "").strip()
    if not preview_id:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="preview_id is required")

    _cleanup_agent_previews()
    preview = _AGENT_PREVIEWS.get(preview_id)
    if not preview or preview.get("user_id") != user.id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Preview expired or not found. Preview the changes again before applying.",
        )

    changes = preview.get("changes") or []
    if not isinstance(changes, list) or not changes:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Preview has no changes to apply")

    granted = _granted_scopes(db, user_id=user.id)
    _require_sheets_write(granted)

    try:
        creds = get_google_credentials(db, user_id=user.id)
        http = authorized_http(creds)
        svc = build("sheets", "v4", http=http, cache_discovery=False)
        body = {
            "valueInputOption": preview.get("value_input_option") or "USER_ENTERED",
            "data": [{"range": c["range"], "values": [[c["new_value"]]]} for c in changes],
        }
        resp = svc.spreadsheets().values().batchUpdate(spreadsheetId=preview["sheet_id"], body=body).execute()
    except HttpError as e:
        code, detail_body = _sheets_http_error_detail(e)
        raise HTTPException(status_code=code, detail=f"Google Sheets API error: {detail_body}") from e

    _AGENT_PREVIEWS.pop(preview_id, None)
    total_updated = resp.get("totalUpdatedCells") or len(changes)

    write_audit_log(
        db=db,
        request=request,
        actor_user_id=user.id,
        action="google.sheets.agent_apply",
        resource_type="google_sheet",
        resource_id=str(preview["sheet_id"]),
        outcome="success",
        metadata={"range": preview.get("range"), "changes": len(changes), "updated_cells": total_updated},
    )

    return {
        "ok": True,
        "sheet_id": preview["sheet_id"],
        "updated_cells": total_updated,
        "changes": changes,
        "result": resp,
    }