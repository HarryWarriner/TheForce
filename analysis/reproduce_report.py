"""Reproduce report cohorts without changing original data."""

import argparse
import hashlib
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]

DEV = (
    "stationary",
    "gyro_calibration",
    "coordinate_alignment",
    "relative_orientation",
    "sensor_fusion",
    "threshold_validation",
)

VAL = (
    "20261204T225422_804748Z",
    "20261204T230339_992561Z",
    "20261204T231020_158241Z",
)

BASE = (
    "20261205_203120_669018",
    "20261205_204514_708520",
)

FIX = (
    "20261206_013500_466662",
    "20261206_013627_550875",
)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--out",
        type=Path,
        default=Path("figures/reproduced"),
    )
    args = parser.parse_args()

    out = args.out.resolve()
    base_out = out
    counter = 1

    while out.exists():
        out = base_out.parent / f"{base_out.name}_{counter}"
        counter += 1

    print(f"Saving results to: {out}")

    out.mkdir(parents=True)
    manifest = []

    def stage(src, dst, cohort):
        shutil.copytree(src, dst)

        for file in sorted(src.iterdir()):
            if file.is_file():
                manifest.append(
                    dict(
                        cohort=cohort,
                        path=file.relative_to(ROOT).as_posix(),
                        sha256=hashlib.sha256(file.read_bytes()).hexdigest(),
                    )
                )

    def call(module, *args):
        subprocess.run(
            [
                sys.executable,
                "-m",
                "analysis." + module,
                *map(str, args),
            ],
            cwd=ROOT,
            check=True,
        )

    with tempfile.TemporaryDirectory() as tmp:
        t = Path(tmp)

        raw = ROOT / "data/raw"
        emb = ROOT / "data/standalone"

        dev = t / "dev"
        threshold = t / "threshold"
        public = t / "public"
        baseline = t / "baseline"
        fixed = t / "fixed"
        py = t / "python"

        from .dataset_selection import select

        groups, notes = select(ROOT)

        roots = {
            "public_python": py,
            "controlled_python": dev,
            "original_threshold_validation": threshold,
            "public_embedded": public,
            "corrected_directional": fixed,
            "initial_directional": baseline,
            "embedded_reference": t / "embedded_reference",
        }

        for cohort, folders in groups.items():
            for src in folders:
                stage(
                    src,
                    roots[cohort] / src.parent.name / src.name,
                    cohort,
                )

        (out / "selection_notes.txt").write_text(
            "\n".join(notes),
            encoding="utf-8",
        )

        for kind in (
            "relative_orientation",
            "threshold_validation",
        ):
            for folder in (dev / kind).iterdir():
                shutil.copytree(
                    folder,
                    threshold / kind / folder.name,
                )

        pd.DataFrame(manifest).to_csv(
            out / "input_manifest.csv",
            index=False,
        )

        call(
            "run_analysis",
            "--data",
            dev,
            "--out",
            out / "metrics",
            "--figures",
            out / "core",
        )

        call(
            "generate_report_figures",
            "--data",
            dev,
            "--out",
            out / "report",
        )

        call(
            "threshold_optimisation",
            "--data",
            threshold,
            "--out",
            out / "threshold",
            *[
                value
                for validation_id in VAL
                for value in ("--validation", validation_id)
            ],
        )

        call(
            "embedded_analysis",
            "--root",
            t / "embedded_reference",
            "--out",
            out / "embedded",
        )

        call(
            "embedded_analysis",
            "--root",
            fixed,
            "--out",
            out / "direction_corrected",
        )

        call(
            "embedded_analysis",
            "--root",
            baseline,
            "--out",
            out / "direction_initial",
        )

        call(
            "accelerometer_analysis",
            "--raw",
            dev,
            "--standalone",
            public,
            "--out",
            out / "accelerometer",
        )

        call(
            "daily_recordings",
            "--raw",
            py,
            "--embedded",
            public,
            "--out",
            out / "daily",
        )

        call(
            "dataset_coverage",
            "--raw",
            py,
            "--embedded",
            public,
            "--out",
            out / "dataset",
        )

        call(
            "plot_appendix_figures",
            "--input",
            out,
            "--out",
            out / "appendix",
        )

        call(
            "plot_communication",
            "--csv",
            out / "embedded/communication_metrics.csv",
            "--out",
            out / "embedded",
        )

        # Calculate state agreement across labelled intervals.
        rows = []

        for source, root in (
            ("Python", py),
            ("Embedded", public),
        ):
            files = set(root.glob("daily_recordings/*/processed_data.csv")) | set(
                root.glob("11_daily_recording/*/processed_data.csv")
            )

            for file in sorted(files):
                data = pd.read_csv(file)
                label_file = file.parent / "action_labels.csv"

                if not label_file.exists():
                    continue

                labels = pd.read_csv(label_file)
                used = pd.Series(False, index=data.index)

                for label in labels.to_dict("records"):
                    expected = label.get("expected_hand")

                    if expected not in (
                        "HAND_OPEN",
                        "HAND_CLOSED",
                        "HAND_UNKNOWN",
                    ):
                        continue

                    mask = (
                        (data.elapsed_s >= label["start_s"])
                        & (data.elapsed_s < label["end_s"])
                        & ~used
                    )

                    used |= mask

                    columns = (
                        ("candidate", "confirmed")
                        if source == "Python"
                        else ("candidate_derived",)
                    )

                    for column in columns:
                        if column not in data or not mask.any():
                            continue

                        values = data.loc[mask, column]

                        rows.append(
                            dict(
                                source=source,
                                state=column,
                                session=file.parent.name,
                                samples=len(values),
                                correct=int((values == expected).sum()),
                                nonclosed=(
                                    len(values) if expected != "HAND_CLOSED" else 0
                                ),
                                false_closed=int(
                                    (
                                        (values == "HAND_CLOSED")
                                        & (expected != "HAND_CLOSED")
                                    ).sum()
                                ),
                            )
                        )

        state_data = pd.DataFrame(rows)

        state_data.to_csv(
            out / "state_intervals.csv",
            index=False,
        )

        summary = state_data.groupby(
            ["source", "state"],
            as_index=False,
        )[["samples", "correct", "nonclosed", "false_closed"]].sum()

        summary["agreement_pct"] = 100 * summary.correct / summary.samples

        summary.to_csv(
            out / "state_summary.csv",
            index=False,
        )

        # Replay directional command predictions.
        direction_data = pd.read_csv(out / "direction_initial/command_accuracy.csv")

        direction_data["replayed"] = direction_data.predicted.replace(
            dict(
                w="s",
                s="w",
                q="z",
                z="q",
                e="c",
                c="e",
            )
        )

        direction_data["replay_correct"] = (
            direction_data.replayed == direction_data.expected
        ).astype(int)

        direction_data.to_csv(
            out / "direction_initial/replay.csv",
            index=False,
        )

        # Generate directional confusion matrices.
        keys = list("wsadqezcx")
        columns = keys + ["N/A"]

        matrix_sources = [
            (
                "direction_replay",
                direction_data,
                "replayed",
            ),
            (
                "direction_corrected_completed",
                pd.read_csv(out / "direction_corrected/command_accuracy.csv").loc[
                    lambda df: df["session"].str.replace("\\", "/", regex=False)
                    == "control_accuracy/20261206_013627_550875"
                ],
                "predicted",
            ),
        ]

        for name, data, column in matrix_sources:
            matrix = pd.crosstab(
                data.expected,
                data[column],
            ).reindex(
                index=keys,
                columns=columns,
                fill_value=0,
            )

            matrix.to_csv(out / f"{name}.csv")

            fig, ax = plt.subplots(figsize=(4.5, 4))

            ax.imshow(matrix, cmap="Blues")

            ax.set_xticks(
                range(len(columns)),
                columns,
                rotation=45,
                ha="right",
            )

            ax.set_yticks(
                range(len(keys)),
                keys,
            )

            ax.set(
                xlabel="Generated command",
                ylabel="Intended command",
                title=name.replace("_", " "),
            )

            for i in range(len(keys)):
                for j in range(len(columns)):
                    if matrix.iloc[i, j]:
                        ax.text(
                            j,
                            i,
                            matrix.iloc[i, j],
                            ha="center",
                            va="center",
                        )

            fig.tight_layout()
            fig.savefig(out / f"{name}.pdf")
            plt.close(fig)

        # Plot embedded daily agreement by session.
        embedded_daily = pd.read_csv(out / "daily/daily_by_session.csv").query(
            "source == 'Embedded'"
        )

        fig, ax = plt.subplots(figsize=(6, 2.8))

        bars = ax.bar(
            [f"S{i + 1}" for i in range(len(embedded_daily))],
            embedded_daily.agreement_pct,
        )

        ax.bar_label(
            bars,
            fmt="%.1f%%",
            fontsize=8,
        )

        overall = 100 * embedded_daily.correct.sum() / embedded_daily.samples.sum()

        ax.axhline(
            overall,
            ls="--",
            label=f"Overall {overall:.2f}%",
        )

        ax.set(
            ylim=(0, 115),
            ylabel="Configuration agreement (%)",
            xlabel="Recording session",
        )

        ax.legend()
        fig.tight_layout()

        fig.savefig(out / "daily/embedded_agreement_by_session.pdf")

        plt.close(fig)

        call("extended_commands", "--embedded", public, "--out", out / "daily")

        print(
            "Initial / replay:",
            len(direction_data),
            direction_data.correct.sum(),
            direction_data.replay_correct.sum(),
        )

        print(summary.to_string(index=False))


if __name__ == "__main__":
    main()
