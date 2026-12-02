"""Explicit-price token cost estimates; never guess provider prices.

Pricing is supplied by the owner in config/model_pricing.json. Estimates are
stored separately from quota counters and labelled with their configured
currency. No prompt, response, key or account identifier is persisted.
"""
from __future__ import annotations

import json
import logging
import os
import re
import tempfile
import threading
import time
from datetime import date
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from pathlib import Path

from core.atomic_file import replace_with_retry

logger = logging.getLogger(__name__)
_MICRO = Decimal("1000000")
_MAX_FILE = 1_048_576
_MAX_MODELS = 100


class CostMeter:
    """Daily estimated spend from owner-supplied per-million-token rates."""

    def __init__(self, pricing_path: Path | str, ledger_path: Path | str, *, today=None) -> None:
        self.pricing_path = Path(pricing_path)
        self.ledger_path = Path(ledger_path)
        self._today = today or date.today
        self._lock = threading.RLock()
        self._pricing = self._load_pricing()
        self._data = self._load_ledger()

    @staticmethod
    def _money(value, field: str) -> Decimal:
        try:
            amount = Decimal(str(value))
        except (InvalidOperation, TypeError, ValueError) as error:
            raise ValueError(f"{field} must be a finite non-negative decimal") from error
        if not amount.is_finite() or amount < 0 or amount > Decimal("1000000"):
            raise ValueError(f"{field} must be between 0 and 1000000")
        return amount

    def _load_pricing(self) -> dict:
        empty = {"currency": None, "daily_cap_micros": None, "warning_percent": 80, "rates": {}}
        if not self.pricing_path.is_file():
            return empty
        try:
            if self.pricing_path.stat().st_size > _MAX_FILE:
                raise ValueError("pricing file exceeds 1 MiB")
            raw = json.loads(self.pricing_path.read_text(encoding="utf-8"))
            if not isinstance(raw, dict) or raw.get("version") != 1:
                raise ValueError("unsupported pricing file version")
            currency = str(raw.get("currency", "")).upper()
            if not re.fullmatch(r"[A-Z]{3}", currency):
                raise ValueError("currency must be a three-letter ISO code")
            cap = raw.get("daily_cap")
            cap_amount = None if cap in (None, "") else self._money(cap, "daily_cap")
            cap_micros = None if cap_amount is None else int(
                (cap_amount * _MICRO).to_integral_value(rounding=ROUND_HALF_UP)
            )
            if cap_amount is not None and cap_amount > 0 and cap_micros == 0:
                raise ValueError("daily_cap is below the one-micro-unit storage precision")
            warning = int(raw.get("warning_percent", 80))
            if not 1 <= warning <= 100:
                raise ValueError("warning_percent must be from 1 to 100")
            raw_rates = raw.get("rates", {})
            if not isinstance(raw_rates, dict) or len(raw_rates) > _MAX_MODELS:
                raise ValueError("rates must be an object with at most 100 model entries")
            rates = {}
            for key, item in raw_rates.items():
                if (not isinstance(key, str) or len(key) > 240
                        or not re.fullmatch(r"[a-zA-Z0-9_.:/ -]+", key)
                        or not isinstance(item, dict)):
                    raise ValueError("invalid provider/model pricing entry")
                source = str(item.get("source", "")).strip()
                effective = str(item.get("effective_date", "")).strip()
                if not source or not effective:
                    raise ValueError(f"{key}: source and effective_date are required")
                if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", effective):
                    raise ValueError(f"{key}: effective_date must use YYYY-MM-DD")
                date.fromisoformat(effective)
                rates[key.casefold()] = {
                    "input": self._money(item.get("input_per_million"), f"{key}.input_per_million"),
                    "output": self._money(item.get("output_per_million"), f"{key}.output_per_million"),
                    "source": source[:500],
                    "effective_date": effective,
                }
            return {"currency": currency, "daily_cap_micros": cap_micros,
                    "warning_percent": warning, "rates": rates}
        except (OSError, TypeError, ValueError, OverflowError, json.JSONDecodeError) as error:
            logger.warning("Cost pricing disabled (%s)", type(error).__name__)
            return empty

    def _load_ledger(self) -> dict:
        if not self.ledger_path.is_file():
            return {"version": 1, "days": {}}
        try:
            if self.ledger_path.stat().st_size > _MAX_FILE:
                raise ValueError("cost ledger exceeds 1 MiB")
            raw = json.loads(self.ledger_path.read_text(encoding="utf-8"))
            if not isinstance(raw, dict) or raw.get("version") != 1:
                raise ValueError("unsupported cost ledger version")
            days = raw.get("days")
            if not isinstance(days, dict):
                raise ValueError("cost ledger days must be an object")
            clean = {}
            for key, day in list(days.items())[-366:]:
                if not isinstance(key, str) or len(key) > 16 or not isinstance(day, dict):
                    continue
                total = max(0, min(10**15, int(day.get("total_micros", 0))))
                by_model = day.get("by_model", {})
                if not isinstance(by_model, dict):
                    by_model = {}
                models = {}
                for model, row in list(by_model.items())[:_MAX_MODELS]:
                    if not isinstance(model, str) or len(model) > 160 or not isinstance(row, dict):
                        continue
                    models[model] = {
                        "requests": max(0, min(10**9, int(row.get("requests", 0)))),
                        "input_tokens": max(0, min(10**15, int(row.get("input_tokens", 0)))),
                        "output_tokens": max(0, min(10**15, int(row.get("output_tokens", 0)))),
                        "cost_micros": max(0, min(10**15, int(row.get("cost_micros", 0)))),
                    }
                clean[key] = {
                    "currency": str(day.get("currency", ""))[:3],
                    "total_micros": total,
                    "unpriced_requests": max(0, min(10**9, int(day.get("unpriced_requests", 0)))),
                    "by_model": models,
                    "warned": [int(x) for x in day.get("warned", [])
                               if 1 <= int(x) <= 100],
                }
            return {"version": 1, "days": clean}
        except (OSError, TypeError, ValueError, OverflowError, json.JSONDecodeError) as error:
            logger.warning("Cost ledger could not be loaded (%s)", type(error).__name__)
            try:
                backup = self.ledger_path.with_name(f"{self.ledger_path.name}.broken-{time.time_ns()}")
                os.replace(self.ledger_path, backup)
            except OSError:
                pass
            return {"version": 1, "days": {}}

    def _day_key(self) -> str:
        return f"{self._today().isoformat()}:{self._pricing['currency'] or 'UNPRICED'}"

    def _day(self) -> dict:
        return self._data["days"].setdefault(self._day_key(), {
            "currency": self._pricing["currency"], "total_micros": 0,
            "unpriced_requests": 0, "by_model": {}, "warned": [],
        })

    def _save(self) -> bool:
        temporary = None
        try:
            self.ledger_path.parent.mkdir(parents=True, exist_ok=True)
            fd, name = tempfile.mkstemp(prefix=f".{self.ledger_path.name}.",
                                        suffix=".tmp", dir=self.ledger_path.parent)
            temporary = Path(name)
            with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as stream:
                json.dump(self._data, stream, ensure_ascii=False, sort_keys=True)
                stream.write("\n")
                stream.flush()
                os.fsync(stream.fileno())
            replace_with_retry(temporary, self.ledger_path)
            return True
        except OSError as error:
            logger.warning("Cost ledger could not be saved (%s)", type(error).__name__)
            if temporary is not None:
                try:
                    temporary.unlink(missing_ok=True)
                except OSError:
                    pass
            return False

    def record(self, provider: str, model: str, input_tokens: int, output_tokens: int) -> dict:
        """Record one completed request; return its estimate and new threshold warnings."""
        provider = str(provider or "").strip()[:80]
        model = str(model or "unknown-model").strip()[:120]
        if not provider or not model:
            return {"priced": False, "reason": "provider/model unavailable"}
        try:
            incoming = {"input": max(0, min(10**12, int(input_tokens))),
                        "output": max(0, min(10**12, int(output_tokens)))}
        except (TypeError, ValueError, OverflowError):
            return {"priced": False, "reason": "invalid token counts"}
        with self._lock:
            day = self._day()
            key = f"{provider}/{model}"
            rate = self._pricing["rates"].get(key.casefold())
            if key not in day["by_model"] and len(day["by_model"]) >= _MAX_MODELS:
                day["unpriced_requests"] = min(10**9, day["unpriced_requests"] + 1)
                self._save()
                return {"priced": False, "reason": "daily model ledger limit reached",
                        "currency": day["currency"]}
            row = day["by_model"].setdefault(key, {
                "requests": 0, "input_tokens": 0, "output_tokens": 0, "cost_micros": 0,
            })
            row["requests"] = min(10**9, row["requests"] + 1)
            row["input_tokens"] = min(10**15, row["input_tokens"] + incoming["input"])
            row["output_tokens"] = min(10**15, row["output_tokens"] + incoming["output"])
            if rate is None or self._pricing["currency"] is None:
                day["unpriced_requests"] = min(10**9, day["unpriced_requests"] + 1)
                self._save()
                return {"priced": False, "reason": "no verified rate configured",
                        "currency": day["currency"]}
            micros = int((Decimal(incoming["input"]) * rate["input"]
                          + Decimal(incoming["output"]) * rate["output"])
                         .to_integral_value(rounding=ROUND_HALF_UP))
            micros = min(10**12, max(0, micros))
            row["cost_micros"] = min(10**15, row["cost_micros"] + micros)
            day["total_micros"] = min(10**15, day["total_micros"] + micros)
            cap = self._pricing["daily_cap_micros"]
            warnings = []
            if cap is not None:
                if cap == 0:
                    percent = 100 if day["total_micros"] > 0 else 0
                else:
                    percent = int(day["total_micros"] * 100 / cap)
                for threshold in (self._pricing["warning_percent"], 100):
                    if percent >= threshold and threshold not in day["warned"]:
                        day["warned"].append(threshold)
                        warnings.append({"threshold_percent": threshold,
                                         "spent_micros": day["total_micros"],
                                         "cap_micros": cap, "currency": day["currency"]})
            saved = self._save()
            return {"priced": True, "currency": day["currency"], "cost_micros": micros,
                    "daily_total_micros": day["total_micros"], "daily_cap_micros": cap,
                    "warnings": warnings, "persisted": saved}

    def summary(self) -> dict:
        with self._lock:
            day = self._day()
            return {"currency": day["currency"], "total_micros": day["total_micros"],
                    "daily_cap_micros": self._pricing["daily_cap_micros"],
                    "unpriced_requests": day["unpriced_requests"],
                    "by_model": {key: dict(value) for key, value in day["by_model"].items()},
                    "configured_rates": len(self._pricing["rates"]),
                    "warning_percent": self._pricing["warning_percent"]}
