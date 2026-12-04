"""Background monitoring scheduler for automatic Sentinel-2 observation checks.

Uses a daemon thread + Event so it never blocks requests or keeps the process alive on exit.
"""
import logging
import os
import threading
from datetime import datetime, timezone
from typing import Any, Dict, Optional

from . import analysis as zone_analysis, imagery, notifications, risk
from .db import SatelliteDB, get_db

log = logging.getLogger("agrogenius.satellite.scheduler")

_STOP_EVENT = threading.Event()
_THREAD: Optional[threading.Thread] = None
_LAST_RUN: Dict[str, Any] = {"last_run_at": None, "farms_checked": 0, "new_alerts": 0}


def run_scheduled_check(db: Optional[SatelliteDB] = None) -> Dict[str, Any]:
    """Check all registered user farms for newly available Sentinel-2 observations."""
    store = db or get_db()
    farms = store.list_all_farms()
    checked = 0
    new_alerts = 0

    for farm in farms:
        try:
            sat = imagery.retrieve_observations(farm)
            obs_list = sat.get("observations") or []
            if not obs_list:
                continue
            saved_obs = store.save_observations(farm["id"], obs_list)
            anom = risk.analyze_farm_stress(store, farm, saved_obs)
            z_sum = zone_analysis.analyze_field_zones(store, farm, saved_obs, anom)
            own_alert = notifications.dispatch_own_field_alert(store, farm, anom, z_sum)
            nb_alerts = notifications.dispatch_neighbourhood_alerts(store, farm, anom)
            checked += 1
            new_alerts += len(nb_alerts) + (1 if own_alert else 0)
        except Exception as exc:
            log.warning("Scheduled check failed for farm %s: %s", farm.get("id"), exc)

    _LAST_RUN["last_run_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    _LAST_RUN["farms_checked"] = checked
    _LAST_RUN["new_alerts"] = new_alerts
    return dict(_LAST_RUN)


def scheduler_status() -> Dict[str, Any]:
    return {
        "running": bool(_THREAD and _THREAD.is_alive()),
        "mode": imagery.get_data_mode(),
        **_LAST_RUN,
    }


def start_scheduler() -> None:
    global _THREAD
    if _THREAD and _THREAD.is_alive():
        return
    if os.environ.get("SATELLITE_SCHEDULER", "1") != "1":
        return
    interval = max(300, int(os.environ.get("SATELLITE_POLL_SECONDS", "21600")))
    _STOP_EVENT.clear()

    def _loop() -> None:
        while not _STOP_EVENT.wait(interval):
            if imagery.get_data_mode() == "real":
                run_scheduled_check()

    _THREAD = threading.Thread(target=_loop, name="satellite-monitor", daemon=True)
    _THREAD.start()


def stop_scheduler() -> None:
    _STOP_EVENT.set()
