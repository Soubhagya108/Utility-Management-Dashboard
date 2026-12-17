from datetime import datetime
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


def strip_optional_text(value: object) -> object:
    if isinstance(value, str):
        return value.strip()
    return value


def require_timezone_aware(value: datetime, field_name: str) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError(f"{field_name} must be timezone-aware")
    return value


def validate_iana_timezone(value: str | None) -> str | None:
    if value is None:
        return None
    try:
        ZoneInfo(value)
    except ZoneInfoNotFoundError as exc:
        raise ValueError(f"Unknown IANA timezone: {value}") from exc
    return value


def validate_non_null_fields(model: object, field_names: tuple[str, ...]) -> None:
    fields_set = getattr(model, "model_fields_set", set())
    for field_name in field_names:
        if field_name in fields_set and getattr(model, field_name) is None:
            raise ValueError(f"{field_name} must not be null")
