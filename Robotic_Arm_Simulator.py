import json
import math
import time
import tkinter as tk
from dataclasses import dataclass
from pathlib import Path
from tkinter import filedialog, messagebox, ttk


# ---------- Geometry and kinematics ----------

@dataclass(frozen=True)
class Vec3:
    x: float
    y: float
    z: float

    def __add__(self, other):
        return Vec3(self.x + other.x, self.y + other.y, self.z + other.z)

    def __sub__(self, other):
        return Vec3(self.x - other.x, self.y - other.y, self.z - other.z)

    def __mul__(self, scalar):
        return Vec3(self.x * scalar, self.y * scalar, self.z * scalar)

    __rmul__ = __mul__

    def dot(self, other):
        return self.x * other.x + self.y * other.y + self.z * other.z

    def cross(self, other):
        return Vec3(
            self.y * other.z - self.z * other.y,
            self.z * other.x - self.x * other.z,
            self.x * other.y - self.y * other.x,
        )

    def norm(self):
        return math.sqrt(self.dot(self))

    def normalized(self):
        n = self.norm()
        return self * (1.0 / n) if n > 1e-12 else Vec3(0, 0, 0)


BASE_HEIGHT = 0.98
UPPER_ARM = 1.72
FOREARM = 1.43
TOOL_LENGTH = 0.55
JOINT_LIMITS = {
    "yaw": (-180.0, 180.0),
    "shoulder": (-85.0, 95.0),
    "elbow": (-150.0, 150.0),
    "wrist": (-150.0, 150.0),
    "grip": (0.0, 100.0),
}
HOME_POSE = {"yaw": 0.0, "shoulder": 42.0, "elbow": -68.0,
             "wrist": 26.0, "grip": 78.0}
PICKUP_POS = Vec3(2.45, 0.0, 0.18)
DROP_POS = Vec3(1.45, 1.45, 0.18)


def arm_points(pose):
    """Forward kinematics for a yawed 3-link vertical plane."""
    yaw = math.radians(pose["yaw"])
    a = math.radians(pose["shoulder"])
    b = a + math.radians(pose["elbow"])
    c = b + math.radians(pose["wrist"])
    cy, sy = math.cos(yaw), math.sin(yaw)

    def direction(angle):
        return Vec3(cy * math.cos(angle), sy * math.cos(angle),
                    math.sin(angle))

    shoulder = Vec3(0, 0, BASE_HEIGHT)
    elbow = shoulder + direction(a) * UPPER_ARM
    wrist = elbow + direction(b) * FOREARM
    tip = wrist + direction(c) * TOOL_LENGTH
    return {"shoulder": shoulder, "elbow": elbow, "wrist": wrist,
            "tip": tip, "tool_direction": direction(c)}


def inverse_kinematics(x, y, z, grip=75.0):
    """Find a downward-elbow solution with a horizontal end tool.

    Raises ValueError for unreachable targets or joint-limit violations.
    """
    for value in (x, y, z):
        if not math.isfinite(value):
            raise ValueError("XYZ coordinates must be finite numbers.")
    yaw = math.degrees(math.atan2(y, x))
    radius = math.hypot(x, y) - TOOL_LENGTH
    vertical = z - BASE_HEIGHT
    cosine = (radius * radius + vertical * vertical - UPPER_ARM ** 2
              - FOREARM ** 2) / (2.0 * UPPER_ARM * FOREARM)
    if abs(cosine) > 1.0 + 1e-9:
        raise ValueError("Target is outside the reachable workspace.")
    cosine = max(-1.0, min(1.0, cosine))
    elbow = -math.acos(cosine)
    shoulder = (math.atan2(vertical, radius)
                - math.atan2(FOREARM * math.sin(elbow),
                             UPPER_ARM + FOREARM * math.cos(elbow)))
    wrist = -shoulder - elbow
    values = {"yaw": yaw, "shoulder": math.degrees(shoulder),
              "elbow": math.degrees(elbow), "wrist": math.degrees(wrist),
              "grip": float(grip)}
    for key, number in values.items():
        low, high = JOINT_LIMITS[key]
        if not low - 1e-7 <= number <= high + 1e-7:
            raise ValueError(f"Target requires {key}={number:.1f}°, "
                             f"outside limits {low:g}° to {high:g}°.")
    return values


def mix_color(hex_color, factor):
    c = hex_color.lstrip("#")
    rgb = [int(c[i:i + 2], 16) for i in (0, 2, 4)]
    return "#" + "".join(f"{max(0, min(255, int(ch * factor))):02x}"
                         for ch in rgb)


@dataclass
class MotionStep:
    label: str
    pose: dict
    duration: float
    action: str = ""


# ---------- Perspective renderer ----------

class SceneRenderer:
    def __init__(self, canvas):
        self.canvas = canvas
        self.azimuth = math.radians(-57)
        self.elevation = math.radians(28)
        self.distance = 10.3
        self.target = Vec3(0.2, 0, 0.85)
        self.shapes = []
        self.light = Vec3(-0.5, -0.8, 1.8).normalized()

    def reset_camera(self):
        self.azimuth = math.radians(-57)
        self.elevation = math.radians(28)
        self.distance = 10.3

    def set_viewport(self):
        self.width = max(self.canvas.winfo_width(), 200)
        self.height = max(self.canvas.winfo_height(), 200)
        ce = math.cos(self.elevation)
        self.camera = self.target + Vec3(
            self.distance * ce * math.cos(self.azimuth),
            self.distance * ce * math.sin(self.azimuth),
            self.distance * math.sin(self.elevation),
        )
        self.forward = (self.target - self.camera).normalized()
        self.right = self.forward.cross(Vec3(0, 0, 1)).normalized()
        self.up = self.right.cross(self.forward).normalized()
        self.focal = min(self.width, self.height) * 1.44

    def project(self, point):
        rel = point - self.camera
        depth = rel.dot(self.forward)
        if depth <= 0.15:
            return None
        return (self.width * 0.5 + self.focal * rel.dot(self.right) / depth,
                self.height * 0.53 - self.focal * rel.dot(self.up) / depth,
                depth)

    def add_polygon(self, vertices, color, edge="", width=1):
        coords = [self.project(p) for p in vertices]
        if any(p is None for p in coords):
            return
        normal = (vertices[1] - vertices[0]).cross(
            vertices[2] - vertices[0]).normalized()
        brightness = 0.50 + 0.45 * max(0.0, normal.dot(self.light))
        self.shapes.append((sum(p[2] for p in coords) / len(coords),
                            "poly", [v for p in coords for v in p[:2]],
                            mix_color(color, brightness), edge, width))

    def add_line(self, a, b, color="#263e53", width=1, dash=None):
        pa, pb = self.project(a), self.project(b)
        if pa is None or pb is None:
            return
        self.shapes.append(((pa[2] + pb[2]) / 2.0, "line",
                            [pa[0], pa[1], pb[0], pb[1]],
                            color, dash, width))

    def add_sphere(self, center, radius, color):
        p = self.project(center)
        if p is None:
            return
        r = max(2.0, self.focal * radius / p[2])
        self.shapes.append((p[2], "sphere", [p[0], p[1], r],
                            color, "#e6f4ff", 1))

    def add_cylinder(self, start, end, radius, color, sides=12):
        axis = (end - start).normalized()
        if axis.norm() < 1e-8:
            return
        reference = Vec3(0, 0, 1) if abs(axis.z) < 0.90 else Vec3(0, 1, 0)
        u = axis.cross(reference).normalized()
        v = axis.cross(u).normalized()
        ring1, ring2 = [], []
        for index in range(sides):
            angle = 2.0 * math.pi * index / sides
            offset = (u * math.cos(angle) + v * math.sin(angle)) * radius
            ring1.append(start + offset)
            ring2.append(end + offset)
        self.add_polygon(list(reversed(ring1)), color)
        self.add_polygon(ring2, color)
        for index in range(sides):
            nxt = (index + 1) % sides
            self.add_polygon([ring1[index], ring1[nxt],
                              ring2[nxt], ring2[index]], color,
                             edge=mix_color(color, 0.44), width=1)

    def add_cube(self, center, size, color):
        h = size / 2.0
        x, y, z = center.x, center.y, center.z
        pts = [Vec3(x + sx * h, y + sy * h, z + sz * h)
               for sx, sy, sz in [(-1,-1,-1),(1,-1,-1),(1,1,-1),(-1,1,-1),
                                  (-1,-1,1),(1,-1,1),(1,1,1),(-1,1,1)]]
        for ids in [(0,3,2,1),(4,5,6,7),(0,1,5,4),
                    (1,2,6,5),(2,3,7,6),(3,0,4,7)]:
            self.add_polygon([pts[i] for i in ids], color,
                             edge="#683d1a", width=1)

    def draw(self, pose, carrying, cargo_position, status_text):
        self.canvas.delete("all")
        self.set_viewport()
        self.shapes = []

        # Floor grid and world coordinate axes.
        for i in range(-5, 6):
            color = "#1c3447" if i != 0 else "#294b61"
            self.add_line(Vec3(i,-5,0), Vec3(i,5,0), color)
            self.add_line(Vec3(-5,i,0), Vec3(5,i,0), color)
        self.add_line(Vec3(0,0,0),Vec3(3.2,0,0),"#ef6a70",3)
        self.add_line(Vec3(0,0,0),Vec3(0,3.2,0),"#77e5ae",3)
        self.add_line(Vec3(0,0,0),Vec3(0,0,3.2),"#65c7ff",3)

        # Floor workpiece (or gripper-held workpiece).
        pts = arm_points(pose)
        cube_center = (pts["tip"] + Vec3(0,0,-0.16)
                       if carrying else cargo_position)
        self.add_cube(cube_center, 0.34, "#ffa24c")

        self.add_cylinder(Vec3(0,0,0.05),Vec3(0,0,0.35),0.59,"#62778b")
        self.add_cylinder(Vec3(0,0,0.35),
                          Vec3(0,0,BASE_HEIGHT),0.22,"#3a7a9f")
        self.add_cylinder(pts["shoulder"],pts["elbow"],0.155,"#27c2df")
        self.add_cylinder(pts["elbow"],pts["wrist"],0.125,"#378bfc")
        self.add_cylinder(pts["wrist"],pts["tip"],0.078,"#acbad0")

        self.add_sphere(pts["shoulder"],0.24,"#ffd36c")
        self.add_sphere(pts["elbow"],0.21,"#ffb247")
        self.add_sphere(pts["wrist"],0.17,"#cdd9ef")

        # Two prongs of an opening / closing end effector.
        yaw = math.radians(pose["yaw"])
        lateral = Vec3(-math.sin(yaw),math.cos(yaw),0)
        forward = pts["tool_direction"]
        opening = 0.068 + 0.21 * pose["grip"] / 100.0
        for sign in (-1.0, 1.0):
            side = lateral * (sign * opening)
            origin = pts["wrist"] + forward * 0.37
            finger_start = origin + side
            finger_end = pts["tip"] + forward * 0.16 + side
            self.add_cylinder(origin, finger_start,0.045,"#d9e8f5",8)
            self.add_cylinder(finger_start,finger_end,0.046,"#f0c57a",8)
            self.add_sphere(finger_end,0.058,"#ffdf9c")

        # Painter algorithm: farthest triangles first.
        for _, kind, coords, fill, extra, width in sorted(
                self.shapes, key=lambda obj: obj[0], reverse=True):
            if kind == "poly":
                self.canvas.create_polygon(coords,fill=fill,outline=extra,width=width)
            elif kind == "line":
                self.canvas.create_line(*coords, fill=fill,width=width,dash=extra)
            else:
                cx, cy, radius = coords
                self.canvas.create_oval(cx-radius,cy-radius,cx+radius,cy+radius,
                                        fill=fill,outline=extra,width=width)
                highlight = radius * 0.22
                self.canvas.create_oval(cx-radius*0.55,cy-radius*0.55,
                                        cx-radius*0.55+highlight,
                                        cy-radius*0.55+highlight,
                                        fill="#fff3d7",outline="")

        for axis, point, color in [("X",Vec3(3.35,0,0),"#ef6a70"),
                                   ("Y",Vec3(0,3.35,0),"#77e5ae"),
                                   ("Z",Vec3(0,0,3.35),"#65c7ff")]:
            projected = self.project(point)
            if projected:
                self.canvas.create_text(projected[0],projected[1],text=axis,
                                        fill=color,font=("Consolas",12,"bold"))

        self.canvas.create_text(18,17,anchor="nw",text="3D ARM / SOFTWARE RENDER",
                                fill="#dbefff",font=("Consolas",12,"bold"))
        self.canvas.create_text(18,42,anchor="nw",text=status_text,
                                fill="#7cd9bd",font=("Consolas",10))
        self.canvas.create_text(18,self.height-17,anchor="sw",
                                text="Drag to orbit  |  Mouse wheel to zoom  |  Offline Tkinter 3D",
                                fill="#95b0c5",font=("Segoe UI",10))


# ---------- Desktop application ----------

class RobotSimulator(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("3D Robotic Arm Simulator | Python Standard Library")
        self.geometry("1320x790")
        self.minsize(1050,670)
        self.configure(bg="#0c1725")

        self.pose = dict(HOME_POSE)
        self.carrying = False
        self.cargo_position = PICKUP_POS
        self.sequence = []
        self.sequence_index = 0
        self.sequence_elapsed = 0.0
        self.sequence_start = dict(self.pose)
        self.animating = False
        self.paused = False
        self.speed = tk.DoubleVar(value=1.0)
        self.last_tick = time.perf_counter()
        self.suppress_slider_callback = False
        self.drag_point = None
        self.status = "READY · Manual joint control"
        self.slider_widgets = {}
        self.value_labels = {}
        self.target_vars = {key:tk.StringVar(value=value)
                            for key,value in [("x","2.45"),("y","0.00"),("z","1.40")]}
        self._build_ui()
        self.renderer = SceneRenderer(self.canvas)
        self._bind_camera()
        self.after(40,self._tick)

    def _build_ui(self):
        title = tk.Frame(self,bg="#0c1725",height=60)
        title.pack(fill="x",padx=15,pady=(9,0))
        tk.Label(title,text="ROBOTIC ARM 3D SIMULATOR",bg="#0c1725",
                 fg="#e4f4ff",font=("Segoe UI",19,"bold")).pack(side="left")
        tk.Label(title,text="PURE PYTHON  •  NO EXTERNAL PACKAGES",
                 bg="#0c1725",fg="#6de0c0",font=("Consolas",10)).pack(side="right")

        outer = tk.Frame(self,bg="#0c1725")
        outer.pack(fill="both",expand=True,padx=12,pady=10)
        control = tk.Frame(outer,bg="#142539",width=300)
        control.pack(side="left",fill="y",padx=(0,8))
        control.pack_propagate(False)
        self.canvas = tk.Canvas(outer,bg="#07131f",highlightthickness=1,
                                highlightbackground="#31516b",cursor="fleur")
        self.canvas.pack(side="left",fill="both",expand=True)
        telemetry = tk.Frame(outer,bg="#142539",width=250)
        telemetry.pack(side="left",fill="y",padx=(8,0))
        telemetry.pack_propagate(False)
        self._build_controls(control)
        self._build_telemetry(telemetry)

    def _heading(self, parent, text):
        tk.Label(parent,text=text.upper(),bg="#142539",fg="#83e4d1",
                 font=("Consolas",11,"bold"),anchor="w").pack(fill="x",padx=13,pady=(13,5))

    def _button(self, parent, label, command, color="#22577b"):
        return tk.Button(parent,text=label,command=command,bg=color,fg="white",
                         activebackground="#34799d",activeforeground="white",
                         font=("Segoe UI",10,"bold"),relief="flat",padx=8,pady=7)

    def _build_controls(self, parent):
        self._heading(parent,"Manual joint controls")
        labels = [("yaw","Base yaw"),("shoulder","Shoulder pitch"),
                  ("elbow","Elbow pitch"),("wrist","Wrist pitch"),
                  ("grip","Gripper opening")]
        for key,label in labels:
            row = tk.Frame(parent,bg="#142539")
            row.pack(fill="x",padx=12,pady=(3,0))
            tk.Label(row,text=label,bg="#142539",fg="#dfebf7",
                     font=("Segoe UI",10)).pack(side="left")
            val = tk.Label(row,text="",bg="#142539",fg="#ffd271",
                           font=("Consolas",10,"bold"))
            val.pack(side="right")
            self.value_labels[key]=val
            low,high=JOINT_LIMITS[key]
            slider=tk.Scale(parent,from_=low,to=high,resolution=1,
                            orient="horizontal",showvalue=False,length=265,
                            bg="#142539",fg="#cfe3ee",troughcolor="#274b66",
                            activebackground="#67d8d3",highlightthickness=0,
                            command=lambda value,k=key:self._slider_changed(k,value))
            slider.pack(fill="x",padx=12)
            self.slider_widgets[key]=slider
        self._sync_sliders()

        row=tk.Frame(parent,bg="#142539")
        row.pack(fill="x",padx=12,pady=7)
        self._button(row,"HOME",self.home).pack(side="left",fill="x",expand=True,padx=2)
        self._button(row,"RESET VIEW",self.reset_camera).pack(
            side="left",fill="x",expand=True,padx=2)

        self._heading(parent,"Animated programs")
        row=tk.Frame(parent,bg="#142539");row.pack(fill="x",padx=12,pady=3)
        self._button(row,"WAVE",self.start_wave,"#166a75").pack(
            side="left",fill="x",expand=True,padx=2)
        self._button(row,"PICK & PLACE",self.start_pick_place,"#166a75").pack(
            side="left",fill="x",expand=True,padx=2)
        row=tk.Frame(parent,bg="#142539");row.pack(fill="x",padx=12,pady=3)
        self.pause_button=self._button(row,"PAUSE",self.toggle_pause)
        self.pause_button.pack(side="left",fill="x",expand=True,padx=2)
        self._button(row,"STOP",self.stop,"#7e3d4a").pack(
            side="left",fill="x",expand=True,padx=2)
        tk.Label(parent,text="Animation speed",bg="#142539",fg="#dfebf7").pack(
            anchor="w",padx=14,pady=(8,0))
        tk.Scale(parent,from_=0.25,to=2.5,resolution=0.05,variable=self.speed,
                 orient="horizontal",bg="#142539",fg="#cfe3ee",
                 troughcolor="#274b66",highlightthickness=0).pack(fill="x",padx=12)
        self.progress=ttk.Progressbar(parent,maximum=100,mode="determinate")
        self.progress.pack(fill="x",padx=14,pady=7)

        self._heading(parent,"Cartesian IK target")
        row=tk.Frame(parent,bg="#142539")
        row.pack(fill="x",padx=12)
        for name in ("x","y","z"):
            part=tk.Frame(row,bg="#142539")
            part.pack(side="left",expand=True)
            tk.Label(part,text=name.upper(),bg="#142539",fg="#95c7e2").pack()
            tk.Entry(part,textvariable=self.target_vars[name],width=8,
                     justify="center",bg="#203b55",fg="white",insertbackground="white",
                     relief="flat").pack(padx=3)
        self._button(parent,"MOVE END EFFECTOR TO XYZ",self.move_to_target,
                     "#2c6d63").pack(fill="x",padx=12,pady=(7,2))
        self._heading(parent,"Save / load pose")
        row=tk.Frame(parent,bg="#142539")
        row.pack(fill="x",padx=12,pady=(0,10))
        self._button(row,"SAVE JSON",self.save_pose).pack(
            side="left",fill="x",expand=True,padx=2)
        self._button(row,"LOAD JSON",self.load_pose).pack(
            side="left",fill="x",expand=True,padx=2)

    def _build_telemetry(self,parent):
        self._heading(parent,"End effector")
        self.xyz_labels={}
        for label in ("X","Y","Z"):
            v=tk.StringVar(value="0.000 m")
            self.xyz_labels[label]=v
            tk.Label(parent,textvariable=v,bg="#142539",fg="#e8f6ff",
                     font=("Consolas",12),anchor="w").pack(fill="x",padx=15,pady=3)
        self._heading(parent,"Joint telemetry")
        self.angle_text=tk.Label(parent,bg="#142539",fg="#d6e4ef",
                                 font=("Consolas",10),justify="left",anchor="nw")
        self.angle_text.pack(fill="x",padx=15,pady=3)
        self._heading(parent,"Simulation")
        self.state_label=tk.Label(parent,bg="#142539",fg="#e6c883",
                                  font=("Segoe UI",10),justify="left",anchor="nw",
                                  wraplength=215)
        self.state_label.pack(fill="x",padx=15,pady=4)
        self._heading(parent,"Information")
        note=("Real 3D coordinates are projected onto a Tkinter Canvas.\n\n"
              "This is a kinematic visualization, not a physics engine.\n\n"
              "Pick-and-place uses a virtual object and preset motion.\n\n"
              "No internet connection, device control, or external libraries.")
        tk.Label(parent,text=note,bg="#142539",fg="#a9c5d9",justify="left",
                 anchor="nw",wraplength=215,font=("Segoe UI",10)).pack(
                     fill="x",padx=15,pady=8)

    def _bind_camera(self):
        self.canvas.bind("<ButtonPress-1>",self._drag_begin)
        self.canvas.bind("<B1-Motion>",self._drag_move)
        self.canvas.bind("<ButtonRelease-1>",lambda event:self._finish_drag())
        self.canvas.bind("<MouseWheel>",self._wheel)
        self.canvas.bind("<Button-4>",lambda event:self._zoom(0.9))
        self.canvas.bind("<Button-5>",lambda event:self._zoom(1.1))

    def _drag_begin(self,event):
        self.drag_point=(event.x,event.y)

    def _drag_move(self,event):
        if self.drag_point is None:
            return
        dx=event.x-self.drag_point[0]
        dy=event.y-self.drag_point[1]
        self.renderer.azimuth-=dx*0.008
        self.renderer.elevation=max(math.radians(8),min(math.radians(85),
                                      self.renderer.elevation+dy*0.008))
        self.drag_point=(event.x,event.y)

    def _finish_drag(self):
        self.drag_point=None

    def _wheel(self,event):
        self._zoom(0.9 if event.delta>0 else 1.1)

    def _zoom(self,factor):
        self.renderer.distance=max(5.5,min(22.0,self.renderer.distance*factor))

    def reset_camera(self):
        self.renderer.reset_camera()
        self.status="Camera reset"

    def _slider_changed(self,key,value):
        if self.suppress_slider_callback:
            return
        if self.animating:
            self.stop()
        self.pose[key]=float(value)
        self.status="MANUAL · Joint parameters changed"
        self._update_value_labels()

    def _update_value_labels(self):
        for key,label in self.value_labels.items():
            label.config(text=f"{self.pose[key]:.0f}%" if key=="grip"
                         else f"{self.pose[key]:+.0f}°")

    def _sync_sliders(self):
        self.suppress_slider_callback=True
        try:
            for key,slider in self.slider_widgets.items():
                if abs(float(slider.get())-self.pose[key]) >= 0.5:
                    slider.set(self.pose[key])
            # tkinter Scale callbacks are sometimes deferred until idle.
            # Flush them while the guard is still active, otherwise the
            # animation would mistake its own slider update for manual input.
            self.update_idletasks()
        finally:
            self.suppress_slider_callback=False
        self._update_value_labels()

    def home(self):
        self.stop()
        self.pose=dict(HOME_POSE)
        self._sync_sliders()
        self.status="HOME · Default joint configuration"

    def stop(self):
        self.animating=False
        self.paused=False
        self.sequence=[]
        self.sequence_elapsed=0
        self.pause_button.config(text="PAUSE")
        self.progress["value"]=0
        self.status="STOPPED · Manual control enabled"

    def toggle_pause(self):
        if not self.animating:
            return
        self.paused=not self.paused
        self.pause_button.config(text="RESUME" if self.paused else "PAUSE")
        self.status="PAUSED" if self.paused else "RUNNING"

    def _start_sequence(self,steps,label):
        self.stop()
        self.sequence=steps
        self.sequence_index=0
        self.sequence_elapsed=0.0
        self.sequence_start=dict(self.pose)
        self.animating=bool(steps)
        self.paused=False
        self.status=f"RUNNING · {label}"

    def start_wave(self):
        def p(yaw,shoulder,elbow,wrist,grip=65):
            return {"yaw":yaw,"shoulder":shoulder,"elbow":elbow,
                    "wrist":wrist,"grip":grip}
        steps=[
            MotionStep("Raise arm",p(0,55,-35,20),1.2),
            MotionStep("Wave left",p(-43,62,-33,-30),1.0),
            MotionStep("Wave right",p(43,62,-33,30),1.0),
            MotionStep("Wave left",p(-43,62,-33,-30),1.0),
            MotionStep("Wave right",p(43,62,-33,30),1.0),
            MotionStep("Return home",dict(HOME_POSE),1.3),
        ]
        self._start_sequence(steps,"WAVE")

    def start_pick_place(self):
        if self.carrying:
            messagebox.showwarning("Workpiece attached",
                                   "Finish or stop the current operation first.")
            return
        self.cargo_position=PICKUP_POS
        try:
            above_pick=inverse_kinematics(2.45,0.0,1.35,85)
            lower_pick=inverse_kinematics(2.45,0.0,0.36,85)
            closed_pick=dict(lower_pick,grip=0.0)
            lift_pick=inverse_kinematics(2.45,0.0,1.40,0)
            above_drop=inverse_kinematics(1.45,1.45,1.40,0)
            lower_drop=inverse_kinematics(1.45,1.45,0.36,0)
            release=dict(lower_drop,grip=85.0)
            exit_drop=inverse_kinematics(1.45,1.45,1.40,85)
        except ValueError as exc:
            messagebox.showerror("IK planning failed",str(exc))
            return
        steps=[
            MotionStep("Move above pickup",above_pick,1.4),
            MotionStep("Descend",lower_pick,1.2),
            MotionStep("Grip object",closed_pick,0.75,"attach"),
            MotionStep("Lift object",lift_pick,1.3),
            MotionStep("Move across workspace",above_drop,1.6),
            MotionStep("Lower at destination",lower_drop,1.2),
            MotionStep("Release object",release,0.75,"release"),
            MotionStep("Retract",exit_drop,1.1),
            MotionStep("Return home",dict(HOME_POSE),1.5),
        ]
        self._start_sequence(steps,"PICK AND PLACE")

    def move_to_target(self):
        try:
            x=float(self.target_vars["x"].get())
            y=float(self.target_vars["y"].get())
            z=float(self.target_vars["z"].get())
            requested=inverse_kinematics(x,y,z,self.pose["grip"])
        except ValueError as exc:
            messagebox.showerror("Invalid or unreachable target",str(exc))
            return
        self._start_sequence([MotionStep("Cartesian IK movement",requested,1.5)],
                             "MOVE TO XYZ")

    def _advance_animation(self,dt):
        if not self.animating or self.paused or not self.sequence:
            return
        step=self.sequence[self.sequence_index]
        self.sequence_elapsed+=dt*max(0.1,float(self.speed.get()))
        fraction=min(1.0,self.sequence_elapsed/max(0.05,step.duration))
        smooth=fraction*fraction*(3.0-2.0*fraction)
        for key in JOINT_LIMITS:
            self.pose[key]=(self.sequence_start[key]+
                            (step.pose[key]-self.sequence_start[key])*smooth)
        self.progress["value"]=(self.sequence_index+fraction)*100/len(self.sequence)
        self.status=f"RUNNING · {step.label} ({fraction*100:.0f}%)"
        if fraction>=1.0:
            self.pose=dict(step.pose)
            if step.action=="attach":
                self.carrying=True
            elif step.action=="release":
                self.carrying=False
                self.cargo_position=DROP_POS
            self.sequence_index+=1
            self.sequence_elapsed=0.0
            self.sequence_start=dict(self.pose)
            if self.sequence_index>=len(self.sequence):
                self.animating=False
                self.progress["value"]=100
                self.status="COMPLETE · Motion program finished"
        self._sync_sliders()

    def save_pose(self):
        path=filedialog.asksaveasfilename(title="Save robot pose",defaultextension=".json",
                 filetypes=[("JSON pose","*.json")],initialfile="robot_pose.json")
        if not path:
            return
        payload={"format":"robot-arm-kinematics-v1","angles_deg":dict(self.pose),
                 "camera":{"azimuth_rad":self.renderer.azimuth,
                            "elevation_rad":self.renderer.elevation,
                            "distance":self.renderer.distance}}
        try:
            Path(path).write_text(json.dumps(payload,indent=2),encoding="utf-8")
            self.status="SAVED · Robot pose JSON"
        except OSError as exc:
            messagebox.showerror("Could not save",str(exc))

    def load_pose(self):
        path=filedialog.askopenfilename(title="Load robot pose",filetypes=[("JSON pose","*.json")])
        if not path:
            return
        try:
            payload=json.loads(Path(path).read_text(encoding="utf-8"))
            if payload.get("format")!="robot-arm-kinematics-v1":
                raise ValueError("Not a supported robot pose file.")
            values=payload["angles_deg"]
            new_pose={}
            for key,(low,high) in JOINT_LIMITS.items():
                value=float(values[key])
                if not math.isfinite(value) or not low<=value<=high:
                    raise ValueError(f"Invalid {key} angle or opening.")
                new_pose[key]=value
            self.stop()
            self.pose=new_pose
            self._sync_sliders()
            self.status="LOADED · Robot pose JSON"
        except (OSError,ValueError,TypeError,KeyError,AttributeError) as exc:
            messagebox.showerror("Could not load pose",str(exc))

    def _update_telemetry(self):
        point=arm_points(self.pose)["tip"]
        for key,number in (("X",point.x),("Y",point.y),("Z",point.z)):
            self.xyz_labels[key].set(f"{key}: {number:+.3f} m")
        self.angle_text.config(text=(
            f"Yaw       {self.pose['yaw']:+7.1f}°\n"
            f"Shoulder  {self.pose['shoulder']:+7.1f}°\n"
            f"Elbow     {self.pose['elbow']:+7.1f}°\n"
            f"Wrist     {self.pose['wrist']:+7.1f}°\n"
            f"Gripper   {self.pose['grip']:7.1f}%"))
        self.state_label.config(text=(self.status+"\n\n"+
                            ("WORKPIECE: ATTACHED" if self.carrying else
                             "WORKPIECE: ON FLOOR")))

    def _tick(self):
        now=time.perf_counter()
        dt=min(max(0.0,now-self.last_tick),0.10)
        self.last_tick=now
        try:
            self._advance_animation(dt)
            self._update_telemetry()
            self.renderer.draw(self.pose,self.carrying,self.cargo_position,self.status)
        except tk.TclError:
            return  # Window has been destroyed.
        self.after(40,self._tick)


def main():
    app=RobotSimulator()
    app.mainloop()


if __name__=="__main__":
    main()