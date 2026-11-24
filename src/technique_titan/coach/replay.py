"""Replay frozen wording probes with templates or a local MLX snapshot."""
import argparse
import hashlib
import json
import platform
import statistics
import time
from datetime import date
from importlib.metadata import version
from pathlib import Path

from technique_titan.coach.draft_paraphrases import SYSTEM_PROMPT, parse_tip, plan_from_row, tip_errors
from technique_titan.coach.wording import wording_contract, WORDING_INSTRUCTION
from technique_titan.coach.eval_adapter import PROBE, prompt_messages, read_jsonl
from technique_titan.coaching import load_coaching_config, lookup_variant


def inputs(path: Path):
    if path.suffix == ".jsonl":
        for i, row in enumerate(read_jsonl(path), 1):
            yield f"probe-{i:02}", plan_from_row(row), prompt_messages(row)
        return
    for scenario in json.loads(path.read_text()):
        previous = None
        for frame in scenario["frames"]:
            key = frame["expected"]
            if key and key != previous:
                hand, criterion, direction = key.split("|")
                observed = next(o for o in frame["observed"] if o["hand"] == hand and o["criterion"] == criterion)
                yield f"{scenario['id']}-{frame['at']}", dict(hand=hand, criterion=criterion,
                    severity=observed["severity"], direction=direction, tip_kind="live",
                    score=30 if observed["severity"] == "critical" else 65), None
            elif not key:
                yield None, None, None
            previous = key


def run(probes: Path, snapshot: Path | None) -> dict:
    started = time.perf_counter()
    if snapshot:
        import mlx.core as mx
        from mlx_lm import generate, load

        model, tokenizer = load(str(snapshot))
        device = mx.device_info()["device_name"]
    config = load_coaching_config()
    load_ms = (time.perf_counter() - started) * 1000
    cases = []
    suppressed = 0
    for case_id, plan, messages in inputs(probes):
        if case_id is None:
            suppressed += 1
            continue
        template = lookup_variant(config, plan["criterion"], plan["severity"], plan["direction"],
                                  user_id=None, plan_key=case_id, on=date(2026, 11, 18))
        reference = {"problem": template.problem, "fix": template.fix}
        if messages is None:
            plan["wording"] = wording_contract(plan, config, template.problem, template.fix)
            short = {k: v for k, v in plan.items() if k != "hand"}
            messages = [dict(role="system", content=SYSTEM_PROMPT + WORDING_INSTRUCTION),
                        dict(role="user", content=json.dumps(short, separators=(",", ":")))]
        begin = time.perf_counter()
        if snapshot:
            prompt = tokenizer.apply_chat_template(messages, add_generation_prompt=True,
                                                   enable_thinking=False)
            tip = parse_tip(generate(model, tokenizer, prompt=prompt, max_tokens=64))
        else:
            tip = reference
        elapsed = (time.perf_counter() - begin) * 1000
        errors = ["invalid_json"] if tip is None else tip_errors(tip, plan)
        cases.append(dict(id=case_id, plan=plan, candidate=tip, displayed=reference if errors else tip,
                          errors=errors, elapsed_ms=round(elapsed, 1)))
    template_sha = hashlib.sha256((PROBE.parents[2] / "config/coaching.yaml").read_bytes()).hexdigest()
    times = sorted(c["elapsed_ms"] for c in cases)
    return dict(fixture_sha256=hashlib.sha256(probes.read_bytes()).hexdigest(),
                model=str(snapshot or "template"), revision=snapshot.name if snapshot else template_sha,
                template_sha256=template_sha,
                device=device if snapshot else platform.machine(), license="Apache-2.0" if snapshot and "Qwen3.5" in str(snapshot) else None,
                runtime=version("mlx-lm") if snapshot else platform.python_version(),
                tokenizer="snapshot chat template, enable_thinking=False" if snapshot else None,
                decoding="greedy, 64 new tokens" if snapshot else None, load_ms=round(load_ms, 1),
                eligible=len(cases), suppressed=suppressed, fallback_rate=sum(bool(c["errors"]) for c in cases)/len(cases) if cases else None,
                median_ms=statistics.median(times) if times else None, p95_ms=times[(95*len(times)-1)//100] if times else None, cases=cases)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--snapshot", type=Path, help="Downloaded 4-bit MLX model snapshot directory")
    parser.add_argument("--probes", type=Path, default=PROBE)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    report = run(args.probes, args.snapshot)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2) + "\n")
    print({k: v for k, v in report.items() if k != "cases"})
