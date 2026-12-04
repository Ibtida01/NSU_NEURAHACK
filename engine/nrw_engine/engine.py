"""Engine facade: the only object the backend needs.

    eng = Engine()                 # data dir from $NRW_DATA_DIR or ../Data_Pack or ../Data
    eng.load_baseline()            # samples + generated history
    eng.replay("B")                # scenario bundles A-E
    result = eng.rank()            # ranked queue + confidence + explanations
"""
from __future__ import annotations

import json
import logging
import threading
import time
from pathlib import Path
from typing import Iterable

import pandas as pd

from . import dispatch, explain, fusion, nlp
from .config import HISTORY_DAYS, HISTORY_SEED, MODEL_VERSION, NIGHT_DAY_FACTOR_H, POLICY_VERSION, default_data_dir
from .features import compute_temporal_features, daily_series
from .fallback import fallback_rank
from .history import generate_history, generator_source
from .ingest import (IngestReport, SchemaRegistry, ingest_csv, ingest_records, init_sensors_from_events,
                     load_boundaries)
from .roles import hydraulic, impact, reports, temporal
from .roles.base import ROLE_NAMES, Evidence, RoleOutput
from .state import EngineState
from .utils import clock_skew_error, iso, jsonable, log_event, parse_ts

BASELINE_FILES = [
    ("dma_master", "dma_master.csv"), ("landmark_gazetteer", "landmark_gazetteer.csv"),
    ("critical_sites", "critical_sites.csv"), ("crews", "crews.csv"), ("dma_metrics", "dma_metrics.csv"),
    ("work_orders", "work_orders.csv"), ("pressure_events", "pressure_events.csv"),
    ("citizen_reports", "citizen_reports.csv"),
]
SCENARIOS = {
    "A": ("scenario_a_billing_spike", [("dma_metrics", "dma_metrics_overlay.csv")]),
    "B": ("scenario_b_report_flood", [("citizen_reports", "citizen_reports_burst.csv"),
                                      ("dma_metrics", "dma_metrics_overlay.csv")]),
    "C": ("scenario_c_stale_pressure", [("pressure_feed_status", "pressure_feed_status.json")]),
    "D": ("scenario_d_combined_stress", [("dma_metrics", "dma_metrics_overlay.csv")]),
    "E": ("scenario_e_case_closure", [("work_order_update", "work_order_update.json"),
                                      ("dma_metrics", "dma_metrics_normalize.csv")]),
}


def _ts_problem(value, clock) -> str | None:
    try:
        return clock_skew_error(parse_ts(value), clock)
    except (ValueError, TypeError) as exc:
        return str(exc)


class Engine:
    def __init__(self, data_dir: str | Path | None = None, history_days: int = HISTORY_DAYS,
                 seed: int = HISTORY_SEED, use_iforest: bool = True):
        self.data_dir = Path(data_dir) if data_dir else default_data_dir()
        self.registry = SchemaRegistry(self.data_dir / "schemas")
        self.history_days = history_days
        self.seed = seed
        self.use_iforest = use_iforest
        self.state = EngineState()
        self.last_good: dict[str, dict] = {}
        self.disabled_roles: set[str] = set()
        self.failing_roles: set[str] = set()     # resilience demo: force a role to raise
        self.force_pipeline_failure = False      # resilience demo: force the fallback ranker
        self._lock = threading.RLock()
        self._cache: dict = {}
        self._gaz = None
        self._last_health: dict = {}
        self.replayed: list[str] = []

    # ================================================================== loading
    def load_baseline(self) -> dict:
        with self._lock:
            self.state = EngineState()
            self.last_good, self._cache, self._gaz, self.replayed = {}, {}, None, []
            samples = self.data_dir / "samples"
            reports = []
            for kind, fname in BASELINE_FILES:
                reports.append(ingest_csv(self.state, self.registry, kind, samples / fname).as_dict())
            geo = samples / "dma_boundaries.geojson"
            n_poly = load_boundaries(self.state, geo) if geo.exists() else 0
            init_sensors_from_events(self.state)
            self.state.snapshot_ts = self.state.clock
            gen_rows = generate_history(self.state.table("dma_metrics"), self.state.dma_ids, self.history_days, self.seed)
            gen = ingest_records(self.state, self.registry, "dma_metrics", gen_rows, generator_source(),
                                 extra_cols={"is_generated": True})
            self.state.add_audit("baseline_loaded", "engine", "baseline", files=[f for _, f in BASELINE_FILES],
                                 generated_rows=gen.accepted)
            self.rank()   # establishes the "last good" snapshot used when feeds go stale
            return jsonable({"loaded": reports, "polygons": n_poly, "generated_history": gen.as_dict(),
                             "clock": iso(self.state.clock), "state_version": self.state.version})

    reset = load_baseline

    # ================================================================== ingest API
    def ingest_file(self, kind: str, path: str | Path, source: str | None = None) -> dict:
        with self._lock:
            path = Path(path)
            if kind == "pressure_feed_status":
                return self.apply_feed_status(json.loads(path.read_text(encoding="utf-8")), source or path.name)
            if kind == "work_order_update":
                return self.apply_work_order_update(json.loads(path.read_text(encoding="utf-8")), source or path.name)
            return jsonable(ingest_csv(self.state, self.registry, kind, path, source).as_dict())

    def ingest_records(self, kind: str, records: Iterable[dict], source: str = "api") -> dict:
        with self._lock:
            return jsonable(ingest_records(self.state, self.registry, kind, list(records), source).as_dict())

    def ingest_invalid_sample(self) -> dict:
        """Run samples/invalid_ingest.csv to demonstrate reject + log."""
        return self.ingest_file("dma_metrics", self.data_dir / "samples" / "invalid_ingest.csv")

    def apply_feed_status(self, payload: dict, source: str = "api") -> dict:
        """Scenario C semantics: per-sensor status + flag-only metric overlays (last readings retained)."""
        with self._lock:
            rep = IngestReport(kind="pressure_feed_status", source=source)
            if not isinstance(payload, dict):
                payload = {"_invalid_payload": repr(payload)[:200]}
            errors = [f"{'.'.join(map(str, e.path)) or '(root)'}: {e.message}"
                      for e in self.registry.validator("pressure_feed_status").iter_errors(payload)]
            known = set(self.state.dma_ids)
            if not errors:
                for s in payload.get("sensors", []):
                    if s.get("dma_id") not in known:
                        errors.append(f"sensors: dma_id {s.get('dma_id')!r} not in dma_master")
                    skew = _ts_problem(s.get("last_live_at"), self.state.clock)
                    if skew:
                        errors.append(f"sensors[{s.get('sensor_id')}].last_live_at: {skew}")
                for ov in payload.get("dma_metric_overlay", []):
                    skew = _ts_problem(ov.get("ts"), self.state.clock)
                    if skew:
                        errors.append(f"dma_metric_overlay[{ov.get('dma_id')}].ts: {skew}")
            if errors:
                rej = {"source": source, "kind": "pressure_feed_status", "row": None, "reasons": errors}
                rep.rejected.append(rej)
                self.state.rejects.append(rej)
                log_event("ingest.rejected", logging.WARNING, kind="pressure_feed_status", source=source, reasons=errors)
                return jsonable(rep.as_dict())
            # snapshot the live-data ranking before anything turns stale
            self.rank()
            for s in payload["sensors"]:
                last = parse_ts(s["last_live_at"])
                prev = self.state.sensors.get(s["sensor_id"], {})
                self.state.sensors[s["sensor_id"]] = {"sensor_id": s["sensor_id"], "dma_id": s["dma_id"],
                                                      "feed_status": s["feed_status"], "last_live_at": last,
                                                      "source": source}
                if prev.get("feed_status") != s["feed_status"]:
                    self.state.add_audit("sensor_status_changed", "sensor", s["sensor_id"],
                                         old=prev.get("feed_status"), new=s["feed_status"], last_live_at=iso(last))
                self.state.advance_clock(last)
                rep.accepted += 1
            for ov in payload["dma_metric_overlay"]:
                if ov["dma_id"] not in known:
                    rep.rejected.append({"source": source, "row": None, "reasons": [f"unknown dma {ov['dma_id']}"]})
                    continue
                applied = parse_ts(ov["ts"])
                self.state.quality_overlays.append({"dma_id": ov["dma_id"], "applied_at": applied,
                                                    "flags": list(ov["data_quality_flags"]), "source": source})
                self.state.add_audit("quality_overlay_applied", "dma_metrics", ov["dma_id"],
                                     flags=ov["data_quality_flags"], applied_at=iso(applied),
                                     note="last known readings and their original timestamps retained")
                self.state.advance_clock(applied)
                rep.accepted += 1
            self.state.global_ingest_status = payload.get("global_ingest_status", "ok")
            self.state.bump()
            log_event("ingest.feed_status", source=source, global_status=self.state.global_ingest_status,
                      sensors=len(payload["sensors"]), overlays=len(payload["dma_metric_overlay"]))
            return jsonable(rep.as_dict())

    def apply_work_order_update(self, payload: dict, source: str = "api") -> dict:
        """Scenario E semantics: merge by wo_id, keep owner, record the change in the audit history."""
        with self._lock:
            rep = IngestReport(kind="work_order_update", source=source)
            if not isinstance(payload, dict):
                payload = {"_invalid_payload": repr(payload)[:200]}
            errors = [f"{'.'.join(map(str, e.path)) or '(root)'}: {e.message}"
                      for e in self.registry.validator("work_order_update").iter_errors(payload)]
            wo = self.state.table("work_orders")
            if not errors and (wo.empty or not (wo["wo_id"] == payload["wo_id"]).any()):
                errors.append(f"wo_id {payload['wo_id']!r} not found")
            closed_at = None
            if not errors and payload.get("closed_at"):
                try:
                    closed_at = parse_ts(payload["closed_at"])
                except ValueError as exc:
                    errors.append(f"closed_at: {exc}")
            if closed_at is not None and not errors:
                opened = wo.loc[wo["wo_id"] == payload["wo_id"], "opened_at"].iloc[-1]
                if pd.notna(opened) and closed_at < opened:
                    errors.append(f"closed_at: {iso(closed_at)} is before opened_at {iso(opened)}")
                skew = clock_skew_error(closed_at, self.state.clock)
                if skew:
                    errors.append(f"closed_at: {skew}")
            if errors:
                rej = {"source": source, "kind": "work_order_update", "row": None, "reasons": errors}
                rep.rejected.append(rej)
                self.state.rejects.append(rej)
                log_event("ingest.rejected", logging.WARNING, kind="work_order_update", source=source, reasons=errors)
                return jsonable(rep.as_dict())
            idx = wo.index[wo["wo_id"] == payload["wo_id"]][-1]
            before = {k: wo.at[idx, k] if k in wo.columns else None for k in ("status", "closed_at", "resolution_code", "notes")}
            for col in ("closed_at", "resolution_code", "notes"):
                if col not in wo.columns:
                    wo[col] = pd.NaT if col == "closed_at" else None
            wo["closed_at"] = pd.to_datetime(wo["closed_at"], utc=True)
            wo.at[idx, "status"] = payload["status"]
            if closed_at is not None:
                wo.at[idx, "closed_at"] = closed_at
            for col in ("resolution_code", "notes"):
                if payload.get(col) is not None:
                    wo[col] = wo[col].astype(object)
                    wo.at[idx, col] = payload[col]
            self.state.tables["work_orders"] = wo
            self.state.advance_clock(closed_at)
            self.state.bump()
            self.state.add_audit("work_order_updated", "work_order", payload["wo_id"],
                                 owner=wo.at[idx, "assignee_role"] if "assignee_role" in wo.columns else None,
                                 status_from=before["status"], status_to=payload["status"],
                                 closed_at=iso(closed_at), resolution_code=payload.get("resolution_code"),
                                 notes=payload.get("notes"), source=source)
            log_event("case.work_order_updated", wo_id=payload["wo_id"], status=payload["status"], source=source)
            rep.accepted = 1
            return jsonable(rep.as_dict())

    def replay(self, scenario: str) -> dict:
        scenario = scenario.upper().replace("SCENARIO_", "")
        if scenario not in SCENARIOS:
            raise ValueError(f"unknown scenario {scenario!r}; expected one of {sorted(SCENARIOS)}")
        folder, files = SCENARIOS[scenario]
        with self._lock:
            results = []
            for kind, fname in files:
                path = self.data_dir / "scenarios" / folder / fname
                results.append(self.ingest_file(kind, path, source=f"scenario_{scenario}:{fname}"))
            self.replayed.append(scenario)
            self.state.add_audit("scenario_replayed", "engine", scenario, files=[f for _, f in files])
            log_event("scenario.replayed", scenario=scenario)
            return jsonable({"scenario": scenario, "results": results, "clock": iso(self.state.clock)})

    def apply_holdout(self) -> dict:
        """Optional self-test: holdout_injection.csv only has night flow, so complete the record.

        metered = last known metered (carried forward); inflow = last inflow + (night-flow change x NDF hours);
        flagged `estimated` because two fields are imputed. ground_truth_tag stays validation-only.
        """
        path = self.data_dir / "samples" / "holdout_injection.csv"
        rows = pd.read_csv(path, dtype=str, keep_default_na=False).to_dict("records")
        metrics = self.state.current_metrics()
        recs = []
        for r in rows:
            last = metrics[metrics["dma_id"] == r["dma_id"]].sort_values("ts").iloc[-1]
            nf = float(r["night_flow_kl_h"])
            recs.append({"dma_id": r["dma_id"], "ts": r["ts"],
                         "metered_consumption_kl": round(float(last["metered_consumption_kl"]), 1),
                         "night_flow_kl_h": nf,
                         "inflow_kl": round(float(last["inflow_kl"]) + (nf - float(last["night_flow_kl_h"])) * NIGHT_DAY_FACTOR_H, 1),
                         "data_quality_flags": "estimated", "ground_truth_tag": r.get("ground_truth_tag", "")})
        with self._lock:
            return jsonable(ingest_records(self.state, self.registry, "dma_metrics", recs, "holdout_injection.csv").as_dict())

    # ================================================================== intelligence
    def _processed_reports(self) -> pd.DataFrame:
        key = ("reports", self.state.version)
        if key not in self._cache:
            if self._gaz is None:
                self._gaz = nlp.Gazetteer.build(self.state.table("landmark_gazetteer"))
            self._cache[key] = nlp.process_reports(self.state, self._gaz)
        return self._cache[key]

    def _run_role(self, name: str, fn, dma_id: str) -> RoleOutput:
        if name in self.disabled_roles:
            return RoleOutput(role=name, dma_id=dma_id, score=0.12, confidence=0.0, status="disabled",
                              evidence=[Evidence("role_disabled", f"Role {name} disabled by operator", direction="0")])
        try:
            if name in self.failing_roles:
                raise RuntimeError(f"simulated failure of role {name}")
            return fn()
        except Exception as exc:  # noqa: BLE001 - a role failure must never take the queue down
            log_event("role.error", logging.ERROR, role=name, dma_id=dma_id, error=str(exc))
            return RoleOutput(role=name, dma_id=dma_id, score=0.12, confidence=0.0, status="error",
                              evidence=[Evidence("role_error", f"Role {name} failed: {exc}", direction="0")])

    def evaluate_dma(self, dma_id: str, as_of: pd.Timestamp, metrics: pd.DataFrame | None = None,
                     processed: pd.DataFrame | None = None) -> dict[str, RoleOutput]:
        metrics = self.state.current_metrics() if metrics is None else metrics
        processed = self._processed_reports() if processed is None else processed
        roles: dict[str, RoleOutput] = {}
        roles["temporal"] = self._run_role("temporal", lambda: temporal.run(
            compute_temporal_features(self.state, dma_id, as_of, metrics), as_of, self.use_iforest), dma_id)
        roles["hydraulic"] = self._run_role("hydraulic", lambda: hydraulic.run(self.state, dma_id, as_of), dma_id)
        roles["reports"] = self._run_role("reports", lambda: reports.run(self.state, processed, dma_id, as_of), dma_id)
        roles["impact"] = self._run_role("impact", lambda: impact.run(
            self.state, dma_id, roles["temporal"], roles["hydraulic"], roles["reports"]), dma_id)
        return roles

    def rank(self, as_of: str | pd.Timestamp | None = None) -> dict:
        """Ranked queue for the coordinator. Cached per state version."""
        with self._lock:
            as_of_ts = parse_ts(as_of) if as_of is not None else self.state.clock
            key = ("rank", self.state.version, iso(as_of_ts), tuple(sorted(self.disabled_roles)),
                   tuple(sorted(self.failing_roles)), self.force_pipeline_failure)
            if key in self._cache:
                return self._cache[key]
            t0 = time.perf_counter()
            try:
                if self.force_pipeline_failure:
                    raise RuntimeError("simulated intelligence pipeline failure")
                result = self._rank_fused(as_of_ts)
            except Exception as exc:  # noqa: BLE001
                log_event("fallback.activated", logging.ERROR, reason=str(exc))
                queue = fallback_rank(self.state, as_of_ts, str(exc))
                result = {"ranker": "fallback", "fallback_reason": str(exc), "queue": queue,
                          "unmapped_reports": [], "role_health": {}, "crews": {}, "system_caveats": [
                              "Primary intelligence unavailable: fallback ranker active, every item needs manual review"]}
            result.update({"as_of": iso(as_of_ts), "state_version": self.state.version,
                           "policy_version": POLICY_VERSION, "model_version": MODEL_VERSION,
                           "global_ingest_status": self.state.global_ingest_status,
                           "compute_ms": round((time.perf_counter() - t0) * 1000, 1)})
            result = jsonable(result)
            self._cache[key] = result
            self._last_health = {"last_rank_at": iso(as_of_ts), "ranker": result["ranker"],
                                 "compute_ms": result["compute_ms"], "role_health": result.get("role_health", {})}
            return result

    def _rank_fused(self, as_of: pd.Timestamp) -> dict:
        metrics = self.state.current_metrics()
        processed = self._processed_reports()
        ctx = fusion.FusionContext(as_of=as_of, last_good=self.last_good)
        items, role_map = [], {}
        health = {r: {"ok": 0, "degraded": 0, "error": 0, "missing": 0, "disabled": 0} for r in ROLE_NAMES}
        for dma_id in self.state.dma_ids:
            roles = self.evaluate_dma(dma_id, as_of, metrics, processed)
            for name, r in roles.items():
                health[name][r.status] = health[name].get(r.status, 0) + 1
            item = fusion.fuse_dma(self.state.dma_row(dma_id), roles, ctx)
            item["ranker"] = "fusion"
            items.append(item)
            role_map[dma_id] = roles
        items.sort(key=lambda x: (-x["priority"], -x["confidence_value"], x["dma_id"]))
        for i, it in enumerate(items, 1):
            it["rank"] = i
        crews = dispatch.plan_crews(items, self.state, as_of)
        gaz = self._gaz or nlp.Gazetteer.build(self.state.table("landmark_gazetteer"))
        for it in items:
            roles = role_map[it["dma_id"]]
            it["explanation_en"] = explain.card_en(it, roles, as_of)
            it["explanation_bn"] = explain.alert_bn(it, roles, as_of, gaz.bn_name.get(it["dma_id"]))
            it["explanation_banglish"] = explain.alert_banglish(it, roles, as_of, gaz.en_name.get(it["dma_id"]))
            if not it["degraded"]:
                self.last_good[it["dma_id"]] = {"priority": it["priority"], "attention": it["attention"],
                                                "as_of": iso(as_of)}
            log_event("fusion.decision", dma_id=it["dma_id"], rank=it["rank"], priority=it["priority"],
                      confidence=it["confidence_value"], decision=it["decision"], review=it["review_required"],
                      rules=[t["rule"] for t in it["policy_trace"]])
        unmapped = []
        if processed is not None and not processed.empty:
            for _, r in processed[processed["dma_id"].isna() | processed["map_needs_review"]].iterrows():
                unmapped.append({"report_id": r["report_id"], "ts": iso(r["ts"]), "channel": r["channel"],
                                 "reason": r["map_reason"], "candidates": r["map_candidates"],
                                 "assigned_dma": r["dma_id"], "landmark": r["landmark"]})
        sys_cav = []
        bad = [s for s in self.state.sensors.values() if s.get("feed_status") in ("stale", "offline")]
        if self.state.global_ingest_status != "ok" or bad:
            sys_cav.append(f"Global ingest {self.state.global_ingest_status}: "
                           f"{len(bad)}/{len(self.state.sensors)} pressure feed(s) stale/offline; affected DMAs run in "
                           f"degraded mode")
        gaps = [r for r, h in health.items() if h.get("error") or h.get("disabled")]
        if gaps:
            sys_cav.append(f"Role(s) unavailable: {', '.join(gaps)} - ranking fused from the remaining roles")
        if crews.get("note"):
            sys_cav.append(crews["note"])
        return {"ranker": "fusion", "queue": items, "unmapped_reports": unmapped, "role_health": health,
                "crews": crews, "system_caveats": sys_cav}

    # ================================================================== read models for the UI
    def dma_detail(self, dma_id: str, as_of: str | None = None) -> dict:
        with self._lock:
            as_of_ts = parse_ts(as_of) if as_of else self.state.clock
            ranked = self.rank(as_of)
            item = next((i for i in ranked["queue"] if i["dma_id"] == dma_id), None)
            roles = self.evaluate_dma(dma_id, as_of_ts) if item is not None and ranked["ranker"] == "fusion" else {}
            series = daily_series(self.state.current_metrics(), dma_id, as_of_ts)
            ts_rows = [{"ts": iso(r["ts"]), "metered_consumption_kl": r["metered_consumption_kl"],
                        "night_flow_kl_h": r["night_flow_kl_h"], "inflow_kl": r["inflow_kl"],
                        "apparent_loss_kl": r["apparent_loss_kl"], "flags": list(r["data_quality_flags"]),
                        "is_generated": bool(r["is_generated"]), "source": r["_source"]} for _, r in series.iterrows()]
            return jsonable({"dma": self.state.dma_row(dma_id), "item": item,
                             "roles": {k: v.as_dict() for k, v in roles.items()}, "timeseries": ts_rows,
                             "boundary": self.state.boundaries.get(dma_id)})

    def reports_view(self) -> list[dict]:
        df = self._processed_reports()
        return jsonable(df.drop(columns=["text_norm"]).to_dict("records")) if not df.empty else []

    def audit_log(self) -> list[dict]:
        return jsonable(self.state.audit)

    def rejects(self) -> list[dict]:
        return jsonable(self.state.rejects)

    def health(self) -> dict:
        return jsonable({
            "status": "degraded" if self.state.global_ingest_status != "ok" or self.disabled_roles or self.failing_roles
            else "ok",
            "clock": iso(self.state.clock), "state_version": self.state.version,
            "global_ingest_status": self.state.global_ingest_status,
            "rows": {k: len(v) for k, v in self.state.tables.items()},
            "rejected_rows": len(self.state.rejects),
            "sensors": [{**s, "last_live_at": iso(s.get("last_live_at"))} for s in self.state.sensors.values()],
            "disabled_roles": sorted(self.disabled_roles), "failing_roles": sorted(self.failing_roles),
            "scenarios_replayed": self.replayed, "policy_version": POLICY_VERSION, "model_version": MODEL_VERSION,
            **self._last_health,
        })

    def export_extended_history(self, path: str | Path) -> Path:
        m = self.state.current_metrics().copy()
        m["data_quality_flags"] = m["data_quality_flags"].map(lambda f: "|".join(f))
        m["ts"] = m["ts"].map(iso)
        cols = ["dma_id", "ts", "metered_consumption_kl", "night_flow_kl_h", "inflow_kl", "data_quality_flags",
                "is_generated", "_source"]
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        m[cols].rename(columns={"_source": "source"}).to_csv(path, index=False)
        return path
