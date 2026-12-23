"""Render a zoomed-out Kubernetes cluster architecture diagram (names only)."""

import matplotlib.pyplot as plt
import matplotlib.patches as mpatches
from matplotlib.patches import FancyBboxPatch, FancyArrowPatch


NAVY = "#14143C"
BLUE = "#2E5C8A"
TEAL = "#2E8A8A"
ORANGE = "#C46A1E"
GREY = "#5A5A5A"
LIGHT = "#F2F4F8"


def node(ax, cx, cy, w, h, label, color):
    box = FancyBboxPatch(
        (cx - w / 2, cy - h / 2), w, h,
        boxstyle="round,pad=0.02,rounding_size=0.12",
        linewidth=2.0, edgecolor=color, facecolor="white", zorder=2,
    )
    ax.add_patch(box)
    ax.text(cx, cy, label, ha="center", va="center",
            fontsize=12, fontweight="bold", color=color, zorder=3)
    return (cx, cy, w, h)


def edge(ax, p1, p2, color=GREY, style="->", lw=1.6, label=None,
         label_pos=0.5, label_dy=0.18, ls="-"):
    a = FancyArrowPatch(
        p1, p2, arrowstyle=style, mutation_scale=16,
        color=color, lw=lw, zorder=1, linestyle=ls,
        shrinkA=4, shrinkB=4,
    )
    ax.add_patch(a)
    if label:
        mx = p1[0] + (p2[0] - p1[0]) * label_pos
        my = p1[1] + (p2[1] - p1[1]) * label_pos + label_dy
        ax.text(mx, my, label, fontsize=9, color=color,
                ha="center", va="center",
                bbox=dict(boxstyle="round,pad=0.20", fc="white",
                          ec="none", alpha=0.95),
                zorder=4)


def main():
    fig, ax = plt.subplots(figsize=(14, 8))
    ax.set_xlim(0, 14)
    ax.set_ylim(0, 8)
    ax.axis("off")
    fig.patch.set_facecolor(LIGHT)
    ax.set_facecolor(LIGHT)

    ax.text(7, 7.55, "Kubernetes Cluster Architecture — TaskScheduler",
            ha="center", va="center", fontsize=16, fontweight="bold", color=NAVY)

    # Row 1
    client = node(ax, 2.0, 6.5, 2.8, 0.8, "Client", GREY)
    api    = node(ax, 7.0, 6.5, 3.0, 0.8, "Kubernetes API", NAVY)
    annot  = node(ax, 12.0, 6.5, 3.0, 0.8, "Node annotations", NAVY)

    # Row 2
    controller = node(ax, 4.0, 4.5, 3.4, 0.9, "ts-controller", BLUE)
    scheduler  = node(ax, 10.0, 4.5, 3.4, 0.9, "ts-scheduler", TEAL)

    # Row 3 — worker fleet
    fs   = node(ax, 2.2, 2.3, 2.8, 0.8, "ts-fileserver",  ORANGE)
    bw   = node(ax, 5.8, 2.3, 2.8, 0.8, "ts-bw-probe",    ORANGE)
    th   = node(ax, 9.4, 2.3, 2.8, 0.8, "ts-thermal",     ORANGE)
    pods = node(ax, 7.0, 0.7, 5.0, 0.9, "Task Pods (workers)", ORANGE)

    # --- Interactions ---
    # Client submits to API
    edge(ax, (client[0] + client[2] / 2, client[1]),
             (api[0] - api[2] / 2, api[1]),
         label="submit Workflow")

    # Controller <-> API
    edge(ax, (controller[0] + 0.6, controller[1] + controller[3] / 2),
             (api[0] - 1.0, api[1] - api[3] / 2),
         color=BLUE, label="watch / create Pods", label_dy=0.20)

    # Scheduler <-> API
    edge(ax, (scheduler[0] - 0.6, scheduler[1] + scheduler[3] / 2),
             (api[0] + 1.0, api[1] - api[3] / 2),
         color=TEAL, label="watch / bind Pods", label_dy=0.20)

    # Scheduler reads annotations
    edge(ax, (scheduler[0] + scheduler[2] / 2, scheduler[1]),
             (annot[0] - annot[2] / 2, annot[1] - 0.1),
         color=TEAL, label="read", label_dy=0.18)

    # DaemonSets write annotations
    edge(ax, (th[0], th[1] + th[3] / 2),
             (annot[0] - 0.4, annot[1] - annot[3] / 2),
         color=ORANGE, ls=":", label="write ts.io/*",
         label_pos=0.85, label_dy=0.18)
    edge(ax, (bw[0], bw[1] + bw[3] / 2),
             (annot[0] - 0.8, annot[1] - annot[3] / 2),
         color=ORANGE, ls=":")

    # Controller creates Pods (down to pods)
    edge(ax, (controller[0], controller[1] - controller[3] / 2),
             (pods[0] - 1.2, pods[1] + pods[3] / 2),
         color=BLUE, ls="--", label="create Pod", label_dy=0.18)

    # Scheduler binds Pods (down to pods)
    edge(ax, (scheduler[0], scheduler[1] - scheduler[3] / 2),
             (pods[0] + 1.2, pods[1] + pods[3] / 2),
         color=TEAL, label="bind Pod", label_dy=0.18)

    # Pods <-> fileserver (Channel B)
    edge(ax, (pods[0] - pods[2] / 2 + 0.5, pods[1] + pods[3] / 2),
             (fs[0], fs[1] - fs[3] / 2),
         color=ORANGE, style="<->", label="Channel B (wget)", label_dy=0.18)

    # bw-probe pings fileserver
    edge(ax, (bw[0] - 0.6, bw[1] - bw[3] / 2 + 0.1),
             (fs[0] + fs[2] / 2 - 0.1, fs[1] - 0.05),
         color=ORANGE, ls=":", label="probe", label_dy=0.18)

    # Legend
    legend = [
        mpatches.Patch(color=NAVY,   label="Kubernetes core"),
        mpatches.Patch(color=BLUE,   label="ts-controller"),
        mpatches.Patch(color=TEAL,   label="ts-scheduler"),
        mpatches.Patch(color=ORANGE, label="Data plane / DaemonSets"),
    ]
    ax.legend(handles=legend, loc="lower center", ncol=4,
              bbox_to_anchor=(0.5, -0.02), frameon=False, fontsize=10)

    out = r"C:\work_proj\TaskScheduler\thesis\cluster_architecture.png"
    fig.savefig(out, dpi=200, bbox_inches="tight", facecolor=LIGHT)
    print(f"Saved {out}")


if __name__ == "__main__":
    main()
