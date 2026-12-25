from __future__ import annotations

import csv
import json
import math
import sys
import time
import tkinter as tk
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from tkinter import Tk, Canvas, Frame, Label, Button, Scale, Entry, StringVar, DoubleVar
from tkinter import ttk, filedialog, messagebox
from typing import Optional

# ---------- Dimensions, configuration, and per-joint limits ----------
ROBOT_NAME = "AXIOM-6 | Industrial Six-Axis Robot Lab"
BASE_HEIGHT = 0.72
UPPER_ARM = 1.48
FOREARM = 1.24
WRIST_SEGMENT_A = 0.27
WRIST_SEGMENT_B = 0.22
WRIST_SEGMENT_C = 0.23
FINGER_LENGTH = 0.53
TIP_OFFSET = WRIST_SEGMENT_C + FINGER_LENGTH + 0.02
JOINT_NAMES = (
    "J1  Base yaw", "J2  Shoulder pitch", "J3  Elbow pitch",
    "J4  Wrist roll", "J5  Wrist pitch", "J6  Tool roll"
)
JOINT_LIMITS = (
    (-170.0, 170.0), (-95.0, 95.0), (-135.0, 135.0),
    (-180.0, 180.0), (-120.0, 120.0), (-180.0, 180.0)
)
HOME = [0.0, -36.0, 72.0, 0.0, -30.0, 0.0]
PRESETS = {
    "Home": HOME,
    "Straight reach": [0, 0, 0, 0, 0, 0],
    "Inspection": [32, -48, 84, 35, -45, 25],
    "High reach": [-32, -72, 92, -40, -25, 55],
    "Left workspace": [85, -34, 76, 25, -36, 0],
    "Right workspace": [-85, -28, 70, -20, -42, 0],
    "Folded transport": [0, 42, -115, 0, 60, 0],
}
COLORS = {
    "background": "#08111f", "panel": "#101d30", "card": "#15253b",
    "border": "#294259", "text": "#eaf2ff", "muted": "#91a9c2",
    "cyan": "#39c4f0", "teal": "#33dfc7", "amber": "#ffc45e",
    "red": "#ff6978", "green": "#70e0a5"
}


def clamp(value, low, high):
    return max(low, min(high, value))


def vadd(a, b):
    return (a[0] + b[0], a[1] + b[1], a[2] + b[2])


def vsub(a, b):
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def vmul(a, k):
    return (a[0] * k, a[1] * k, a[2] * k)


def vdot(a, b):
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def vcross(a, b):
    return (a[1] * b[2] - a[2] * b[1],
            a[2] * b[0] - a[0] * b[2],
            a[0] * b[1] - a[1] * b[0])


def vlength(a):
    return math.sqrt(vdot(a, a))


def vunit(a):
    size = vlength(a)
    return vmul(a, 1.0 / size) if size > 1e-12 else (0.0, 0.0, 0.0)


def mmul(a, b):
    return tuple(tuple(sum(a[i][k] * b[k][j] for k in range(3))
                       for j in range(3)) for i in range(3))


def mvec(m, v):
    return tuple(sum(m[i][k] * v[k] for k in range(3)) for i in range(3))


IDENTITY = ((1., 0., 0.), (0., 1., 0.), (0., 0., 1.))


def rotation(axis, degrees):
    t = math.radians(degrees)
    c, s = math.cos(t), math.sin(t)
    if axis == "x":
        return ((1, 0, 0), (0, c, -s), (0, s, c))
    if axis == "y":
        return ((c, 0, s), (0, 1, 0), (-s, 0, c))
    if axis == "z":
        return ((c, -s, 0), (s, c, 0), (0, 0, 1))
    raise ValueError(f"Unknown rotation axis: {axis}")


@dataclass(frozen=True)
class Frame3D:
    rotation: tuple = IDENTITY
    position: tuple = (0.0, 0.0, 0.0)

    def point(self, local=(0., 0., 0.)):
        return vadd(self.position, mvec(self.rotation, local))

    def vector(self, local):
        return mvec(self.rotation, local)

    def turn(self, axis, degrees):
        return Frame3D(mmul(self.rotation, rotation(axis, degrees)), self.position)

    def move(self, x=0., y=0., z=0.):
        return Frame3D(self.rotation, self.point((x, y, z)))


@dataclass
class RobotState:
    angles: list
    grip: float
    pivots: list
    axes: list
    segments: list
    tool_frame: Frame3D
    tip: tuple
    fingers: list


def validate_angles(values):
    if not isinstance(values, (list, tuple)) or len(values) != 6:
        raise ValueError("Exactly six joint angles are required.")
    new_values = []
    for index, (value, limits) in enumerate(zip(values, JOINT_LIMITS)):
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ValueError(f"Joint {index + 1} must be a number.")
        numeric = float(value)
        if not math.isfinite(numeric):
            raise ValueError(f"Joint {index + 1} must be finite.")
        if not limits[0] <= numeric <= limits[1]:
            raise ValueError(f"Joint {index + 1} is outside its simulation limits {limits}.")
        new_values.append(numeric)
    return new_values


def robot_forward(angles, grip=0.5):
    """Forward kinematics. Joint numbering follows a simple six-revolute model."""
    q = validate_angles(angles)
    if not math.isfinite(float(grip)):
        raise ValueError("Gripper opening must be finite.")
    grip = clamp(float(grip), 0, 1)
    segments = []
    pivots = []
    axes = []

    # J1: world Z yaw. The centre of rotation is above the foundation.
    pivots.append((0., 0., 0.48))
    axes.append((0., 0., 1.))
    base = Frame3D(IDENTITY, (0., 0., BASE_HEIGHT)).turn("z", q[0])

    # J2: shoulder pitch about the locally rotated Y axis.
    pivots.append(base.position)
    axes.append(base.vector((0., 1., 0.)))
    shoulder = base.turn("y", q[1])
    elbow = shoulder.move(UPPER_ARM)
    segments.append((shoulder.position, elbow.position, 0.16, "#42b5e5"))

    # J3: elbow pitch, also about local Y.
    pivots.append(elbow.position)
    axes.append(elbow.vector((0., 1., 0.)))
    elbow = elbow.turn("y", q[2])
    wrist_a = elbow.move(FOREARM)
    segments.append((elbow.position, wrist_a.position, 0.135, "#5fc9dc"))

    # J4: roll about the current arm axis.
    pivots.append(wrist_a.position)
    axes.append(wrist_a.vector((1., 0., 0.)))
    wrist_a = wrist_a.turn("x", q[3])
    wrist_b = wrist_a.move(WRIST_SEGMENT_A)
    segments.append((wrist_a.position, wrist_b.position, 0.115, "#f4b75c"))

    # J5: wrist pitch.
    pivots.append(wrist_b.position)
    axes.append(wrist_b.vector((0., 1., 0.)))
    wrist_b = wrist_b.turn("y", q[4])
    wrist_c = wrist_b.move(WRIST_SEGMENT_B)
    segments.append((wrist_b.position, wrist_c.position, 0.095, "#d99c53"))

    # J6: tool-axis roll.
    pivots.append(wrist_c.position)
    axes.append(wrist_c.vector((1., 0., 0.)))
    tool = wrist_c.turn("x", q[5])
    palm = tool.move(WRIST_SEGMENT_C)
    segments.append((wrist_c.position, palm.position, 0.085, "#d4e4f3"))

    # Two prongs are displaced along tool-local Y and extend along tool-local X.
    separation = 0.10 + grip * 0.25
    fingers = []
    for sign in (-1., 1.):
        start = tool.point((WRIST_SEGMENT_C, sign * separation, 0))
        end = tool.point((WRIST_SEGMENT_C + FINGER_LENGTH,
                          sign * separation, 0))
        fingers.append((start, end))
        segments.append((start, end, 0.045, "#7ee5d9"))
    segments.append((fingers[0][0], fingers[1][0], 0.065, "#9adacf"))
    tip = tool.point((TIP_OFFSET, 0., 0.))
    return RobotState(q, grip, pivots, axes, segments, tool, tip, fingers)


def solve_linear_3x3(matrix, rhs):
    """Gaussian elimination with partial pivoting; None for singular systems."""
    work = [list(matrix[i]) + [float(rhs[i])] for i in range(3)]
    for col in range(3):
        pivot = max(range(col, 3), key=lambda row: abs(work[row][col]))
        if abs(work[pivot][col]) < 1e-13:
            return None
        work[col], work[pivot] = work[pivot], work[col]
        v = work[col][col]
        for j in range(col, 4):
            work[col][j] /= v
        for row in range(3):
            if row == col:
                continue
            v = work[row][col]
            for j in range(col, 4):
                work[row][j] -= v * work[col][j]
    return [work[i][3] for i in range(3)]


def position_inverse_kinematics(target, initial, max_iterations=240):
    """Approximate position-only IK for J1-J3; orientation and J4-J6 are held.

    Uses a damped numerical Jacobian. It is deliberately not advertised as a
    collision-free or industrial-grade whole-pose IK solution.
    """
    q = validate_angles(initial)
    if len(target) != 3 or any(not math.isfinite(float(v)) for v in target):
        raise ValueError("Target XYZ must contain three finite numbers.")
    target = tuple(float(v) for v in target)
    best_q, best_error = q[:], float("inf")
    for _ in range(max_iterations):
        state = robot_forward(q)
        error = vsub(target, state.tip)
        distance = vlength(error)
        if distance < best_error:
            best_q, best_error = q[:], distance
        if distance <= 0.018:
            return q, distance
        jacobian = [vcross(state.axes[i], vsub(state.tip, state.pivots[i]))
                    for i in range(3)]
        damping = 0.09
        matrix = [[vdot(jacobian[i], jacobian[j]) +
                   (damping * damping if i == j else 0.)
                   for j in range(3)] for i in range(3)]
        rhs = [vdot(jacobian[i], error) for i in range(3)]
        step = solve_linear_3x3(matrix, rhs)
        if step is None:
            break
        for i in range(3):
            candidate = q[i] + clamp(math.degrees(step[i]) * 0.68, -9., 9.)
            q[i] = clamp(candidate, *JOINT_LIMITS[i])
    return best_q, best_error


# ---------- Software-only 3-D projection and geometric primitives ----------

def shade_color(hexcolor, factor):
    raw = hexcolor.lstrip("#")
    rgb = [int(raw[i:i + 2], 16) for i in (0, 2, 4)]
    return "#" + "".join(f"{int(clamp(ch * factor, 0, 255)):02x}" for ch in rgb)


class SceneRenderer:
    def __init__(self, canvas):
        self.canvas = canvas
        self.azimuth = 42.0
        self.elevation = 28.0
        self.distance = 8.5
        self.target = (1.10, 0., 1.02)
        self.draw_grid = True
        self.draw_axes = True
        self.draw_trail = True
        self.wire_edges = False
        self._faces = []
        self.width = 960
        self.height = 720

    def camera_vectors(self):
        a, e = math.radians(self.azimuth), math.radians(self.elevation)
        direction = (math.cos(e) * math.cos(a), math.cos(e) * math.sin(a), math.sin(e))
        camera = vadd(self.target, vmul(direction, self.distance))
        forward = vunit(vsub(self.target, camera))
        right = vunit(vcross(forward, (0., 0., 1.)))
        up = vunit(vcross(right, forward))
        return camera, forward, right, up

    def project(self, p):
        camera, forward, right, up = self._camera
        offset = vsub(p, camera)
        depth = vdot(offset, forward)
        if depth < 0.18:
            return None
        focal = min(self.width, self.height) * 1.20
        return (self.width / 2 + focal * vdot(offset, right) / depth,
                self.height / 2 - focal * vdot(offset, up) / depth, depth)

    def line(self, a, b, color, width=1, dash=None):
        pa, pb = self.project(a), self.project(b)
        if pa is None or pb is None:
            return
        args = [pa[0], pa[1], pb[0], pb[1]]
        self.canvas.create_line(*args, fill=color, width=width, dash=dash,
                                capstyle="round")

    def mesh_tube(self, start, end, radius, color, facets=9):
        axis = vsub(end, start)
        if vlength(axis) < 1e-8:
            return
        z = vunit(axis)
        ref = (0., 0., 1.) if abs(z[2]) < 0.90 else (0., 1., 0.)
        u = vunit(vcross(z, ref))
        v = vcross(z, u)
        ring_a, ring_b = [], []
        for i in range(facets):
            t = 2 * math.pi * i / facets
            off = vadd(vmul(u, radius * math.cos(t)), vmul(v, radius * math.sin(t)))
            ring_a.append(vadd(start, off))
            ring_b.append(vadd(end, off))
        self.face(ring_a[::-1], shade_color(color, 0.68), "#253e52")
        self.face(ring_b, shade_color(color, 1.08), "#253e52")
        for i in range(facets):
            nxt = (i + 1) % facets
            normal = vunit(vsub(vadd(ring_a[i], ring_a[nxt]), vmul(start, 2)))
            light = vunit((-0.35, -0.7, 1.0))
            multiplier = 0.57 + 0.50 * max(0, vdot(normal, light))
            outline = "#203d52" if self.wire_edges else ""
            self.face([ring_a[i], ring_a[nxt], ring_b[nxt], ring_b[i]],
                      shade_color(color, multiplier), outline)

    def sphere(self, position, radius, color):
        p = self.project(position)
        if p is None:
            return
        pixel_r = min(self.width, self.height) * 1.20 * radius / p[2]
        self._faces.append((p[2], "sphere", (p[0], p[1], pixel_r, color)))

    def face(self, points, fill, outline=""):
        projected = [self.project(p) for p in points]
        if any(p is None for p in projected):
            return
        depth = sum(p[2] for p in projected) / len(projected)
        flat = [coord for p in projected for coord in p[:2]]
        self._faces.append((depth, "polygon", (flat, fill, outline)))

    def cube(self, centre, side, color):
        x, y, z = centre
        h = side / 2
        corners = [(x + a*h, y + b*h, z + c*h)
                   for a, b, c in ((-1,-1,-1),(1,-1,-1),(1,1,-1),(-1,1,-1),
                                   (-1,-1,1),(1,-1,1),(1,1,1),(-1,1,1))]
        for indices, mult in (((0,1,2,3),0.56), ((4,5,6,7),1.05),
                              ((0,1,5,4),0.68), ((1,2,6,5),0.85),
                              ((2,3,7,6),0.78), ((3,0,4,7),0.65)):
            self.face([corners[i] for i in indices], shade_color(color, mult),
                      "#344c60" if self.wire_edges else "")

    def _paint_shapes(self):
        for _, shape, payload in sorted(self._faces, key=lambda x: -x[0]):
            if shape == "polygon":
                coords, fill, outline = payload
                self.canvas.create_polygon(*coords, fill=fill, outline=outline,
                                           width=1)
            elif shape == "sphere":
                x, y, r, color = payload
                self.canvas.create_oval(x-r, y-r, x+r, y+r,
                                        fill=shade_color(color, 0.86), outline="#11273b")
                self.canvas.create_oval(x-r*0.65, y-r*0.7, x+r*0.35, y+r*0.2,
                                        fill=shade_color(color, 1.17), outline="")

    def render(self, state, trail, selected_joint, target=None, status="READY"):
        self.canvas.delete("all")
        self.width = max(self.canvas.winfo_width(), 100)
        self.height = max(self.canvas.winfo_height(), 100)
        self._camera = self.camera_vectors()
        self._faces = []
        if self.draw_grid:
            for i in range(-4, 5):
                self.line((-3.6, i, 0.), (4.4, i, 0.), "#1a3447")
                self.line((i, -3.6, 0.), (i, 3.6, 0.), "#1a3447")
        if self.draw_axes:
            for vector, color, label in [((1,0,0),"#ef777b","X"),
                                         ((0,1,0),"#7ade9e","Y"),
                                         ((0,0,1),"#62b9f2","Z")]:
                end = vmul(vector, 0.84)
                self.line((0,0,0), end, color, 2)
                pixel = self.project(end)
                if pixel:
                    self.canvas.create_text(pixel[0]+7, pixel[1]-7,
                                            text=label, fill=color, font=("Consolas", 11, "bold"))
        # Mechanical foundation, visible world-space reference markers.
        self.mesh_tube((0,0,0.03), (0,0,0.20), 0.61, "#49617d", 14)
        self.mesh_tube((0,0,0.19), (0,0,0.46), 0.36, "#6b87a3", 12)
        self.mesh_tube((0,0,0.45), (0,0,BASE_HEIGHT), 0.25, "#819bb8", 12)
        for start, end, radius, color in state.segments:
            self.mesh_tube(start, end, radius, color)
        self.sphere(state.pivots[1], 0.25, "#ffaa57")
        self.sphere(state.pivots[2], 0.20, "#e5af5a")
        for index in (3, 4, 5):
            self.sphere(state.pivots[index], 0.145 if index == 3 else 0.125,
                        "#7ba6bb" if index != selected_joint else "#ffe17a")
        selected = state.pivots[selected_joint]
        self.sphere(selected, 0.24 if selected_joint <= 2 else 0.165, "#ffce61")
        self.sphere(state.tip, 0.078, "#52e9c7")
        if target is not None:
            self.cube(target, 0.14, "#ff6f98")
            self.line((target[0], target[1], 0), target, "#e98aa4", 1, (4, 5))
        self._paint_shapes()

        if self.draw_trail and len(trail) > 1:
            for a, b in zip(trail[:-1], trail[1:]):
                self.line(a, b, "#e4d17c", 2)

        # End-effector frame axes; drawn over geometry for readability.
        for axis, color, label in [((1,0,0),"#ef777b","x"),
                                   ((0,1,0),"#6fdaa0","y"),
                                   ((0,0,1),"#6acbff","z")]:
            end = vadd(state.tip, vmul(state.tool_frame.vector(axis), 0.29))
            self.line(state.tip, end, color, 3)
            p = self.project(end)
            if p:
                self.canvas.create_text(p[0]+5,p[1]-8,text=label,fill=color,
                                        font=("Consolas",10,"bold"))

        self.canvas.create_text(19, 18, anchor="nw", text="AXIOM-6 / DIGITAL ROBOT LAB",
                                fill=COLORS["text"], font=("Segoe UI", 16, "bold"))
        self.canvas.create_text(19, 51, anchor="nw",
                                text="SIX ROTATIONAL JOINTS   •   3D KINEMATICS   •   LOCAL SIMULATION",
                                fill=COLORS["muted"], font=("Consolas", 9))
        self.canvas.create_text(19, self.height-49, anchor="nw",
                                text=f"TOOL XYZ   X {state.tip[0]:+.3f}   Y {state.tip[1]:+.3f}   Z {state.tip[2]:+.3f} m",
                                fill=COLORS["cyan"], font=("Consolas", 11, "bold"))
        self.canvas.create_text(19, self.height-24, anchor="nw",
                                text=f"MODE: {status}  •  Drag to orbit  •  Mouse wheel to zoom",
                                fill=COLORS["muted"], font=("Consolas", 9))
        self.canvas.create_text(self.width-16, 21, anchor="ne",
                                text="EDUCATIONAL MODEL  /  NOT A REAL ROBOT CONTROLLER",
                                fill=COLORS["amber"], font=("Consolas", 9))


# ---------- Pose sequences and desktop interface ----------
@dataclass
class MotionStep:
    angles: list
    seconds: float
    grip: float = 0.5
    label: str = "Move"


class RobotSimulator(Tk):
    def __init__(self):
        super().__init__()
        self.title(ROBOT_NAME)
        self.geometry("1490x900")
        self.minsize(1050, 690)
        self.configure(background=COLORS["background"])
        self.angles = HOME[:]
        self.grip = 0.6
        self.running = False
        self.paused = False
        self.steps = []
        self.step_index = 0
        self.elapsed = 0.0
        self.segment_start = (self.angles[:], self.grip)
        self.last_tick = time.perf_counter()
        self.last_log = 0.0
        self.syncing = False
        self.status = "READY"
        self.selected_joint = 1
        self.path = []
        self.motion_log = []
        self.ik_target = None
        self.last_drag = None
        self.speed = 1.0
        self._build_window()
        self._sync_controls()
        self._redraw()
        self.after(35, self._tick)

    def _label(self, parent, text, size=10, color=None, bold=False, **kwargs):
        return Label(parent, text=text, bg=parent.cget("bg"),
                     fg=color or COLORS["text"], font=("Segoe UI", size, "bold" if bold else "normal"),
                     **kwargs)

    def _button(self, parent, text, callback, color=None):
        return Button(parent, text=text, command=callback,
                      bg=color or COLORS["card"], fg=COLORS["text"],
                      activebackground="#264861", activeforeground="white",
                      relief="flat", cursor="hand2", padx=9, pady=7,
                      font=("Segoe UI", 9, "bold"))

    def _section(self, parent, title):
        panel = Frame(parent, bg=COLORS["panel"], highlightbackground=COLORS["border"],
                      highlightthickness=1, padx=12, pady=10)
        panel.pack(fill="x", padx=10, pady=(0,10))
        self._label(panel, title.upper(), 11, COLORS["cyan"], True).pack(anchor="w", pady=(0,7))
        return panel

    def _build_window(self):
        top = Frame(self, bg=COLORS["panel"], height=74, padx=22, pady=10)
        top.pack(fill="x")
        self._label(top, "AXIOM-6", 20, COLORS["cyan"], True).pack(side="left")
        self._label(top, "    INDUSTRIAL SIX-AXIS ROBOT SIMULATOR", 12, COLORS["text"], True).pack(side="left")
        self.status_var = StringVar(value="READY")
        self._label(top, "SIMULATION ONLY  •  NO HARDWARE CONTROL", 9, COLORS["amber"]).pack(side="right")
        body = Frame(self, bg=COLORS["background"])
        body.pack(fill="both", expand=True)
        body.grid_rowconfigure(0, weight=1)
        body.grid_columnconfigure(0, weight=1)

        stage = Frame(body, bg=COLORS["background"], padx=10, pady=9)
        stage.grid(row=0, column=0, sticky="nsew")
        self.canvas = Canvas(stage, bg=COLORS["background"], highlightthickness=1,
                             highlightbackground=COLORS["border"])
        self.canvas.pack(fill="both", expand=True)
        self.renderer = SceneRenderer(self.canvas)
        self.canvas.bind("<ButtonPress-1>", self._drag_start)
        self.canvas.bind("<B1-Motion>", self._drag_move)
        self.canvas.bind("<MouseWheel>", self._mousewheel)
        self.canvas.bind("<Button-4>", lambda _e: self._zoom(-1))
        self.canvas.bind("<Button-5>", lambda _e: self._zoom(1))
        self.canvas.bind("<Configure>", lambda _e: self._redraw())

        # Scrollable right control column (all its children use pack, not grid).
        sidebar = Frame(body, bg=COLORS["panel"], width=410)
        sidebar.grid(row=0, column=1, sticky="ns")
        sidebar.grid_propagate(False)
        self.scroll = Canvas(sidebar, bg=COLORS["panel"], highlightthickness=0, width=390)
        scroller = ttk.Scrollbar(sidebar, orient="vertical", command=self.scroll.yview)
        self.scroll.configure(yscrollcommand=scroller.set)
        scroller.pack(side="right", fill="y")
        self.scroll.pack(side="left", fill="both", expand=True)
        self.controls = Frame(self.scroll, bg=COLORS["panel"])
        self.scroll_window = self.scroll.create_window(0, 0, window=self.controls, anchor="nw")
        self.controls.bind("<Configure>", self._on_panel_resize)
        self.scroll.bind("<Configure>", lambda e: self.scroll.itemconfigure(self.scroll_window, width=e.width))
        self.scroll.bind("<Enter>", lambda _e: self.scroll.bind_all("<MouseWheel>", self._scroll_wheel))
        self.scroll.bind("<Leave>", lambda _e: self.scroll.unbind_all("<MouseWheel>"))
        self._build_controls()
        footer = Frame(self, bg=COLORS["panel"], padx=16, pady=8)
        footer.pack(fill="x")
        Label(footer, textvariable=self.status_var, bg=COLORS["panel"],
              fg=COLORS["teal"], font=("Consolas", 10, "bold")).pack(side="left")
        self._label(footer, "No internet / no external packages / Tkinter Canvas renderer",
                    9, COLORS["muted"]).pack(side="right")

    def _on_panel_resize(self, _event=None):
        self.scroll.configure(scrollregion=self.scroll.bbox("all"))

    def _scroll_wheel(self, event):
        self.scroll.yview_scroll(-1 if event.delta > 0 else 1, "units")

    def _build_controls(self):
        joint_panel = self._section(self.controls, "Six rotary axes · limits enforced")
        self.sliders = []
        self.degree_vars = []
        for i, (name, (low, high)) in enumerate(zip(JOINT_NAMES, JOINT_LIMITS)):
            header = Frame(joint_panel, bg=COLORS["panel"])
            header.pack(fill="x", pady=(5,0))
            self._label(header, name, 10, bold=True).pack(side="left")
            degree_var = StringVar(value="0.0°")
            self.degree_vars.append(degree_var)
            Label(header, textvariable=degree_var, bg=COLORS["panel"], fg=COLORS["cyan"],
                  font=("Consolas",10,"bold")).pack(side="right")
            slider = Scale(joint_panel, from_=low, to=high, orient="horizontal",
                           length=320, resolution=0.5, showvalue=0, bg=COLORS["panel"],
                           fg=COLORS["muted"], troughcolor="#273f56", highlightthickness=0,
                           activebackground=COLORS["teal"], command=lambda value, j=i: self._joint_moved(j, value))
            slider.pack(fill="x", padx=2)
            self.sliders.append(slider)
            self._label(joint_panel, f"Range {low:+.0f}° to {high:+.0f}°", 8, COLORS["muted"]).pack(anchor="w")

        grip_panel = self._section(self.controls, "Two-finger tool")
        self.grip_var = StringVar(value="60%")
        self._label(grip_panel, "Gripper opening", 10).pack(side="left")
        Label(grip_panel, textvariable=self.grip_var, bg=COLORS["panel"],
              fg=COLORS["teal"], font=("Consolas",10,"bold")).pack(side="right")
        self.grip_slider = Scale(grip_panel, from_=0, to=100, orient="horizontal",
                                 showvalue=False, highlightthickness=0, bg=COLORS["panel"],
                                 troughcolor="#273f56", command=self._grip_moved)
        self.grip_slider.pack(fill="x")

        preset_panel = self._section(self.controls, "Position presets")
        self.preset_var = StringVar(value="Home")
        box = ttk.Combobox(preset_panel, values=list(PRESETS), state="readonly",
                           textvariable=self.preset_var)
        box.pack(fill="x", pady=3)
        self._button(preset_panel, "MOVE TO SELECTED PRESET", self.move_preset, COLORS["card"]).pack(fill="x", pady=3)
        grid = Frame(preset_panel, bg=COLORS["panel"])
        grid.pack(fill="x")
        self._button(grid, "HOME", lambda: self.motion([MotionStep(HOME[:],2.0,.6,"Home")])).pack(side="left", fill="x", expand=True, padx=2)
        self._button(grid, "HALT", self.stop_motion, "#643444").pack(side="left", fill="x", expand=True, padx=2)
        self._button(grid, "PAUSE / RESUME", self.pause_motion).pack(side="left", fill="x", expand=True, padx=2)

        auto_panel = self._section(self.controls, "Automatic demonstration motion")
        self._button(auto_panel, "INSPECTION CYCLE", self.inspection_sequence).pack(fill="x",pady=3)
        self._button(auto_panel, "WRIST-ROLL DEMONSTRATION", self.wrist_sequence).pack(fill="x",pady=3)
        self._button(auto_panel, "PICK / PLACE MOTION PATH (VISUAL ONLY)", self.pick_place_sequence).pack(fill="x",pady=3)
        self._label(auto_panel, "Motion is interpolated; no physical grasp or collision avoidance.",
                    8, COLORS["muted"], wraplength=345, justify="left").pack(anchor="w",pady=3)
        spd = Frame(auto_panel, bg=COLORS["panel"])
        spd.pack(fill="x", pady=(8,0))
        self._label(spd, "Animation speed", 9).pack(side="left")
        self.speed_display = StringVar(value="1.00×")
        Label(spd,textvariable=self.speed_display,fg=COLORS["cyan"],bg=COLORS["panel"]).pack(side="right")
        self.speed_scale = Scale(auto_panel, from_=0.25, to=3.0, resolution=0.05,
                                 orient="horizontal", showvalue=False, highlightthickness=0,
                                 bg=COLORS["panel"], troughcolor="#273f56", command=self._set_speed)
        self.speed_scale.set(1.0)
        self.speed_scale.pack(fill="x")

        pos_panel = self._section(self.controls, "Position-only inverse kinematics")
        self._label(pos_panel, "XYZ target (metres). Solver moves J1–J3 only.",
                    9, COLORS["muted"]).pack(anchor="w")
        coord_row = Frame(pos_panel, bg=COLORS["panel"])
        coord_row.pack(fill="x", pady=5)
        self.xyz_vars = []
        for label, default in (("X", "2.5"), ("Y", "0.0"), ("Z", "1.2")):
            cell = Frame(coord_row, bg=COLORS["panel"])
            cell.pack(side="left", fill="x", expand=True, padx=3)
            self._label(cell, label, 9).pack(anchor="w")
            var = StringVar(value=default)
            self.xyz_vars.append(var)
            Entry(cell,textvariable=var,width=7,bg="#22354c",fg="white",insertbackground="white",
                  relief="flat",font=("Consolas",10)).pack(fill="x",ipady=6)
        self._button(pos_panel,"SOLVE AND MOVE TO XYZ",self.solve_xyz).pack(fill="x",pady=3)
        self._label(pos_panel,"IK is approximate and not a complete six-axis pose solver.",
                    8,COLORS["muted"]).pack(anchor="w")

        display_panel = self._section(self.controls, "3D viewport")
        self.display_vars = {}
        for label, key, initial in (("Ground grid","grid",True),
                                    ("XYZ axes","axes",True),
                                    ("Motion trail","trail",True),
                                    ("Mesh edge outlines","edges",False)):
            var = tk.BooleanVar(value=initial)
            self.display_vars[key] = var
            check = ttk.Checkbutton(display_panel,text=label,variable=var,command=self._toggle_display)
            check.pack(anchor="w")
        self._button(display_panel,"RESET CAMERA",self.reset_camera).pack(fill="x",pady=5)
        self._button(display_panel,"CLEAR TOOL TRAIL",self.clear_trail).pack(fill="x",pady=5)

        storage = self._section(self.controls, "Pose storage and analysis")
        self._button(storage,"SAVE CURRENT POSE AS JSON",self.save_pose).pack(fill="x",pady=3)
        self._button(storage,"LOAD POSE FROM JSON",self.load_pose).pack(fill="x",pady=3)
        self._button(storage,"EXPORT MOTION HISTORY (CSV)",self.export_history).pack(fill="x",pady=3)
        self._button(storage,"SAVE CANVAS SNAPSHOT (.PS)",self.save_snapshot).pack(fill="x",pady=3)
        self._label(storage,"PostScript export needs no Pillow; open or convert .ps using a compatible viewer.",
                    8,COLORS["muted"],wraplength=345,justify="left").pack(anchor="w",pady=4)

        telem = self._section(self.controls, "Live telemetry")
        self.telemetry_var = StringVar(value="Initializing...")
        Label(telem,textvariable=self.telemetry_var,bg=COLORS["panel"],fg=COLORS["text"],
              justify="left",anchor="w",font=("Consolas",9),wraplength=345).pack(fill="x")
        self._label(self.controls,
                    "Educational six-axis kinematics.\nNot certified for controlling physical equipment.",
                    9,COLORS["amber"],justify="center").pack(pady=(0,20))

    def _set_status(self, value):
        self.status = value
        if hasattr(self, "status_var"):
            self.status_var.set(f"STATUS  ·  {value}")

    def _joint_moved(self, index, value):
        numeric = float(value)
        # Tk may deliver a scheduled Scale command *after* programmatic set().
        # Discard stale callbacks and values already synchronized by the model.
        if (self.syncing or
                abs(numeric - float(self.sliders[index].get())) > 0.26 or
                abs(numeric - self.angles[index]) <= 0.26):
            return
        if self.running:
            self.stop_motion(silent=True)
        self.angles[index] = clamp(float(value), *JOINT_LIMITS[index])
        self.selected_joint = index
        self._set_status("MANUAL JOINT CONTROL")
        self._update_numbers()
        self._redraw()

    def _grip_moved(self, value):
        numeric = float(value)
        if (self.syncing or
                abs(numeric - float(self.grip_slider.get())) > 0.51 or
                abs(numeric / 100. - self.grip) <= 0.006):
            return
        if self.running:
            self.stop_motion(silent=True)
        self.grip = clamp(float(value)/100, 0., 1.)
        self._set_status("MANUAL TOOL CONTROL")
        self._update_numbers()
        self._redraw()

    def _sync_controls(self):
        self.syncing = True
        try:
            for i, control in enumerate(self.sliders):
                control.set(self.angles[i])
            self.grip_slider.set(self.grip*100)
        finally:
            self.syncing = False
        self._update_numbers()

    def _update_numbers(self):
        for i, var in enumerate(self.degree_vars):
            var.set(f"{self.angles[i]:+.1f}°")
        self.grip_var.set(f"{self.grip*100:.0f}%")
        state = robot_forward(self.angles, self.grip)
        minimum_margin = min(min(q-low,high-q) for q,(low,high) in zip(self.angles,JOINT_LIMITS))
        alert = "GROUND CLEARANCE WARNING" if state.tip[2] < 0.12 else (
            "NEAR JOINT LIMIT" if minimum_margin < 3.0 else "NORMAL")
        self.telemetry_var.set(
            f"TCP position (m)\n  X = {state.tip[0]:+.3f}\n"
            f"  Y = {state.tip[1]:+.3f}\n  Z = {state.tip[2]:+.3f}\n\n"
            f"Gripper opening: {self.grip*100:.0f}%\n"
            f"Joint-limit margin: {minimum_margin:.1f}°\n"
            f"Model state: {alert}\n"
            f"Motion samples: {len(self.motion_log)}"
        )
        return state

    def _redraw(self):
        if not hasattr(self,"renderer"):
            return
        state = self._update_numbers()
        self.renderer.render(state,self.path,self.selected_joint,self.ik_target,self.status)

    def _set_speed(self, value):
        self.speed = float(value)
        self.speed_display.set(f"{self.speed:.2f}×")

    def _toggle_display(self):
        self.renderer.draw_grid = self.display_vars["grid"].get()
        self.renderer.draw_axes = self.display_vars["axes"].get()
        self.renderer.draw_trail = self.display_vars["trail"].get()
        self.renderer.wire_edges = self.display_vars["edges"].get()
        self._redraw()

    def _drag_start(self,event):
        self.last_drag = (event.x,event.y)

    def _drag_move(self,event):
        if self.last_drag is None:
            self.last_drag = (event.x,event.y)
        dx = event.x - self.last_drag[0]
        dy = event.y - self.last_drag[1]
        self.renderer.azimuth += dx*0.45
        self.renderer.elevation = clamp(self.renderer.elevation + dy*0.35, -70, 80)
        self.last_drag = (event.x,event.y)
        self._redraw()

    def _zoom(self, direction):
        self.renderer.distance = clamp(self.renderer.distance*(1.09 if direction > 0 else 0.91),3.5,16.)
        self._redraw()

    def _mousewheel(self,event):
        self._zoom(-1 if event.delta>0 else 1)

    def reset_camera(self):
        self.renderer.azimuth,self.renderer.elevation,self.renderer.distance = 42.,28.,8.5
        self.renderer.target = (1.10,0.,1.02)
        self._redraw()

    def clear_trail(self):
        self.path.clear()
        self._set_status("TOOL TRAIL CLEARED")
        self._redraw()

    def motion(self, steps):
        if not steps:
            return
        for step in steps:
            validate_angles(step.angles)
            if not 0 <= step.grip <= 1 or step.seconds <= 0:
                raise ValueError("Invalid motion step or tool opening.")
        self.steps = list(steps)
        self.step_index = 0
        self.elapsed = 0.
        self.segment_start = (self.angles[:],self.grip)
        self.running = True
        self.paused = False
        self.last_tick = time.perf_counter()
        self._set_status(f"RUNNING  /  {self.steps[0].label}")

    def stop_motion(self, silent=False):
        self.running = False
        self.paused = False
        self.steps = []
        if not silent:
            self._set_status("STOPPED BY USER")

    def pause_motion(self):
        if self.running:
            self.paused = not self.paused
            self.last_tick = time.perf_counter()
            self._set_status("PAUSED" if self.paused else "RUNNING")

    def move_preset(self):
        name = self.preset_var.get()
        if name in PRESETS:
            self.ik_target = None
            self.motion([MotionStep(PRESETS[name][:], 2.3, 0.6, name)])

    def inspection_sequence(self):
        self.ik_target = None
        self.motion([
            MotionStep(PRESETS["Inspection"][:],2.2,.8,"Approach inspection"),
            MotionStep(PRESETS["High reach"][:],2.0,.8,"Inspect upper region"),
            MotionStep(PRESETS["Left workspace"][:],2.2,.5,"Inspect left"),
            MotionStep(PRESETS["Right workspace"][:],2.6,.5,"Inspect right"),
            MotionStep(HOME[:],2.3,.6,"Return home")
        ])

    def wrist_sequence(self):
        self.ik_target = None
        base = PRESETS["Inspection"][:]
        poses = [base[:]]
        for roll, pitch, end_roll in ((120,-30,110),(-120,15,-110),
                                       (160,-60,160),(-160,-20,-160),(0,-45,0)):
            q = base[:]
            q[3], q[4], q[5] = roll, pitch, end_roll
            poses.append(q)
        steps = [MotionStep(q,1.9,.5,"Wrist articulation") for q in poses]
        steps.append(MotionStep(HOME[:],2.0,.6,"Home"))
        self.motion(steps)

    def pick_place_sequence(self):
        # Trajectory-only, no collision checks, object grasp, or grasp forces.
        self.ik_target = None
        self.motion([
            MotionStep([60,-30,70,0,-25,0],2.2,1.0,"Approach pick zone"),
            MotionStep([60,-49,104,0,-45,0],1.7,1.0,"Lower tool"),
            MotionStep([60,-49,104,0,-45,0],0.7,0.1,"Close gripper (illustrative)"),
            MotionStep([60,-22,65,0,-30,0],1.6,0.1,"Lift tool"),
            MotionStep([-60,-22,65,0,-30,0],2.6,0.1,"Move toward place zone"),
            MotionStep([-60,-49,104,0,-45,0],1.7,0.1,"Lower at place zone"),
            MotionStep([-60,-49,104,0,-45,0],0.7,1.0,"Open gripper (illustrative)"),
            MotionStep(HOME[:],2.3,.6,"Return home")
        ])

    def solve_xyz(self):
        try:
            target = tuple(float(v.get()) for v in self.xyz_vars)
            if any(not math.isfinite(x) or abs(x)>7 for x in target):
                raise ValueError("Each coordinate must be finite and within ±7 metres.")
            solution,error = position_inverse_kinematics(target,self.angles)
            self.ik_target = target
            if error > 0.12:
                self._set_status(f"IK APPROXIMATE  /  residual {error:.3f} m")
                messagebox.showwarning("Approximate IK",
                    f"Target cannot be reached accurately with these joint constraints.\n"
                    f"Best residual: {error:.3f} m\nThe closest found pose will be displayed.")
            else:
                self._set_status(f"IK SOLVED  /  residual {error:.3f} m")
            self.motion([MotionStep(solution,2.6,self.grip,"Position-only IK")])
        except (ValueError,OverflowError) as exc:
            messagebox.showerror("Invalid XYZ target",str(exc))

    def _tick(self):
        now = time.perf_counter()
        dt = min(now-self.last_tick,0.12)
        self.last_tick = now
        if self.running and not self.paused:
            self._advance_motion(dt*self.speed)
            # Keep numeric readouts live. Updating Tk Scale handles during every
            # playback frame can schedule late callbacks interpreted as user jogs.
            # Synchronize handles once when a sequence completes instead.
            if not self.running:
                self._sync_controls()
            self._redraw()
            if now-self.last_log > 0.15:
                self._log_sample()
                self.last_log = now
        self.after(35,self._tick)

    def _advance_motion(self,dt):
        while self.running and dt>0:
            step = self.steps[self.step_index]
            time_left = max(step.seconds-self.elapsed,0.)
            consume = min(dt,time_left)
            self.elapsed += consume
            dt -= consume
            f = clamp(self.elapsed/step.seconds,0.,1.)
            ease = f*f*(3.-2.*f)
            a0,g0 = self.segment_start
            self.angles = [a+(b-a)*ease for a,b in zip(a0,step.angles)]
            self.grip = g0+(step.grip-g0)*ease
            tip = robot_forward(self.angles,self.grip).tip
            if not self.path or vlength(vsub(tip,self.path[-1]))>0.04:
                self.path.append(tip)
                if len(self.path)>600:
                    self.path.pop(0)
            if self.elapsed+1e-9 >= step.seconds:
                self.angles = step.angles[:]
                self.grip = step.grip
                self.step_index += 1
                if self.step_index >= len(self.steps):
                    self.running = False
                    self._set_status("SEQUENCE COMPLETE")
                    self._log_sample()
                    break
                self.segment_start=(self.angles[:],self.grip)
                self.elapsed=0.
                self._set_status(f"RUNNING  /  {self.steps[self.step_index].label}")
            if consume<=0:
                break

    def _log_sample(self):
        tool = robot_forward(self.angles,self.grip).tip
        self.motion_log.append({
            "timestamp":datetime.now().isoformat(timespec="milliseconds"),
            "status":self.status, "j1_deg":round(self.angles[0],3),
            "j2_deg":round(self.angles[1],3),"j3_deg":round(self.angles[2],3),
            "j4_deg":round(self.angles[3],3),"j5_deg":round(self.angles[4],3),
            "j6_deg":round(self.angles[5],3),"grip_pct":round(100*self.grip,1),
            "tcp_x_m":round(tool[0],4),"tcp_y_m":round(tool[1],4),
            "tcp_z_m":round(tool[2],4)
        })
        if len(self.motion_log)>30000:
            del self.motion_log[:5000]

    def save_pose(self):
        filename = filedialog.asksaveasfilename(defaultextension=".json",
            filetypes=[("Robot poses","*.json")],initialfile="axiom6_pose.json")
        if not filename:
            return
        payload = {"format":"AXIOM6-POSE", "version":1,
                   "created_at":datetime.now().isoformat(),
                   "angles_deg":[round(x,4) for x in self.angles],
                   "gripper_opening":round(self.grip,4),
                   "fictional_joint_limits_deg":JOINT_LIMITS}
        try:
            Path(filename).write_text(json.dumps(payload,indent=2),encoding="utf-8")
            self._set_status("POSE SAVED")
        except OSError as exc:
            messagebox.showerror("Cannot save pose",str(exc))

    def load_pose(self):
        filename = filedialog.askopenfilename(filetypes=[("Robot poses","*.json")])
        if not filename:
            return
        try:
            if Path(filename).stat().st_size>1024*1024:
                raise ValueError("Pose file is unexpectedly large (>1 MB).")
            payload = json.loads(Path(filename).read_text(encoding="utf-8"))
            if not isinstance(payload,dict) or payload.get("format")!="AXIOM6-POSE":
                raise ValueError("Not an AXIOM6 pose file.")
            angles = validate_angles(payload.get("angles_deg"))
            grip = payload.get("gripper_opening")
            if isinstance(grip,bool) or not isinstance(grip,(int,float)) or not math.isfinite(grip) or not 0<=grip<=1:
                raise ValueError("Invalid gripper opening in pose file.")
            self.ik_target=None
            self.motion([MotionStep(angles,2.0,float(grip),"Loaded pose")])
        except (OSError,ValueError,TypeError,json.JSONDecodeError) as exc:
            messagebox.showerror("Cannot load pose",str(exc))

    def export_history(self):
        if not self.motion_log:
            messagebox.showinfo("No motion data","Run an animation before exporting motion history.")
            return
        filename = filedialog.asksaveasfilename(defaultextension=".csv",
            filetypes=[("CSV file","*.csv")],initialfile="axiom6_motion_history.csv")
        if not filename:
            return
        try:
            with open(filename,"w",newline="",encoding="utf-8-sig") as file:
                writer=csv.DictWriter(file,fieldnames=list(self.motion_log[0]))
                writer.writeheader()
                writer.writerows(self.motion_log)
            self._set_status(f"EXPORTED {len(self.motion_log)} MOTION SAMPLES")
        except OSError as exc:
            messagebox.showerror("CSV export error",str(exc))

    def save_snapshot(self):
        filename = filedialog.asksaveasfilename(defaultextension=".ps",
            filetypes=[("PostScript snapshot","*.ps")],initialfile="axiom6_view.ps")
        if not filename:
            return
        try:
            self.canvas.postscript(file=filename,colormode="color")
            self._set_status("POSTSCRIPT SNAPSHOT SAVED")
        except Exception as exc:
            messagebox.showerror("Snapshot error",str(exc))


def run_self_test():
    """Numerical checks that do not require a graphical display."""
    a = robot_forward([0.]*6)
    expected = (UPPER_ARM+FOREARM+WRIST_SEGMENT_A+WRIST_SEGMENT_B+TIP_OFFSET,
                0.,BASE_HEIGHT)
    assert vlength(vsub(a.tip,expected)) < 1e-9, (a.tip, expected)
    b = robot_forward([90.,0.,0.,0.,0.,0.])
    assert abs(b.tip[0])<1e-9 and abs(b.tip[1]-expected[0])<1e-9
    assert abs(b.tip[2]-BASE_HEIGHT)<1e-9
    assert len(a.pivots)==6 and len(a.axes)==6 and len(a.segments)==8
    try:
        validate_angles([999.,0.,0.,0.,0.,0.])
        raise AssertionError("Invalid joint angles should fail validation")
    except ValueError:
        pass
    pose = [35.,-37.,74.,0.,0.,0.]
    p = robot_forward(pose).tip
    guess,error = position_inverse_kinematics(p,[27.,-34.,69.,0.,0.,0.])
    assert error<0.035, (error,guess,p)
    assert vlength(vsub(robot_forward(guess).tip,p))<0.035
    assert solve_linear_3x3(((2.,0.,0.),(0.,3.,0.),(0.,0.,4.)), (4.,6.,8.)) == [2.,2.,2.]
    print("PASS: six-axis forward kinematics, base rotation, link dimensions,")
    print("      joint limits, position-only IK and linear system solver")


def main():
    if "--self-test" in sys.argv:
        run_self_test()
        return
    try:
        RobotSimulator().mainloop()
    except Exception as exc:
        print(f"Could not initialize the Tkinter GUI: {exc}",file=sys.stderr)
        raise


if __name__ == "__main__":
    main()