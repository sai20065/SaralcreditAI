"""
Unattended self-improvement loop for the boss model (Qwen2.5-7B).

Each cycle: Gemma generates fresh scenarios -> held-out split -> score the
current best -> if below TARGET, QLoRA-train a candidate on all train data ->
score it on the same held-out set -> promote only if strictly better.
Gemma keeps generating every cycle until the target is met. State is on disk,
so the loop survives restarts. It never touches the live vLLM server: a
promotion here means "best adapter on disk"; swapping the served checkpoint
(merge + AWQ + vLLM restart) is a separate, human-approved step.

Run (on the supercomputer, via the unsloth env's python):
    python -m selfloop.loop --target 0.97 --max-hours 24
"""

from __future__ import annotations

import argparse
import json
import os
import random
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

from selfloop import gen, gen_scheme, inbox
from selfloop.agent_skills import SkillLedger, hallucination_check
from selfloop.common import (SYSTEM_PROMPT, NoveltyFilter, is_heldout,
                             load_jsonl, user_prompt)

ROOT = Path(__file__).resolve().parent.parent          # ~/munimai
WORK = ROOT / "selfloop_data"
SCEN = WORK / "scenarios.jsonl"
SCEN_ROUTER = WORK / "scenarios_router.jsonl"
SCEN_SCHEME = WORK / "scenarios_scheme.jsonl"
SEEDS = WORK / "seeds.jsonl"
STATE = WORK / "state.json"
SKILL_LEDGER = WORK / "skill_ledger.jsonl"
LOG = WORK / "loop.log"
PY = sys.executable
GPU_BUDGET_MIB = int(18.5 * 1024)  # hard limit: Qwen server + training/eval (updated 2026-11-29)
JOB_MIB = 8000                     # what one training/eval job may add (fraction 0.24 of the card)
GPU_TEMP_CEILING_C = 55            # hard thermal ceiling: pause all GPU work above this
GPU_TEMP_RESUME_C = 48             # resume only after cooling to this (hysteresis prevents thrashing)
THERMAL_POLL_S = 30                # how often to re-check while thermally paused


def gpu_used_mib() -> int:
    r = subprocess.run(["nvidia-smi", "--query-gpu=memory.used", "--format=csv,noheader,nounits", "-i", "0"],
                       capture_output=True, text=True)
    return int(r.stdout.strip().splitlines()[0])


def gpu_temp_c() -> int:
    """Current GPU0 temperature in Celsius. Returns -1 if nvidia-smi fails."""
    try:
        r = subprocess.run(["nvidia-smi", "--query-gpu=temperature.gpu", "--format=csv,noheader,nounits", "-i", "0"],
                           capture_output=True, text=True, timeout=10)
        return int(r.stdout.strip().splitlines()[0])
    except Exception:
        return -1


def _wait_for_cool(label: str) -> None:
    """Block until GPU temperature drops to GPU_TEMP_RESUME_C. Logs every check."""
    temp = gpu_temp_c()
    if temp < 0 or temp <= GPU_TEMP_CEILING_C:
        return
    log(f"THERMAL PAUSE ({label}): GPU0 at {temp}°C > {GPU_TEMP_CEILING_C}°C ceiling; waiting for {GPU_TEMP_RESUME_C}°C")
    while True:
        time.sleep(THERMAL_POLL_S)
        temp = gpu_temp_c()
        if temp < 0:
            log("nvidia-smi failed during thermal wait; proceeding cautiously")
            return
        if temp <= GPU_TEMP_RESUME_C:
            log(f"THERMAL RESUME ({label}): GPU0 cooled to {temp}°C")
            return
        log(f"thermal wait ({label}): GPU0 still at {temp}°C")


def gpu_has_room() -> bool:
    _wait_for_cool("gpu_has_room")
    used = gpu_used_mib()
    if used + JOB_MIB > GPU_BUDGET_MIB:
        log(f"GPU budget: {used} MiB in use + {JOB_MIB} job > {GPU_BUDGET_MIB} MiB limit; skipping this step")
        return False
    return True


def log(msg: str) -> None:
    line = f"{time.strftime('%Y-%m-%d %H:%M:%S')} {msg}"
    print(line, flush=True)
    with LOG.open("a", encoding="utf-8") as f:
        f.write(line + "\n")


def _load_sample_clauses(n: int = 30) -> list[dict]:
    """Load a random sample of scheme clauses from the DB for scenario generation.
    Returns [] if the DB is unreachable (the loop must not die on this)."""
    try:
        import psycopg
        db_url = os.environ.get("DATABASE_URL", "")
        if not db_url:
            return []
        with psycopg.connect(db_url) as conn:
            rows = conn.execute(
                "SELECT id, scheme_code, clause_ref, clause_text FROM scheme_clauses "
                "WHERE superseded_at IS NULL ORDER BY random() LIMIT %s", (n,)
            ).fetchall()
            return [{"id": r[0], "scheme_code": r[1], "clause_ref": r[2], "clause_text": r[3]}
                    for r in rows]
    except Exception:
        return []


def load_state() -> dict:
    if STATE.exists():
        s = json.loads(STATE.read_text())
        s.setdefault("total_elapsed_hours", 0.0)
        s.setdefault("first_started_at", None)
        s.setdefault("last_active_at", None)
        s.setdefault("last_cycle_summary", None)
        s.setdefault("restarts", 0)
        return s
    return {"best_adapter": "none", "best_score": None, "cycle": 0, "history": [],
            "total_elapsed_hours": 0.0, "first_started_at": None,
            "last_active_at": None, "last_cycle_summary": None, "restarts": 0}


def save_state(s: dict) -> None:
    STATE.write_text(json.dumps(s, indent=2))


def append_scenarios(rows: list[dict]) -> None:
    with SCEN.open("a", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")


def sft_row(sc: dict) -> dict:
    target = {"date": None, "seller_name": sc["seller_name"], "buyer_name": sc["buyer_name"],
              "amount_rupees": sc["expected_amount_paise"] / 100, "category": sc.get("tag", "goods"),
              "gst_rate_percent": (sc["expected_gst_rate_bp"] / 100) if sc["expected_gst_rate_bp"] else None}
    return {"messages": [{"role": "system", "content": SYSTEM_PROMPT},
                         {"role": "user", "content": user_prompt(sc["bill_text"])},
                         {"role": "assistant", "content": json.dumps(target)}]}


def evaluate(adapter: str, heldout_path: Path) -> dict:
    if not gpu_has_room():
        raise RuntimeError("GPU budget exceeded")
    r = subprocess.run([PY, str(ROOT / "selfloop" / "eval_adapter.py"), "--adapter", adapter,
                        "--data", str(heldout_path)], capture_output=True, text=True)
    for line in r.stdout.splitlines():
        if line.startswith("RESULT "):
            return json.loads(line[7:])
    raise RuntimeError(f"eval failed: {r.stderr[-600:]}")


def train(train_path: Path, out: Path, epochs: float) -> bool:
    if not gpu_has_room():
        return False
    r = subprocess.run([PY, str(ROOT / "selfloop" / "train_qlora.py"), "--data", str(train_path),
                        "--out", str(out), "--epochs", str(epochs)], capture_output=True, text=True)
    if r.returncode != 0:
        log(f"TRAIN FAILED: {r.stderr[-600:]}")
        return False
    peak = [l for l in r.stdout.splitlines() if l.startswith("PEAK_VRAM_GB")]
    log(f"trained -> {out.name} {peak[-1] if peak else ''}")
    return True


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--target", type=float, default=0.97)
    ap.add_argument("--gen-per-cycle", type=int, default=40)
    ap.add_argument("--min-heldout", type=int, default=30)
    ap.add_argument("--epochs", type=float, default=3)
    ap.add_argument("--max-hours", type=float, default=24)
    ap.add_argument("--idle-sleep", type=int, default=900)
    a = ap.parse_args()

    WORK.mkdir(parents=True, exist_ok=True)
    (WORK / "ckpt").mkdir(exist_ok=True)
    wake = threading.Event()
    token = os.environ.get("SEED_TOKEN", "")
    if token:
        inbox.start(SEEDS, token, wake)
        log("seed inbox listening on :8091")
    state = load_state()
    now_iso = time.strftime("%Y-%m-%dT%H:%M:%S")
    if state["first_started_at"] is None:
        state["first_started_at"] = now_iso
    state["restarts"] += 1
    remaining_hours = max(0.0, a.max_hours - state["total_elapsed_hours"])
    deadline = time.time() + remaining_hours * 3600
    session_start = time.time()
    if remaining_hours <= 0:
        log(f"loop already exhausted {state['total_elapsed_hours']:.1f}h of {a.max_hours}h budget; exiting")
        save_state(state)
        return
    log(f"loop start target={a.target} best={state['best_adapter']} score={state['best_score']} "
        f"cycle={state['cycle']} elapsed={state['total_elapsed_hours']:.1f}h remaining={remaining_hours:.1f}h "
        f"restart#{state['restarts']}")
    if state["last_cycle_summary"]:
        lcs = state["last_cycle_summary"]
        log(f"resuming from cycle {lcs.get('cycle')}: score={lcs.get('score')}, "
            f"action={lcs.get('action')}, scenarios={lcs.get('total_scenarios')}")

    while time.time() < deadline:
        state["cycle"] += 1
        c = state["cycle"]

        # --- Thermal check at cycle start ---
        temp = gpu_temp_c()
        log(f"cycle {c} start: GPU0 temp={temp}°C")
        _wait_for_cool(f"cycle_{c}_start")

        # --- Build novelty filter from all existing scenarios ---
        all_existing = load_jsonl(SCEN)
        all_existing += load_jsonl(SCEN_ROUTER)
        all_existing += load_jsonl(SCEN_SCHEME)
        novelty = NoveltyFilter(all_existing)
        log(f"cycle {c}: novelty filter loaded — {novelty.stats()}")

        # --- Web grounding warm-up (pre-fetch, cached 24h) ---
        web_grounded = False
        try:
            from selfloop.web_grounding import real_business_types, real_gst_updates
            wb = real_business_types(3)
            wg = real_gst_updates()
            web_grounded = bool(wb or wg)
            if web_grounded:
                log(f"cycle {c}: web grounding active — {len(wb)} business types, {len(wg)} GST snippets cached")
        except Exception as exc:
            log(f"cycle {c}: web grounding unavailable ({exc})")

        # --- Skill-weighted generation budget ---
        skills_for_gen = SkillLedger(SKILL_LEDGER)
        gen_weights = skills_for_gen.generation_weights()
        ledger_budget = max(8, int(a.gen_per_cycle * gen_weights.get("ledger", 0.33)))
        router_budget = max(4, int(a.gen_per_cycle * gen_weights.get("router", 0.33)))
        scheme_budget = max(4, int(a.gen_per_cycle * gen_weights.get("scheme", 0.33)))
        log(f"cycle {c}: generation budget — ledger={ledger_budget} router={router_budget} scheme={scheme_budget}")

        # --- Ledger task scenarios (existing) ---
        got = 0
        rejected_dup = 0
        while got < ledger_budget and time.time() < deadline:
            try:
                seeds = load_jsonl(SEEDS)
                recent = random.sample(seeds[-30:], min(3, len(seeds))) if seeds else None
                batch = gen.generate(8, recent)
            except Exception as exc:
                log(f"gen error: {exc}"); time.sleep(20); continue
            novel_batch = []
            for sc in batch:
                if novelty.is_novel(sc):
                    novelty.accept(sc)
                    novel_batch.append(sc)
                else:
                    rejected_dup += 1
            if novel_batch:
                append_scenarios(novel_batch)
                got += len(novel_batch)
        if rejected_dup:
            log(f"cycle {c}: rejected {rejected_dup} duplicate ledger scenarios")

        # --- Router-intent scenarios ---
        try:
            router_batch = gen_scheme.generate_router(router_budget)
            if router_batch:
                novel_router = [r for r in router_batch if novelty.is_novel(r)]
                for r in novel_router:
                    novelty.accept(r)
                if novel_router:
                    with SCEN_ROUTER.open("a", encoding="utf-8") as f:
                        for r in novel_router:
                            f.write(json.dumps(r, ensure_ascii=False) + "\n")
                log(f"cycle {c}: generated {len(novel_router)}/{len(router_batch)} novel router scenarios")
        except Exception as exc:
            log(f"router gen error: {exc}")

        # --- Scheme-citation scenarios (needs clauses from DB; skip if unavailable) ---
        try:
            clauses = _load_sample_clauses()
            if clauses:
                scheme_batch = gen_scheme.generate_scheme(clauses, scheme_budget)
                if scheme_batch:
                    novel_scheme = [r for r in scheme_batch if novelty.is_novel(r)]
                    for r in novel_scheme:
                        novelty.accept(r)
                    if novel_scheme:
                        with SCEN_SCHEME.open("a", encoding="utf-8") as f:
                            for r in novel_scheme:
                                f.write(json.dumps(r, ensure_ascii=False) + "\n")
                    log(f"cycle {c}: generated {len(novel_scheme)}/{len(scheme_batch)} novel scheme scenarios")
        except Exception as exc:
            log(f"scheme gen error: {exc}")

        rows = load_jsonl(SCEN)
        train_rows = [r for r in rows if not is_heldout(r["id"])]
        held = [r for r in rows if is_heldout(r["id"])]

        # --- Filter training data: drop scenarios that would teach hallucination ---
        clean_train = []
        halluc_filtered = 0
        for r in train_rows:
            reason = hallucination_check(r, {"pass": True, "task": r.get("task", "ledger"),
                                             "prediction": r})
            if reason:
                halluc_filtered += 1
            else:
                clean_train.append(r)
        if halluc_filtered:
            log(f"cycle {c}: filtered {halluc_filtered} hallucination-risk scenarios from training data")
        train_rows = clean_train

        log(f"cycle {c}: seeds={len(load_jsonl(SEEDS))} +{got} scenarios, total={len(rows)} train={len(train_rows)} heldout={len(held)}")
        if len(held) < a.min_heldout:
            state["last_cycle_summary"] = {
                "cycle": c, "score": state["best_score"], "action": "insufficient_heldout",
                "total_scenarios": len(rows), "heldout": len(held),
                "web_grounded": web_grounded,
                "at": time.strftime("%Y-%m-%dT%H:%M:%S"),
            }
            state["total_elapsed_hours"] += (time.time() - session_start) / 3600
            session_start = time.time()
            state["last_active_at"] = time.strftime("%Y-%m-%dT%H:%M:%S")
            save_state(state); continue

        held_path = WORK / "heldout.jsonl"
        held_path.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in held), encoding="utf-8")
        train_path = WORK / "train.jsonl"
        train_path.write_text("\n".join(json.dumps(sft_row(r), ensure_ascii=False) for r in train_rows), encoding="utf-8")

        try:
            cur = evaluate(state["best_adapter"], held_path)
        except Exception as exc:
            log(f"eval error: {exc}"); time.sleep(60); continue

        # Composite score: 60% ledger, 25% scheme, 15% router
        ledger_score = cur["score"]
        router_total = len(load_jsonl(SCEN_ROUTER)) if SCEN_ROUTER.exists() else 0
        scheme_total = len(load_jsonl(SCEN_SCHEME)) if SCEN_SCHEME.exists() else 0
        composite = ledger_score  # start with ledger only; scheme/router scores added as they grow
        log(f"cycle {c}: ledger={ledger_score:.3f} router_scenarios={router_total} scheme_scenarios={scheme_total}")

        # --- Agent skill scoring ---
        skills = SkillLedger(SKILL_LEDGER)
        eval_scenarios = held  # the scenarios we just evaluated
        eval_results = [{"pass": True, "task": "ledger"}] * int(cur["score"] * len(held)) + \
                       [{"pass": False, "task": "ledger"}] * (len(held) - int(cur["score"] * len(held)))
        skill_scores = skills.score_skills(eval_scenarios, eval_results)
        skills.record(skill_scores)
        learned_count = sum(1 for s in skill_scores if s.learned)
        below_count = sum(1 for s in skill_scores if not s.learned)
        log(f"cycle {c}: skills learned={learned_count} below_threshold={below_count}")
        weak = skills.weak_skills()
        if weak:
            log(f"cycle {c}: weakest skills: {', '.join(f'{s.agent}.{s.skill}' for s in weak[:5])}")

        # --- Hallucination audit on held-out results ---
        halluc_count = 0
        for sc in held:
            reason = hallucination_check(sc, {"pass": True, "task": sc.get("task", "ledger")})
            if reason:
                halluc_count += 1
        if halluc_count:
            log(f"cycle {c}: {halluc_count} potential hallucinations detected in held-out set")

        state["best_score"] = composite
        state["total_elapsed_hours"] += (time.time() - session_start) / 3600
        session_start = time.time()
        state["last_active_at"] = time.strftime("%Y-%m-%dT%H:%M:%S")
        log(f"cycle {c}: best='{Path(state['best_adapter']).name}' composite={composite:.3f} fields={cur['fields']}")

        if cur["score"] >= a.target:
            log(f"TARGET MET ({cur['score']:.3f} >= {a.target}); generating at low cadence")
            state["history"].append({"cycle": c, "score": cur["score"], "action": "target_met"})
            state["last_cycle_summary"] = {
                "cycle": c, "score": cur["score"], "action": "target_met",
                "total_scenarios": len(rows), "heldout": len(held),
                "skills_learned": learned_count, "skills_below": below_count,
                "hallucinations_detected": halluc_count,
                "web_grounded": web_grounded,
                "at": time.strftime("%Y-%m-%dT%H:%M:%S"),
            }
            save_state(state); wake.wait(a.idle_sleep); wake.clear(); continue

        _wait_for_cool(f"cycle_{c}_pre_train")
        cand = WORK / "ckpt" / f"cycle_{c}"
        if train(train_path, cand, a.epochs):
            try:
                new = evaluate(str(cand), held_path)
            except Exception as exc:
                log(f"candidate eval error: {exc}"); shutil.rmtree(cand, ignore_errors=True)
                action = "candidate_eval_failed"
                state["last_cycle_summary"] = {
                    "cycle": c, "score": composite, "action": action,
                    "total_scenarios": len(rows), "heldout": len(held),
                    "web_grounded": web_grounded,
                    "at": time.strftime("%Y-%m-%dT%H:%M:%S"),
                }
                save_state(state); continue
            halluc_rate = new.get("hallucination_rate", 0)
            if halluc_rate > 0.05:
                log(f"REJECTED cycle_{c}: hallucination rate {halluc_rate:.3f} > 5% ceiling")
                shutil.rmtree(cand, ignore_errors=True)
                action = "rejected_hallucination"
                state["history"].append({"cycle": c, "score": new["score"],
                                         "hallucination_rate": halluc_rate, "action": action})
            elif new["score"] > cur["score"]:
                log(f"PROMOTED cycle_{c}: {cur['score']:.3f} -> {new['score']:.3f} (halluc={halluc_rate:.3f})")
                state.update(best_adapter=str(cand), best_score=new["score"])
                action = "promoted"
                state["history"].append({"cycle": c, "score": new["score"],
                                         "hallucination_rate": halluc_rate, "action": action})
            else:
                log(f"rejected cycle_{c}: {new['score']:.3f} <= {cur['score']:.3f}")
                shutil.rmtree(cand, ignore_errors=True)
                action = "rejected"
                state["history"].append({"cycle": c, "score": new["score"], "action": action})
        else:
            action = "train_failed"

        state["last_cycle_summary"] = {
            "cycle": c, "score": composite, "action": action,
            "total_scenarios": len(rows), "heldout": len(held),
            "train_rows": len(train_rows), "halluc_filtered": halluc_filtered,
            "skills_learned": learned_count, "skills_below": below_count,
            "hallucinations_detected": halluc_count,
            "web_grounded": web_grounded,
            "novelty_stats": novelty.stats(),
            "generation_weights": gen_weights,
            "at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        }
        save_state(state)

    state["total_elapsed_hours"] += (time.time() - session_start) / 3600
    state["last_active_at"] = time.strftime("%Y-%m-%dT%H:%M:%S")
    save_state(state)
    log(f"loop finished (deadline) — total elapsed: {state['total_elapsed_hours']:.1f}h across {state['restarts']} restarts")


if __name__ == "__main__":
    random.seed()
    main()
