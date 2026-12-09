"""Launch one OpenHands conversation for the complete factor experiment."""

import argparse
import json
import os
import shlex
import shutil
import subprocess
import sys
import time
from pathlib import Path
from tempfile import mkdtemp

from rdagent.app.qlib_rd_loop.conf import FactorBasePropSetting

PROFILE = Path(__file__).resolve().parent
REPO = PROFILE.parents[3]
DEFAULT_BRIEF = "Propose one distinct daily CSI300 price-volume factor to add to the Alpha20 baseline."


def render_instruction(brief: str, dates: dict[str, str | None], *, multi_agent: bool = False) -> str:
    template = PROFILE / ("orchestrator/instruction.md" if multi_agent else "instruction.md")
    return template.read_text(encoding="utf-8").format(
        brief=brief,
        splits="\n".join(
            f"- {split}: {dates[f'{split}_start']} to {dates[f'{split}_end'] or 'last available date'}"
            for split in ("train", "valid", "test")
        ),
        finance_skill=(PROFILE / "finance_skill.md").read_text(encoding="utf-8").strip(),
        workflow=(PROFILE / "workflow.md").read_text(encoding="utf-8").strip(),
    )


def run_experiment(
    brief: str | None = None,
    research_seconds: int = 0,
    *,
    multi_agent: bool = False,
    no_continue: bool = False,
    request_timeout: int = 180,
) -> Path:
    if multi_agent and research_seconds <= 0:
        raise ValueError("Multi-agent mode requires a positive research duration.")
    if request_timeout <= 0:
        raise ValueError("Request timeout must be positive.")
    proxy_key = os.getenv("RDAGENT_OPENHANDS_PROXY_KEY") or os.getenv("LITELLM_PROXY_API_KEY")
    if not proxy_key:
        raise RuntimeError("Set RDAGENT_OPENHANDS_PROXY_KEY for the LiteLLM endpoint.")
    model = os.getenv("RDAGENT_OPENHANDS_MODEL", "rdagent-deepseek")
    python = Path(os.getenv("RDAGENT_OPENHANDS_PYTHON", str(REPO / ".venv-openhands/bin/python"))).expanduser()
    python = python.absolute()
    factor_dir = Path(os.getenv("FACTOR_COSTEER_DATA_FOLDER", "git_ignore_folder/factor_implementation_source_data"))
    source = Path(os.getenv("RDAGENT_FACTOR_DATA", str(factor_dir / "daily_pv.h5"))).expanduser().resolve()
    provider = Path(os.getenv("RDAGENT_QLIB_DATA", "~/.qlib/qlib_data/cn_data")).expanduser().resolve()
    for path, check in ((python, python.is_file()), (source, source.is_file()), (provider, provider.is_dir())):
        if not check:
            raise FileNotFoundError(path)
    dates = {
        key: value
        for key, value in FactorBasePropSetting().model_dump().items()
        if key in {"train_start", "train_end", "valid_start", "valid_end", "test_start", "test_end"}
    }
    image = os.getenv("RDAGENT_QLIB_IMAGE", os.getenv("QLIB_DOCKER_IMAGE", "local_qlib:latest"))
    subprocess.run(["docker", "image", "inspect", image], check=True, stdout=subprocess.DEVNULL)  # noqa: S603

    output_root = Path(os.getenv("RDAGENT_OPENHANDS_OUTPUT", "log/openhands")).expanduser().resolve()
    output_root.mkdir(parents=True, exist_ok=True)
    run_dir = Path(mkdtemp(prefix="factor-", dir=output_root))
    workspace = run_dir / "workspace"
    workspace.mkdir()
    print(f"OpenHands experiment artifacts: {run_dir}", flush=True)
    instruction = render_instruction(brief or DEFAULT_BRIEF, dates, multi_agent=multi_agent)
    deadline = time.time() + research_seconds if research_seconds > 0 else 0
    if deadline and multi_agent:
        instruction += f"\nThe research budget is {research_seconds / 60:g} minutes across all four roles.\n"
        for role in ("hypothesis", "implementation", "feedback"):
            snapshot = workspace / "roles" / role
            snapshot.mkdir(parents=True)
            shutil.copyfile(PROFILE / role / "instruction.md", snapshot / "instruction.md")
    elif deadline:
        instruction += (
            f"\n## Timed research override\n\nFor {research_seconds / 60:g} minutes, propose several economically distinct "
            "factors in sequence. Each new candidate replaces hypothesis.json and factor.py. Run ./experiment validate "
            "for every candidate and keep notes in research.md. The harness separately archives valid candidates. "
            "Validation Rank IC measures daily cross-sectional Spearman correlation against next-day-to-following-day "
            "close returns, using only the available OHLCV stock panel and labels inside validation. "
            "Use a positive-oriented signal and weigh robustness, coverage and distinctness. The harness selects by "
            "highest mean validation Rank IC, then runs one holdout comparison. Your role before the deadline is "
            "research and validation. Do not run or inspect a holdout during research.\n"
        )
    if deadline and no_continue:
        instruction += "\n" + (PROFILE / "continuous_research.md").read_text(encoding="utf-8")
    (workspace / "instruction.md").write_text(instruction, encoding="utf-8")
    (run_dir / "settings.json").write_text(
        json.dumps(
            {
                "factor_data": str(source),
                "provider": str(provider),
                "image": image,
                "model": model,
                "request_timeout": request_timeout,
                "no_continue": no_continue,
                "docker_memory_limit": os.getenv("RDAGENT_QLIB_MEMORY_LIMIT"),
                "docker_cpus": os.getenv("RDAGENT_QLIB_CPUS"),
                "dates": dates,
                "research_deadline": deadline,
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    command = shlex.join(
        [
            sys.executable,
            "-m",
            "rdagent.scenarios.qlib.openhands.evaluate",
            str(run_dir),
        ]
    )
    helper = workspace / "experiment"
    helper.write_text(f'#!/bin/sh\nexport PYTHONPATH={shlex.quote(str(REPO))}\nexec {command} "$@"\n', encoding="utf-8")
    helper.chmod(0o700)

    child_env = {
        key: os.environ[key]
        for key in (
            "PATH",
            "LANG",
            "LC_ALL",
            "TMPDIR",
            "SSL_CERT_FILE",
            "SSL_CERT_DIR",
            "DOCKER_HOST",
            "PYTHONPYCACHEPREFIX",
        )
        if key in os.environ
    }
    child_env["PATH"] = os.pathsep.join((str(python.parent), child_env.get("PATH", os.defpath)))
    child_env["LITELLM_LOCAL_MODEL_COST_MAP"] = "True"
    with (run_dir / "runner.log").open("w", encoding="utf-8") as log:
        try:
            result = subprocess.run(  # noqa: S603
                [
                    str(python),
                    str(PROFILE / "runner.py"),
                    "--workspace",
                    str(workspace),
                    "--trajectory",
                    str(run_dir / "trajectory.jsonl"),
                    "--proxy-url",
                    os.getenv("RDAGENT_OPENHANDS_PROXY_URL")
                    or os.getenv("LITELLM_PROXY_API_BASE", "http://127.0.0.1:4011"),
                    "--model",
                    model,
                    "--research-deadline",
                    str(deadline),
                    "--request-timeout",
                    str(request_timeout),
                    *(["--multi-agent"] if multi_agent else []),
                    *(["--no-continue"] if no_continue else []),
                ],
                input=proxy_key,
                text=True,
                cwd=workspace,
                env=child_env,
                stdout=log,
                stderr=subprocess.STDOUT,
                timeout=research_seconds + 90 if deadline else None,
            )
        except subprocess.TimeoutExpired:
            if not deadline:
                raise
            result = None
    if result is not None and result.returncode:
        raise RuntimeError(f"OpenHands exited with status {result.returncode}. See {run_dir / 'runner.log'}")

    from rdagent.scenarios.qlib.openhands.evaluate import candidate_digest

    if deadline:
        if not any((run_dir / "shortlist").glob("*/validation.json")):
            raise RuntimeError(f"No candidate passed validation. See {run_dir}")
        while time.time() < deadline:
            time.sleep(min(30, max(0, deadline - time.time())))
        candidates = [
            (json.loads(path.read_text(encoding="utf-8")), path.parent)
            for path in (run_dir / "shortlist").glob("*/validation.json")
        ]
        if not candidates:
            raise RuntimeError(f"No candidate passed validation before the deadline. See {run_dir}")
        ranked = sorted(candidates, key=lambda item: (-item[0]["validation_rank_ic"], item[0]["candidate_digest"]))
        (run_dir / "leaderboard.json").write_text(json.dumps([item[0] for item in ranked], indent=2), encoding="utf-8")
        best, winner = ranked[0]
        for name in ("hypothesis.json", "factor.py", "validation.json"):
            shutil.copyfile(winner / name, workspace / name)
        subprocess.run([str(helper), "backtest"], cwd=workspace, check=True)  # noqa: S603
        comparison = json.loads((workspace / "backtest.json").read_text(encoding="utf-8"))
        timeout_note = (
            "The model request exhausted its timeout retries during research.\n\n"
            if (run_dir / "request-timeout.txt").is_file()
            else ""
        )
        (workspace / "report.md").write_text(
            f"# Timed factor experiment\n\nSelected **{best['factor']}** from {len(ranked)} validated candidates "
            f"by mean validation Rank IC ({best['validation_rank_ic']:.5f}).\n\n"
            f"{timeout_note}"
            f"Holdout IC was {comparison['baseline']['IC']:.5f} for Alpha20 and "
            f"{comparison['candidate']['IC']:.5f} with the selected factor. "
            f"Holdout Rank IC was {comparison['baseline']['Rank IC']:.5f} and "
            f"{comparison['candidate']['Rank IC']:.5f}, respectively.\n",
            encoding="utf-8",
        )

    evidence = [workspace / name for name in ("validation.json", "backtest.json")]
    report = workspace / "report.md"
    if (
        not all(path.is_file() for path in evidence)
        or not report.is_file()
        or not report.read_text(encoding="utf-8").strip()
    ):
        raise RuntimeError(f"The experiment stopped before writing the validation, backtest and report. See {run_dir}")
    digest = candidate_digest(workspace)
    if any(json.loads(path.read_text(encoding="utf-8"))["candidate_digest"] != digest for path in evidence):
        raise RuntimeError(f"The hypothesis or factor differs from the evaluated candidate. See {run_dir}")
    print(f"Report: {report}", flush=True)
    return run_dir


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--brief")
    parser.add_argument("--research-seconds", type=int, default=0)
    parser.add_argument("--multi-agent", action="store_true")
    parser.add_argument("--no-continue", action="store_true")
    parser.add_argument("--request-timeout", type=int, default=180)
    args = parser.parse_args()
    run_experiment(
        args.brief,
        args.research_seconds,
        multi_agent=args.multi_agent,
        no_continue=args.no_continue,
        request_timeout=args.request_timeout,
    )
