"""Structured JSONL execution logging for P5 evaluation tooling (owner: P5).

Writes per-task and run-summary records as JSON Lines inside `eval_tools/logs/`
while redacting API keys, tokens, and URL credentials.
"""

from __future__ import annotations

from datetime import datetime, timezone
import json
import pathlib
import re
from typing import Any
import uuid

EVAL_TOOLS_DIR = pathlib.Path(__file__).resolve().parent
DEFAULT_LOG_DIR = EVAL_TOOLS_DIR / "logs"

_SECRET_PATTERNS = (
    # Query parameters / key=value credentials
    re.compile(r"(?i)((?:api[_-]?key|token|secret|password|authorization|key)\s*[=:]\s*)([^\s,;\"'&]+)"),
    # Bearer tokens
    re.compile(r"(?i)(Bearer\s+)[A-Za-z0-9._\-]+"),
    # Common API key prefixes (OpenAI, Google AI Studio, Hugging Face, GitHub, etc.)
    re.compile(r"\b(?:sk-[A-Za-z0-9_\-]{12,}|AIza[0-9A-Za-z_\-]{20,}|hf_[A-Za-z0-9]{12,}|ghp_[A-Za-z0-9]{12,})\b"),
    # Basic auth userinfo in URLs
    re.compile(r"(https?://)([^/@\s]+@)"),
)


def utc_now_iso() -> str:
  """Returns the current UTC timestamp in ISO-8601 format."""
  return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def new_run_id(prefix: str = "eval") -> str:
  """Generates a unique, filesystem-safe evaluation run identifier."""
  stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
  short = uuid.uuid4().hex[:8]
  clean_prefix = re.sub(r"[^a-zA-Z0-9_-]+", "-", prefix).strip("-") or "eval"
  return f"{clean_prefix}-{stamp}-{short}"


def redact_text(text: str) -> str:
  """Redacts probable API keys, tokens, and URL credentials from log strings."""
  out = text
  out = _SECRET_PATTERNS[0].sub(r"\1[REDACTED]", out)
  out = _SECRET_PATTERNS[1].sub(r"\1[REDACTED]", out)
  out = _SECRET_PATTERNS[2].sub("[REDACTED_TOKEN]", out)
  out = _SECRET_PATTERNS[3].sub(r"\1[REDACTED]@", out)
  return out


def sanitize_value(value: Any) -> Any:
  """Recursively redacts sensitive strings in JSON-serializable structures."""
  if isinstance(value, str):
    return redact_text(value)
  if isinstance(value, dict):
    out: dict[str, Any] = {}
    for k, v in value.items():
      key_lower = str(k).lower()
      if any(s in key_lower for s in ("api_key", "secret", "password", "auth_token", "hf_token")):
        out[str(k)] = "[REDACTED]" if v else ""
      else:
        out[str(k)] = sanitize_value(v)
    return out
  if isinstance(value, (list, tuple)):
    return [sanitize_value(v) for v in value]
  if isinstance(value, pathlib.Path):
    return str(value)
  return value


class EvalLogger:
  """Appends structured evaluation events to a JSONL log file."""

  def __init__(self, run_id: str | None = None, log_dir: pathlib.Path | str | None = None):
    self.run_id = run_id or new_run_id()
    self.log_dir = pathlib.Path(log_dir) if log_dir else DEFAULT_LOG_DIR
    self.log_dir.mkdir(parents=True, exist_ok=True)
    self.log_path = self.log_dir / f"{self.run_id}.jsonl"

  def log_event(self, event_type: str, payload: dict[str, Any]) -> dict[str, Any]:
    """Serializes and appends one sanitized JSONL record."""
    record = {
        "event": event_type,
        "run_id": self.run_id,
        "timestamp": utc_now_iso(),
        **sanitize_value(payload),
    }
    with self.log_path.open("a", encoding="utf-8") as fh:
      fh.write(json.dumps(record, ensure_ascii=False, default=str) + "\n")
    return record

  def log_task(
      self,
      *,
      task_id: str,
      status: str,
      score: float,
      duration_sec: float | None = None,
      failure_label: str | None = None,
      responsible_component: str | None = None,
      error_details: dict[str, Any] | None = None,
      extra: dict[str, Any] | None = None,
  ) -> dict[str, Any]:
    """Logs a completed or failed task evaluation record."""
    payload: dict[str, Any] = {
        "task_id": task_id,
        "status": status,
        "score": round(float(score), 6),
        "duration_sec": None if duration_sec is None else round(float(duration_sec), 4),
        "failure_label": failure_label,
        "responsible_component": responsible_component,
    }
    if error_details:
      payload["error"] = error_details
    if extra:
      payload.update(extra)
    return self.log_event("task_result", payload)

  def log_summary(self, summary: dict[str, Any]) -> dict[str, Any]:
    """Logs the aggregate summary at the end of an evaluation run."""
    return self.log_event("run_summary", summary)
