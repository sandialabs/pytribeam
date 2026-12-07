"""Generate the geometry figures of the user guide.

Writes SVG files next to the guide pages that show them:

- ``docs/userguide/src/reference_frame/face_angle.svg``: pre-tilt, stage tilt,
  and the face angle alpha for the three steps of the FIB-only example.
- ``docs/userguide/src/config_file/steps/general/cut_face_tracking.svg``: the
  per-slice working-distance and scan-box change at alpha = 70 deg.
- ``docs/userguide/src/config_file/steps/general/stage_update_modes.svg``: the
  working-distance change and scan-box shift over slices, for ``every_slice``
  and ``never``.

Frame: the side view from the front door, chamber +Y to the right, +Z up
(toward the electron column). The face normal of a ``Z`` cut is
``(-sin alpha, cos alpha)`` in (Y, Z), with ``alpha = s * pre_tilt + T``.
Only trigonometry of the configured angles is drawn; nothing is fitted.

Usage::

    python scripts/guide_figures_generate.py
"""

import math
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parents[1]
GUIDE = REPO_ROOT / "docs" / "userguide" / "src"

# Reference palette, light mode (dataviz skill), validated as a set.
TEXT = "#191919"
TEXT_2 = "#666666"
GRID = "#d9d9d9"
SAMPLE = "#e8e8e8"
STAGE = "#9c9c9c"
RED = "#ec4647"  # slice thickness (as on slide 4 of the MWE)
BLUE = "#257de0"  # working-distance change
GREEN = "#008a17"  # shift across the image
ELECTRON = "#f2a600"  # electron beam
ION = "#6a4ce2"  # ion beam

plt.rcParams.update(
    {
        "font.family": "DejaVu Sans",
        "font.size": 10,
        "text.color": TEXT,
        "axes.edgecolor": TEXT_2,
        "axes.labelcolor": TEXT,
        "xtick.color": TEXT_2,
        "ytick.color": TEXT_2,
        "svg.fonttype": "none",
        "figure.facecolor": "white",
        "savefig.facecolor": "white",
    }
)


def _rot(vec, deg):
    """Rotate a 2D (Y, Z) vector counterclockwise by ``deg`` (+T direction)."""
    c, s = math.cos(math.radians(deg)), math.sin(math.radians(deg))
    return (c * vec[0] - s * vec[1], s * vec[0] + c * vec[1])


def _arrow(ax, start, end, color, width=2.0, head=10):
    ax.annotate(
        "",
        xy=end,
        xytext=start,
        arrowprops=dict(arrowstyle="-|>", color=color, lw=width, mutation_scale=head),
    )


def _angle_arc(ax, center, radius, from_deg, to_deg, color, label, label_r=1.35):
    """Arc between two directions given as math angles (deg from +Y, CCW)."""
    lo, hi = sorted((from_deg, to_deg))
    steps = 40
    pts = [
        (
            center[0] + radius * math.cos(math.radians(lo + (hi - lo) * i / steps)),
            center[1] + radius * math.sin(math.radians(lo + (hi - lo) * i / steps)),
        )
        for i in range(steps + 1)
    ]
    ax.plot([p[0] for p in pts], [p[1] for p in pts], color=color, lw=1.2)
    mid = math.radians((lo + hi) / 2)
    ax.text(
        center[0] + label_r * radius * math.cos(mid),
        center[1] + label_r * radius * math.sin(mid),
        label,
        color=TEXT,
        ha="center",
        va="center",
        fontsize=10,
    )


def _face_angle_panel(ax, *, title, tilt_deg, side, pre_tilt_deg, show_ion):
    alpha = side * pre_tilt_deg + tilt_deg
    # stage plate: tangent along +Y rotated by T
    plate_t = _rot((1.0, 0.0), tilt_deg)
    plate_n = _rot((0.0, 1.0), tilt_deg)
    # sample top surface: tangent rotated by alpha
    top_n = _rot((0.0, 1.0), alpha)

    # holder wedge between the stage plate (normal plate_n) and the sample
    # bottom (normal top_n); the sample sits on the wedge
    corners = [(-0.6, -0.65), (0.6, -0.65), (0.6, 0.0), (-0.6, 0.0)]
    block = [_rot(c, alpha) for c in corners]
    bottom_mid = _rot((0.0, -0.65), alpha)
    plate_c = (bottom_mid[0] - 0.75 * plate_n[0], bottom_mid[1] - 0.75 * plate_n[1])
    p0 = (plate_c[0] - 1.25 * plate_t[0], plate_c[1] - 1.25 * plate_t[1])
    p1 = (plate_c[0] + 1.25 * plate_t[0], plate_c[1] + 1.25 * plate_t[1])

    # wedge: the two bottom corners of the block, projected onto the plate
    def _onto_plate(pt):
        d = (pt[0] - plate_c[0]) * plate_n[0] + (pt[1] - plate_c[1]) * plate_n[1]
        return (pt[0] - d * plate_n[0], pt[1] - d * plate_n[1])

    wedge = [block[0], block[1], _onto_plate(block[1]), _onto_plate(block[0])]
    ax.fill(
        [c[0] for c in wedge],
        [c[1] for c in wedge],
        color=STAGE,
        alpha=0.45,
        ec=TEXT_2,
        lw=0.8,
    )
    ax.plot([p0[0], p1[0]], [p0[1], p1[1]], color=STAGE, lw=6, solid_capstyle="butt")
    ax.text(
        p1[0] + 0.08,
        p1[1] - 0.05,
        f"stage\nT = {tilt_deg:g}°",
        color=TEXT_2,
        fontsize=9,
        ha="left",
        va="top",
    )
    ax.fill(
        [c[0] for c in block],
        [c[1] for c in block],
        color=SAMPLE,
        ec=TEXT_2,
        lw=1.0,
    )
    centre = _rot((0.0, -0.33), alpha)
    ax.text(
        centre[0],
        centre[1],
        "sample",
        color=TEXT_2,
        ha="center",
        va="center",
        fontsize=8.5,
        rotation=alpha,
    )
    side_name = "fsl_mill" if side == 1 else "fib_mill"
    ax.text(
        0,
        -2.45,
        f"pre-tilt φ = {pre_tilt_deg:g}°, {side_name} (s = {side:+d})\n"
        f"α = s·φ + T = {alpha:g}°",
        ha="center",
        va="top",
        fontsize=9.5,
    )
    # top surface highlighted
    ax.plot([block[3][0], block[2][0]], [block[3][1], block[2][1]], color=TEXT, lw=2.2)
    # electron beam, travelling -Z
    _arrow(ax, (0.0, 2.3), (0.0, 0.08), ELECTRON, width=2.4)
    ax.text(0.08, 2.3, "electron beam", color=TEXT, fontsize=9, va="top")
    # face normal
    _arrow(ax, (0.0, 0.0), (1.3 * top_n[0], 1.3 * top_n[1]), TEXT, width=1.6)
    if abs(alpha) > 1e-6:
        ax.text(
            1.45 * top_n[0],
            1.45 * top_n[1],
            "face normal",
            fontsize=9,
            ha="right" if top_n[0] < 0 else "left",
            va="center",
        )
        _angle_arc(
            ax, (0, 0), 0.8, 90.0, 90.0 + alpha, TEXT, f"α = {alpha:g}°", label_r=1.45
        )
    else:
        ax.text(
            0.12, 1.0, "face normal ∥ beam\nα = 0° (face-on)", fontsize=9, va="center"
        )
    if show_ion:
        # ion column 52 deg from the electron column, on the -Y side
        d = (math.sin(math.radians(52.0)), -math.cos(math.radians(52.0)))
        start = (-2.3 * d[0], -2.3 * d[1])
        end = (-0.12 * d[0], -0.12 * d[1])
        _arrow(ax, start, end, ION, width=2.4)
        ax.text(
            start[0] - 0.05,
            start[1] + 0.12,
            "ion beam, 52° from\nthe e-beam, ∥ top",
            color=TEXT,
            fontsize=9,
            ha="left",
            va="bottom",
        )
    ax.set_title(title, fontsize=10.5, color=TEXT)
    ax.set_xlim(-2.4, 2.4)
    ax.set_ylim(-3.1, 2.5)
    ax.set_aspect("equal")
    ax.axis("off")


def face_angle_figure(path):
    fig, axes = plt.subplots(1, 3, figsize=(11.5, 4.6))
    _face_angle_panel(
        axes[0],
        title="FIB slice: ion beam ∥ top surface",
        tilt_deg=-2.0,
        side=-1,
        pre_tilt_deg=36.0,
        show_ion=True,
    )
    _face_angle_panel(
        axes[1],
        title="SEM image: same R, face-on",
        tilt_deg=36.0,
        side=-1,
        pre_tilt_deg=36.0,
        show_ion=False,
    )
    _face_angle_panel(
        axes[2],
        title="EBSD map: R + 180°",
        tilt_deg=34.0,
        side=1,
        pre_tilt_deg=36.0,
        show_ion=False,
    )
    # frame key
    ax = axes[0]
    _arrow(ax, (-2.3, -1.9), (-1.8, -1.9), TEXT_2, width=1.2, head=8)
    _arrow(ax, (-2.3, -1.9), (-2.3, -1.4), TEXT_2, width=1.2, head=8)
    ax.text(-1.75, -1.9, "+Y", color=TEXT_2, fontsize=8, va="center")
    ax.text(-2.3, -1.33, "+Z", color=TEXT_2, fontsize=8, ha="center")
    fig.suptitle(
        "Face angle α: the angle between the cut-face normal and the electron "
        "beam (FIB-only example, viewed from the front door)",
        fontsize=11,
    )
    fig.tight_layout()
    fig.savefig(path, format=Path(path).suffix[1:], dpi=110)
    plt.close(fig)


def cut_face_tracking_figure(path, alpha_deg=70.0):
    a = math.radians(alpha_deg)
    n = (-math.sin(a), math.cos(a))  # face normal, (Y, Z), toward the beam
    u = (math.cos(a), math.sin(a))  # along the face, up the page
    t = 1.0  # slice thickness, drawn large
    p = (0.0, 0.0)  # a point of material on face n
    q = (p[0] - t * n[0], p[1] - t * n[1])  # the same point on face n + 1

    fig, ax = plt.subplots(figsize=(8.4, 5.4))
    half = 2.1

    def _line(origin, length):
        return (
            (origin[0] - length * u[0], origin[1] - length * u[1]),
            (origin[0] + length * u[0], origin[1] + length * u[1]),
        )

    old0, old1 = _line(p, half)
    new0, new1 = _line(q, half)
    deep = 2.0
    back0 = (new0[0] - deep * n[0], new0[1] - deep * n[1])
    back1 = (new1[0] - deep * n[0], new1[1] - deep * n[1])
    ax.fill(
        [new0[0], new1[0], back1[0], back0[0]],
        [new0[1], new1[1], back1[1], back0[1]],
        color=SAMPLE,
        ec="none",
    )
    ax.fill(
        [old0[0], old1[0], new1[0], new0[0]],
        [old0[1], old1[1], new1[1], new0[1]],
        fc="white",
        hatch="////",
        ec=GRID,
        lw=0.0,
    )
    ax.plot([old0[0], old1[0]], [old0[1], old1[1]], color=TEXT, lw=1.4, ls="--")
    ax.plot([new0[0], new1[0]], [new0[1], new1[1]], color=TEXT, lw=2.2)
    ax.text(
        old0[0] - 0.08, old0[1], "face, slice n", ha="right", va="center", fontsize=9.5
    )
    ax.text(
        new1[0] + 0.08, new1[1] + 0.08, "face, slice n + 1", ha="left", fontsize=9.5
    )
    mid_removed = (
        (old0[0] + new0[0]) / 2 + 0.55 * u[0],
        (old0[1] + new0[1]) / 2 + 0.55 * u[1],
    )
    ax.text(
        mid_removed[0],
        mid_removed[1],
        "milled\naway",
        color=TEXT_2,
        fontsize=8.5,
        ha="center",
        va="center",
        bbox=dict(fc="white", ec="none", pad=1.0),
    )
    sample_label = (q[0] - 1.0 * n[0] - 1.2 * u[0], q[1] - 1.0 * n[1] - 1.2 * u[1])
    ax.text(
        sample_label[0],
        sample_label[1],
        "sample",
        color=TEXT_2,
        fontsize=9,
        ha="center",
        va="center",
    )

    # focal planes: perpendicular to the beam, through p and q
    for z, label in ((p[1], "focus, slice n"), (q[1], "focus, slice n + 1")):
        ax.plot([-3.0, 2.2], [z, z], color=TEXT_2, lw=1.0, ls=(0, (4, 3)))
        ax.text(-3.05, z, label, ha="right", va="center", color=TEXT_2, fontsize=9)

    # electron beam
    _arrow(ax, (p[0], 2.3), (p[0], 0.12), ELECTRON, width=2.6)
    ax.text(p[0] + 0.1, 2.2, "electron beam", fontsize=9.5, va="top")

    # the triangle of slide 4
    corner = (p[0], q[1])
    ax.plot(
        [p[0], corner[0]], [p[1], corner[1]], color=BLUE, lw=3.2, solid_capstyle="butt"
    )
    ax.plot(
        [corner[0], q[0]],
        [corner[1], q[1]],
        color=GREEN,
        lw=3.2,
        ls=(0, (3, 1.5)),
        solid_capstyle="butt",
    )
    _arrow(ax, p, q, RED, width=2.4, head=12)
    # angle alpha between the red vector (along -n) and the beam (-Z), at p
    _angle_arc(ax, p, 0.5, -90.0, -90.0 + alpha_deg, TEXT, "α", label_r=1.35)

    ax.annotate(
        "t: one slice, along the face normal",
        xy=((p[0] + q[0]) / 2, (p[1] + q[1]) / 2),
        xytext=(1.0, 1.0),
        fontsize=9.5,
        arrowprops=dict(arrowstyle="-", color=RED, lw=1.0),
        bbox=dict(fc="white", ec=RED, lw=1.2, boxstyle="round,pad=0.25"),
    )
    ax.annotate(
        "ΔWD = t·cos α\n(along the beam)",
        xy=(p[0], (p[1] + q[1]) / 2),
        xytext=(-2.4, -1.15),
        fontsize=9.5,
        arrowprops=dict(arrowstyle="-", color=BLUE, lw=1.0),
        bbox=dict(fc="white", ec=BLUE, lw=1.2, boxstyle="round,pad=0.25"),
    )
    ax.annotate(
        "t·sin α\n(across the image)",
        xy=((corner[0] + q[0]) / 2, q[1]),
        xytext=(0.2, -1.6),
        fontsize=9.5,
        arrowprops=dict(arrowstyle="-", color=GREEN, lw=1.0),
        bbox=dict(fc="white", ec=GREEN, lw=1.2, boxstyle="round,pad=0.25"),
    )

    c, s_, tn = math.cos(a), math.sin(a), math.tan(a)
    ax.text(
        2.55,
        -0.2,
        f"α = {alpha_deg:g}°, t = 0.1 µm\n"
        f"(EBSD step of the\n FIB-only example)\n\n"
        f"working distance\n  + t·cos α = +{100 * c:.1f} nm\n"
        f"shift in the image\n  t·sin α = {100 * s_:.1f} nm\n"
        f"EDAX box y_start\n  − t·tan α = −{100 * tn:.1f} nm",
        ha="left",
        va="center",
        fontsize=9.5,
    )
    ax.set_title(
        "Fixed stage, thin slices: follow one point of the material per slice",
        fontsize=11,
    )
    ax.set_xlim(-4.6, 4.6)
    ax.set_ylim(-2.3, 2.4)
    ax.set_aspect("equal")
    ax.axis("off")
    fig.tight_layout()
    fig.savefig(path, format=Path(path).suffix[1:], dpi=110)
    plt.close(fig)


def stage_update_modes_figure(path, slice_thickness_um=0.1, slices=200):
    n = list(range(1, slices + 1))
    angles = ((0.0, BLUE), (36.0, ION), (70.0, RED))
    fig, (ax_wd, ax_box) = plt.subplots(1, 2, figsize=(11.0, 4.2))
    for alpha, color in angles:
        a = math.radians(alpha)
        wd = [(k - 1) * slice_thickness_um * math.cos(a) for k in n]
        ax_wd.plot(n, wd, color=color, lw=2)
        ax_wd.text(
            n[-1] + 3,
            wd[-1],
            f"never, α = {alpha:g}°",
            color=TEXT,
            va="center",
            fontsize=9,
        )
        box = [-(k - 1) * slice_thickness_um * math.tan(a) for k in n]
        if alpha > 0:
            ax_box.plot(n, box, color=color, lw=2)
            ax_box.text(
                n[-1] + 3,
                box[-1],
                f"never, α = {alpha:g}°",
                color=TEXT,
                va="center",
                fontsize=9,
            )
    for ax in (ax_wd, ax_box):
        ax.plot(n, [0.0] * len(n), color=TEXT_2, lw=2, ls=(0, (5, 3)))
        ax.text(
            n[len(n) // 2],
            0.0,
            "every_slice: the stage moves, 0",
            color=TEXT_2,
            fontsize=9,
            va="bottom" if ax is ax_wd else "top",
            ha="center",
        )
        ax.grid(color=GRID, lw=0.6)
        ax.set_axisbelow(True)
        for spine in ("top", "right"):
            ax.spines[spine].set_visible(False)
        ax.set_xlabel("slice n")
        ax.set_xlim(1, slices * 1.32)
    ax_wd.set_ylabel("working-distance change (µm)")
    ax_wd.set_title(
        f"Working distance: +(n − 1)·t·cos α, t = {slice_thickness_um:g} µm",
        fontsize=10.5,
    )
    ax_box.set_ylabel("EDAX scan-box y_start change (µm)")
    ax_box.set_title("EDAX scan box: −(n − 1)·t·tan α", fontsize=10.5)
    fig.tight_layout()
    fig.savefig(path, format=Path(path).suffix[1:], dpi=110)
    plt.close(fig)


def main() -> int:
    face_angle_figure(GUIDE / "reference_frame" / "face_angle.svg")
    general = GUIDE / "config_file" / "steps" / "general"
    cut_face_tracking_figure(general / "cut_face_tracking.svg")
    stage_update_modes_figure(general / "stage_update_modes.svg")
    print("wrote 3 figures")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
