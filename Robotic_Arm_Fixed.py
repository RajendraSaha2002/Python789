
from pathlib import Path
import sys

try:
    import pyvista as pv
except ImportError:
    raise SystemExit(
        "PyVista is not installed.\n"
        "Run: python -m pip install --upgrade pyvista vtk"
    )

OUTPUT_IMAGE = (
    Path(__file__).resolve().parent
    / "robotic_arm_preview.png"
)


def build_robotic_arm(plotter):
    """Create and display connected 3D robotic arm parts."""

    plotter.set_background("#101827")

    # 1. Robotic arm base
    base = pv.Cylinder(
        center=(0.0, 0.0, 0.15),
        direction=(0, 0, 1),
        radius=0.55,
        height=0.30,
        resolution=64
    )

    plotter.add_mesh(
        base,
        color="#64748b",
        smooth_shading=True,
        show_edges=True,
        edge_color="#334155"
    )

    # 2. Vertical robotic arm
    arm = pv.Cylinder(
        center=(0.0, 0.0, 1.05),
        direction=(0, 0, 1),
        radius=0.13,
        height=1.50,
        resolution=48
    )

    plotter.add_mesh(
        arm,
        color="#38bdf8",
        smooth_shading=True,
        show_edges=True,
        edge_color="#0c4a6e"
    )

    # 3. Robotic joint
    joint = pv.Sphere(
        radius=0.24,
        center=(0.0, 0.0, 1.80),
        theta_resolution=48,
        phi_resolution=48
    )

    plotter.add_mesh(
        joint,
        color="#fbbf24",
        smooth_shading=True,
        show_edges=True,
        edge_color="#92400e"
    )

    # 4. Horizontal connector
    connector = pv.Cylinder(
        center=(0.30, 0.0, 1.80),
        direction=(1, 0, 0),
        radius=0.095,
        height=0.45,
        resolution=36
    )

    plotter.add_mesh(
        connector,
        color="#cbd5e1",
        smooth_shading=True
    )

    # 5. Robotic end tool
    tool = pv.Cone(
        center=(0.78, 0.0, 1.80),
        direction=(1, 0, 0),
        radius=0.28,
        height=0.90,
        resolution=48
    )

    plotter.add_mesh(
        tool,
        color="#f97316",
        smooth_shading=True,
        show_edges=True,
        edge_color="#9a3412"
    )

    # Coordinate axes
    plotter.add_axes()

    # Window label
    plotter.add_text(
        "3D ROBOTIC ARM | PyVista",
        position="upper_left",
        font_size=14,
        color="white"
    )

    # Camera position
    plotter.camera_position = [
        (3.6, -5.0, 3.0),
        (0.30, 0.0, 1.10),
        (0.0, 0.0, 1.0)
    ]


def main():

    print(
        f"PyVista version: {pv.__version__}",
        flush=True
    )

    print(
        "Preparing your robotic arm...",
        flush=True
    )

    # Save PNG preview
    try:
        preview = pv.Plotter(
            off_screen=True,
            window_size=(1100, 760)
        )

        try:
            build_robotic_arm(preview)

            preview.show(
                screenshot=str(OUTPUT_IMAGE),
                interactive=False
            )

            if OUTPUT_IMAGE.is_file():
                print(
                    f"Preview saved: {OUTPUT_IMAGE}",
                    flush=True
                )
            else:
                print(
                    "Preview rendering finished, "
                    "but no PNG was written.",
                    flush=True
                )

        finally:
            preview.close()

    except Exception as exc:
        print(
            f"Warning: Could not save PNG: {exc}",
            file=sys.stderr
        )

    # Display interactive 3D window
    print(
        "Opening interactive 3D window...",
        flush=True
    )

    try:
        viewer = pv.Plotter(
            off_screen=False,
            window_size=(1100, 760)
        )

        try:
            build_robotic_arm(viewer)

            viewer.show(
                title="3D Robotic Arm - PyVista",
                interactive=True,
                auto_close=False
            )

        finally:
            viewer.close()

    except Exception as exc:

        print(
            f"Could not open 3D window: {exc}",
            file=sys.stderr
        )

        if OUTPUT_IMAGE.is_file():
            print(
                f"Open the saved preview: {OUTPUT_IMAGE}"
            )
        else:
            print(
                "Check PyVista, VTK and graphics driver."
            )

        raise SystemExit(1)


if __name__ == "__main__":
    main()
