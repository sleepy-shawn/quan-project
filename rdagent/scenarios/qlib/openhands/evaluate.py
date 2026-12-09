"""Deterministic validation and fixed-model backtest tools for the agent."""

import argparse
import hashlib
import json
import math
import shutil
import subprocess
import time
from pathlib import Path

import numpy as np
import pandas as pd
import yaml
from filelock import FileLock
from jinja2 import Environment, StrictUndefined
from rdagent.scenarios.qlib.experiment.base_features import ALPHA20

TEMPLATE = Path(__file__).resolve().parent.parent / "experiment" / "factor_template"
CONTAINER_PROVIDER = "/root/.qlib/qlib_data/cn_data"


def candidate_digest(workspace: Path) -> str:
    parts = []
    for name in ("hypothesis.json", "factor.py"):
        path = workspace / name
        if path.is_symlink() or not path.is_file() or not path.stat().st_size:
            raise ValueError(f"Write a nonempty {name} before running the experiment tool.")
        parts.append(hashlib.sha256(path.read_bytes()).hexdigest())
    return ":".join(parts)


def read_hypothesis(workspace: Path) -> str:
    hypothesis = json.loads((workspace / "hypothesis.json").read_text(encoding="utf-8"))
    fields = ("name", "hypothesis", "formula", "signal_timing")
    if not isinstance(hypothesis, dict) or any(
        not isinstance(hypothesis.get(field), str) or not hypothesis[field].strip() for field in fields
    ):
        raise ValueError(f"hypothesis.json requires nonempty strings for {', '.join(fields)}.")
    name = hypothesis["name"]
    if name in ALPHA20:
        raise ValueError(f"{name} is already in Alpha20.")
    return name


def docker_run(settings: dict, directory: Path, command: list[str], mounts: list[tuple[Path, str]]) -> None:
    args = [
        "docker",
        "run",
        "--rm",
        "--network",
        "none",
        "--cap-drop",
        "ALL",
        "--security-opt",
        "no-new-privileges",
        "--shm-size",
        "1g",
        "--workdir",
        "/work",
        "-v",
        f"{directory}:/work",
    ]
    for source, destination in mounts:
        args.extend(["-v", f"{source}:{destination}:ro"])
    for option, name in (("--memory", "docker_memory_limit"), ("--cpus", "docker_cpus")):
        if settings.get(name):
            args.extend([option, settings[name]])
    log = directory / "execution.log"
    with log.open("ab") as stream:
        result = subprocess.run(  # noqa: S603
            [*args, settings["image"], *command],
            stdout=stream,
            stderr=subprocess.STDOUT,
            timeout=1800,
        )
    if result.returncode:
        detail = log.read_text(encoding="utf-8", errors="replace")[-3500:]
        raise ValueError(f"Execution failed in {directory}.\n{detail}")


def compute_factor(settings: dict, code: Path, data: Path, directory: Path, name: str) -> pd.DataFrame:
    directory.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(code, directory / "factor.py")
    (directory / "result.h5").unlink(missing_ok=True)
    local_input = directory / "daily_pv.h5"
    local_input.unlink(missing_ok=True)
    local_input.symlink_to("/input/daily_pv.h5")
    docker_run(settings, directory, ["python", "factor.py"], [(data, "/input/daily_pv.h5")])
    output = directory / "result.h5"
    if output.is_symlink() or not output.is_file():
        raise ValueError("factor.py must write result.h5.")
    frame = pd.read_hdf(output, key="data")
    if (
        not isinstance(frame, pd.DataFrame)
        or list(frame.columns) != [name]
        or not pd.api.types.is_numeric_dtype(frame[name])
        or list(frame.index.names) != ["datetime", "instrument"]
        or not pd.api.types.is_datetime64_any_dtype(frame.index.get_level_values("datetime"))
        or not frame.index.is_unique
        or not frame.index.is_monotonic_increasing
    ):
        raise ValueError("Expected a numeric factor column and a unique sorted (datetime, instrument) index.")
    values = frame[name].to_numpy(dtype=float, na_value=np.nan)
    if np.isinf(values).any() or frame[name].nunique() < 2:
        raise ValueError("Factor must have variation and cannot contain infinities.")
    return frame


def validate(settings: dict, run_dir: Path, name: str, digest: str) -> dict:
    workspace = run_dir / "workspace"
    validation_dir = run_dir / "validation"
    validation_dir.mkdir(exist_ok=True)
    dates = settings["dates"]
    raw = pd.read_hdf(settings["factor_data"], key="data")
    timestamps = raw.index.get_level_values("datetime")
    outputs = []
    for split in ("train", "valid"):
        cutoff = pd.Timestamp(dates[f"{split}_end"])
        input_path = validation_dir / f"{split}.h5"
        sample = raw.loc[timestamps <= cutoff]
        if sample.empty:
            raise ValueError(f"No factor input before {cutoff.date()}.")
        if not input_path.exists():
            sample.to_hdf(input_path, key="data")
        frame = compute_factor(settings, workspace / "factor.py", input_path, validation_dir / split, name)
        if not frame.index.isin(sample.index).all():
            raise ValueError(f"{split} output has keys absent from the input.")
        outputs.append(frame)
    train, valid = outputs
    valid_prefix = valid.loc[valid.index.get_level_values("datetime") <= pd.Timestamp(dates["train_end"])]
    if not train.index.equals(valid_prefix.index) or not np.allclose(
        train[name].to_numpy(dtype=float, na_value=np.nan),
        valid_prefix[name].to_numpy(dtype=float, na_value=np.nan),
        equal_nan=True,
    ):
        raise ValueError("Historical factor values changed when later dates were added.")
    later = valid.loc[valid.index.get_level_values("datetime") >= pd.Timestamp(dates["valid_start"]), name]
    if later.nunique() < 2:
        raise ValueError("The validation period must contain varying factor values.")
    close = sample["$close"].sort_index().groupby(level="instrument")
    forward_return = close.shift(-2).div(close.shift(-1)).sub(1).replace([np.inf, -np.inf], np.nan)
    paired = pd.concat([later.rename("factor"), forward_return.rename("label")], axis=1).dropna()
    paired = paired.loc[paired.index.get_level_values("datetime") >= pd.Timestamp(dates["valid_start"])]
    if paired.empty:
        raise ValueError("No observable validation returns overlap with the factor.")
    daily_ic = (
        paired.groupby(level="datetime")
        .apply(lambda day: day["factor"].corr(day["label"], method="spearman") if len(day) >= 10 else np.nan)
        .dropna()
    )
    result = {
        "factor": name,
        "candidate_digest": digest,
        "prefix_check": "passed",
        "validation_rows": len(later),
        "validation_missing_rate": float(later.isna().mean()),
        "validation_rank_ic": float(daily_ic.mean()) if len(daily_ic) else None,
        "validation_ic_days": len(daily_ic),
    }
    if settings.get("research_deadline") and time.time() <= settings["research_deadline"]:
        snapshots = run_dir / "shortlist"
        snapshots.mkdir(exist_ok=True)
        if len(daily_ic) >= 20:
            if candidate_digest(workspace) != digest:
                raise ValueError("Candidate files changed during validation.")
            slot = snapshots / digest.replace(":", "-")
            slot.mkdir(exist_ok=True)
            for filename in ("hypothesis.json", "factor.py"):
                shutil.copyfile(workspace / filename, slot / filename)
            (slot / "validation.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    return result


def model_config(dates: dict, with_factor: bool) -> dict:
    template = Environment(undefined=StrictUndefined, autoescape=False).from_string(
        (TEMPLATE / "conf_combined_factors.yaml").read_text(encoding="utf-8")
    )
    config = yaml.safe_load(
        template.render(
            **dates,
            feature_names=list(ALPHA20),
            feature_expressions=list(ALPHA20.values()),
        )
    )
    config["qlib_init"]["provider_uri"] = CONTAINER_PROVIDER
    if not with_factor:
        handler = config["task"]["dataset"]["kwargs"]["handler"]["kwargs"]
        handler["data_loader"] = handler["data_loader"]["kwargs"]["dataloader_l"][0]
    return config


def score(settings: dict, directory: Path, factor: pd.DataFrame | None) -> dict[str, float]:
    directory.mkdir(exist_ok=True)
    if factor is not None:
        combined = factor.copy()
        combined.columns = pd.MultiIndex.from_product([["feature"], combined.columns])
        combined.to_parquet(directory / "combined_factors_df.parquet")
    (directory / "config.yaml").write_text(
        yaml.safe_dump(model_config(settings["dates"], factor is not None)),
        encoding="utf-8",
    )
    shutil.copyfile(TEMPLATE / "read_exp_res.py", directory / "read_exp_res.py")
    docker_run(
        settings,
        directory,
        ["sh", "-ec", "qrun config.yaml && python read_exp_res.py"],
        [(Path(settings["provider"]), CONTAINER_PROVIDER)],
    )
    series = pd.read_csv(directory / "qlib_res.csv", index_col=0).iloc[:, 0]
    metrics = {str(key): float(value) for key, value in series.items() if math.isfinite(float(value))}
    if not {"IC", "Rank IC"} <= metrics.keys():
        raise ValueError(f"Qlib did not produce finite IC and Rank IC in {directory}.")
    return metrics


def backtest(settings: dict, run_dir: Path, name: str, digest: str) -> dict:
    if settings.get("research_deadline"):
        leaderboard = run_dir / "leaderboard.json"
        if time.time() < settings["research_deadline"] or not leaderboard.is_file():
            raise ValueError("The holdout opens after the harness selects a candidate from the completed search.")
        selected = json.loads(leaderboard.read_text(encoding="utf-8"))[0]
        if selected["candidate_digest"] != digest:
            raise ValueError("The holdout is reserved for the selected candidate.")
    workspace = run_dir / "workspace"
    prior = workspace / "backtest.json"
    if prior.exists():
        result = json.loads(prior.read_text(encoding="utf-8"))
        if result["candidate_digest"] != digest:
            raise ValueError("This experiment already used its holdout. Start a new experiment for changes.")
        return result
    validation = workspace / "validation.json"
    if not validation.exists() or json.loads(validation.read_text(encoding="utf-8"))["candidate_digest"] != digest:
        raise ValueError("Run ./experiment validate successfully for the current candidate first.")
    factor = compute_factor(
        settings,
        workspace / "factor.py",
        Path(settings["factor_data"]),
        run_dir / "full_factor",
        name,
    )
    baseline = score(settings, run_dir / "baseline", None)
    candidate = score(settings, run_dir / "candidate", factor)
    return {
        "factor": name,
        "candidate_digest": digest,
        "baseline": baseline,
        "candidate": candidate,
        "delta": {key: candidate[key] - baseline[key] for key in candidate if key in baseline},
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run_dir", type=Path)
    parser.add_argument("stage", choices=("validate", "backtest"))
    args = parser.parse_args()
    workspace = args.run_dir / "workspace"
    try:
        with FileLock(str(args.run_dir / "evaluation.lock"), timeout=1):
            settings = json.loads((args.run_dir / "settings.json").read_text(encoding="utf-8"))
            digest = candidate_digest(workspace)
            name = read_hypothesis(workspace)
            stage = validate if args.stage == "validate" else backtest
            result = stage(settings, args.run_dir, name, digest)
            if candidate_digest(workspace) != digest:
                raise ValueError("Candidate files changed while the tool was running.")
            text = json.dumps(result, indent=2, allow_nan=False)
            (workspace / f"{'validation' if args.stage == 'validate' else 'backtest'}.json").write_text(
                text + "\n",
                encoding="utf-8",
            )
            print(text)
    except (ValueError, OSError, KeyError, subprocess.SubprocessError) as exc:
        parser.exit(1, f"{exc}\n")


if __name__ == "__main__":
    main()
