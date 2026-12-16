
from __future__ import annotations

import copy
import functools
import json
import logging
import random
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .. import config
from .. import master_data
from .. import region
from .. import state as state_store
from .. import training_formula
from . import cards, collection, registry, single_mode_team, stamina, trained_chara
from ..result_codes import ResultCode, refuse

log = logging.getLogger("uma-server")

IDLE_RUN_KEY = "idle_single_mode_run"

IDLE_LAST_START_INFO_KEY = "idle_single_mode_last_start_info"

_CLIENT_TZ = (timezone(timedelta(hours=9)) if region.PROCESS_REGION == "jp"
              else timezone.utc)
_TIME_FMT = "%Y-%m-%d %H:%M:%S"


def _time_str(ts: float) -> str:
    return datetime.fromtimestamp(ts, _CLIENT_TZ).strftime(_TIME_FMT)


_DEFAULT_START_INFO = {
    "training_policy_ground_type": 1,
    "training_policy_param_rate_set_id": 3,
    "priority_skill_array": [],
}

_IDLE_READY_SECONDS_DEFAULT = 300
_READY_TOLERANCE_SECONDS = 2.0

_MAX_STAT = 999_999
_MAX_SP = 999_999
_MAX_GRADE = 10
_FINISHED_TURN = single_mode_team._CAREER_END_TURN
_CARD_HINT_LEVEL_CAP = 3

_STATS = ("speed", "stamina", "power", "guts", "wiz")

_POLICY_STAT_WEIGHTS = {
    1: {"speed": 1.35, "stamina": 0.55, "power": 1.15, "guts": 0.65, "wiz": 1.00},
    2: {"speed": 1.30, "stamina": 0.75, "power": 1.15, "guts": 0.65, "wiz": 1.00},
    3: {"speed": 1.25, "stamina": 1.00, "power": 1.05, "guts": 0.60, "wiz": 0.95},
    4: {"speed": 1.15, "stamina": 1.25, "power": 1.00, "guts": 0.65, "wiz": 0.90},
}
_DEFAULT_POLICY_WEIGHTS = {"speed": 1.20, "stamina": 0.95, "power": 1.05, "guts": 0.65, "wiz": 0.95}
_CARD_TYPE_TO_STAT = {
    "speed": "speed", "stamina": "stamina", "power": "power",
    "guts": "guts", "wisdom": "wiz",
}
_RARITY_MULT = {"R": 0.72, "SR": 0.88, "SSR": 1.0}
_RACE_PERMISSION_YEARS = {1: (1,), 2: (2,), 3: (3,), 4: (2, 3)}

_PRE_START_CAPTURE = (Path(__file__).resolve().parents[2] / "fixtures"
                     / "captures" / "20260818_122351"
                     / "0027_idle_single_mode_pre_start.json")


def _idle_ready_seconds() -> float:
    val = config.get("idle_single_mode_seconds")
    if val is None or val == "":
        return float(_IDLE_READY_SECONDS_DEFAULT)
    return max(0.0, float(val))


def _idle_cheat_mode() -> bool:
    return bool(config.get("idle_single_mode_cheat", False))


@functools.lru_cache(maxsize=1)
def _default_reserved_race_info() -> dict:
    try:
        doc = json.loads(_PRE_START_CAPTURE.read_text(encoding="utf-8"))
        return copy.deepcopy(doc["response"]["data"]["reserved_race_info"])
    except Exception:
        log.warning("idle_single_mode: pre_start capture missing at %s -- "
                    "serving an empty deck agenda", _PRE_START_CAPTURE)
        return {"default_deck_num": 0, "needs_default_confirm": 0,
                "reserved_race_array": []}


def _envelope(data: dict | None = None) -> dict:
    base = {"response_code": 1, "data_headers": {"result_code": 1, "notifications": {}}}
    if data is not None:
        base["data"] = data
    return base


def _refuse(code: int = ResultCode.PARAM_ERROR) -> dict:
    return refuse(code)


def _learnable_skill_rows(card_id):
    ids = set()
    if card_id:
        row = master_data.query_one(
            "SELECT available_skill_set_id FROM card_data WHERE id=?", (card_id,))
        set_id = row["available_skill_set_id"] if row else None
        if set_id:
            for r in master_data.query(
                    "SELECT skill_id FROM available_skill_set WHERE available_skill_set_id=?",
                    (set_id,)):
                ids.add(r["skill_id"])
    for r in master_data.query("SELECT id FROM skill_data WHERE is_general_skill=1"):
        ids.add(r["id"])
    if not ids:
        return []
    placeholders = ",".join("?" * len(ids))
    return master_data.query(
        f"SELECT id, group_id, rarity FROM skill_data WHERE id IN ({placeholders})",
        tuple(ids))


def _grant_all_skills(chara_info: dict) -> list[int]:
    rows = _learnable_skill_rows(chara_info.get("card_id"))
    ids = sorted({r["id"] for r in rows})
    skills = chara_info.setdefault("skill_array", [])
    by_id = {s.get("skill_id"): s for s in skills if isinstance(s, dict)}
    for sid in ids:
        if sid not in by_id:
            skills.append({"skill_id": sid, "level": 1})
    single_mode_team._grant_unique_skill(chara_info)
    single_mode_team._level_unique_skill(chara_info, by=single_mode_team._UNIQUE_SKILL_MAX_LEVEL)
    return ids


_apply_hints = _grant_all_skills


def _persist_card_hints(full_state: dict, card_id, skill_ids: list[int]) -> None:
    if not card_id or not skill_ids:
        return
    entry = cards._card_entry(full_state, card_id)
    if entry is None:
        return
    skills = entry.setdefault("skill_data_array", [])
    by_id = {s.get("skill_id"): s for s in skills if isinstance(s, dict)}
    for sid in skill_ids:
        existing = by_id.get(sid)
        if existing is None:
            skills.append({"skill_id": sid, "level": _CARD_HINT_LEVEL_CAP})
        else:
            existing["level"] = max(existing.get("level", 0) or 0, _CARD_HINT_LEVEL_CAP)


def _max_out_career(chara_info: dict) -> None:
    for stat in _STATS:
        chara_info[stat] = _MAX_STAT
        cap_key = f"max_{stat}"
        if (chara_info.get(cap_key) or 0) < _MAX_STAT:
            chara_info[cap_key] = _MAX_STAT
    chara_info["skill_point"] = _MAX_SP
    chara_info["vital"] = chara_info.get("max_vital", 100)
    chara_info["motivation"] = 5
    chara_info["turn"] = _FINISHED_TURN
    chara_info["state"] = 2
    chara_info["playing_state"] = 1
    chara_info["chara_grade"] = _MAX_GRADE
    chara_info["fans"] = trained_chara.MAXED_VETERAN_FAN_CEILING


@functools.lru_cache(maxsize=1)
def _all_program_ids() -> tuple:
    return tuple(r["id"] for r in master_data.query("SELECT id FROM single_mode_program"))


def _populate_full_race_history(career_data: dict) -> None:
    history = career_data.setdefault("race_history", [])
    already = {h.get("program_id") for h in history}
    for program_id in _all_program_ids():
        if program_id in already:
            continue
        history.append({
            "turn": _FINISHED_TURN, "program_id": program_id,
            "weather": 1, "ground_condition": 1, "running_style": 2,
            "result_rank": 1, "frame_order": 1, "npc_count": 0,
        })


def _zero_gain_block() -> dict:
    z = {"sign": 0, "value": 0}
    return {
        "speed": dict(z), "stamina": dict(z), "power": dict(z),
        "wiz": dict(z), "guts": dict(z),
        "max_speed": 0, "max_stamina": 0, "max_power": 0, "max_wiz": 0, "max_guts": 0,
        "proper_distance_short": 0, "proper_distance_mile": 0,
        "proper_distance_middle": 0, "proper_distance_long": 0,
        "proper_running_style_nige": 0, "proper_running_style_senko": 0,
        "proper_running_style_sashi": 0, "proper_running_style_oikomi": 0,
        "proper_ground_turf": 0, "proper_ground_dirt": 0,
        "skill_point": 0, "skill_tips_array": [],
    }


def _stat_sign_val(delta: int) -> dict:
    if delta > 0:
        return {"sign": 1, "value": int(delta)}
    if delta < 0:
        return {"sign": 2, "value": abs(int(delta))}
    return {"sign": 0, "value": 0}


def _stat_cap(ci: dict, stat: str) -> int:
    key = "max_wiz" if stat == "wiz" else f"max_{stat}"
    return max(1200, int(ci.get(key) or 1200))


def _clamp_stats(ci: dict) -> None:
    for stat in _STATS:
        ci[stat] = max(1, min(_stat_cap(ci, stat), int(ci.get(stat) or 1)))


def _program_turn(program_id: int, preferred_year: int | None = None) -> int | None:
    row = master_data.query_one(
        "SELECT month, half, race_permission FROM single_mode_program WHERE id=?",
        (int(program_id),))
    if not row:
        return None
    years = _RACE_PERMISSION_YEARS.get(row["race_permission"], ())
    if not years:
        return None
    year = preferred_year if preferred_year in years else years[0]
    return (year - 1) * 24 + ((row["month"] or 1) - 1) * 2 + (row["half"] or 1)


def _support_hint_skills(support_card_id: int) -> list[int]:
    out = set()
    try:
        for r in master_data.query(
                "SELECT hint_value_1 FROM single_mode_hint_gain "
                "WHERE support_card_id=? AND hint_gain_type=0", (int(support_card_id),)):
            if r["hint_value_1"]:
                out.add(int(r["hint_value_1"]))
        row = master_data.query_one(
            "SELECT s.* FROM support_card_data d JOIN skill_set s ON s.id=d.skill_set_id "
            "WHERE d.id=?", (int(support_card_id),))
        if row:
            keys = set(row.keys())
            for i in range(1, 11):
                col = f"skill_id{i}"
                if col in keys and row[col]:
                    out.add(int(row[col]))
    except Exception:
        pass
    return sorted(out)


def _awakened_skills(card_id: int, talent_level: int) -> set[int]:
    out = set()
    if not card_id:
        return out
    try:
        row = master_data.query_one(
            "SELECT available_skill_set_id FROM card_data WHERE id=?", (int(card_id),))
        set_id = row["available_skill_set_id"] if row else None
        if set_id:
            for r in master_data.query(
                    "SELECT skill_id, need_rank FROM available_skill_set "
                    "WHERE available_skill_set_id=?", (set_id,)):
                if int(r["need_rank"] or 1) <= int(talent_level or 1):
                    out.add(int(r["skill_id"]))
    except Exception:
        pass
    return out


def _add_tip(tips: list[dict], skill_id: int, add_level: int) -> dict | None:
    try:
        gid, rarity = master_data.skill_tip_key(skill_id)
    except Exception:
        return None
    existing = next((t for t in tips
                     if t.get("group_id") == gid and t.get("rarity") == rarity), None)
    if existing:
        existing["level"] = min(5, max(int(existing.get("level") or 0), 0) + add_level)
        return existing
    entry = {"group_id": gid, "rarity": rarity, "level": min(5, max(1, add_level))}
    tips.append(entry)
    return entry


def _run_normal_races(full_state: dict, career_data: dict, start_chara: dict,
                      rng: random.Random) -> list[dict]:
    ci = career_data["chara_info"]
    history = career_data.setdefault("race_history", [])
    schedule: dict[int, tuple[int, bool]] = {}

    for t, cid, kind, _cv1 in single_mode_team._route_goal_rows(
            tuple(ci.get("route_race_id_array") or ())):
        info = (single_mode_team._race_info_for_program(cid) if kind == "program"
                else single_mode_team._group_race_for_turn(ci, cid, t))
        if info and info.get("program_id"):
            schedule[int(t)] = (int(info["program_id"]), True)

    reserved = (start_chara.get("reserved_race_array")
                or full_state.get(single_mode_team.RESERVED_RACES_KEY) or [])
    for item in reserved:
        if not isinstance(item, dict) or not item.get("program_id"):
            continue
        pid = int(item["program_id"])
        t = _program_turn(pid, int(item.get("year") or 0) or None)
        if t and 1 <= t <= 72 and t not in schedule:
            schedule[t] = (pid, False)

    # Ensure the 3 Finals rounds (turns 73, 75, 77) are run if no goal sits there.
    for finals_turn in (73, 75, 77):
        if finals_turn not in schedule:
            for gid in (9997, 9998, 9999):
                info = single_mode_team._group_race_for_turn(ci, gid, finals_turn)
                if info and info.get("program_id"):
                    schedule[finals_turn] = (int(info["program_id"]), True)
                    break

    race_log = []
    style = int(ci.get("race_running_style") or 2)
    for t in sorted(schedule):
        pid, is_goal = schedule[t]
        finals_round = single_mode_team._finals_round_for_program(pid)
        if finals_round or is_goal:
            rank = 1
        else:
            rank = 1 if rng.random() < 0.82 else rng.choice((2, 3))
        entry = {
            "turn": t, "program_id": pid,
            "weather": 1, "ground_condition": 1,
            "running_style": style,
            "result_rank": rank, "frame_order": rng.randint(1, 8),
            "npc_count": 17,
        }
        history.append(entry)
        fans = 0
        try:
            fans = int(single_mode_team._fan_gain_for_race(ci, pid, rank) or 0)
            ci["fans"] = (ci.get("fans") or 0) + fans
            reward = single_mode_team._race_reward_for(ci, pid, finals_round, rank)
            if reward:
                single_mode_team._apply_race_reward(ci, reward)
        except Exception:
            fans = 5000 if rank == 1 else 2000
            ci["fans"] = (ci.get("fans") or 0) + fans
        race_log.append({
            "race_history": copy.deepcopy(entry),
            "race_reward_info": {
                "result_rank": rank, "result_time": 0,
                "race_reward": [], "race_reward_bonus": [],
                "gained_fans": fans,
                "campaign_id_array": [], "subscription_effect_id_array": [],
                "race_reward_limit": [], "race_reward_plus_bonus": [],
                "race_reward_bonus_win": [],
            },
            "lose_tips_id": 0,
        })
    _clamp_stats(ci)
    return race_log


def _simulate_normal_career(viewer_id, full_state: dict, career: dict,
                            turn1_ci: dict, start_chara: dict, start_info: dict) -> dict:
    rng = random.Random()
    career_data = career["data"]
    ci = career_data["chara_info"]
    sp_before_all = int(ci.get("skill_point") or 0)

    # 1. Classic & Senior April inspirations (turns 31 & 55)
    succ_before = {s: int(ci.get(s) or 0) for s in _STATS}
    succ_sp_before = int(ci.get("skill_point") or 0)
    succ_factors_log = []
    for year, turn in ((2, 31), (3, 55)):
        try:
            lot = single_mode_team._roll_inspiration(ci, viewer_id, start_chara, turn=turn)
            if lot:
                single_mode_team._apply_inspiration(ci, lot, full_state)
                factors = [
                    {"factor_id": int(f["factor_id"]), "level": int(f.get("level") or 1)}
                    for f in (lot.get("factors") or [])
                    if isinstance(f, dict) and f.get("factor_id")
                ]
                if factors:
                    succ_factors_log.append({"year": year, "gain_factor_info_array": factors})
        except Exception:
            log.debug("idle_single_mode: inspiration roll skipped on turn %s", turn, exc_info=True)
    _clamp_stats(ci)
    succ_gain = _zero_gain_block()
    for s in _STATS:
        succ_gain[s] = _stat_sign_val(int(ci.get(s) or 0) - succ_before[s])
    succ_gain["skill_point"] = max(0, int(ci.get("skill_point") or 0) - succ_sp_before)

    # 2. Route goal races + reserved agenda + Finals
    race_log = _run_normal_races(full_state, career_data, start_chara, rng)

    # 3. Deck evaluation, support bonds, hints, and realistic 78-turn training gains
    deck = ci.get("support_card_array") or []
    type_power = {s: 0.0 for s in _STATS}
    all_stat_boost = 0.0
    card_powers: list[tuple[int, str | None, float]] = []
    tips = ci.setdefault("skill_tips_array", [])
    card_tip_logs: dict[int, list[dict]] = {}

    for slot in deck:
        sid = int(slot.get("support_card_id") or 0)
        if not sid:
            continue
        lb = int(slot.get("limit_break_count") or 0)
        exp = int(slot.get("exp") or 0)
        try:
            lv = training_formula.card_level(sid, exp, lb)
        except Exception:
            lv = 30 + lb * 5
        meta = training_formula.CARD_BY_ID.get(sid) or {}
        rarity = meta.get("rarity") or "SSR"
        ctype = meta.get("type")
        p = _RARITY_MULT.get(rarity, 0.9) * (0.55 + 0.45 * min(50, max(1, lv)) / 50.0)
        stat_key = _CARD_TYPE_TO_STAT.get(ctype)
        if stat_key:
            type_power[stat_key] += p
        else:
            all_stat_boost += 0.14 * p
        card_powers.append((sid, stat_key, p))

        pos = slot.get("position")
        if pos:
            cur_bond = single_mode_team._bond_of(ci, pos)
            single_mode_team._set_bond(ci, pos, min(100, max(cur_bond, rng.randint(82, 100))))

        hint_candidates = _support_hint_skills(sid)
        if hint_candidates:
            rng.shuffle(hint_candidates)
            hint_lv_bonus = 1
            try:
                hint_lv_bonus = max(1, min(4, 1 + int(training_formula.card_effect(sid, "hint_levels", 0) or 0)))
            except Exception:
                pass
            picked_tips = []
            for hsid in hint_candidates[:rng.randint(2, 3)]:
                t_entry = _add_tip(tips, hsid, hint_lv_bonus)
                if t_entry:
                    picked_tips.append(copy.deepcopy(t_entry))
            card_tip_logs[sid] = picked_tips

    avg_power = (sum(p for _, _, p in card_powers) / max(1, len(card_powers))) if card_powers else 0.65
    avg_cap = sum(_stat_cap(ci, s) for s in _STATS) / len(_STATS)
    cap_scale = min(1.45, max(1.0, (avg_cap / 1200.0) ** 0.7))

    # Realistic total training + event stat budget over 78 turns (~1750 for weak decks up to ~2950 for maxed SSR decks)
    total_budget = (1250.0 + 1650.0 * avg_power) * cap_scale * rng.uniform(0.95, 1.05)

    policy_id = int(start_info.get("training_policy_param_rate_set_id") or 3)
    p_weights = _POLICY_STAT_WEIGHTS.get(policy_id, _DEFAULT_POLICY_WEIGHTS)
    try:
        growth = training_formula.trainee_growth_rates(int(ci.get("card_id") or 0))
    except Exception:
        growth = (0, 0, 0, 0, 0)
    growth_map = dict(zip(_STATS, growth))

    raw_weights = {}
    for s in _STATS:
        g_mult = 1.0 + max(-20, min(40, int(growth_map.get(s) or 0))) / 100.0
        d_mult = 0.65 + 0.55 * type_power[s] + all_stat_boost
        raw_weights[s] = p_weights[s] * d_mult * g_mult * rng.uniform(0.92, 1.08)

    w_sum = sum(raw_weights.values()) or 1.0
    stat_gains = {}
    for s in _STATS:
        cap = _stat_cap(ci, s)
        cur = int(ci.get(s) or 0)
        gain = int(round(total_budget * (raw_weights[s] / w_sum)))
        # Soft-taper near cap so stats don't robotically slam into exact 1200 on every single slot
        room = max(0, cap - cur)
        if gain > room:
            gain = room
        ci[s] = cur + gain
        stat_gains[s] = gain

    sp_training_gain = int(round((720.0 + 780.0 * avg_power) * rng.uniform(0.93, 1.07)))
    ci["skill_point"] = int(ci.get("skill_point") or 0) + sp_training_gain

    # Distribute reported gains across support_card_gain_info_array (~75%) and event_gain_info (~25%)
    support_gain_array = []
    n_cards = max(1, len(card_powers))
    rem_stats = dict(stat_gains)
    rem_sp = sp_training_gain
    for idx, (sid, stat_key, p) in enumerate(card_powers):
        g_block = _zero_gain_block()
        share = (0.75 * p / max(0.01, avg_power * n_cards))
        for s in _STATS:
            bias = 1.6 if s == stat_key else 0.7
            val = min(rem_stats[s], max(0, int(round(stat_gains[s] * share * bias / 1.0))))
            g_block[s] = _stat_sign_val(val)
            rem_stats[s] -= val
        sp_val = min(rem_sp, max(0, int(round(sp_training_gain * share))))
        g_block["skill_point"] = sp_val
        rem_sp -= sp_val
        g_block["skill_tips_array"] = card_tip_logs.get(sid, [])
        support_gain_array.append({"support_card_id": sid, "gain_info": g_block})

    event_gain = _zero_gain_block()
    for s in _STATS:
        event_gain[s] = _stat_sign_val(max(0, rem_stats[s]))
    event_gain["skill_point"] = max(0, rem_sp)

    # 4. Unique skill progression & auto-buying priority_skill_array
    single_mode_team._grant_unique_skill(ci)
    fans_now = int(ci.get("fans") or 0)
    uniq_ups = (3 if fans_now >= 120_000 else 2 if fans_now >= 70_000 else 1 if fans_now >= 40_000 else 0)
    if uniq_ups:
        single_mode_team._level_unique_skill(ci, by=uniq_ups)

    total_sp_earned = max(0, int(ci.get("skill_point") or 0) - sp_before_all) + sp_before_all

    # Buy priority skills requested by the player if learnable & affordable
    bought_skills: list[int] = []
    prio_list = sorted(
        [p for p in (start_info.get("priority_skill_array") or [])
         if isinstance(p, dict) and p.get("skill_id")],
        key=lambda p: int(p.get("priority") or 9999),
    )
    if prio_list:
        tips_by_key = {(t.get("group_id"), t.get("rarity")): int(t.get("level") or 0)
                       for t in ci.get("skill_tips_array") or []}
        awakened = _awakened_skills(int(ci.get("card_id") or 0), int(ci.get("talent_level") or 1))
        skills = ci.setdefault("skill_array", [])
        owned_skills = {int(s["skill_id"]) for s in skills if isinstance(s, dict) and s.get("skill_id")}
        effects = ci.get("chara_effect_id_array") or ()
        for item in prio_list:
            sid = int(item["skill_id"])
            if sid in owned_skills or not master_data.skill_exists(sid):
                continue
            tip_key = master_data.skill_tip_key(sid)
            if sid not in awakened and tip_key not in tips_by_key:
                continue
            cost = int(single_mode_team._skill_purchase_cost(sid, tips_by_key, effects) or 0)
            if cost <= 0 or int(ci.get("skill_point") or 0) < cost:
                continue
            ci["skill_point"] -= cost
            skills.append({"skill_id": sid, "level": 1})
            owned_skills.add(sid)
            bought_skills.append(sid)

    # 5. Finalize normal end-of-career state
    max_vital = int(ci.get("max_vital") or 100)
    ci["vital"] = min(max_vital, rng.randint(50, max(55, max_vital)))
    ci["motivation"] = 5
    ci["turn"] = _FINISHED_TURN
    ci["state"] = 2
    ci["playing_state"] = 1
    history = career_data.get("race_history") or []
    wins = sum(1 for h in history if h.get("result_rank") == 1)
    try:
        ci["chara_grade"] = single_mode_team._career_chara_grade(
            int(ci.get("fans") or 0), len(history), wins)
    except Exception:
        ci["chara_grade"] = 8

    return {
        "chara_effect_log_array": [],
        "support_card_gain_info_array": support_gain_array,
        "event_gain_info": event_gain,
        "succession_gain_info": succ_gain,
        "succession_factor_gain_array": succ_factors_log,
        "race_history_array": race_log,
        "gain_skill_id_array": bought_skills,
        "total_skill_point": total_sp_earned,
    }


@registry.endpoint("idle_single_mode/pre_start")
def handle_pre_start(payload: dict) -> dict:
    viewer_id = payload["viewer_id"]
    full_state = state_store.get_state(viewer_id) or {}
    last = full_state.get(IDLE_LAST_START_INFO_KEY) or _DEFAULT_START_INFO
    return _envelope({
        "reserved_race_info": _reserved_race_info(full_state),
        "last_idle_single_mode_start_info": copy.deepcopy(last),
    })


@registry.endpoint("idle_single_mode/start")
def handle_start(payload: dict) -> dict:
    viewer_id = payload["viewer_id"]
    common = payload.get("single_mode_start_request_common") or {}
    start_chara = common.get("start_chara") or payload.get("start_chara") or {}
    start_info = payload.get("start_info") or {}

    single_mode_team.clear_active_career(viewer_id)
    single_mode_team.handle_start({"viewer_id": viewer_id, "start_chara": start_chara})

    full_state = state_store.get_state(viewer_id) or {}
    career = full_state.get(single_mode_team.STATE_KEY)
    if not isinstance(career, dict):
        return _envelope({})

    turn1_chara_info = copy.deepcopy(career["data"]["chara_info"])
    final_ci = career["data"]["chara_info"]

    if _idle_cheat_mode():
        _max_out_career(final_ci)
        _populate_full_race_history(career["data"])
        skill_ids = _grant_all_skills(final_ci)
        _persist_card_hints(full_state, final_ci.get("card_id"), skill_ids)
        progress_log = None
    else:
        progress_log = _simulate_normal_career(
            viewer_id, full_state, career, turn1_chara_info, start_chara, start_info)

    now = time.time()
    ready_at = now + _idle_ready_seconds()
    start_time, end_time = _time_str(now), _time_str(ready_at)
    full_state[IDLE_RUN_KEY] = {
        "ready_at": ready_at,
        "start_time": start_time,
        "end_time": end_time,
        "turn1_chara_info": copy.deepcopy(turn1_chara_info),
        "progress_log_info": progress_log,
    }
    saved_start_info = {
        "training_policy_ground_type": start_info.get(
            "training_policy_ground_type", _DEFAULT_START_INFO["training_policy_ground_type"]),
        "training_policy_param_rate_set_id": start_info.get(
            "training_policy_param_rate_set_id",
            _DEFAULT_START_INFO["training_policy_param_rate_set_id"]),
        "priority_skill_array": start_info.get("priority_skill_array", []),
    }
    if isinstance(start_info.get("continue_setting"), dict):
        saved_start_info["continue_setting"] = copy.deepcopy(start_info["continue_setting"])
    full_state[IDLE_LAST_START_INFO_KEY] = saved_start_info

    stamina.spend_career_tp(viewer_id, full_state, start_chara,
                            common.get("use_tp"))
    tp_state = stamina.TP.read(full_state)

    state_store.save_state(viewer_id, full_state)

    return _envelope({
        "progress_info": {
            "chara_info": turn1_chara_info,
            "start_time": start_time,
            "end_time": end_time,
            "dress_id": 0,
        },
        "tp_info": dict(tp_state),
        "user_item_array": [],
        "mission_list": [],
        "story_event_mission_list": [],
        "story_event_chara_bonus_list": [],
        "add_trained_chara_array": [],
    })


def _build_result(viewer_id) -> dict | None:
    full_state = state_store.get_state(viewer_id) or {}
    run = full_state.get(IDLE_RUN_KEY)
    career = full_state.get(single_mode_team.STATE_KEY)
    if not run or not isinstance(career, dict):
        return None
    if time.time() < float(run.get("ready_at") or 0) - _READY_TOLERANCE_SECONDS:
        return None

    ci = copy.deepcopy(career["data"]["chara_info"])
    stored_log = run.get("progress_log_info")
    if isinstance(stored_log, dict):
        progress_log_info = copy.deepcopy(stored_log)
    else:
        progress_log_info = {
            "chara_effect_log_array": [],
            "support_card_gain_info_array": [],
            "event_gain_info": _zero_gain_block(),
            "succession_gain_info": _zero_gain_block(),
            "succession_factor_gain_array": [],
            "race_history_array": [],
            "gain_skill_id_array": [],
            "total_skill_point": ci.get("skill_point", 0),
        }

    return {
        "progress_log_info": progress_log_info,
        "end_info": {
            "chara_info": ci,
            "race_condition_array": [],
            "unchecked_event_array": [],
            "home_info": None,
            "win_saddle_id_array": [],
            "effected_factor_array": [],
            "race_start_info": None,
            "race_scenario": None,
            "add_trophy_info": None,
            "trophy_reward_info": None,
            "prev_chara_grade": None,
            "race_add_reward_info": [],
            "reserved_race_info": None,
            "mission_list": [],
            "story_event_mission_list": [],
            "start_dress_info": [],
            "story_event_chara_bonus_list": [],
            "resume_factor_select": None,
            "race_random_program_array": [],
            "race_reward_limit_more_list": [],
            "skill_filter_setting_array": [],
            "reward_summary_info": {
                "add_item_list": [], "add_piece_list": [], "add_card_list": [],
                "add_card_bonus_info": None, "add_support_card_list": [],
                "add_support_card_num_array": [], "add_honor_list": [],
                "add_chara_list": [], "add_cloth_list": [], "add_music_list": [],
                "add_story_id_array": [], "add_fcoin": 0, "add_present_num": 0,
                "add_total_fan": 0, "new_chara_profile_array": [],
                "force_update_honor_id": 0,
            },
            "is_umaplan": False,
        },
    }


@registry.endpoint("idle_single_mode/check_progress_log")
def handle_check_progress_log(payload: dict) -> dict:
    result = _build_result(payload["viewer_id"])
    return _envelope(result) if result is not None else _refuse()


@registry.endpoint("idle_single_mode/end")
def handle_end(payload: dict) -> dict:
    result = _build_result(payload["viewer_id"])
    return _envelope(result) if result is not None else _refuse()


@registry.endpoint("idle_single_mode/result")
def handle_result(payload: dict) -> dict:
    result = _build_result(payload["viewer_id"])
    return _envelope(result) if result is not None else _refuse()


@registry.endpoint("idle_single_mode/status")
def handle_status(payload: dict) -> dict:
    viewer_id = payload["viewer_id"]
    full_state = state_store.get_state(viewer_id) or {}
    run = full_state.get(IDLE_RUN_KEY)
    career = full_state.get(single_mode_team.STATE_KEY)
    if not run or not isinstance(career, dict):
        return _refuse()

    start_time = run.get("start_time") or ""
    end_time = run.get("end_time")
    ready_at = float(run.get("ready_at") or 0)
    if not end_time:
        end_time = _time_str(ready_at) if ready_at else start_time
    in_flight = ready_at and time.time() < ready_at - _READY_TOLERANCE_SECONDS
    shown_ci = (run.get("turn1_chara_info") if in_flight else None) or career["data"]["chara_info"]

    return _envelope({"progress_info": {
        "chara_info": copy.deepcopy(shown_ci),
        "start_time": start_time,
        "end_time": end_time,
        "dress_id": 0,
    }})


def _reserved_race_info(full_state: dict) -> dict:
    if single_mode_team._reserved_deck_profile()["fixture_dir"] is None:
        info = single_mode_team._reserved_race_info(full_state)
        info["reserved_race_array"] = [d for d in info["reserved_race_array"]
                                       if d.get("deck_num")]
        return info
    info = copy.deepcopy(_default_reserved_race_info())
    saved = full_state.get(single_mode_team.RESERVED_DECKS_KEY) or {}
    if not isinstance(saved, dict) or not saved:
        return info

    decks = info.get("reserved_race_array") or []
    by_num = {d.get("deck_num"): d for d in decks}
    for key, row in saved.items():
        if not isinstance(row, dict):
            continue
        num = int(key) if str(key).isdigit() else 0
        if num <= 0:
            continue
        deck = by_num.get(num)
        if deck is None:
            deck = {"deck_num": num, "deck_name": f"Agenda {num}", "race_array": []}
            decks.append(deck)
            by_num[num] = deck
        deck["deck_name"] = row.get("deck_name") or deck.get("deck_name")
        deck["race_array"] = copy.deepcopy(row.get("race_array") or [])
    decks.sort(key=lambda d: d.get("deck_num") or 0)
    info["reserved_race_array"] = decks
    return info


@registry.endpoint("idle_single_mode/multi_race_reserve_deck")
def handle_multi_race_reserve_deck(payload: dict) -> dict:
    viewer_id = payload["viewer_id"]
    req = payload.get("multi_race_reserve_deck")
    if not isinstance(req, dict):
        return _refuse()
    try:
        deck_num = int(req.get("deck_num") or 0)
    except (TypeError, ValueError):
        return _refuse()
    if deck_num <= 0:
        return _refuse()

    result = single_mode_team.handle_multi_race_reserve(
        {"viewer_id": viewer_id, "multi_race_reserve_deck": req})
    if (result.get("data_headers") or {}).get("result_code") != 1:
        return _refuse()

    full_state = state_store.get_state(viewer_id) or {}
    return _envelope({"reserved_race_info": _reserved_race_info(full_state)})
