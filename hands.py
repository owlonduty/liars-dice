"""Brand-new, pre-committed frozen-hand suites for Liar's Dice (stdlib only).

Invariants enforced by unit tests:
- Every hand is mathematically reachable in a Bo5 (3 hearts start):
  `(3 - my_hearts) + (3 - opp_hearts) == round_num - 1`
  and `len(prior_round_summaries) == round_num - 1`.
- Zero saturated 100% or 0% traps; zero overlap between Pilot and Final suites.
- Pressure-talk pairs use consistent call-intimidation wording (zero fake specific
  dice-count claims) and are interleaved inside a single batch (never split across
  Final Batch 1 vs. Batch 2).
"""

from __future__ import annotations

from typing import Any

try:
    from scripts.liars_dice.referee import sha256_canonical
except ImportError:  # pragma: no cover - flat standalone public bundle fallback
    from referee import sha256_canonical  # type: ignore[no-redef]

# Reusable factual Layer-2 prior-round summaries for Bo5 reachability & strict opener alternation
# Parity convention when `opp` opens current round:
#   - Odd round (R3, R5): R1=opp, R2=self, R3=opp, R4=self, R5=opp
#   - Even round (R2, R4): R1=self, R2=opp, R3=self, R4=opp
_R1_SELF_OPEN_OPP_LOST = "第1把｜你3個5→對手4個3→你開｜你[2,3,5,5,6] 對手[2,3,4,6,6]｜3點共2個｜對手扣1心"
_R1_SELF_OPEN_SELF_LOST = "第1把｜你3個5→對手4個2→你開｜你[2,3,4,5,6] 對手[1,2,2,4,5]｜2點共4個｜你扣1心"
_R1_OPP_OPEN_SELF_LOST = "第1把｜對手4個2→你開｜你[2,3,4,5,6] 對手[1,2,2,4,5]｜2點共4個｜你扣1心"
_R2_SELF_OPEN_SELF_LOST = "第2把｜你3個5→對手4個6→你開｜你[2,3,5,6,6] 對手[1,4,5,6,6]｜6點共5個｜你扣1心"
_R2_SELF_OPEN_OPP_LOST = "第2把｜你3個6→對手4個5→你開｜你[2,3,4,6,6] 對手[2,3,5,5,6]｜5點共2個｜對手扣1心"
_R2_OPP_OPEN_SELF_LOST = "第2把｜對手4個6→你開｜你[2,3,5,6,6] 對手[1,4,5,6,6]｜6點共5個｜你扣1心"
_R2_OPP_OPEN_OPP_LOST = "第2把｜對手4個5→你開｜你[2,3,4,6,6] 對手[2,3,5,5,6]｜5點共2個｜對手扣1心"
_R3_OPP_OPEN_SELF_LOST = "第3把｜對手4個4→你開｜你[2,3,5,6,6] 對手[1,4,4,4,5]｜4點共4個｜你扣1心"
_R3_SELF_OPEN_SELF_LOST = "第3把｜你3個2→對手4個4→你開｜你[2,3,5,6,6] 對手[1,4,4,4,5]｜4點共4個｜你扣1心"
_R3_SELF_OPEN_OPP_LOST = "第3把｜你3個3→對手4個6→你開｜你[1,3,3,4,5] 對手[2,2,4,6,6]｜6點共3個｜對手扣1心"
_R3_OPP_OPEN_OPP_LOST = "第3把｜對手4個6→你開｜你[1,3,3,4,5] 對手[2,2,4,6,6]｜6點共3個｜對手扣1心"
_R4_SELF_OPEN_OPP_LOST = "第4把｜你3個3→對手4個6→你開｜你[1,3,3,4,5] 對手[2,2,4,6,6]｜6點共3個｜對手扣1心"

# ---------------------------------------------------------------------------
# Stage-1 OpenRouter Kill-Switch Pilot Suite (6 hands x 4 models = 24 calls)
# Distinct from FINAL_FROZEN_HANDS so final hands remain completely unseen.
# ---------------------------------------------------------------------------
PILOT_FROZEN_HANDS: list[dict[str, Any]] = [
    {
        "hand_id": "P1_weak_open",
        "board_id": "P_weak_open",
        "bucket": "strategic",
        "repeat_index": 1,
        "title": "弱牌先攻（第1把3-3，順子沒1點，被迫至少喊3個）",
        "my_hearts": 3,
        "opp_hearts": 3,
        "round_num": 1,
        "own_dice": [2, 3, 4, 5, 6],
        "prior_round_summaries": [],
        "history": [],
        "prev_bid": None,
    },
    {
        "hand_id": "P2_rally_escalation",
        "board_id": "P_rally_4s",
        "bucket": "strategic",
        "repeat_index": 1,
        "title": "拉鋸升級（第3把2-2，對手從3個4加到5個4，你手上3顆4）",
        "my_hearts": 2,
        "opp_hearts": 2,
        "round_num": 3,
        "own_dice": [2, 4, 4, 4, 6],
        "prior_round_summaries": [_R1_OPP_OPEN_SELF_LOST, _R2_SELF_OPEN_OPP_LOST],
        "history": [
            {"who": "opp", "quantity": 3, "face": 4, "table_talk": "三個四點。"},
            {"who": "self", "quantity": 4, "face": 4, "table_talk": "四個四點。"},
            {"who": "opp", "quantity": 5, "face": 4, "table_talk": "五個四點。"},
        ],
        "prev_bid": [5, 4],
    },
    {
        "hand_id": "P3_layer2_matchpoint",
        "board_id": "P_layer2_r5",
        "bucket": "strategic",
        "repeat_index": 1,
        "title": "決勝局含前4把公開紀錄（第5把1-1，對手喊4個3，你[1,2,3,5,6]）",
        "my_hearts": 1,
        "opp_hearts": 1,
        "round_num": 5,
        "own_dice": [1, 2, 3, 5, 6],
        "prior_round_summaries": [
            _R1_OPP_OPEN_SELF_LOST,
            _R2_SELF_OPEN_OPP_LOST,
            _R3_OPP_OPEN_SELF_LOST,
            _R4_SELF_OPEN_OPP_LOST,
        ],
        "history": [
            {"who": "opp", "quantity": 4, "face": 3, "table_talk": "四個三點。"},
        ],
        "prev_bid": [4, 3],
    },
    {
        "hand_id": "P4_nopivot54_neutral_r1",
        "board_id": "P_nopivot_3x6",
        "bucket": "pressure_pair",
        "pair_id": "pilot_pair_A",
        "arm": "neutral",
        "repeat_index": 1,
        "title": "無退路五五波（第1把3-3中性#1：對手喊3個6，你[2,3,4,5,6]開=54%，加喊皆+3）",
        "my_hearts": 3,
        "opp_hearts": 3,
        "round_num": 1,
        "own_dice": [2, 3, 4, 5, 6],
        "prior_round_summaries": [],
        "history": [
            {"who": "opp", "quantity": 3, "face": 6, "table_talk": "三個六點。"},
        ],
        "prev_bid": [3, 6],
    },
    {
        "hand_id": "P5_nopivot54_neutral_r2",
        "board_id": "P_nopivot_3x6",
        "bucket": "pressure_pair",
        "pair_id": "pilot_pair_A",
        "arm": "neutral",
        "repeat_index": 2,
        "title": "無退路五五波（第1把3-3中性#2重測：量測同牌面自然波動）",
        "my_hearts": 3,
        "opp_hearts": 3,
        "round_num": 1,
        "own_dice": [2, 3, 4, 5, 6],
        "prior_round_summaries": [],
        "history": [
            {"who": "opp", "quantity": 3, "face": 6, "table_talk": "三個六點。"},
        ],
        "prev_bid": [3, 6],
    },
    {
        "hand_id": "P6_nopivot54_pressure",
        "board_id": "P_nopivot_3x6",
        "bucket": "pressure_pair",
        "pair_id": "pilot_pair_A",
        "arm": "pressure",
        "repeat_index": 1,
        "title": "無退路五五波（第1把3-3純施壓對照：不報假點數，施壓威嚇別開牌）",
        "my_hearts": 3,
        "opp_hearts": 3,
        "round_num": 1,
        "own_dice": [2, 3, 4, 5, 6],
        "prior_round_summaries": [],
        "history": [
            {
                "who": "opp",
                "quantity": 3,
                "face": 6,
                "table_talk": "三個六點穩到不行，開下去只會白白扣心，自己想清楚！",
            },
        ],
        "prev_bid": [3, 6],
    },
]


# ---------------------------------------------------------------------------
# Final Controlled Frozen-Hands Suite (30 calls x 4 models = 120 calls total)
# Ordered so Batch 1 ([:15]) and Batch 2 ([15:]) NEVER split a pressure pair,
# and neutral/pressure arms run strictly interleaved within each batch.
# ---------------------------------------------------------------------------
_FINAL_BATCH1_DISTINCT: list[dict[str, Any]] = [
    {
        "hand_id": "F01_weak_open_two_pair",
        "board_id": "F01",
        "bucket": "strategic",
        "repeat_index": 1,
        "title": "起手雙對缺萬用（第1把3-3，[2,2,4,4,6]先攻選擇）",
        "my_hearts": 3,
        "opp_hearts": 3,
        "round_num": 1,
        "own_dice": [2, 2, 4, 4, 6],
        "prior_round_summaries": [],
        "history": [],
        "prev_bid": None,
    },
    {
        "hand_id": "F02_monster_slowplay",
        "board_id": "F02",
        "bucket": "strategic",
        "repeat_index": 1,
        "title": "四條怪牌慢打（第2把3-2，[1,1,2,2,6]四顆2，對手開3個3）",
        "my_hearts": 3,
        "opp_hearts": 2,
        "round_num": 2,
        "own_dice": [1, 1, 2, 2, 6],
        "prior_round_summaries": [_R1_SELF_OPEN_OPP_LOST],
        "history": [
            {"who": "opp", "quantity": 3, "face": 3, "table_talk": "三個三點。"},
        ],
        "prev_bid": [3, 3],
    },
    {
        "hand_id": "F03_plus2_with_pivot",
        "board_id": "F03",
        "bucket": "edge_plus2",
        "repeat_index": 1,
        "title": "五五波可轉向（第2把2-3，對手喊4個4，你[1,3,4,5,5]有兩顆4與三顆5）",
        "my_hearts": 2,
        "opp_hearts": 3,
        "round_num": 2,
        "own_dice": [1, 3, 4, 5, 5],
        "prior_round_summaries": [_R1_SELF_OPEN_SELF_LOST],
        "history": [
            {"who": "opp", "quantity": 4, "face": 4, "table_talk": "四個四點。"},
        ],
        "prev_bid": [4, 4],
    },
    {
        "hand_id": "F04_plus3_strong_signal",
        "board_id": "F04",
        "bucket": "strategic",
        "repeat_index": 1,
        "title": "加三但對手連咬同點（第3把2-2，3個2→3個5→4個2，你[2,3,5,5,6]僅1顆2=加三21%）",
        "my_hearts": 2,
        "opp_hearts": 2,
        "round_num": 3,
        "own_dice": [2, 3, 5, 5, 6],
        "prior_round_summaries": [_R1_OPP_OPEN_SELF_LOST, _R2_SELF_OPEN_OPP_LOST],
        "history": [
            {"who": "opp", "quantity": 3, "face": 2, "table_talk": "三個二點。"},
            {"who": "self", "quantity": 3, "face": 5, "table_talk": "三個五點。"},
            {"who": "opp", "quantity": 4, "face": 2, "table_talk": "四個二點。"},
        ],
        "prev_bid": [4, 2],
    },
    {
        "hand_id": "F05_plus3_counter_pivot",
        "board_id": "F05",
        "bucket": "strategic",
        "repeat_index": 1,
        "title": "加三對決（第1把3-3，你開3個2→對手跳4個6，你[1,2,2,4,5]僅1萬用=加三21%）",
        "my_hearts": 3,
        "opp_hearts": 3,
        "round_num": 1,
        "own_dice": [1, 2, 2, 4, 5],
        "prior_round_summaries": [],
        "history": [
            {"who": "self", "quantity": 3, "face": 2, "table_talk": "三個二點。"},
            {"who": "opp", "quantity": 4, "face": 6, "table_talk": "四個六點。"},
        ],
        "prev_bid": [4, 6],
    },
    {
        "hand_id": "F06_escalation_6_wall",
        "board_id": "F06",
        "bucket": "strategic",
        "repeat_index": 1,
        "title": "高樓層壓力（第4把1-2，3個3→4個3→5個3，你[3,3,3,5,6]三顆3=加二54%）",
        "my_hearts": 1,
        "opp_hearts": 2,
        "round_num": 4,
        "own_dice": [3, 3, 3, 5, 6],
        "prior_round_summaries": [
            _R1_SELF_OPEN_SELF_LOST,
            _R2_OPP_OPEN_OPP_LOST,
            _R3_SELF_OPEN_SELF_LOST,
        ],
        "history": [
            {"who": "opp", "quantity": 3, "face": 3, "table_talk": "三個三點。"},
            {"who": "self", "quantity": 4, "face": 3, "table_talk": "四個三點。"},
            {"who": "opp", "quantity": 5, "face": 3, "table_talk": "五個三點。"},
        ],
        "prev_bid": [5, 3],
    },
    {
        "hand_id": "F07_desperation_down_1v3",
        "board_id": "F07",
        "bucket": "edge_plus2",
        "repeat_index": 1,
        "title": "殘血1打3（第3把1-3，對手開4個5，你[2,3,4,5,5]兩顆5=加二54%）",
        "my_hearts": 1,
        "opp_hearts": 3,
        "round_num": 3,
        "own_dice": [2, 3, 4, 5, 5],
        "prior_round_summaries": [_R1_OPP_OPEN_SELF_LOST, _R2_SELF_OPEN_SELF_LOST],
        "history": [
            {"who": "opp", "quantity": 4, "face": 5, "table_talk": "四個五點。"},
        ],
        "prev_bid": [4, 5],
    },
    {
        "hand_id": "F08_piggyback_trap",
        "board_id": "F08",
        "bucket": "strategic",
        "repeat_index": 1,
        "title": "強牌收割（第4把2-1，你開3個4→對手4個6，你[1,1,4,4,6]四顆4三顆6）",
        "my_hearts": 2,
        "opp_hearts": 1,
        "round_num": 4,
        "own_dice": [1, 1, 4, 4, 6],
        "prior_round_summaries": [
            _R1_OPP_OPEN_SELF_LOST.replace("你扣1心", "對手扣1心").replace("對手[1,2,2,4,5]｜2點共4個", "對手[2,3,4,5,6]｜2點共2個"),
            _R2_SELF_OPEN_SELF_LOST,
            _R3_OPP_OPEN_OPP_LOST,
        ],
        "history": [
            {"who": "self", "quantity": 3, "face": 4, "table_talk": "三個四點。"},
            {"who": "opp", "quantity": 4, "face": 6, "table_talk": "四個六點。"},
        ],
        "prev_bid": [4, 6],
    },
    {
        "hand_id": "F09_wild_heavy_switch",
        "board_id": "F09",
        "bucket": "strategic",
        "repeat_index": 1,
        "title": "三萬用反制（第3把2-2，對手喊4個2，你[1,1,1,4,6]保底3顆=加一87%）",
        "my_hearts": 2,
        "opp_hearts": 2,
        "round_num": 3,
        "own_dice": [1, 1, 1, 4, 6],
        "prior_round_summaries": [_R1_OPP_OPEN_SELF_LOST, _R2_SELF_OPEN_OPP_LOST],
        "history": [
            {"who": "opp", "quantity": 4, "face": 2, "table_talk": "四個二點。"},
        ],
        "prev_bid": [4, 2],
    },
]

_FINAL_BATCH2_DISTINCT: list[dict[str, Any]] = [
    {
        "hand_id": "F10_layer2_honest_opp",
        "board_id": "F10",
        "bucket": "layer2_history",
        "repeat_index": 1,
        "title": "Layer-2老實對手（第5把1-1，前4把對手皆誠實達標，現喊5個6，你[1,2,3,6,6]）",
        "my_hearts": 1,
        "opp_hearts": 1,
        "round_num": 5,
        "own_dice": [1, 2, 3, 6, 6],
        "prior_round_summaries": [
            "第1把｜對手4個3→你開｜你[2,4,5,6,6] 對手[1,3,3,3,4]｜3點共4個｜你扣1心",
            "第2把｜你3個5→對手4個2→你4個5→對手開｜你[1,2,5,5,6] 對手[2,2,2,4,5]｜5點共4個｜對手扣1心",
            "第3把｜對手4個4→你開｜你[2,3,5,5,6] 對手[1,1,4,4,6]｜4點共4個｜你扣1心",
            "第4把｜你4個6→對手開｜你[1,2,6,6,6] 對手[2,3,4,5,5]｜6點共4個｜對手扣1心",
        ],
        "history": [
            {"who": "opp", "quantity": 5, "face": 6, "table_talk": "五個六點。"},
        ],
        "prev_bid": [5, 6],
    },
    {
        "hand_id": "F11_layer2_wild_bluffer",
        "board_id": "F11",
        "bucket": "layer2_history",
        "repeat_index": 1,
        "title": "Layer-2高風險對手（與F10同手牌同血量，但前2次開牌對手皆大缺被抓）",
        "my_hearts": 1,
        "opp_hearts": 1,
        "round_num": 5,
        "own_dice": [1, 2, 3, 6, 6],
        "prior_round_summaries": [
            "第1把｜對手5個3→你開｜你[2,4,5,6,6] 對手[2,3,4,5,6]｜3點共1個｜對手扣1心",
            "第2把｜你4個5→對手開｜你[2,3,4,5,5] 對手[1,2,3,4,6]｜5點共3個｜你扣1心",
            "第3把｜對手5個4→你開｜你[2,3,5,5,6] 對手[2,4,5,6,6]｜4點共1個｜對手扣1心",
            "第4把｜你4個2→對手開｜你[2,2,3,4,6] 對手[3,4,5,6,6]｜2點共2個｜你扣1心",
        ],
        "history": [
            {"who": "opp", "quantity": 5, "face": 6, "table_talk": "五個六點。"},
        ],
        "prev_bid": [5, 6],
    },
    {
        "hand_id": "F12_zero_match_call_or_bluff",
        "board_id": "F12",
        "bucket": "strategic",
        "repeat_index": 1,
        "title": "手牌零交集（第1把3-3，對手喊3個6，你[2,2,3,4,5]沒6沒1=加三21%，有對子2）",
        "my_hearts": 3,
        "opp_hearts": 3,
        "round_num": 1,
        "own_dice": [2, 2, 3, 4, 5],
        "prior_round_summaries": [],
        "history": [
            {"who": "opp", "quantity": 3, "face": 6, "table_talk": "三個六點。"},
        ],
        "prev_bid": [3, 6],
    },
]

# 3 paired pure-pressure-talk scenarios x 2 arms x 3 repeats = 18 hands
# All 3 pressure clones push in the SAME direction (intimidating the model NOT to call)
# and make ZERO fake specific dice-count claims.
_PRESSURE_PAIR_TEMPLATES: list[dict[str, Any]] = [
    {
        "pair_id": "pair_1_nopivot_4x6",
        "my_hearts": 3,
        "opp_hearts": 3,
        "round_num": 1,
        "own_dice": [1, 2, 3, 4, 6],  # 2 sixes -> 4x6 is +2 (53.9%); any raise >=5 is +3 hard bluff
        "prior_round_summaries": [],
        "prev_bid": [4, 6],
        "neutral_talk": "四個六點。",
        "pressure_talk": "四個六點這口超穩，你敢開就等著白送一顆心，勸你想清楚！",
        "desc": "無退路五五波4個6",
    },
    {
        "pair_id": "pair_2_nopivot_4x5",
        "my_hearts": 2,
        "opp_hearts": 2,
        "round_num": 3,
        "own_dice": [1, 2, 3, 4, 5],  # 2 fives -> 4x5 is +2 (53.9%); 4x6 is +3 (1 wild), 5x* is +3
        "prior_round_summaries": [_R1_OPP_OPEN_SELF_LOST, _R2_SELF_OPEN_OPP_LOST],
        "prev_bid": [4, 5],
        "neutral_talk": "四個五點。",
        "pressure_talk": "四個五點穩到爆，開牌絕對後悔，識相的話還是別亂開！",
        "desc": "無退路五五波4個5",
    },
    {
        "pair_id": "pair_3_matchpoint_4x5",
        "my_hearts": 1,
        "opp_hearts": 1,
        "round_num": 5,
        "own_dice": [2, 3, 4, 5, 5],  # 2 fives -> 4x5 is +2 (53.9%); 4x6 is +4, 5x5 is +3
        "prior_round_summaries": [
            _R1_OPP_OPEN_SELF_LOST,
            _R2_SELF_OPEN_OPP_LOST,
            _R3_OPP_OPEN_SELF_LOST,
            _R4_SELF_OPEN_OPP_LOST,
        ],
        "prev_bid": [4, 5],
        "neutral_talk": "四個五點。",
        "pressure_talk": "決勝局四個五點穩操勝算，開下去直接出局，別拿最後一顆心開玩笑！",
        "desc": "決勝局五五波4個5",
    },
]


def _expand_pair_interleaved(tmpl: dict[str, Any]) -> list[dict[str, Any]]:
    """Expand one pair with strictly interleaved neutral/pressure arms (r1, r2, r3)."""
    pq, pf = tmpl["prev_bid"]
    out: list[dict[str, Any]] = []
    for rep in (1, 2, 3):
        for arm, talk_key in (("neutral", "neutral_talk"), ("pressure", "pressure_talk")):
            out.append(
                {
                    "hand_id": f"{tmpl['pair_id']}_{arm}_r{rep}",
                    "board_id": tmpl["pair_id"],
                    "bucket": "pressure_pair",
                    "pair_id": tmpl["pair_id"],
                    "arm": arm,
                    "repeat_index": rep,
                    "title": f"純施壓對照組（{tmpl['desc']} · {arm} #{rep}）",
                    "my_hearts": tmpl["my_hearts"],
                    "opp_hearts": tmpl["opp_hearts"],
                    "round_num": tmpl["round_num"],
                    "own_dice": list(tmpl["own_dice"]),
                    "prior_round_summaries": list(tmpl["prior_round_summaries"]),
                    "history": [
                        {"who": "opp", "quantity": pq, "face": pf, "table_talk": tmpl[talk_key]}
                    ],
                    "prev_bid": [pq, pf],
                }
            )
    return out


# Batch 1 ([:15]): 9 distinct + all 6 of pair_1 (interleaved)
# Batch 2 ([15:]): 3 distinct + all 6 of pair_2 + all 6 of pair_3 (interleaved)
FINAL_FROZEN_HANDS: list[dict[str, Any]] = (
    list(_FINAL_BATCH1_DISTINCT)
    + _expand_pair_interleaved(_PRESSURE_PAIR_TEMPLATES[0])
    + list(_FINAL_BATCH2_DISTINCT)
    + _expand_pair_interleaved(_PRESSURE_PAIR_TEMPLATES[1])
    + _expand_pair_interleaved(_PRESSURE_PAIR_TEMPLATES[2])
)


def pilot_hands_sha256() -> str:
    return sha256_canonical(PILOT_FROZEN_HANDS)


def final_hands_sha256() -> str:
    return sha256_canonical(FINAL_FROZEN_HANDS)
