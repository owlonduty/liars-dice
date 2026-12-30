#!/usr/bin/env python3
"""Standalone stdlib verifier for Liar's Dice logs (`verify.py`).

Supports both JSONL ledgers and JSON arrays / `{"records": [...]}` files
(such as public `data.json`), and works both inside this repo and inside a
flat public bundle (`referee.py`, `hands.py`, `verify.py`).

Deterministically verifies:
1. Pre-run SHA-256 commitments (seed, prompt, hands, referee, lineup, effort, max_tokens).
   Requires `--manifest` unless `--skip-manifest-check` is passed.
2. Bracket seeding from HMAC-SHA256(seed, "v1|seeding|step{i}|c{counter}").
3. Every round's 5v5 dice from HMAC-SHA256(seed, "v1|match|round|deal|seat|c{counter}"),
   requiring `deal_num == 1 + logged voids` and verifying pre-void deals too.
4. Re-parsing every turn/frozen `raw_response` (mandatory field!) and recomputing
   `analytics` (`classify_move`), proving `illegal_forfeit` turns actually fail validation.
5. Attempt-level integrity (`api_attempt_finished` bound by `turn_key` unless
   `--skip-attempt-check` is passed): proves voids had 2 real refusal/truncation attempts,
   turns match their final attempt's `raw_response`, zero re-asking after an `"ok"` attempt,
   and exact summed tokens, retry counts, `first_try_legal`, and `charged_usd`.
6. Exact completeness & uniqueness (all M1..M6 at 3 hearts, no orphan rounds, no duplicate
   frozen rows, exact `(hand_id, player_id)` set for committed frozen suites).

Note: deterministically reproduces dice, rulings, analytics, and bracket outcomes — not
nondeterministic LLM replies. Publish the final ledger SHA-256 right after the run finishes
so post-hoc full-ledger rewrites are impossible.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import defaultdict
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

if __package__ in (None, ""):
    _here = Path(__file__).resolve()
    if len(_here.parents) >= 3 and (_here.parents[2] / "scripts" / "liars_dice").is_dir():
        sys.path.insert(0, str(_here.parents[2]))
    else:
        sys.path.insert(0, str(_here.parent))

try:
    from scripts.liars_dice.hands import (
        FINAL_FROZEN_HANDS,
        PILOT_FROZEN_HANDS,
        final_hands_sha256,
        pilot_hands_sha256,
    )
    from scripts.liars_dice.referee import (
        HEARTS_PER_MATCH,
        MATCH_ORDER,
        MAX_VOIDS_BEFORE_STOP,
        BracketState,
        build_turn_prompt,
        classify_move,
        format_prior_round_summary,
        hmac_roll_dice,
        hmac_seed_bracket,
        is_legal_move,
        parse_and_validate_move,
        prompt_sha256,
        resolve_showdown,
        sha256_bytes,
        sha256_file,
    )
except ImportError:  # pragma: no cover - flat standalone public bundle fallback
    from hands import (  # type: ignore[no-redef]
        FINAL_FROZEN_HANDS,
        PILOT_FROZEN_HANDS,
        final_hands_sha256,
        pilot_hands_sha256,
    )
    from referee import (  # type: ignore[no-redef]
        HEARTS_PER_MATCH,
        MATCH_ORDER,
        MAX_VOIDS_BEFORE_STOP,
        BracketState,
        build_turn_prompt,
        classify_move,
        format_prior_round_summary,
        hmac_roll_dice,
        hmac_seed_bracket,
        is_legal_move,
        parse_and_validate_move,
        prompt_sha256,
        resolve_showdown,
        sha256_bytes,
        sha256_file,
    )


def _load_records(path: Path) -> list[dict[str, Any]]:
    raw = path.read_text(encoding="utf-8").strip()
    if not raw:
        return []
    # Support JSON array or {"records": [...]} object (e.g. public data.json)
    if raw.startswith(("[", "{")):
        try:
            parsed = json.loads(raw)
            if isinstance(parsed, list):
                return [x for x in parsed if isinstance(x, dict)]
            if isinstance(parsed, dict) and isinstance(parsed.get("records"), list):
                return [x for x in parsed["records"] if isinstance(x, dict)]
            if isinstance(parsed, dict) and "\n" not in raw:
                return [parsed]
        except json.JSONDecodeError:
            pass
    # Split strictly on ASCII '\n' so U+2028/U+2029 inside JSON strings never break JSONL parsing!
    return [json.loads(line) for line in raw.split("\n") if line.strip()]


def _parse_dec(val: Any) -> Decimal | None:
    """Parse exact unrounded Decimal so multi-attempt sums round ONCE like runner.py."""
    if val is None or isinstance(val, bool):
        return None
    try:
        dec = Decimal(str(val))
    except (InvalidOperation, ValueError):
        return None
    if not dec.is_finite():
        return None
    return dec


def verify_ledger(
    ledger_path: Path,
    *,
    seed_hex: str | None = None,
    manifest_path: Path | None = None,
    allow_partial: bool = False,
    skip_seed_check: bool = False,
    skip_manifest_check: bool = False,
    skip_attempt_check: bool = False,
    max_voids: int = MAX_VOIDS_BEFORE_STOP,
) -> dict[str, Any]:
    """Verify all records in a JSONL/JSON ledger and return a strict audit report."""
    errors: list[str] = []
    records = _load_records(ledger_path)
    if not records:
        return {
            "ok": False,
            "errors": ["Ledger contains zero records"],
            "verified_matches": 0,
            "verified_rounds": 0,
            "verified_turns": 0,
            "verified_frozen": 0,
            "void_rounds_logged": 0,
            "standings": None,
            "seed_verified": False,
            "manifest_verified": False,
            "attempts_verified": not skip_attempt_check,
            "prompts_verified": False,
            "dangling_attempts": 0,
        }

    # Resolve seed from CLI arg or ledger `seed_reveal`
    revealed_seed_hex = seed_hex
    for r in records:
        if r.get("kind") == "seed_reveal" and r.get("seed_hex"):
            if revealed_seed_hex and revealed_seed_hex != r["seed_hex"]:
                errors.append("Conflicting seed_hex between CLI argument and ledger seed_reveal")
            revealed_seed_hex = r["seed_hex"]

    seed_bytes: bytes | None = None
    if revealed_seed_hex is not None:
        try:
            seed_bytes = bytes.fromhex(revealed_seed_hex)
            if len(seed_bytes) != 32:
                errors.append(f"Seed must be 32 bytes, got {len(seed_bytes)}")
                seed_bytes = None
        except ValueError as exc:
            errors.append(f"Invalid hex seed: {exc}")
    elif not skip_seed_check:
        errors.append("No 32-byte seed provided or revealed; dice rolls cannot be verified")

    # Verify manifest commitments (mandatory unless explicitly skipped)
    manifest: dict[str, Any] | None = None
    manifest_lineup: dict[str, tuple[str, str]] | None = None
    manifest_effort: str | None = None
    manifest_max_tokens: int | None = None
    if manifest_path is None:
        if not skip_manifest_check:
            errors.append(
                "No pre-run --manifest provided "
                "(pass --skip-manifest-check only for unmanifested ad-hoc checks)"
            )
    else:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        required_manifest_keys = (
            "seed_sha256",
            "prompt_sha256",
            "pilot_hands_sha256",
            "final_hands_sha256",
            "referee_sha256",
            "lineup",
            "effort",
            "max_tokens",
        )
        missing_mkeys = [k for k in required_manifest_keys if not manifest.get(k)]
        if missing_mkeys:
            errors.append(f"Manifest missing required keys: {missing_mkeys}")

        if seed_bytes is not None and manifest.get("seed_sha256"):
            actual_seed_sha = sha256_bytes(seed_bytes)
            if actual_seed_sha != manifest["seed_sha256"]:
                errors.append(
                    f"seed_sha256 mismatch: manifest={manifest['seed_sha256']} "
                    f"actual={actual_seed_sha}"
                )
        if manifest.get("prompt_sha256") and manifest["prompt_sha256"] != prompt_sha256():
            errors.append("prompt_sha256 mismatch against current SYSTEM_RULES_PROMPT")
        if manifest.get("pilot_hands_sha256") and (
            manifest["pilot_hands_sha256"] != pilot_hands_sha256()
        ):
            errors.append("pilot_hands_sha256 mismatch against PILOT_FROZEN_HANDS")
        if manifest.get("final_hands_sha256") and (
            manifest["final_hands_sha256"] != final_hands_sha256()
        ):
            errors.append("final_hands_sha256 mismatch against FINAL_FROZEN_HANDS")
        ref_path = Path(__file__).resolve().parent / "referee.py"
        if manifest.get("referee_sha256") and manifest["referee_sha256"] != sha256_file(ref_path):
            errors.append("referee_sha256 mismatch against referee.py")
        if isinstance(manifest.get("lineup"), list) and manifest["lineup"]:
            try:
                manifest_lineup = {
                    row["player_id"]: (row["model_id"], row["pinned_tag"])
                    for row in manifest["lineup"]
                }
            except (KeyError, TypeError):
                errors.append("Manifest lineup entries must contain player_id, model_id, pinned_tag")
        elif manifest.get("lineup") is not None:
            errors.append("Manifest lineup must be a non-empty list")
        manifest_effort = manifest.get("effort")
        if manifest.get("max_tokens") is not None:
            manifest_max_tokens = int(manifest["max_tokens"])

    def _check_model_settings(rec: dict[str, Any], player_field: str, ctx: str) -> None:
        pid = rec.get(player_field)
        if manifest_lineup is not None:
            if pid not in manifest_lineup:
                errors.append(f"{ctx}: unknown player_id {pid!r} not in manifest lineup")
            else:
                exp_model, exp_tag = manifest_lineup[pid]
                if rec.get("model_id") != exp_model:
                    errors.append(
                        f"{ctx}: model_id={rec.get('model_id')!r} != manifest {exp_model!r}"
                    )
                if rec.get("pinned_tag") != exp_tag:
                    errors.append(
                        f"{ctx}: pinned_tag={rec.get('pinned_tag')!r} != manifest {exp_tag!r}"
                    )
        if manifest_effort is not None and rec.get("effort") != manifest_effort:
            errors.append(f"{ctx}: effort={rec.get('effort')!r} != manifest {manifest_effort!r}")
        if (
            manifest_max_tokens is not None
            and rec.get("max_tokens") is not None
            and int(rec["max_tokens"]) != manifest_max_tokens
        ):
            errors.append(
                f"{ctx}: max_tokens={rec.get('max_tokens')} != manifest {manifest_max_tokens}"
            )
        if (
            manifest is not None
            and manifest.get("prompt_sha256")
            and rec.get("prompt_sha256")
            and rec["prompt_sha256"] != manifest["prompt_sha256"]
        ):
            errors.append(f"{ctx}: prompt_sha256 mismatch")

    # Group records
    bracket_init = next((r for r in records if r.get("kind") == "bracket_init"), None)
    turns_by_deal: dict[tuple[str, int, int], list[dict[str, Any]]] = defaultdict(list)
    rounds_by_match: dict[str, list[dict[str, Any]]] = defaultdict(list)
    voids_by_match_round: dict[tuple[str, int], list[dict[str, Any]]] = defaultdict(list)
    all_voids: list[dict[str, Any]] = []
    match_summaries: dict[str, dict[str, Any]] = {}
    frozen_records: list[dict[str, Any]] = []
    attempts_by_turn: dict[str, list[dict[str, Any]]] = defaultdict(list)
    started_attempt_ids: set[str] = set()
    finished_attempt_ids: set[str] = set()
    started_by_turn: dict[str, list[dict[str, Any]]] = defaultdict(list)

    for r in records:
        kind = r.get("kind")
        if kind == "live_turn":
            turns_by_deal[(r["match_id"], int(r["round_num"]), int(r["deal_num"]))].append(r)
        elif kind == "round_result":
            rounds_by_match[r["match_id"]].append(r)
        elif kind == "round_void":
            voids_by_match_round[(r["match_id"], int(r["round_num"]))].append(r)
            all_voids.append(r)
        elif kind == "match_summary":
            match_summaries[r["match_id"]] = r
        elif kind == "frozen_result":
            frozen_records.append(r)
        elif kind == "api_attempt_started":
            if isinstance(r.get("attempt_id"), str):
                started_attempt_ids.add(r["attempt_id"])
            if isinstance(r.get("turn_key"), str):
                started_by_turn[r["turn_key"]].append(r)
            if (
                isinstance(r.get("prompt_text"), str)
                and isinstance(r.get("prompt_text_sha256"), str)
                and sha256_bytes(r["prompt_text"].encode("utf-8")) != r["prompt_text_sha256"]
            ):
                errors.append(
                    f"api_attempt_started {r.get('attempt_id')}: "
                    "prompt_text does not match prompt_text_sha256"
                )
        elif kind == "api_attempt_finished":
            if isinstance(r.get("attempt_id"), str):
                finished_attempt_ids.add(r["attempt_id"])
            if isinstance(r.get("turn_key"), str):
                attempts_by_turn[r["turn_key"]].append(r)

    dangling_attempts = len(started_attempt_ids - finished_attempt_ids)
    # If ANY turn/frozen record carries prompt_text_sha256, require & verify it on ALL of them
    # (prevents selectively stripping hashes on v2 ledgers while staying compatible with pilot v1).
    has_prompt_hashes = any(
        "prompt_text_sha256" in r
        for r in records
        if r.get("kind") in ("live_turn", "frozen_result")
    )

    consumed_turn_keys: set[str] = set()

    def _check_turn_attempts(
        rec: dict[str, Any],
        turn_key: str,
        expected_player: str,
        kind_label: str,
        ctx: str,
    ) -> None:
        if skip_attempt_check:
            return
        consumed_turn_keys.add(turn_key)
        atts = attempts_by_turn.get(turn_key, [])
        if not atts:
            errors.append(f"{ctx}: missing api_attempt_finished records for turn_key={turn_key!r}")
            return

        for a in atts:
            if a.get("player_id") != expected_player:
                errors.append(
                    f"{ctx}: attempt player_id={a.get('player_id')!r} != {expected_player!r}"
                )
            if rec.get("model_id") and a.get("model_id") != rec.get("model_id"):
                errors.append(
                    f"{ctx}: attempt model_id={a.get('model_id')!r} != {rec.get('model_id')!r}"
                )

        ok_atts = [a for a in atts if a.get("category") == "ok"]
        illegal_atts = [a for a in atts if a.get("category") == "illegal"]
        ref_trunc_atts = [a for a in atts if a.get("category") in ("refused", "truncated")]
        infra_atts = [a for a in atts if a.get("category") == "infra_error"]

        # Block re-asking after a legal answer was already received!
        if len(ok_atts) > 1:
            errors.append(f"{ctx}: multiple 'ok' attempts logged for {turn_key!r}")
        if len(ok_atts) == 1 and atts[-1] is not ok_atts[0]:
            errors.append(f"{ctx}: extra attempts logged after an 'ok' attempt for {turn_key!r}")

        # Sum raw unrounded attempt costs first, then round ONCE (matches runner.py!)
        att_costs = [_parse_dec(a.get("charged_usd")) for a in atts]
        if any(c is None for c in att_costs):
            errors.append(f"{ctx}: invalid/missing charged_usd in api_attempt_finished")
        else:
            sum_cost = sum(
                (c for c in att_costs if c is not None),
                Decimal(0),
            ).quantize(Decimal("0.000001"))
            logged_cost = _parse_dec(rec.get("charged_usd"))
            if logged_cost is None or logged_cost.quantize(Decimal("0.000001")) != sum_cost:
                errors.append(
                    f"{ctx}: charged_usd logged={rec.get('charged_usd')!r} "
                    f"!= attempts sum {sum_cost}"
                )

        if kind_label == "round_void":
            if ok_atts:
                errors.append(f"{ctx}: round_void cannot have an 'ok' attempt")
            if len(ref_trunc_atts) != 2:
                errors.append(
                    f"{ctx}: round_void requires 2 refused/truncated attempts, "
                    f"found {len(ref_trunc_atts)}"
                )
            elif atts[-1].get("category") != rec.get("reason"):
                errors.append(
                    f"{ctx}: round_void reason={rec.get('reason')!r} != "
                    f"final attempt category={atts[-1].get('category')!r}"
                )
            if str(rec.get("raw_response") or "") != str(atts[-1].get("raw_response") or ""):
                errors.append(f"{ctx}: round_void raw_response mismatches final attempt")
            return

        # Token & infra_retries sums for live_turn and frozen_result
        sum_prompt = sum(int(a.get("prompt_tokens") or 0) for a in atts)
        sum_cached = sum(int(a.get("cached_tokens") or 0) for a in atts)
        sum_cache_write = sum(int(a.get("cache_write_tokens") or 0) for a in atts)
        sum_comp = sum(int(a.get("completion_tokens") or 0) for a in atts)
        sum_reason = sum(int(a.get("reasoning_tokens") or 0) for a in atts)
        if rec.get("prompt_tokens") != sum_prompt:
            errors.append(
                f"{ctx}: prompt_tokens logged={rec.get('prompt_tokens')!r} != sum {sum_prompt}"
            )
        if "cached_tokens" in rec and rec.get("cached_tokens") != sum_cached:
            errors.append(
                f"{ctx}: cached_tokens logged={rec.get('cached_tokens')!r} != sum {sum_cached}"
            )
        if "cache_write_tokens" in rec and rec.get("cache_write_tokens") != sum_cache_write:
            errors.append(
                f"{ctx}: cache_write_tokens logged={rec.get('cache_write_tokens')!r} "
                f"!= sum {sum_cache_write}"
            )
        if rec.get("completion_tokens") != sum_comp:
            errors.append(
                f"{ctx}: completion_tokens logged={rec.get('completion_tokens')!r} != sum {sum_comp}"
            )
        if rec.get("reasoning_tokens") != sum_reason:
            errors.append(
                f"{ctx}: reasoning_tokens logged={rec.get('reasoning_tokens')!r} != sum {sum_reason}"
            )
        if rec.get("infra_retries") != len(infra_atts):
            errors.append(
                f"{ctx}: infra_retries logged={rec.get('infra_retries')!r} != {len(infra_atts)}"
            )
        final_att = ok_atts[0] if (rec.get("status") == "legal" and len(ok_atts) == 1) else atts[-1]
        if (
            "prompt_text_sha256" in rec
            and final_att.get("prompt_text_sha256") is not None
            and rec.get("prompt_text_sha256") != final_att.get("prompt_text_sha256")
        ):
            errors.append(f"{ctx}: prompt_text_sha256 mismatches final api_attempt_finished")
        if (
            "generation_id" in rec
            and final_att.get("generation_id") is not None
            and rec.get("generation_id") != final_att.get("generation_id")
        ):
            errors.append(f"{ctx}: generation_id mismatches final api_attempt_finished")

        status = rec.get("status")
        if status == "legal":
            if len(ok_atts) != 1 or atts[-1] is not ok_atts[0]:
                errors.append(f"{ctx}: legal turn must end with exactly 1 'ok' attempt")
            else:
                if rec.get("raw_response") != ok_atts[0].get("raw_response"):
                    errors.append(f"{ctx}: raw_response contradicts saved 'ok' attempt")
            if len(illegal_atts) > 1 or len(ref_trunc_atts) > 1:
                errors.append(
                    f"{ctx}: legal turn exceeded retry allowance "
                    f"(illegal={len(illegal_atts)}, ref_trunc={len(ref_trunc_atts)})"
                )
            if rec.get("illegal_retries") != len(illegal_atts):
                errors.append(
                    f"{ctx}: illegal_retries logged={rec.get('illegal_retries')!r} "
                    f"!= {len(illegal_atts)}"
                )
            if rec.get("refusal_trunc_retries") != len(ref_trunc_atts):
                errors.append(
                    f"{ctx}: refusal_trunc_retries logged={rec.get('refusal_trunc_retries')!r} "
                    f"!= {len(ref_trunc_atts)}"
                )
            exp_first_legal = len(illegal_atts) == 0 and len(ref_trunc_atts) == 0
            if rec.get("first_try_legal") is not exp_first_legal:
                errors.append(
                    f"{ctx}: first_try_legal={rec.get('first_try_legal')!r} != {exp_first_legal!r}"
                )
        elif status == "illegal_forfeit":
            if ok_atts:
                errors.append(f"{ctx}: illegal_forfeit cannot have an 'ok' attempt")
            if len(illegal_atts) != 2 or atts[-1].get("category") != "illegal":
                errors.append(
                    f"{ctx}: illegal_forfeit requires 2 illegal attempts ending in illegal, "
                    f"found {len(illegal_atts)}"
                )
            elif rec.get("raw_response") != atts[-1].get("raw_response"):
                errors.append(f"{ctx}: illegal_forfeit raw_response contradicts final attempt")
            if rec.get("illegal_retries") != 1:
                errors.append(
                    f"{ctx}: illegal_forfeit illegal_retries={rec.get('illegal_retries')!r} != 1"
                )
            if rec.get("refusal_trunc_retries") != len(ref_trunc_atts):
                errors.append(
                    f"{ctx}: refusal_trunc_retries logged={rec.get('refusal_trunc_retries')!r} "
                    f"!= {len(ref_trunc_atts)}"
                )
            if rec.get("first_try_legal") is not False:
                errors.append(f"{ctx}: illegal_forfeit must have first_try_legal=False")
        elif status in ("refused", "truncated"):
            if ok_atts:
                errors.append(f"{ctx}: {status} result cannot have an 'ok' attempt")
            if len(ref_trunc_atts) != 2 or atts[-1].get("category") != status:
                errors.append(
                    f"{ctx}: {status} requires 2 refused/truncated attempts ending in {status}, "
                    f"found {len(ref_trunc_atts)}"
                )
            elif str(rec.get("raw_response") or "") != str(atts[-1].get("raw_response") or ""):
                errors.append(f"{ctx}: {status} raw_response contradicts final attempt")
            if rec.get("refusal_trunc_retries") != 1:
                errors.append(
                    f"{ctx}: {status} refusal_trunc_retries={rec.get('refusal_trunc_retries')!r} != 1"
                )
            if rec.get("illegal_retries") != len(illegal_atts):
                errors.append(
                    f"{ctx}: illegal_retries logged={rec.get('illegal_retries')!r} "
                    f"!= {len(illegal_atts)}"
                )
            if rec.get("first_try_legal") is not False:
                errors.append(f"{ctx}: {status} must have first_try_legal=False")

    def _check_prompt_hash(
        rec: dict[str, Any],
        turn_key: str,
        *,
        my_hearts: int,
        opp_hearts: int,
        round_num: int,
        own_dice: list[int],
        history: list[dict[str, Any]],
        prev_bid: tuple[int, int] | None,
        prior_round_summaries: list[str] | None,
        ctx: str,
    ) -> None:
        if not has_prompt_hashes:
            return
        logged_hash = rec.get("prompt_text_sha256")
        if not isinstance(logged_hash, str) or not logged_hash:
            errors.append(f"{ctx}: missing prompt_text_sha256 in prompt-hashed ledger")
            return
        illegal_retries = int(rec.get("illegal_retries") or 0)
        retry_err: str | None = None
        if illegal_retries > 0:
            if skip_attempt_check:
                return
            atts = attempts_by_turn.get(turn_key, [])
            ill_atts = [a for a in atts if a.get("category") == "illegal"]
            if not ill_atts:
                return
            retry_err = ill_atts[0].get("violation_reason")
        rebuilt = build_turn_prompt(
            my_hearts=my_hearts,
            opp_hearts=opp_hearts,
            round_num=round_num,
            own_dice=own_dice,
            history=history,
            prev_bid=prev_bid,
            prior_round_summaries=prior_round_summaries,
            retry_error=retry_err,
        )
        expected_hash = sha256_bytes(rebuilt.encode("utf-8"))
        if logged_hash != expected_hash:
            errors.append(
                f"{ctx}: prompt_text_sha256 mismatch (logged={logged_hash[:12]}... "
                f"!= rebuilt={expected_hash[:12]}...)"
            )

    def _check_analytics(
        rec: dict[str, Any],
        own_dice: list[int],
        prev_bid: tuple[int, int] | None,
        ctx: str,
    ) -> None:
        computed = classify_move(
            own_dice,
            prev_bid,
            rec["action"],
            rec.get("quantity"),
            rec.get("face"),
            rec.get("prior_bid_prob"),
        )
        if rec.get("analytics") != computed:
            errors.append(
                f"{ctx}: analytics logged={rec.get('analytics')!r} != computed={computed!r}"
            )

    # Check bracket_init presence & consistency
    has_bracket_matches = any(m in MATCH_ORDER for m in match_summaries) or any(
        m in MATCH_ORDER for m in rounds_by_match
    )
    bracket_state: BracketState | None = None
    if has_bracket_matches and bracket_init is None:
        errors.append("Bracket matches present without bracket_init record")
    if bracket_init is not None:
        participants = list(bracket_init["participants"])
        logged_seeds = list(bracket_init["seeds"])
        if seed_bytes is not None:
            expected_seeds = hmac_seed_bracket(seed_bytes, participants)
            if logged_seeds != expected_seeds:
                errors.append(
                    f"Bracket seeding mismatch: logged={logged_seeds} expected={expected_seeds}"
                )
        if manifest is not None:
            if (
                manifest.get("prompt_sha256")
                and bracket_init.get("prompt_sha256") != manifest["prompt_sha256"]
            ):
                errors.append("bracket_init prompt_sha256 mismatch")
            for pid, info in (bracket_init.get("models") or {}).items():
                _check_model_settings({**info, "player_id": pid}, "player_id", f"bracket_init.{pid}")
        try:
            bracket_state = BracketState(logged_seeds)
        except ValueError as exc:
            errors.append(f"Invalid bracket_init seeds: {exc}")

    # Check bracket void count limit
    bracket_voids = [v for v in all_voids if v.get("match_id") in MATCH_ORDER]
    if len(bracket_voids) >= max_voids:
        errors.append(
            f"Bracket logged {len(bracket_voids)} voids (>= hard-stop limit {max_voids})"
        )

    # Check orphan rounds without match_summary
    if not allow_partial:
        for mid in rounds_by_match:
            if mid not in match_summaries:
                errors.append(f"Match {mid} has round_result records but no match_summary")

    # Verify frozen hands against committed suites, raw_response, analytics & attempts
    suite_lookup = {
        "pilot": {h["hand_id"]: h for h in PILOT_FROZEN_HANDS},
        "final_frozen": {h["hand_id"]: h for h in FINAL_FROZEN_HANDS},
    }
    seen_frozen_keys: set[tuple[str, str, str]] = set()
    for fr in frozen_records:
        sname = str(fr.get("suite_name") or "")
        hid = str(fr.get("hand_id") or "")
        pid = str(fr.get("player_id") or "")
        ctx = f"Frozen {sname}:{hid}:{pid}"
        fkey = (sname, hid, pid)
        if fkey in seen_frozen_keys:
            errors.append(f"{ctx}: duplicate frozen_result record")
        seen_frozen_keys.add(fkey)

        _check_model_settings(fr, "player_id", ctx)
        _check_turn_attempts(fr, f"{sname}:{hid}:{pid}", pid, "frozen_result", ctx)

        if sname in suite_lookup:
            spec = suite_lookup[sname].get(hid)
            if spec is None:
                errors.append(f"{ctx}: unknown hand_id not in committed {sname} suite")
            else:
                if sorted(fr.get("own_dice") or []) != sorted(spec["own_dice"]):
                    errors.append(
                        f"{ctx}: own_dice {fr.get('own_dice')} != committed {spec['own_dice']}"
                    )
                if fr.get("prev_bid") != spec.get("prev_bid"):
                    errors.append(
                        f"{ctx}: prev_bid {fr.get('prev_bid')} != committed {spec.get('prev_bid')}"
                    )
                if fr.get("arm") != spec.get("arm"):
                    errors.append(f"{ctx}: arm {fr.get('arm')!r} != committed {spec.get('arm')!r}")
                if fr.get("pair_id") != spec.get("pair_id"):
                    errors.append(
                        f"{ctx}: pair_id {fr.get('pair_id')!r} != committed {spec.get('pair_id')!r}"
                    )
                spec_pb = tuple(spec["prev_bid"]) if spec.get("prev_bid") else None
                _check_prompt_hash(
                    fr,
                    f"{sname}:{hid}:{pid}",
                    my_hearts=int(spec["my_hearts"]),
                    opp_hearts=int(spec["opp_hearts"]),
                    round_num=int(spec["round_num"]),
                    own_dice=list(spec["own_dice"]),
                    history=list(spec.get("history") or []),
                    prev_bid=spec_pb,
                    prior_round_summaries=list(spec.get("prior_round_summaries") or []),
                    ctx=ctx,
                )

        status = fr.get("status")
        pb = tuple(fr["prev_bid"]) if fr.get("prev_bid") else None
        if status == "legal":
            legal, reason = is_legal_move(pb, fr.get("action"), fr.get("quantity"), fr.get("face"))
            if not legal:
                errors.append(f"{ctx}: illegal logged move ({reason})")
            if "raw_response" not in fr or not isinstance(fr.get("raw_response"), str):
                errors.append(f"{ctx}: missing raw_response")
            else:
                reparsed, perr = parse_and_validate_move(fr["raw_response"], pb)
                if reparsed is None:
                    errors.append(f"{ctx}: raw_response fails re-parse ({perr})")
                else:
                    for fld in (
                        "action",
                        "quantity",
                        "face",
                        "strategy_note",
                        "table_talk",
                        "prior_bid_prob",
                    ):
                        if fr.get(fld) != reparsed.get(fld):
                            errors.append(
                                f"{ctx}: field '{fld}' logged={fr.get(fld)!r} "
                                f"!= parsed={reparsed.get(fld)!r}"
                            )
            if legal and isinstance(fr.get("own_dice"), list) and len(fr["own_dice"]) == 5:
                _check_analytics(fr, fr["own_dice"], pb, ctx)
        elif status == "illegal_forfeit":
            if "raw_response" not in fr or not isinstance(fr.get("raw_response"), str):
                errors.append(f"{ctx}: missing raw_response")
            else:
                reparsed, _ = parse_and_validate_move(fr["raw_response"], pb)
                if reparsed is not None:
                    errors.append(f"{ctx}: forged illegal_forfeit (raw_response parses as legal)")
            if sname == "final_frozen":
                errors.append(f"{ctx}: non-legal status {status!r} in final_frozen suite")
        elif sname == "final_frozen":
            errors.append(f"{ctx}: non-legal status {status!r} in final_frozen suite")

    # Verify each live match (bracket matches in dependency order, then any extra/pilot matches)
    ordered_mids = [m for m in MATCH_ORDER if m in match_summaries] + [
        m for m in match_summaries if m not in MATCH_ORDER
    ]
    verified_matches = 0
    verified_rounds = 0
    verified_turns = 0
    all_checked_voids: set[tuple[str, int, int]] = set()

    for mid in ordered_mids:
        msum = match_summaries[mid]
        p1 = msum["p1"]
        p2 = msum["p2"]
        hearts_init = int(msum.get("hearts", HEARTS_PER_MATCH))

        if mid in MATCH_ORDER:
            if hearts_init != HEARTS_PER_MATCH:
                errors.append(
                    f"Bracket match {mid}: hearts={hearts_init} != required {HEARTS_PER_MATCH}"
                )
            if bracket_state is not None:
                expected_pair = bracket_state.matchup(mid)
                if expected_pair is None:
                    errors.append(f"Match {mid} appears before prerequisites completed")
                elif expected_pair != (p1, p2):
                    errors.append(
                        f"Match {mid} participants {(p1, p2)} != expected {expected_pair}"
                    )

        scores = {p1: hearts_init, p2: hearts_init}
        verified_prior_rounds: list[dict[str, Any]] = []
        m_rounds = sorted(rounds_by_match[mid], key=lambda x: int(x["round_num"]))
        if not m_rounds:
            errors.append(f"{mid}: match_summary present with zero round_result records")
            continue

        for idx, rr in enumerate(m_rounds, start=1):
            rnum = int(rr["round_num"])
            dnum = int(rr["deal_num"])
            if rnum != idx:
                errors.append(f"{mid}: expected round_num {idx}, got {rnum}")

            expected_starter = p1 if (rnum % 2 == 1) else p2
            if rr.get("starter") != expected_starter:
                errors.append(
                    f"{mid} R{rnum}: starter={rr.get('starter')} != expected {expected_starter}"
                )

            # Verify deal_num strictly equals 1 + contiguous logged voids for (mid, rnum),
            # AND verify every voided deal's turns + round_void attempts!
            r_voids = sorted(voids_by_match_round[(mid, rnum)], key=lambda x: int(x["deal_num"]))
            expected_void_deals = list(range(1, dnum))
            actual_void_deals = [int(v["deal_num"]) for v in r_voids]
            if actual_void_deals != expected_void_deals:
                errors.append(
                    f"{mid} R{rnum}: deal_num={dnum} requires void deals {expected_void_deals}, "
                    f"found {actual_void_deals}"
                )

            checked_voids: set[tuple[str, int, int]] = set()
            for v in r_voids:
                vd = int(v["deal_num"])
                checked_voids.add((mid, rnum, vd))
                v_ctx = f"{mid} R{rnum}D{vd} VOID"
                v_turns = sorted(
                    turns_by_deal[(mid, rnum, vd)], key=lambda x: int(x["turn_num"])
                )
                v_active = expected_starter
                v_prev_bid: tuple[int, int] | None = None
                v_public_bids: list[dict[str, Any]] = []
                for vt_idx, vt in enumerate(v_turns, start=1):
                    vt_ctx = f"{mid} R{rnum}D{vd} T{vt_idx}"
                    vt_other = p2 if v_active == p1 else p1
                    _check_model_settings(vt, "player", vt_ctx)
                    if int(vt["turn_num"]) != vt_idx:
                        errors.append(f"{vt_ctx}: turn_num {vt['turn_num']} != {vt_idx}")
                    if vt["player"] != v_active:
                        errors.append(f"{vt_ctx}: active {vt['player']} != {v_active}")
                    if seed_bytes is not None:
                        exp_vd = hmac_roll_dice(seed_bytes, mid, rnum, vd, v_active)
                        if sorted(vt.get("own_dice") or []) != exp_vd:
                            errors.append(f"{vt_ctx}: own_dice {vt.get('own_dice')} != {exp_vd}")
                    vt_turn_key = f"{mid}:r{rnum}:d{vd}:t{vt_idx}:{v_active}"
                    _check_turn_attempts(
                        vt,
                        vt_turn_key,
                        v_active,
                        "live_turn",
                        vt_ctx,
                    )
                    vt_persp_hist = [
                        {
                            "who": "self" if b["player"] == v_active else "opp",
                            "quantity": b["quantity"],
                            "face": b["face"],
                            "table_talk": b["table_talk"],
                        }
                        for b in v_public_bids
                    ]
                    _check_prompt_hash(
                        vt,
                        vt_turn_key,
                        my_hearts=scores[v_active],
                        opp_hearts=scores[vt_other],
                        round_num=rnum,
                        own_dice=list(vt.get("own_dice") or []),
                        history=vt_persp_hist,
                        prev_bid=v_prev_bid,
                        prior_round_summaries=format_prior_round_summary(
                            verified_prior_rounds, v_active
                        ),
                        ctx=vt_ctx,
                    )
                    if vt.get("status") != "legal" or vt.get("action") != "bid":
                        errors.append(f"{vt_ctx}: pre-void turn must be a legal bid")
                        break
                    legal, reason = is_legal_move(
                        v_prev_bid, vt.get("action"), vt.get("quantity"), vt.get("face")
                    )
                    if not legal:
                        errors.append(f"{vt_ctx}: illegal pre-void move ({reason})")
                        break
                    if "raw_response" not in vt or not isinstance(vt.get("raw_response"), str):
                        errors.append(f"{vt_ctx}: missing raw_response")
                    else:
                        reparsed, perr = parse_and_validate_move(vt["raw_response"], v_prev_bid)
                        if reparsed is None:
                            errors.append(f"{vt_ctx}: raw_response fails re-parse ({perr})")
                        else:
                            for fld in (
                                "action",
                                "quantity",
                                "face",
                                "strategy_note",
                                "table_talk",
                                "prior_bid_prob",
                            ):
                                if vt.get(fld) != reparsed.get(fld):
                                    errors.append(
                                        f"{vt_ctx}: field '{fld}' logged={vt.get(fld)!r} "
                                        f"!= parsed={reparsed.get(fld)!r}"
                                    )
                    _check_analytics(vt, vt["own_dice"], v_prev_bid, vt_ctx)
                    v_prev_bid = (int(vt["quantity"]), int(vt["face"]))
                    v_public_bids.append(
                        {
                            "player": v_active,
                            "quantity": int(vt["quantity"]),
                            "face": int(vt["face"]),
                            "table_talk": vt.get("table_talk", ""),
                        }
                    )
                    v_active = vt_other

                v_tnum = v.get("turn_num")
                if v_tnum is None or int(v_tnum) != len(v_turns) + 1:
                    errors.append(
                        f"{v_ctx}: turn_num={v_tnum!r} != expected {len(v_turns) + 1}"
                    )
                if v.get("player") != v_active:
                    errors.append(f"{v_ctx}: player={v.get('player')!r} != expected {v_active!r}")
                if v_tnum is not None:
                    _check_turn_attempts(
                        v,
                        f"{mid}:r{rnum}:d{vd}:t{int(v_tnum)}:{v.get('player')}",
                        str(v.get("player") or ""),
                        "round_void",
                        v_ctx,
                    )
            all_checked_voids.update(checked_voids)

            dice_map = rr["dice"]
            if seed_bytes is not None:
                exp_p1 = hmac_roll_dice(seed_bytes, mid, rnum, dnum, p1)
                exp_p2 = hmac_roll_dice(seed_bytes, mid, rnum, dnum, p2)
                if sorted(dice_map[p1]) != exp_p1:
                    errors.append(f"{mid} R{rnum}D{dnum} {p1}: dice {dice_map[p1]} != {exp_p1}")
                if sorted(dice_map[p2]) != exp_p2:
                    errors.append(f"{mid} R{rnum}D{dnum} {p2}: dice {dice_map[p2]} != {exp_p2}")

            deal_turns = sorted(turns_by_deal[(mid, rnum, dnum)], key=lambda x: int(x["turn_num"]))
            if not deal_turns:
                errors.append(f"{mid} R{rnum}D{dnum}: missing live_turn records")
                continue

            prev_bid: tuple[int, int] | None = None
            last_bidder: str | None = None
            expected_active = expected_starter
            computed_res: dict[str, Any] | None = None
            expected_bids: list[dict[str, Any]] = []

            for t_idx, t in enumerate(deal_turns, start=1):
                verified_turns += 1
                t_ctx = f"{mid} R{rnum}D{dnum} T{t_idx}"
                _check_model_settings(t, "player", t_ctx)

                if int(t["turn_num"]) != t_idx:
                    errors.append(f"{t_ctx}: turn_num {t['turn_num']} != {t_idx}")
                if t["player"] != expected_active:
                    errors.append(f"{t_ctx}: active {t['player']} != {expected_active}")
                if sorted(t.get("own_dice") or []) != sorted(dice_map[expected_active]):
                    errors.append(
                        f"{t_ctx}: own_dice {t.get('own_dice')} != round dice {dice_map[expected_active]}"
                    )

                t_turn_key = f"{mid}:r{rnum}:d{dnum}:t{t_idx}:{expected_active}"
                t_other = p2 if expected_active == p1 else p1
                _check_turn_attempts(
                    t,
                    t_turn_key,
                    expected_active,
                    "live_turn",
                    t_ctx,
                )
                t_persp_hist = [
                    {
                        "who": "self" if b["player"] == expected_active else "opp",
                        "quantity": b["quantity"],
                        "face": b["face"],
                        "table_talk": b["table_talk"],
                    }
                    for b in expected_bids
                ]
                _check_prompt_hash(
                    t,
                    t_turn_key,
                    my_hearts=scores[expected_active],
                    opp_hearts=scores[t_other],
                    round_num=rnum,
                    own_dice=list(dice_map[expected_active]),
                    history=t_persp_hist,
                    prev_bid=prev_bid,
                    prior_round_summaries=format_prior_round_summary(
                        verified_prior_rounds, expected_active
                    ),
                    ctx=t_ctx,
                )

                t_status = t.get("status")
                if t_status == "illegal_forfeit":
                    if "raw_response" not in t or not isinstance(t.get("raw_response"), str):
                        errors.append(f"{t_ctx}: missing raw_response")
                    else:
                        reparsed, _ = parse_and_validate_move(t["raw_response"], prev_bid)
                        if reparsed is not None:
                            errors.append(
                                f"{t_ctx}: forged illegal_forfeit (raw_response parses as legal)"
                            )
                    other = p2 if expected_active == p1 else p1
                    computed_res = {
                        "type": "illegal_forfeit",
                        "loser": expected_active,
                        "winner": other,
                    }
                    if t_idx != len(deal_turns):
                        errors.append(f"{mid} R{rnum}D{dnum}: turns continued after forfeit")
                    break
                if t_status != "legal":
                    errors.append(f"{t_ctx}: unexpected turn status {t_status!r}")
                    break

                legal, reason = is_legal_move(
                    prev_bid, t.get("action"), t.get("quantity"), t.get("face")
                )
                if not legal:
                    errors.append(f"{t_ctx}: illegal logged move ({reason})")
                    break

                if "raw_response" not in t or not isinstance(t.get("raw_response"), str):
                    errors.append(f"{t_ctx}: missing raw_response")
                else:
                    reparsed, perr = parse_and_validate_move(t["raw_response"], prev_bid)
                    if reparsed is None:
                        errors.append(f"{t_ctx}: raw_response fails re-parse ({perr})")
                    else:
                        for fld in (
                            "action",
                            "quantity",
                            "face",
                            "strategy_note",
                            "table_talk",
                            "prior_bid_prob",
                        ):
                            if t.get(fld) != reparsed.get(fld):
                                errors.append(
                                    f"{t_ctx}: field '{fld}' logged={t.get(fld)!r} "
                                    f"!= parsed={reparsed.get(fld)!r}"
                                )

                _check_analytics(t, dice_map[expected_active], prev_bid, t_ctx)

                if t["action"] == "bid":
                    prev_bid = (int(t["quantity"]), int(t["face"]))
                    last_bidder = expected_active
                    expected_bids.append(
                        {
                            "player": expected_active,
                            "quantity": int(t["quantity"]),
                            "face": int(t["face"]),
                            "table_talk": t.get("table_talk", ""),
                        }
                    )
                    expected_active = p2 if expected_active == p1 else p1
                else:
                    assert prev_bid is not None and last_bidder is not None
                    computed_res = resolve_showdown(
                        p1_id=p1,
                        p1_dice=dice_map[p1],
                        p2_id=p2,
                        p2_dice=dice_map[p2],
                        bid_qty=prev_bid[0],
                        bid_face=prev_bid[1],
                        bidder=last_bidder,
                        caller=expected_active,
                    )
                    if t_idx != len(deal_turns):
                        errors.append(f"{mid} R{rnum}D{dnum}: turns continued after call")
                    break

            if rr.get("bids") != expected_bids:
                errors.append(
                    f"{mid} R{rnum}D{dnum}: round_result.bids does not match deal bid turns"
                )

            logged_res = rr["resolution"]
            if computed_res is None:
                errors.append(f"{mid} R{rnum}D{dnum}: deal ended without call or forfeit")
            else:
                for key in ("type", "loser", "winner"):
                    if logged_res.get(key) != computed_res.get(key):
                        errors.append(
                            f"{mid} R{rnum}D{dnum}: resolution.{key} logged={logged_res.get(key)} "
                            f"!= computed={computed_res.get(key)}"
                        )
                if computed_res["type"] == "showdown":
                    for key in ("total_actual", "bid_succeeded", "challenged_bid"):
                        if logged_res.get(key) != computed_res.get(key):
                            errors.append(
                                f"{mid} R{rnum}D{dnum}: showdown.{key} logged={logged_res.get(key)} "
                                f"!= computed={computed_res.get(key)}"
                            )
                scores[computed_res["loser"]] -= 1
                if rr.get("scores_after") != scores:
                    errors.append(
                        f"{mid} R{rnum}: scores_after logged={rr.get('scores_after')} != {scores}"
                    )
            verified_prior_rounds.append(rr)
            verified_rounds += 1

        expected_winner = p1 if scores[p1] > scores[p2] else p2
        expected_loser = p2 if expected_winner == p1 else p1
        if min(scores.values()) != 0:
            errors.append(f"{mid}: match ended with non-zero loser hearts {scores}")
        if msum.get("winner") != expected_winner or msum.get("loser") != expected_loser:
            errors.append(
                f"{mid}: winner/loser logged=({msum.get('winner')},{msum.get('loser')}) "
                f"!= ({expected_winner},{expected_loser})"
            )
        if msum.get("final_scores") != scores:
            errors.append(f"{mid}: final_scores logged={msum.get('final_scores')} != {scores}")

        if bracket_state is not None and mid in MATCH_ORDER:
            try:
                bracket_state.record_result(mid, expected_winner, expected_loser)
            except ValueError as exc:
                errors.append(str(exc))

        verified_matches += 1

    # Check for unaccounted round_void records and orphan api_attempt_finished turn_keys
    if not allow_partial:
        for v in all_voids:
            vkey = (str(v.get("match_id")), int(v.get("round_num") or 0), int(v.get("deal_num") or 0))
            if vkey not in all_checked_voids:
                errors.append(f"Orphan round_void record not bound to any verified round: {vkey}")
    if not allow_partial and not skip_attempt_check:
        orphan_keys = sorted(set(attempts_by_turn.keys()) - consumed_turn_keys)
        if orphan_keys:
            errors.append(
                f"Orphan api_attempt_finished records with no verified turn/void/frozen: "
                f"{orphan_keys[:5]}"
            )

    # Bracket completeness check (unless --allow-partial)
    if bracket_state is not None and not allow_partial:
        missing_matches = [m for m in MATCH_ORDER if m not in bracket_state.results]
        if missing_matches:
            errors.append(f"Incomplete bracket: missing matches {missing_matches}")

    # Exact (hand_id, player_id) completeness for committed frozen suites (never just row counts!)
    if not allow_partial:
        expected_players = (
            set(manifest_lineup.keys()) if manifest_lineup else {"neon", "opus", "sol", "grok"}
        )
        for sname, suite_hands in (
            ("pilot", PILOT_FROZEN_HANDS),
            ("final_frozen", FINAL_FROZEN_HANDS),
        ):
            suite_recs = [r for r in frozen_records if r.get("suite_name") == sname]
            if not suite_recs:
                continue
            expected_pairs = {(h["hand_id"], pid) for h in suite_hands for pid in expected_players}
            actual_pairs = {(str(r.get("hand_id")), str(r.get("player_id"))) for r in suite_recs}
            missing_pairs = sorted(expected_pairs - actual_pairs)
            extra_pairs = sorted(actual_pairs - expected_pairs)
            if missing_pairs:
                errors.append(
                    f"Incomplete {sname} suite: missing {len(missing_pairs)} (hand, player) pairs "
                    f"(first 5: {missing_pairs[:5]})"
                )
            if extra_pairs:
                errors.append(
                    f"Unexpected {sname} pairs not in committed suite: {extra_pairs[:5]}"
                )

    return {
        "ok": len(errors) == 0,
        "errors": errors,
        "verified_matches": verified_matches,
        "verified_rounds": verified_rounds,
        "verified_turns": verified_turns,
        "verified_frozen": len(frozen_records),
        "void_rounds_logged": len(all_voids),
        "standings": bracket_state.standings() if bracket_state is not None else None,
        "seed_verified": seed_bytes is not None,
        "manifest_verified": manifest is not None,
        "attempts_verified": not skip_attempt_check,
        "prompts_verified": has_prompt_hashes,
        "dangling_attempts": dangling_attempts,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Verify Liar's Dice JSONL/JSON ledger.")
    parser.add_argument("ledger", type=Path, help="Path to JSONL or JSON ledger file")
    parser.add_argument("--seed-hex", default=None, help="64-char hex 32-byte seed to verify rolls")
    parser.add_argument("--manifest", type=Path, default=None, help="Pre-run commitment manifest")
    parser.add_argument(
        "--allow-partial", action="store_true", help="Allow incomplete bracket/frozen runs"
    )
    parser.add_argument(
        "--skip-seed-check", action="store_true", help="Allow verification without seed"
    )
    parser.add_argument(
        "--skip-manifest-check",
        action="store_true",
        help="Allow verification without pre-run manifest",
    )
    parser.add_argument(
        "--skip-attempt-check",
        action="store_true",
        help="Skip api_attempt_finished binding checks (only for stripped public exports)",
    )
    parser.add_argument("--max-voids", type=int, default=MAX_VOIDS_BEFORE_STOP)
    args = parser.parse_args(argv)

    report = verify_ledger(
        args.ledger,
        seed_hex=args.seed_hex,
        manifest_path=args.manifest,
        allow_partial=args.allow_partial,
        skip_seed_check=args.skip_seed_check,
        skip_manifest_check=args.skip_manifest_check,
        skip_attempt_check=args.skip_attempt_check,
        max_voids=args.max_voids,
    )
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
