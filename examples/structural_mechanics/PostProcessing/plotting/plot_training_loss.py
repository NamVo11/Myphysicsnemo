"""Convert a TensorBoard training loss series into CSV and PNG."""
from __future__ import annotations

import csv
from pathlib import Path


def find_training_log(output_dir: Path, explicit: str | None) -> Path | None:
    """Find TensorBoard data inside output or in its run directory.

    Never guess when multiple log folders are present.
    """
    if explicit is not None:
        path = Path(explicit).expanduser().resolve()
        if not path.is_dir():
            raise FileNotFoundError(f"TensorBoard directory does not exist: {path}")
        if not any(path.rglob("events.out.tfevents.*")):
            raise FileNotFoundError(f"No TensorBoard event files under {path}")
        return path

    candidates = []
    for base in (output_dir, output_dir.parent):
        for folder in sorted(base.glob("tensorboard*")):
            if folder.is_dir() and any(folder.rglob("events.out.tfevents.*")):
                candidates.append(folder.resolve())
        if any(base.glob("events.out.tfevents.*")):
            candidates.append(base.resolve())
    candidates = sorted(set(candidates))
    if len(candidates) > 1:
        print(
            f"Multiple TensorBoard log directories detected: {candidates}; "
            "pass --tensorboard-dir explicitly. Skipping training plot."
        )
        return None
    return candidates[0] if candidates else None


def export_training_loss(tb_dir: Path, destination: Path) -> list[Path]:
    """Read scalar 'loss' logged per epoch by train.py."""
    try:
        from tensorboard.backend.event_processing import event_accumulator
    except ImportError as exc:
        raise RuntimeError(
            "TensorBoard is required for training-loss export: pip install tensorboard"
        ) from exc
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    acc = event_accumulator.EventAccumulator(
        str(tb_dir),
        size_guidance={event_accumulator.SCALARS: 0}
    )
    acc.Reload()
    tags = acc.Tags().get("scalars", [])
    tag = next((name for name in ("loss", "train/loss") if name in tags), None)
    if tag is None:
        raise ValueError(f"No training loss scalar tag found in {tb_dir}; available: {tags}")
    values = sorted(acc.Scalars(tag), key=lambda entry: (entry.step, entry.wall_time))
    # If training was resumed, retain the latest entry for each epoch.
    per_step = {int(x.step): float(x.value) for x in values}
    if not per_step:
        raise ValueError(f"No training-loss values found in {tb_dir}")

    destination.mkdir(parents=True, exist_ok=True)
    csv_path = destination / "training_loss.csv"
    with csv_path.open("w", newline="", encoding="utf-8") as fp:
        writer = csv.writer(fp)
        writer.writerow(["epoch", "training_loss"])
        for step, loss in sorted(per_step.items()):
            writer.writerow([step + 1, loss])

    xs = [step + 1 for step in sorted(per_step)]
    ys = [per_step[step] for step in sorted(per_step)]
    fig, ax = plt.subplots(figsize=(8, 4.6))
    if min(ys) > 0:
        ax.semilogy(xs, ys, linewidth=1.4)
    else:
        ax.plot(xs, ys, linewidth=1.4)
    ax.set(title="Training evolution", xlabel="Epoch", ylabel="Training MSE loss")
    ax.grid(alpha=0.3)
    fig.tight_layout()
    image_path = destination / "training_loss.png"
    fig.savefig(image_path, dpi=220)
    plt.close(fig)
    return [csv_path, image_path]
