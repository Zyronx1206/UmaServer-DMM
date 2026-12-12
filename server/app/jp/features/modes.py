
from __future__ import annotations

import time

from ... import master_data
from ... import state as state_store
from ...result_codes import refuse
from . import jobs

_WEEK = 7 * 24 * 3600


def _ok(data=None) -> dict:
    env = {"response_code": 1, "data_headers": {"result_code": 1, "notifications": {}}}
    if data is not None:
        env["data"] = data
    return env


def _latest(table: str, id_col: str, start_col: str = "start_date"):
    if not master_data.has_table(table):
        return None
    return master_data.query_one(
        f"SELECT * FROM {table} WHERE {start_col} <= ? ORDER BY {start_col} DESC, {id_col} DESC LIMIT 1",
        (int(time.time()),))


def handle_heroes_index(payload: dict) -> dict:
    row = _latest("heroes_data", "heroes_id")
    return _ok({"heroes_id": int(row["heroes_id"]) if row else 0})


def handle_ultimate_race_index(payload: dict) -> dict:
    return _ok({"ultimate_race_record_array": [], "ultimate_race_archive_record_array": [],
                "ultimate_race_top_cutin_info_array": []})


def handle_collect_raid_index(payload: dict) -> dict:
    return _ok({"raid_polling_interval": 5})


_ROTATION_STATE_KEY = "transfer_rotation_state"


def _current_rotation_id() -> int:
    sched = _latest("transfer_rotation_schedule", "id")
    if sched is None:
        return 0
    ids = [r["id"] for r in master_data.query(
        "SELECT id FROM transfer_rotation_data WHERE schedule_id=? ORDER BY id", (sched["id"],))]
    if not ids:
        return 0
    weeks = max(0, (int(time.time()) - int(sched["base_date"])) // _WEEK)
    return int(ids[weeks % len(ids)])


def _detail_table() -> tuple[str | None, str, str]:
    for tbl in ("transfer_rotation_detail", "transfer_event_detail"):
        if not master_data.has_table(tbl):
            continue
        id_col = "transfer_detail_id" if master_data.has_column(tbl, "transfer_detail_id") else "id"
        for fk in ("transfer_rotation_id", "rotation_id", "transfer_event_id"):
            if master_data.has_column(tbl, fk):
                return tbl, fk, id_col
        return tbl, "", id_col
    return None, "", "transfer_detail_id"


def _rotation_detail_rows(rotation_id: int) -> list:
    tbl, fk, id_col = _detail_table()
    if not tbl:
        return []
    if fk and rotation_id:
        rows = master_data.query(f"SELECT * FROM {tbl} WHERE {fk}=? ORDER BY {id_col}", (rotation_id,))
        if rows:
            return rows
    # Some JP master builds link rotation -> detail via transfer_rotation_data.transfer_detail_id_*
    if rotation_id and master_data.has_table("transfer_rotation_data"):
        rot = master_data.query_one("SELECT * FROM transfer_rotation_data WHERE id=?", (rotation_id,))
        if rot:
            keys = rot.keys()
            dids = [int(rot[k]) for k in keys if "detail_id" in k and rot[k]]
            if dids:
                ph = ",".join("?" * len(dids))
                rows = master_data.query(f"SELECT * FROM {tbl} WHERE {id_col} IN ({ph}) ORDER BY {id_col}", tuple(dids))
                if rows:
                    return rows
    return []


def _rotation_detail_row(detail_id: int):
    tbl, _, id_col = _detail_table()
    if not tbl:
        return None
    return master_data.query_one(f"SELECT * FROM {tbl} WHERE {id_col}=?", (detail_id,))


def _rotation_reward_rows(detail_id: int, rank: int) -> list:
    for tbl in ("transfer_rotation_reward", "transfer_event_reward"):
        if not master_data.has_table(tbl):
            continue
        id_col = "transfer_detail_id" if master_data.has_column(tbl, "transfer_detail_id") else "detail_id"
        rows = master_data.query(
            f"SELECT * FROM {tbl} WHERE {id_col}=? AND reward_rank=?", (detail_id, rank))
        if rows:
            return rows
    return []


def _row_get(row, key: str, default=0):
    try:
        v = row[key]
        return default if v is None else v
    except (KeyError, IndexError):
        return default


def _rotation_reward_array(detail_row, chara: dict) -> list:
    from ...handlers import transfer as tr
    rank = tr._achieved_rank(detail_row, chara)
    did = int(_row_get(detail_row, "transfer_detail_id") or _row_get(detail_row, "id"))
    out = []
    for r in _rotation_reward_rows(did, rank):
        cat, iid, num = tr._resolve_reward_item(r, chara)
        out.append({"item_type": cat, "item_id": iid, "item_num": num})
    return out


def _rotation_home_details(viewer_id, rotation_id: int, full_state: dict) -> list:
    from ...handlers import trained_chara
    st = full_state.get(_ROTATION_STATE_KEY)
    if not isinstance(st, dict):
        st = {}
    roster = trained_chara._get_or_seed_roster(viewer_id)
    now = int(time.time())
    out = []
    for row in _rotation_detail_rows(rotation_id):
        did = int(_row_get(row, "transfer_detail_id") or _row_get(row, "id"))
        last_submit = (st.get(str(did)) or {}).get("last_submit_at") or 0
        cool_time = int(_row_get(row, "cool_time", 0))
        ready = (now - last_submit) >= cool_time
        out.append({
            "transfer_detail_id": did,
            "exists_trained_chara": bool(roster),
            "remaining_num": 1 if ready else 0,
        })
    return out


def handle_transfer_rotation_index(payload: dict) -> dict:
    viewer_id = payload["viewer_id"]
    rotation_id = _current_rotation_id()
    full_state = state_store.get_state(viewer_id) or {}
    details = _rotation_home_details(viewer_id, rotation_id, full_state)
    return _ok({"transfer_rotation_id": rotation_id,
                "transfer_rotation_detail_array": details or None})


def handle_transfer_rotation_detail(payload: dict) -> dict:
    from ...handlers import trained_chara
    viewer_id = payload["viewer_id"]
    detail_id = payload.get("transfer_detail_id")
    row = _rotation_detail_row(detail_id)
    if not row:
        return refuse()
    roster = trained_chara._get_or_seed_roster(viewer_id)
    reward_info = [
        {"reward_array": _rotation_reward_array(row, chara),
         "trained_chara_id": chara.get("trained_chara_id")}
        for chara in roster
    ]
    return _ok({
        "transfer_rotation_reward_info": reward_info,
        "room_match_entry_chara_id_array": [],
        "compare_source_array": [],
    })


def handle_transfer_rotation_exec_multi(payload: dict) -> dict:
    from ...handlers import archive_directory, trained_chara, transfer as tr
    viewer_id = payload["viewer_id"]
    detail_id = payload.get("transfer_detail_id")
    ids = payload.get("trained_chara_ids")
    if not isinstance(ids, list) or not ids:
        return refuse()
    row = _rotation_detail_row(detail_id)
    if not row:
        return refuse()

    full_state = state_store.get_state(viewer_id) or {}
    st = full_state.setdefault(_ROTATION_STATE_KEY, {})
    now = int(time.time())
    last_submit = (st.get(str(detail_id)) or {}).get("last_submit_at") or 0
    if (now - last_submit) < int(_row_get(row, "cool_time", 0)):
        return refuse()

    roster = full_state.get(trained_chara.ROSTER_KEY)
    if roster is None:
        roster = trained_chara._get_or_seed_roster(viewer_id)
    by_id = {c.get("trained_chara_id"): c for c in roster}
    submitted = [by_id[i] for i in ids if i in by_id]
    if not submitted:
        return refuse()

    summary = tr._empty_summary()
    did = int(_row_get(row, "transfer_detail_id") or _row_get(row, "id"))
    for chara in submitted:
        rank = tr._achieved_rank(row, chara)
        for r in _rotation_reward_rows(did, rank):
            cat, iid, num = tr._resolve_reward_item(r, chara)
            tr._grant(full_state, cat, iid, num, summary)

    submitted_ids = [c.get("trained_chara_id") for c in submitted]
    submitted_set = set(submitted_ids)
    archive_directory.retire(full_state, roster, submitted_set)
    full_state[trained_chara.ROSTER_KEY] = [
        c for c in roster if c.get("trained_chara_id") not in submitted_set]

    st[str(detail_id)] = {"last_submit_at": now}
    state_store.save_state(viewer_id, full_state)

    rotation_id = int(payload.get("transfer_rotation_id") or _current_rotation_id())
    home_details = _rotation_home_details(viewer_id, rotation_id, full_state)
    return _ok({
        "reward_summary_info": summary,
        "transfer_event_info": None,
        "transfer_rotation_info": {
            "transfer_rotation_id": rotation_id,
            "transfer_rotation_home_detail_info": home_details,
        },
        "update_trained_chara_id_array": [],
        "remove_trained_chara_id_array": submitted_ids,
    })


def handle_training_report_index(payload: dict) -> dict:
    row = jobs.training_report_season()
    season_id = int(row["season_id"]) if row else 0
    full_state = state_store.get_state(payload["viewer_id"]) or {}
    return _ok({"training_report_info": {"season_id": season_id,
                                         "point": jobs.season_points(full_state, season_id),
                                         "is_payment": 0,
                                         "is_need_premium_pass_purchase_start_dialog": False},
                "reward_info_array": [], "season_change_flag": False,
                "premium_pass_reward_confirm_dialog_flag": False})


def _ack(payload: dict) -> dict:
    return _ok()


def _not_built(payload: dict) -> dict:
    return refuse()


_INDEX = {
    "heroes/index": handle_heroes_index,
    "ultimate_race/index": handle_ultimate_race_index,
    "collect_raid/index": handle_collect_raid_index,
    "transfer/rotation_index": handle_transfer_rotation_index,
    "transfer/rotation_detail": handle_transfer_rotation_detail,
    "transfer/rotation_exec_multi": handle_transfer_rotation_exec_multi,
    "training_report/index": handle_training_report_index,
    "champions/index": lambda p: _ok({}),
}

_ACKS = ("champions/poll", "champions_stamp/poll", "collect_raid/polling",
         "collect_raid/get_event_info", "live/live_start")

_NOT_BUILT = (
    "champions/all_race_exec", "champions/entry", "champions/final_lobby",
    "champions/final_race_end", "champions/final_race_start", "champions/final_round_end",
    "champions/lobby", "champions/paddock_index", "champions/race_end", "champions/race_entry",
    "champions/race_start", "champions/round_end", "champions/select_league",
    "champions/set_entry_chara",
    "heroes/final_check_race", "heroes/final_get_race_list", "heroes/final_get_race_replay",
    "heroes/final_get_umaine", "heroes/final_set_umaine", "heroes/stage1_check_hero_skill",
    "heroes/stage1_check_opponent_teams", "heroes/stage1_check_round", "heroes/stage1_edit_team",
    "heroes/stage1_finish_set", "heroes/stage1_get_opponent_teams", "heroes/stage1_grand_result",
    "heroes/stage1_honor_select_chara", "heroes/stage1_honor_select_chara_list",
    "heroes/stage1_start_set",
    "ultimate_race/race_entry", "ultimate_race/race_start", "ultimate_race/reflect_item_effect",
    "ultimate_race/replay_check",
    "collect_raid/receive_individual_reward", "collect_raid/story_clear",
    "schedule_book/start",
    "training_roadmap/get_share_info", "training_roadmap/import_share_for_tutorial",
    "training_roadmap/pre_import_share", "training_roadmap/tutorial_finish",
    "generate_succession/index", "generate_succession/change_support_card_deck",
    "generate_succession/exec", "generate_succession/factor_select",
    "generate_succession/finish", "generate_succession/priority_factor",
)

HANDLERS = {**_INDEX,
            **{ep: _ack for ep in _ACKS},
            **{ep: _not_built for ep in _NOT_BUILT}}
