#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
PICO 4 侧面固定带 · USB Hub 竖直挂载支架 v3（封顶 + 底插弹扣）
==================================================================
被夹持物（用户实测）：Hub 114 × 44 × 16 mm；侧绑带 厚 5 mm × 高 25 mm（沿头侧前后走向）。

坐标（逻辑姿态）：x = 沿绑带前后方向；y = 由头向外（+y 朝外）；z = 竖直向上。
  * Hub 竖直放置：114 沿 z，44 沿 x，16 沿 y（贴着绑带这一侧为 Hub 背面，端口朝 ±x 之一侧）。
  * 壳身：背面(y -3..0) + 外面(y 16.5..19.5) 两块立板 + 上下两圈方环，Hub 卡槽 45 × 16.5 × 114.5。
  * 两侧(±x) 在 z 10..104 整段开窗：4 个 USB-A 口插拔方向完全敞开（哪边朝外都可，支架左右对称）。
  * 外面板中部开一个 24×76 观察/散热窗。
  * 顶盖 3 mm 全封（封顶，Hub 无法向上脱出），中央留 32×12 穿线窗（USB-C 插头/线可穿）。
  * 底部开口插入：Hub 从下方往上推到底（顶面距顶盖 0.5），外面板下摆的弹性舌片
    （13 宽 × 2 厚 × 13.5 长，鼻尖伸入槽内 1.5 mm，带 45° 导入斜坡）顶过 Hub 底部边缘后回弹，
    托住 Hub 底面（搭边 1.0–1.5 mm）——防掉；取出时把外面板底部的指拨凸台往外掰即可。
  * 背面挂钩（与背板同宽 45，x ±22.5）：开口朝下的 C 形钩，
    槽 5.75(厚 y) × 35.75(高 z)，挂在封闭侧绑带的上沿（绑带 25×5 落入钩槽，钩桥压在带子上沿；钩臂总长 38.75，比带高大 10）；
    位置在距顶部 1/3 全高处（钩中心 z≈73）。钩桥上方做 45° 三角筋（倒扣打印免支撑 + 加强）。
    挂上后支架背板贴住绑带外侧面、钩外侧臂贴住绑带内侧面，天然不晃。

打印：STL 即打印姿态——【倒扣、顶盖朝下贴热床】，免支撑。
  热床接触 = 顶盖外表面（约 750 mm²）；挂钩桥的悬挑由 45° 三角筋承接；
  其余（舌片、鼻尖、观察窗、侧窗、穿线窗）均为竖直面或 ≤2.5 mm 小台阶 / 短桥。
  材料 PETG，0.2 mm 层高，4 墙，20% 填充。
"""
from __future__ import annotations

import argparse
import json
import math
from dataclasses import dataclass, asdict, fields
from pathlib import Path

import numpy as np
import manifold3d as m3d
import trimesh

HERE = Path(__file__).resolve().parent


# --------------------------------------------------------------------------- #
# 参数
# --------------------------------------------------------------------------- #
@dataclass
class Params:
    # ---- 被夹持物（实测）----
    hub_l: float = 114.0        # Hub 长度（竖直 z）
    hub_w: float = 44.0         # Hub 宽度（沿绑带 x）
    hub_t: float = 16.0         # Hub 厚度（径向 y）
    clr: float = 0.5            # 卡槽单边间隙（背面贴零，其余留 clr）
    # ---- 壳身 ----
    wall: float = 3.0           # 壁厚（背板 / 外面板 / 侧墙 / 环壁）
    cap_t: float = 3.0          # 顶盖厚度
    win_z0: float = 10.0        # 两侧 USB-A 窗口下沿（z）
    win_z1: float = 104.0       # 两侧窗口上沿（z）
    cap_win_hx: float = 16.0    # 顶盖穿线窗半宽（x 向），总宽 2*hx
    cap_win_y0: float = 2.0     # 穿线窗 y 范围（0=Hub 背面，16.5=外面板内侧）
    cap_win_y1: float = 14.0
    outer_win_hx: float = 10.0  # 外面板观察窗半宽
    outer_win_z0: float = 20.0
    outer_win_z1: float = 96.0
    # ---- 底插弹扣 ----
    skirt_h: float = 16.0       # 裙边下伸长度（z -16..0）
    skirt_t: float = 2.0        # 外面板裙边（舌片）厚度
    slot_depth: float = 13.5    # 舌片两侧开槽深度（= 悬臂长）
    slot_w: float = 2.0         # 槽宽
    tongue_w: float = 13.0      # 舌片宽
    nose_over: float = 1.5      # 鼻尖伸入槽内量（托住 Hub 底面的搭边）
    tab_out: float = 1.5        # 指拨凸台外凸量
    tab_h: float = 4.0          # 指拨凸台高度
    # ---- 背面挂钩（全宽 C 形钩，挂封闭侧绑带）----
    strap_w: float = 25.0       # 绑带高（z）
    strap_t: float = 5.0        # 绑带厚（y）
    strap_clr: float = 0.75     # 钩槽单边间隙
    hook_t: float = 3.0         # 钩桥 / 钩臂厚度（= 筋的 45° 水平伸出量）
    hook_extra: float = 10.0    # 钩臂附加长度（在"槽高=带高+间隙"之外的额外下伸量）
    hook_from_top: float = 1 / 3  # 钩中心距"支架顶部"占全高(133.5)比例
    insert_top: float = 1.0     # 1 = Hub 从顶部装入（弹扣/裙边在上，封底在下）；0 = 旧的底部装入
    seat_clr: float = 0.25      # 顶部装入时：Hub 落底后顶面与弹扣平面之间的余隙（向上窜动余量）
    hook_lead: float = 1.5      # 钩槽底口导入倒角（只在钩臂内侧底角；背板侧不做）
    # ---- 圆角 ----
    r_out: float = 4.0
    r_pocket: float = 2.0

    # ---- 派生量 ----
    @property
    def pocket_x(self) -> float: return self.hub_w + 2 * self.clr
    @property
    def pocket_y(self) -> float: return self.hub_t + self.clr
    @property
    def pocket_z(self) -> float: return self.hub_l + self.clr
    @property
    def side_half(self) -> float: return self.pocket_x / 2 + self.wall
    @property
    def y_back_out(self) -> float: return -self.wall
    @property
    def y_outer_in(self) -> float: return self.pocket_y
    @property
    def y_outer_out(self) -> float: return self.pocket_y + self.wall
    @property
    def out_w(self) -> float: return self.y_outer_out - self.y_back_out
    @property
    def cy(self) -> float: return (self.y_outer_out + self.y_back_out) / 2
    @property
    def z_top(self) -> float: return self.pocket_z + self.cap_t
    @property
    def total_h(self) -> float: return self.z_top + self.skirt_h
    @property
    def top_edge(self) -> float: return self.total_h if self.insert_top >= 0.5 else self.z_top
    @property
    def pocket_z_eff(self) -> float:
        # 顶部装入：底面(封底)厚度 = cap_t + seat_clr，使 Hub 落底后顶面正好在弹扣平面(z_top)下方 seat_clr
        return self.pocket_z if self.insert_top < 0.5 else self.z_top - self.cap_t - self.seat_clr
    @property
    def hub_rest_z0(self) -> float:
        return 0.0 if self.insert_top < 0.5 else self.z_top - self.pocket_z_eff
    @property
    def hook_drop(self) -> float: return self.strap_w + self.strap_clr + self.hook_t + self.hook_extra
    @property
    def hook_cz(self) -> float: return self.top_edge - self.hook_from_top * self.total_h
    @property
    def hook_top(self) -> float: return self.hook_cz + self.hook_drop / 2
    @property
    def hook_bot(self) -> float: return self.hook_top - self.hook_drop
    @property
    def hook_ch_top(self) -> float: return self.hook_top - self.hook_t
    @property
    def hook_y_arm_in(self) -> float: return self.y_back_out - (self.strap_t + self.strap_clr)
    @property
    def hook_y_arm_out(self) -> float: return self.hook_y_arm_in - self.hook_t
    @property
    def hook_hx(self) -> float: return self.pocket_x / 2   # 挂钩半宽 = 窗口段背板半宽(22.5)
    @property
    def hook_rib_h(self) -> float: return self.y_back_out - self.hook_y_arm_out
    @property
    def strap_rest_zc(self) -> float: return self.hook_ch_top - self.strap_w / 2


# --------------------------------------------------------------------------- #
# 基元
# --------------------------------------------------------------------------- #
def _ccw(pts):
    a = 0.0
    n = len(pts)
    for i in range(n):
        x0, y0 = pts[i]
        x1, y1 = pts[(i + 1) % n]
        a += x0 * y1 - x1 * y0
    return list(pts) if a > 0 else list(reversed(pts))


def rrect(w, h, r, cx=0.0, cy=0.0, seg=10):
    r = min(r, w / 2 - 1e-3, h / 2 - 1e-3)
    pts = []
    corners = [
        (cx + w / 2 - r, cy - h / 2 + r, -90.0),
        (cx + w / 2 - r, cy + h / 2 - r, 0.0),
        (cx - w / 2 + r, cy + h / 2 - r, 90.0),
        (cx - w / 2 + r, cy - h / 2 + r, 180.0),
    ]
    for ox, oy, a0 in corners:
        for i in range(seg + 1):
            a = math.radians(a0 + 90.0 * i / seg)
            pts.append((ox + r * math.cos(a), oy + r * math.sin(a)))
    return _ccw(pts)


def rect(x0, x1, y0, y1):
    return _ccw([(x0, y0), (x1, y0), (x1, y1), (x0, y1)])


def extrude_xy(pts_xy, z0, z1):
    return m3d.CrossSection([_ccw(pts_xy)]).extrude(float(z1 - z0)).translate([0.0, 0.0, float(z0)])


def extrude_yz(pts_yz, x0, x1):
    m = m3d.CrossSection([_ccw(pts_yz)]).extrude(float(x1 - x0))
    return m.rotate([90.0, 0.0, 0.0]).rotate([0.0, 0.0, 90.0]).translate([float(x0), 0.0, 0.0])


def extrude_xz(pts_xz, y0, y1):
    m = m3d.CrossSection([_ccw([(x, -z) for x, z in pts_xz])]).extrude(float(y1 - y0))
    return m.rotate([-90.0, 0.0, 0.0]).translate([0.0, float(y0), 0.0])


def box(x0, x1, y0, y1, z0, z1):
    return m3d.Manifold.cube([x1 - x0, y1 - y0, z1 - z0], False).translate([x0, y0, z0])


# --------------------------------------------------------------------------- #
# 建模
# --------------------------------------------------------------------------- #
def build(p: Params) -> m3d.Manifold:
    eps = 0.05
    cx, cy = 0.0, p.cy
    S = p.side_half
    a = p.tongue_w / 2

    # ---- 壳身：全高 + 裙边（同截面柱体）----
    part = extrude_xy(rrect(2 * S, p.out_w, p.r_out, cx, cy), -p.skirt_h, p.z_top)

    # ---- Hub 卡槽（底部敞开，顶到 z=pocket_z_eff）----
    shell = part - extrude_xy(rrect(p.pocket_x, p.pocket_y, p.r_pocket, cx, cy), -p.skirt_h - 1, p.pocket_z_eff)
    part = shell

    # ---- 裙边外面板减薄到 skirt_t（内缩 wall-skirt_t），形成舌片厚度 ----
    part -= box(-S - 1, S + 1, p.y_outer_in, p.y_outer_in + (p.wall - p.skirt_t), -p.skirt_h - 1, 0.0)

    # ---- 舌片两侧竖槽（从 z=0 开口向下切到 -slot_depth）----
    y_slot0 = p.y_outer_in + (p.wall - p.skirt_t) - 0.5
    for sgn in (1, -1):
        xa, xb = (a, a + p.slot_w) if sgn > 0 else (-(a + p.slot_w), -a)
        part -= box(xa, xb, y_slot0, p.y_outer_out + 1, -p.slot_depth, 0.0)

    # ---- 鼻尖钩：贴在舌片内侧面，顶面 z=0（托 Hub 底面），下表面 45° 斜坡 ----
    y_sk_in = p.y_outer_in + (p.wall - p.skirt_t)          # 舌片内侧面
    y_tip = p.y_outer_in - p.nose_over                      # 鼻尖
    dz_nose = y_sk_in - y_tip                               # 45° 斜坡高度
    nose = [(y_tip, 0.0), (y_sk_in, 0.0), (y_sk_in, -dz_nose)]
    part += extrude_yz(nose, -a, a)

    # ---- 指拨凸台：舌片外侧面底部，向外凸出 ----
    yo = p.y_outer_out
    tab = [(yo, 0.0), (yo, -p.tab_h), (yo + p.tab_out, -p.tab_h),
           (yo + p.tab_out, -1.0), (yo + p.tab_out * 0.5, 0.0)]
    part += extrude_yz(tab, -a, a)

    # ---- 两侧 USB-A 窗口（±x 整段敞开）----
    part -= box(p.pocket_x / 2, S + 1, -p.out_w, p.out_w + p.y_outer_out, p.win_z0, p.win_z1)
    part -= box(-S - 1, -p.pocket_x / 2, -p.out_w, p.out_w + p.y_outer_out, p.win_z0, p.win_z1)

    # ---- 外面板观察/散热窗（圆角矩形）----
    ow = rrect(2 * p.outer_win_hx, p.outer_win_z1 - p.outer_win_z0, 4.0,
               0.0, (p.outer_win_z0 + p.outer_win_z1) / 2)
    part -= extrude_xz(ow, p.y_outer_in - 0.5, p.y_outer_out + 1)

    # ---- 顶盖穿线窗 / 底部穿线窗 ----
    part -= box(-p.cap_win_hx, p.cap_win_hx, p.cap_win_y0, p.cap_win_y1, p.pocket_z_eff, p.z_top + 1)

    # ---- 顶部装入模式：把壳身整体上下翻转（绕 Y 转 180°：x→−x、z→−z，再 +z_top）----
    # 翻转后：z 新 = z_top − z 旧；弹扣裙边到顶部（z 117.5..133.5，开口朝上），封底在底部（z 0..3.25）
    if p.insert_top >= 0.5:
        part = part.rotate([0.0, 180.0, 0.0]).translate([0.0, 0.0, p.z_top])

    # ---- 背面挂钩：C 形钩（开口朝下），挂封闭侧绑带上沿；宽度 = 背板同宽（窗口段背板 x ±pocket_x/2 = 45）----
    hw = p.hook_hx
    htop, hbot, cht = p.hook_top, p.hook_bot, p.hook_ch_top
    yai, yao = p.hook_y_arm_in, p.hook_y_arm_out
    yb = p.y_back_out
    # 钩桥（压在绑带上沿）+ 外侧钩臂（伸到绑带内侧）
    part += box(-hw, hw, yao, yb, htop - p.hook_t, htop)
    part += box(-hw, hw, yao, yai, hbot, htop)
    # 钩桥上方 45° 三角筋（与钩同宽）：倒扣打印时把桥底悬挑变成 45° 斜面，同时大幅加强钩子
    part += extrude_yz([(yb, htop + p.hook_rib_h), (yb, htop), (yao, htop)], -hw, hw)
    # 钩槽底口导入倒角：只在钩臂内侧底角（背板侧保持直角，不切缺口）
    ld = p.hook_lead
    part -= extrude_yz([(yai, hbot + ld), (yai, hbot), (yai - ld, hbot)], -hw - 1, hw + 1)
    return part


def to_trimesh(m: m3d.Manifold) -> trimesh.Trimesh:
    mesh = m.to_mesh()
    v = np.asarray(mesh.vert_properties, dtype=np.float64)[:, :3]
    f = np.asarray(mesh.tri_verts, dtype=np.int64)
    return trimesh.Trimesh(vertices=v, faces=f, process=False)


def to_print_orientation(m: m3d.Manifold, p: Params) -> m3d.Manifold:
    """打印姿态：
    - 顶部装入版（开口在顶、封底在底）：直接正立打印即可——封底外表面贴床（z=0），顶部无封顶=无大悬挑，
      剩下只有 ≤20 mm 的短桥和小台阶 → 免支撑。
    - 旧底部装入版（顶盖在顶）：倒扣 180°，顶盖外表面贴床。
    """
    if p.insert_top >= 0.5:
        return m
    return m.rotate([180.0, 0.0, 0.0]).translate([0.0, 0.0, p.z_top])


# --------------------------------------------------------------------------- #
# 预览渲染
# --------------------------------------------------------------------------- #
def _shade(tris, base_rgb, light=(-0.35, -0.55, 0.76), ambient=0.38, alpha=1.0):
    n = np.cross(tris[:, 1] - tris[:, 0], tris[:, 2] - tris[:, 0])
    n = n / np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-12)
    l = np.asarray(light, float)
    l /= np.linalg.norm(l)
    inten = ambient + (1 - ambient) * np.abs(n @ l)
    rgb = np.clip(np.asarray(base_rgb)[None, :] * inten[:, None], 0, 1)
    return np.column_stack([rgb, np.full(len(tris), alpha)])


def _add(ax, tm: trimesh.Trimesh, color, alpha=1.0):
    from mpl_toolkits.mplot3d.art3d import Poly3DCollection
    tri = tm.vertices[tm.faces]
    pc = Poly3DCollection(tri, facecolors=_shade(tri, color, alpha=alpha),
                          edgecolors="none", linewidths=0)
    pc.set_zsort("average")
    ax.add_collection3d(pc)


def _setup_axes(ax, lo, hi, elev, azim):
    ax.set_xlim(lo[0], hi[0]); ax.set_ylim(lo[1], hi[1]); ax.set_zlim(lo[2], hi[2])
    ax.set_box_aspect(np.asarray(hi) - np.asarray(lo))
    ax.view_init(elev=elev, azim=azim)
    ax.set_axis_off()


def _mock(p: Params):
    hub = to_trimesh(extrude_xy(rrect(p.hub_w, p.hub_t, 3.0, 0.0, p.hub_t / 2), 0.0, p.hub_l))
    hub.apply_translation([0.0, 0.0, p.hub_rest_z0])
    # 挂好后的绑带：贴住钩槽内顶（z=hook_ch_top）与槽底（y=y_back_out），沿 x 伸出两端
    strap = to_trimesh(box(-78, 78, p.y_back_out - p.strap_t, p.y_back_out,
                           p.hook_ch_top - p.strap_w, p.hook_ch_top))
    return hub, strap


def render_preview(p: Params, part: m3d.Manifold, out_png: Path):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.patches import Polygon as MplPolygon
    from matplotlib.collections import PolyCollection

    plt.rcParams["font.sans-serif"] = ["Microsoft YaHei", "SimHei", "DejaVu Sans"]
    plt.rcParams["axes.unicode_minus"] = False

    tm_part = to_trimesh(part)
    tm_hub, tm_strap = _mock(p)
    col_part = (0.60, 0.72, 0.88)
    col_hub = (0.93, 0.94, 0.97)
    col_strap = (0.95, 0.55, 0.20)

    lo = np.array([-p.side_half, p.hook_y_arm_out, 0.0])
    hi = np.array([p.side_half, p.y_outer_out + p.tab_out, p.total_h])
    pad = 6.0

    fig = plt.figure(figsize=(16, 13), dpi=130)
    fig.patch.set_facecolor("#f4f5f7")

    # ① 支架本体（斜视）
    ax = fig.add_subplot(2, 2, 1, projection="3d")
    _add(ax, tm_part, col_part)
    _setup_axes(ax, lo - pad, hi + pad, 18, 52)
    ax.set_title("① 支架本体（正立装配姿态）：顶部开口 + 弹扣舌片 · 底部封底 · 背面挂钩（与背板同宽 45）", fontsize=11.5)

    # ② 装配示意（壳体半透明，便于看到内部 Hub）
    ax = fig.add_subplot(2, 2, 2, projection="3d")
    _add(ax, tm_part, col_part, alpha=0.30)
    _add(ax, tm_strap, col_strap)
    _add(ax, tm_hub, (0.25, 0.72, 0.50))
    s_lo = np.array([-80, -16, -6]); s_hi = np.array([80, 26, 140])
    _setup_axes(ax, s_lo, s_hi, 16, 52)
    ax.set_title("② 装配示意（壳半透明）：Hub 从顶部开口装入、落到底；挂钩挂在封闭侧绑带上沿", fontsize=11.5)

    # ③ 横截面 z=hook_cz（XY 平面，过挂钩中部）
    axs = fig.add_subplot(2, 2, 3)
    axs.set_facecolor("white")
    sec = tm_part.section(plane_origin=[0, 0, p.hook_cz], plane_normal=[0, 0, 1])
    for disp in sec.discrete:
        axs.add_patch(MplPolygon(disp[:, [1, 0]], closed=True, facecolor=(0.80, 0.87, 0.95, 0.55),
                                 edgecolor="#1d3f66", linewidth=2.0, joinstyle="round"))
    axs.add_patch(plt.Rectangle((p.y_back_out - p.strap_t, -p.side_half), p.strap_t, 2 * p.side_half,
                                facecolor=(0.95, 0.55, 0.20, 0.6), edgecolor="#b45309", lw=1.2))
    axs.text(p.y_back_out - p.strap_t / 2, 0, "绑带 5×25", rotation=90, color="#7c2d12", fontsize=9.5,
             ha="center", va="center")
    axs.add_patch(plt.Rectangle((0, -p.hub_w / 2), p.hub_t, p.hub_w, fill=False, ls="--", lw=1.8, ec="#1f5fd1"))
    axs.text(p.hub_t + 2.5, 0, "Hub 截面\n16 × 44", color="#1f5fd1", fontsize=9.5, va="center")
    axs.text(p.hook_y_arm_out - 2.6, 4.0,
             f"挂钩（与背板同宽 {2*p.hook_hx:.0f}，开口朝下）\n槽 {p.strap_t + p.strap_clr:.2f}厚 × {p.hook_drop - p.hook_t:.2f}高",
             rotation=90, color="#b45309", fontsize=9.0, ha="center", va="center")
    axs.text(p.y_outer_out / 2, -p.side_half - 4.0,
             f"壳内 {p.pocket_x:.1f} × {p.pocket_y:.1f}；外面板 3 mm（中段另有观察窗）",
             color="#1d3f66", fontsize=9.5, ha="center", va="top")
    axs.set_xlim(p.hook_y_arm_out - 7, p.y_outer_out + 24)
    axs.set_ylim(-p.side_half - 16, p.side_half + 8)
    axs.set_aspect("equal")
    axs.set_xlabel("Y / mm（← 贴头侧    朝外 →）", fontsize=9.5)
    axs.set_ylabel("X / mm", fontsize=9.5)
    axs.grid(alpha=0.25, ls=":")
    axs.set_title(f"③ 横截面（z = {p.hook_cz:.0f}，过挂钩中部；此高度两侧墙为 USB 窗口故无侧墙）", fontsize=12)
    for sp in axs.spines.values():
        sp.set_visible(False)

    # ④ 侧视投影（沿 +X 看，Y-Z 平面）：轮廓 + 实心面着色
    ax4 = fig.add_subplot(2, 2, 4)
    ax4.set_facecolor("white")
    tris = tm_part.triangles
    fn = tm_part.face_normals
    fc = tm_part.triangles_center
    proj = tris[:, :, [1, 2]]
    ax4.add_collection(PolyCollection(proj, facecolors=(0.78, 0.85, 0.93), edgecolors="none"))
    mask = ((fn[:, 0] > 0.9) & (fc[:, 0] > p.pocket_x / 2 - 0.8)) | \
           ((fn[:, 2] > 0.9) & (fc[:, 2] > p.z_top - 0.8)) | ((np.abs(fn[:, 1]) < 0.2) & (fn[:, 2] > 0.9))
    ax4.add_collection(PolyCollection(proj[mask], facecolors=(0.30, 0.45, 0.68), edgecolors="none"))
    ax4.add_patch(plt.Rectangle((0, p.hub_rest_z0), p.hub_t, p.hub_l, fill=False, ls="--", lw=1.8, ec="#1f5fd1"))
    ax4.text(p.hub_t / 2, p.hub_rest_z0 + p.hub_l * 0.35, "Hub\n16×114", color="#1f5fd1", fontsize=9, ha="center", va="center")
    ax4.add_patch(plt.Rectangle((p.y_back_out - p.strap_t, p.hook_ch_top - p.strap_w), p.strap_t, p.strap_w,
                                facecolor=(0.95, 0.55, 0.20, 0.75), edgecolor="#b45309", lw=1.2))
    ax4.annotate("", xy=(p.y_outer_out + 3.5, 0), xytext=(p.y_outer_out + 3.5, p.total_h),
                 arrowprops=dict(arrowstyle="<->", color="#333", lw=1.4))
    ax4.text(p.y_outer_out + 5.2, p.total_h / 2, f"总高 {p.total_h:.1f}", rotation=90, va="center", fontsize=9.5)
    ax4.annotate(f"封底 {p.cap_t:.0f}（承重，Hub 坐落其上）", xy=(p.hub_t / 2, p.cap_t / 2),
                 xytext=(p.hub_t + 14, 7), fontsize=9, color="#1d3f66",
                 arrowprops=dict(arrowstyle="->", color="#1d3f66", lw=1.2))
    ax4.annotate("顶部开口向下装入\n裙边 16 + 弹扣舌片/鼻尖\n(挡住 Hub 顶面，防上脱)", xy=(p.y_outer_in - 1.0, p.z_top + 1.2),
                 xytext=(p.hub_t + 14, p.z_top + 2.5), fontsize=8.6, color="#1d3f66",
                 arrowprops=dict(arrowstyle="->", color="#1d3f66", lw=1.2))
    ax4.annotate("挂钩（与背板同宽 45，距整个支架顶 1/3）\n开口朝下 · 挂住绑带上沿 + 45° 加强筋",
                 xy=(p.hook_y_arm_out + 1.0, p.hook_cz),
                 xytext=(p.hub_t + 14, p.hook_cz - 26), fontsize=8.6, color="#7c2d12",
                 arrowprops=dict(arrowstyle="->", color="#7c2d12", lw=1.2))
    ax4.set_xlim(p.hook_y_arm_out - 10, p.y_outer_out + 33)
    ax4.set_ylim(-6, p.total_h + 8)
    ax4.set_aspect("equal")
    ax4.set_xlabel("Y / mm（← 贴头侧    朝外 →）", fontsize=9.5)
    ax4.set_ylabel("Z / mm", fontsize=9.5)
    ax4.grid(alpha=0.25, ls=":")
    ax4.set_title("④ 侧视（沿 ±X 看，深色为 ±x 侧墙投影；虚线=Hub）", fontsize=12)
    for sp in ax4.spines.values():
        sp.set_visible(False)

    fig.suptitle("PICO 4 侧绑带 · USB Hub 竖直挂架 v3（正立：顶部装入 / 封底在下 / 挂钩距顶 1/3、开口朝下）",
                 fontsize=15.5, fontweight="bold", y=0.985)
    fig.tight_layout(rect=(0, 0, 1, 0.96))
    fig.savefig(out_png, facecolor=fig.get_facecolor())
    plt.close(fig)


# --------------------------------------------------------------------------- #
# 主流程
# --------------------------------------------------------------------------- #
def main():
    ap = argparse.ArgumentParser(description="PICO 4 侧绑带 USB Hub 竖直挂架 v3")
    for f in fields(Params):
        ap.add_argument("--" + f.name.replace("_", "-"), type=float, default=f.default,
                        help=f"{f.name}（默认 {f.default}）")
    ap.add_argument("--name", default="pico4_hub_side_mount", help="输出文件名前缀")
    ap.add_argument("--no-preview", action="store_true")
    ap.add_argument("--no-gauge", action="store_true")
    args = ap.parse_args()
    p = Params(**{f.name: getattr(args, f.name) for f in fields(Params)})

    part = build(p)
    tm = to_trimesh(part)
    assert tm.is_watertight and tm.is_volume and tm.volume > 0, "网格非水密，建模失败"
    comps = part.decompose()
    assert len(comps) == 1, f"应为单一连通实体，实际 {len(comps)} 个"

    # ---- 主 STL = 装配姿态（正立：顶盖朝上、挂钩开口朝下、挂钩在距顶 1/3 处），裙边底面落 z=0 ----
    up = to_trimesh(part)
    up.apply_translation([0, 0, -up.bounds[0][2]])
    assert up.is_watertight
    assert abs(up.bounds[0][2]) < 1e-6 and abs(up.bounds[1][2] - p.total_h) < 1e-3
    up.export(HERE / f"{args.name}.stl")

    # ---- 打印姿态 STL = 同模型绕 X 翻转 180°（倒扣，顶盖外表面贴床，免支撑）----
    pm = to_print_orientation(part, p)
    tmp = to_trimesh(pm)
    assert tmp.is_watertight
    bb = tmp.bounds
    assert abs(bb[0][2]) < 1e-6, f"打印姿态 zmin 应为 0，实际 {bb[0][2]}"
    tmp.export(HERE / f"{args.name}_print.stl")

    # ---- 试配切片：含弹扣的开口端环段（正立打印：环底贴床）----
    #   顶部装入模式：取 z ∈ [z_top-9.9, total_h]（顶部裙边+弹扣舌片+鼻尖 + 9.9 壳段）
    #   底部装入(旧)：z ∈ [-skirt_h, win_z0-0.1]
    if not args.no_gauge:
        if p.insert_top >= 0.5:
            zlo, zhi = p.z_top - (p.win_z0 - 0.1), p.total_h + 1
        else:
            zlo, zhi = -p.skirt_h - 1, p.win_z0 - 0.1
        g = to_trimesh(part ^ box(-80, 80, -60, 60, zlo, zhi))
        g.apply_translation([0, 0, -g.bounds[0][2]])
        g.export(HERE / f"{args.name}_fit_slice.stl")

    meta = asdict(p)
    meta.update(dict(pocket_x=p.pocket_x, pocket_y=p.pocket_y, pocket_z=p.pocket_z,
                     side_half=p.side_half, out_w=p.out_w, z_top=p.z_top,
                     hook_hx=p.hook_hx, hook_cz=p.hook_cz, hook_top=p.hook_top, hook_bot=p.hook_bot,
                     top_edge=p.top_edge, pocket_z_eff=p.pocket_z_eff, hub_rest_z0=p.hub_rest_z0, cap_floor=p.hub_rest_z0,
                     hook_ch_top=p.hook_ch_top, hook_y_arm_in=p.hook_y_arm_in,
                     hook_y_arm_out=p.hook_y_arm_out, hook_rib_top=p.hook_top + p.hook_rib_h,
                     volume_mm3=float(tm.volume), mass_petg_g=float(tm.volume * 1.27 / 1000)))
    (HERE / f"{args.name}_params.json").write_text(json.dumps(meta, indent=2, ensure_ascii=False), "utf-8")

    # ---- 弹扣力学 ----
    E = 2000.0
    t = p.skirt_t
    w = p.tongue_w
    L = p.slot_depth
    I = w * t ** 3 / 12.0
    k = 3 * E * I / L ** 3
    dmax = (p.y_outer_in - (p.y_outer_in - p.nose_over)) - 0.0  # 鼻尖从伸出位到与外面板内表面齐平
    pose_note = "正立打印姿态 = 装配姿态（封底贴床），_print.stl 与主文件相同" if p.insert_top >= 0.5 else "主 STL 正立装配姿态，_print.stl 为倒扣打印姿态"
    print(f"外廓: {tmp.bounds[1][0]-tmp.bounds[0][0]:.1f} × {tmp.bounds[1][1]-tmp.bounds[0][1]:.1f} × {tmp.bounds[1][2]-tmp.bounds[0][2]:.1f} mm (X×Y×Z；{pose_note})")
    print(f"体积: {tm.volume:.0f} mm³ ≈ {tm.volume*1.27/1000:.1f} g 实心 PETG")
    print(f"水密: {tm.is_watertight}  体积有效: {tm.is_volume}  连通体: {len(comps)}  欧拉数: {tm.euler_number}")
    print(f"弹扣舌片: I={I:.2f} mm⁴, k={k:.1f} N/mm, 最大按压(δ={p.nose_over:.1f} mm)≈{k*p.nose_over:.0f} N, "
          f"根部应变≈{1.5*t*p.nose_over/L**2*100:.2f}%")

    if not args.no_preview:
        render_preview(p, part, HERE / "preview.png")
        print("预览图: preview.png（正立装配姿态）")


if __name__ == "__main__":
    main()