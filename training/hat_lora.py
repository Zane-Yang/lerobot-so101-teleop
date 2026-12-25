"""Print the joint LoRA command for the two red-hat runs. No training on import or run."""

import argparse
import json
from pathlib import Path
import shlex
import sys

BASE = Path(__file__).resolve().parents[1]


def module_lora_patterns(args):
    """Build opt-in module ranks while preserving the configured alpha/r ratio."""
    modules = {
        "vision": r"model\.vlm_with_expert\.vlm\.model\.vision_model\..*",
        "language": r"model\.vlm_with_expert\.vlm\.model\.text_model\..*",
        "action": r"model\.vlm_with_expert\.lm_expert\..*",
        "connector": r"model\.vlm_with_expert\.vlm\.model\.connector\..*",
    }
    selected = {name: getattr(args, name + "_lora_rank", None) for name in modules}
    selected = {name: rank for name, rank in selected.items() if rank is not None}
    if not selected:
        return {}, {}
    if min(args.lora_rank, args.lora_alpha, *selected.values()) < 1:
        raise ValueError("LoRA ranks and alpha must be positive")
    ranks = {}
    alphas = {}
    for name, rank in selected.items():
        alpha, remainder = divmod(args.lora_alpha * rank, args.lora_rank)
        if remainder:
            raise ValueError(
                "Choose rank/alpha values that preserve an integer per-module alpha"
            )
        ranks[modules[name]] = rank
        alphas[modules[name]] = alpha
    return ranks, alphas


def build_command(args):
    rank_pattern, alpha_pattern = module_lora_patterns(args)
    train, val = args.train_root.resolve(), args.val_root.resolve()
    if train == val:
        raise ValueError("Use separate training and validation splits")
    model = args.run_dir.resolve() / "training"
    initial = args.init_policy.resolve()
    common = [
        f"--steps={args.steps}",
        f"--output_dir={model}",
        f"--save_freq={args.checkpoint_every}",
        f"--eval_steps={args.checkpoint_every}",
        f"--max_eval_samples={args.validation_samples}",
        f"--log_freq={args.log_every}",
        "--env_eval_freq=0",
        "--wandb.enable=false",
        "--policy.push_to_hub=false",
        f"--dataset.eval_root={val}",
        f"--dataset.eval_repo_id=local/{val.name}",
    ]
    common.append("--eval_per_task=true")
    policy_args = [f"--policy.path={initial}"]
    lora = True
    extra = [
        *policy_args,
        f"--dataset.root={train}",
        f"--dataset.repo_id=local/{train.name}",
        "--dataset.video_backend=pyav",
        f"--batch_size={args.batch_size}",
        "--policy.device=cuda",
        "--policy.use_amp=true",
        f"--num_workers={args.num_workers}",
        "--prefetch_factor=2",
        "--seed=42",
    ]
    extra.extend(
        [
            f"--policy.freeze_vision_encoder={str(not lora).lower()}",
            f"--policy.train_expert_only={str(not lora).lower()}",
            "--policy.train_state_proj=true",
            f"--policy.vlm_model_name={args.assets}",
            "--policy.load_vlm_weights=false",
            f"--policy.optimizer_lr={args.learning_rate}",
            f"--policy.scheduler_decay_steps={args.steps}",
        ]
    )
    if lora:
        # Explicit module paths: default SmolVLA PEFT covers the expert only.
        targets = r"(model\.vlm_with_expert\.(vlm\.model\.(vision_model|text_model)|lm_expert)\..*\.(q_proj|k_proj|v_proj|o_proj|out_proj)|model\.vlm_with_expert\.vlm\.model\.connector\.modality_projection\.proj)"
        projections = [
            "state_proj",
            "action_in_proj",
            "action_out_proj",
            "action_time_mlp_in",
            "action_time_mlp_out",
        ]
        extra.extend(
            [
                "--peft.method_type=LORA",
                f"--peft.r={args.lora_rank}",
                f"--peft.lora_alpha={args.lora_alpha}",
                f"--peft.target_modules={targets}",
                "--peft.full_training_modules=" + json.dumps(projections),
            ]
        )
        if rank_pattern:
            extra.extend(
                [
                    "--peft.rank_pattern=" + json.dumps(rank_pattern),
                    "--peft.alpha_pattern=" + json.dumps(alpha_pattern),
                ]
            )
    return [sys.executable, "-u", str(BASE / "tools/smolvla_train.py"), *extra, *common]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for option in ("train-root", "val-root", "init-policy", "assets", "run-dir"):
        parser.add_argument("--" + option, type=Path, required=True)
    parser.add_argument("--language-lora-rank", type=int, choices=[32, 64], default=32)
    parser.set_defaults(
        lora_rank=32,
        lora_alpha=64,
        steps=40000,
        checkpoint_every=2500,
        validation_samples=0,
        log_every=100,
        learning_rate=1e-4,
        batch_size=2,
        num_workers=2,
    )
    args = parser.parse_args()
    if args.language_lora_rank == 32:
        args.language_lora_rank = None
    print(shlex.join(build_command(args)))
