#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
PICO 4 顶部绑带 USB Hub 支架 · v2「全包壳式」 —— 参数化生成脚本
==================================================================
相比 v1（半开放托盘 + 两片矮挡边），v2 把 Hub 整个包进壳里：

  * 四面围墙全高 3 mm（背墙 + 两端墙 + 接口侧两根粗角柱），底板 2.4 mm 整托；
  * 接口侧(+Y)开一个 80 mm 大窗（win_x0..win_x1），4 个 USB-A 口及插头全部让开；
  * 两端墙各开一个通顶缺口：-X 端(电源/USB-C 端) 20 mm 宽，+X 端(出线端) 16 mm 宽；
  * 背墙顶部 0.95 mm 卡唇压住 Hub 顶面 0.45 mm —— 放 Hub：先贴接口侧窗台放到底(+0.5 mm)，
    再往背墙横推 0.5 mm 滑进卡唇下；取出反向操作。全程无干涉（lip_over 0.95 < 0.5+clr）。
  * 下方仍是 32 mm 宽绑带通道：槽高 4.6 mm（底面带 0.8 mm 咬带齿），
    槽顶做成 45° 人字形屋顶 + 16 mm 平脊 —— 这样**正着放（通道在底）就能打印**，
    人字顶 45° 自支撑、平脊只有 16 mm 小桥，通道内部不用任何支撑。

打印姿态：STL 就是正放姿态（通道在底、卡槽朝上）。
  切片时开「树状支撑（自动）」，只会在底板两翼下方（z≈14.6）长出两小块，
  拆掉后接触面朝下、藏在支架与绑带之间；其余全部免支撑。
  材料 PETG，0.2 mm 层高，3 墙，15% 填充，外圈 5 mm brim。

用法：
  python generate_mount.py
  python generate_mount.py --hub-l 104 --hub-w 30.6 --hub-t 11 --strap-w 28
  python generate_mount.py --win-x0 -38 --win-x1 42 --wall 3.4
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
    # ---- 被夹持物（请用卡尺复核后覆盖）----
    hub_l: float = 105.0        # Hub 长度（不含线）
    hub_w: float = 30.0         # Hub 宽度（接口面到背面）
    hub_t: float = 11.5         # Hub 厚度
    strap_w: float = 30.0       # PICO 4 顶绑带宽度
    # ---- Hub 卡槽配合 ----
    clr: float = 0.5            # Hub 四周单边间隙
    lip_over: float = 0.95      # 背墙卡唇伸入卡槽的宽度（须 < 0.5+clr 才能垂直落料无干涉）
    lip_gap: float = 0.3        # 卡唇底面与 Hub 顶面间隙
    lip_th: float = 2.0         # 卡唇厚度
    lip_ch: float = 0.35        # 卡唇底面内侧 45° 导角（正放打印时底面更易成型）
    # ---- 四面壳开窗 ----
    win_x0: float = -36.0       # 接口侧(+Y)大窗 X 起点（-X 为电源端）
    win_x1: float = 44.0        # 接口侧大窗 X 终点（+X 为出线端）
    win_sill: float = 1.2       # 大窗下方保留的窗台高度（相对卡槽底面）
    slot_near_half: float = 10.0  # -X 端缺口半宽（USB-C 供电口，20 mm 宽）
    slot_near_bot: float = 0.6    # -X 端缺口底沿高度（相对卡槽底面）
    slot_far_half: float = 8.0    # +X 端缺口半宽（出线口，16 mm 宽）
    slot_far_bot: float = 2.0     # +X 端缺口底沿高度
    # ---- 结构壁厚 ----
    wall: float = 3.0           # 四周墙厚
    sleeve_side: float = 2.5    # 绑带通道块侧壁厚
    base_t: float = 2.4         # 底板（卡槽地面）厚
    bot_t: float = 2.0          # 通道槽底厚
    sleeve_l: float = 36.0      # 通道块沿绑带方向长度
    # ---- 绑带通道（人字顶）----
    strap_side_gap: float = 2.0 # 通道比绑带两侧共宽出的量
    strap_slot_h: float = 4.6   # 通道直槽段高度（绑带从这段穿过）
    ridge_w: float = 16.0       # 人字顶平脊宽度（= 免支撑小桥宽度）
    rib_h: float = 0.8          # 槽底咬带齿高
    rib_base: float = 1.6       # 咬带齿底宽
    rib_pitch: float = 4.0      # 齿距
    chamfer: float = 1.0        # 通道口喇叭口单边外扩
    chamfer_depth: float = 2.0  # 喇叭口深度
    # ---- 圆角 ----
    r_out: float = 4.0
    r_sleeve: float = 3.0
    r_pocket: float = 2.5

    # ---- 派生量 ----
    @property
    def tunnel_w(self) -> float:
        return self.strap_w + self.strap_side_gap

    @property
    def pocket_l(self) -> float:
        return self.hub_l + 2 * self.clr

    @property
    def pocket_w(self) -> float:
        return self.hub_w + 2 * self.clr

    @property
    def out_l(self) -> float:
        return self.pocket_l + 2 * self.wall

    @property
    def out_w(self) -> float:
        return max(self.pocket_w + 2 * self.wall,
                   self.tunnel_w + 2 * self.sleeve_side)

    @property
    def z_t0(self) -> float:            # 通道直槽底
        return self.bot_t

    @property
    def z_spring(self) -> float:        # 直槽顶 / 人字肩起点
        return self.z_t0 + self.strap_slot_h

    @property
    def z_ridge(self) -> float:         # 人字顶平脊高度
        return self.z_spring + (self.tunnel_w - self.ridge_w) / 2

    @property
    def z_t1(self) -> float:            # 通道块顶 = 底板底面
        return self.z_ridge

    @property
    def z_floor(self) -> float:         # 卡槽底面（Hub 落座面）
        return self.z_t1 + self.base_t

    @property
    def head_gap(self) -> float:        # 墙顶高出 Hub 顶面 = 卡唇厚 + 唇下间隙
        return self.lip_th + self.lip_gap

    @property
    def z_top(self) -> float:
        return self.z_floor + self.hub_t + self.head_gap

    @property
    def z_lip_bot(self) -> float:
        return self.z_floor + self.hub_t + self.lip_gap


# --------------------------------------------------------------------------- #
# 2D / 3D 基元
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
    """圆角矩形轮廓（逆时针）。"""
    r = min(r, w / 2 - 1e-3, h / 2 - 1e-3)
    pts = []
    corners = [
        (cx + w / 2 - r, cy - h / 2 + r, -90.0),   # 右下
        (cx + w / 2 - r, cy + h / 2 - r, 0.0),     # 右上
        (cx - w / 2 + r, cy + h / 2 - r, 90.0),    # 左上
        (cx - w / 2 + r, cy - h / 2 + r, 180.0),   # 左下
    ]
    for ox, oy, a0 in corners:
        for i in range(seg + 1):
            a = math.radians(a0 + 90.0 * i / seg)
            pts.append((ox + r * math.cos(a), oy + r * math.sin(a)))
    return _ccw(pts)


def house_profile(p: Params, e: float = 0.0):
    """绑带通道 (y,z) 截面：直槽 + 45° 人字肩 + 平脊，e 为整体外扩量（做喇叭口用）。"""
    hw = p.tunnel_w / 2 + e
    zb = p.z_t0 - e
    zs = p.z_spring + e * (math.sqrt(2.0) - 1.0)
    zr = p.z_ridge + e
    rw = p.ridge_w / 2 + e * (math.sqrt(2.0) - 1.0)
    pts = [(-hw, zb), (hw, zb), (hw, zs), (rw, zr), (-rw, zr), (-hw, zs)]
    return _ccw(pts)


def extrude(pts2d, z0, z1):
    cs = m3d.CrossSection([_ccw(pts2d)])
    return cs.extrude(float(z1 - z0)).translate([0.0, 0.0, float(z0)])


def extrude_yz(pts_yz, x0, x1):
    """轮廓在 (y,z) 平面内，沿 X 拉伸。"""
    cs = m3d.CrossSection([_ccw(pts_yz)])
    m = cs.extrude(float(x1 - x0))
    return m.rotate([90.0, 0.0, 0.0]).rotate([0.0, 0.0, 90.0]).translate([float(x0), 0.0, 0.0])


def extrude_xz(pts_xz, y0, y1):
    """轮廓在 (x,z) 平面内，沿 Y 拉伸。"""
    cs = m3d.CrossSection([_ccw([(x, -z) for x, z in pts_xz])])
    m = cs.extrude(float(y1 - y0))
    return m.rotate([-90.0, 0.0, 0.0]).translate([0.0, float(y0), 0.0])


def box(x0, x1, y0, y1, z0, z1):
    return m3d.Manifold.cube([x1 - x0, y1 - y0, z1 - z0], False).translate([x0, y0, z0])


# --------------------------------------------------------------------------- #
# 建模
# --------------------------------------------------------------------------- #
def build(p: Params) -> m3d.Manifold:
    eps = 0.05
    # ---- 外轮廓：四面壳柱体 + 下方通道块 ----
    part = extrude(rrect(p.out_l, p.out_w, p.r_out), p.z_t1, p.z_top)
    part += extrude(rrect(p.sleeve_l, p.out_w, p.r_sleeve), 0.0, p.z_t1)

    # ---- 绑带通道（人字顶）----
    part -= extrude_yz(house_profile(p, 0.0), -p.sleeve_l / 2 - 1.0, p.sleeve_l / 2 + 1.0)

    # ---- 槽底咬带齿（三角锥朝上，沿 Y 贯通，45° 自支撑）----
    y_a, y_b = -p.tunnel_w / 2 - 0.4, p.tunnel_w / 2 + 0.4
    limit = p.sleeve_l / 2 - p.chamfer_depth - 1.5
    n = int(math.floor(limit / p.rib_pitch))
    rb = p.rib_base / 2
    for k in range(-n, n + 1):
        xi = k * p.rib_pitch
        if abs(xi) > limit:
            continue
        part += extrude_xz([(xi - rb, p.z_t0 - 0.02), (xi + rb, p.z_t0 - 0.02),
                            (xi, p.z_t0 + p.rib_h)], y_a, y_b)

    # ---- 通道口 1 mm 阶梯喇叭口（沿人字截面整体外扩）----
    steps = 8
    dd = p.chamfer_depth / steps
    for side in (1, -1):
        for i in range(steps):
            d0, d1 = i * dd, (i + 1) * dd
            e = p.chamfer * (1.0 - (d0 + d1) / 2 / p.chamfer_depth)
            if e < 0.03:
                continue
            if side > 0:
                xa, xb = p.sleeve_l / 2 - d1, p.sleeve_l / 2 - d0 + (eps if i == 0 else 0)
            else:
                xa, xb = -p.sleeve_l / 2 + d0 - (eps if i == 0 else 0), -p.sleeve_l / 2 + d1
            part -= extrude_yz(house_profile(p, e), xa, xb)

    # ---- Hub 卡槽 ----
    part -= extrude(rrect(p.pocket_l, p.pocket_w, p.r_pocket), p.z_floor, p.z_top + 5)

    # ---- 接口侧(+Y)大窗：4 个 USB-A 口 + 插头位置全让开 ----
    part -= box(p.win_x0, p.win_x1, p.pocket_w / 2, p.out_w / 2 + 1,
                p.z_floor + p.win_sill, p.z_top + 5)

    # ---- 两端墙通顶缺口：-X 电源/USB-C 端，+X 出线端 ----
    part -= box(-p.out_l / 2 - 1, -p.pocket_l / 2, -p.slot_near_half, p.slot_near_half,
                p.z_floor + p.slot_near_bot, p.z_top + 5)
    part -= box(p.pocket_l / 2, p.out_l / 2 + 1, -p.slot_far_half, p.slot_far_half,
                p.z_floor + p.slot_far_bot, p.z_top + 5)

    # ---- 背墙(-Y)顶部卡唇：压住 Hub 顶面 lip_over-clr 的量 ----
    y0 = -p.pocket_w / 2
    g, o, ch = p.lip_gap, p.lip_over, p.lip_ch
    zlb = p.z_lip_bot
    lip = [(y0, zlb - g), (y0 + g, zlb), (y0 + o - ch, zlb), (y0 + o, zlb + ch),
           (y0 + o, p.z_top), (y0, p.z_top)]
    part += extrude_yz(lip, -p.pocket_l / 2, p.pocket_l / 2)
    return part


def to_trimesh(m: m3d.Manifold) -> trimesh.Trimesh:
    mesh = m.to_mesh()
    v = np.asarray(mesh.vert_properties, dtype=np.float64)[:, :3]
    f = np.asarray(mesh.tri_verts, dtype=np.int64)
    return trimesh.Trimesh(vertices=v, faces=f, process=False)


# --------------------------------------------------------------------------- #
# 预览渲染
# --------------------------------------------------------------------------- #
def _shade(tris, base_rgb, light=(-0.35, -0.55, 0.76), ambient=0.38, alpha=1.0):
    n = np.cross(tris[:, 1] - tris[:, 0], tris[:, 2] - tris[:, 0])
    ln = np.linalg.norm(n, axis=1, keepdims=True)
    n = n / np.maximum(ln, 1e-12)
    l = np.asarray(light, dtype=float)
    l /= np.linalg.norm(l)
    inten = ambient + (1 - ambient) * np.abs(n @ l)
    rgb = np.clip(np.asarray(base_rgb)[None, :] * inten[:, None], 0, 1)
    return np.column_stack([rgb, np.full(len(tris), alpha)])


def _add(ax, tm: trimesh.Trimesh, color, alpha=1.0, light=(-0.35, -0.55, 0.76)):
    from mpl_toolkits.mplot3d.art3d import Poly3DCollection
    tri = tm.vertices[tm.faces]
    pc = Poly3DCollection(tri, facecolors=_shade(tri, color, light, alpha=alpha),
                          edgecolors="none", linewidths=0)
    pc.set_zsort("average")
    ax.add_collection3d(pc)


def _setup_axes(ax, lo, hi, elev, azim):
    ax.set_xlim(lo[0], hi[0])
    ax.set_ylim(lo[1], hi[1])
    ax.set_zlim(lo[2], hi[2])
    ax.set_box_aspect(np.asarray(hi) - np.asarray(lo))
    ax.view_init(elev=elev, azim=azim)
    ax.set_axis_off()


def _strap_mesh(p: Params, half_len: float = 72.0, R: float = 88.0, thick: float = 2.4):
    """穿过通道、两端向下弯曲的绑带示意网格。"""
    xb = p.sleeve_l / 2 + 2.0
    zc = p.z_t0 + 0.6 + thick / 2
    s_straight = np.linspace(-xb, xb, 25)
    phi_max = half_len / R
    s_arc = np.linspace(phi_max, 0, 22, endpoint=False)
    pts = []
    for s in s_arc:
        pts.append((-(xb + R * math.sin(s)), zc - R * (1 - math.cos(s))))
    for x in s_straight:
        pts.append((x, zc))
    for s in s_arc[::-1]:
        pts.append((xb + R * math.sin(s), zc - R * (1 - math.cos(s))))
    pts = np.asarray(pts)
    tan = np.gradient(pts, axis=0)
    tan /= np.linalg.norm(tan, axis=1, keepdims=True)
    nor = np.column_stack([-tan[:, 1], tan[:, 0]])
    k = len(pts)
    y0, y1 = -p.strap_w / 2, p.strap_w / 2
    V = []
    for i in range(k):
        for dz in (-thick / 2, thick / 2):
            for y in (y0, y1):
                V.append((pts[i, 0] + nor[i, 0] * dz, y, pts[i, 1] + nor[i, 1] * dz))
    V = np.asarray(V)
    F = []

    def vid(i, layer, side):
        return i * 4 + layer * 2 + side

    for i in range(k - 1):
        for layer in (0, 1):
            F.append((vid(i, layer, 0), vid(i + 1, layer, 0), vid(i + 1, layer, 1)))
            F.append((vid(i, layer, 0), vid(i + 1, layer, 1), vid(i, layer, 1)))
        for side in (0, 1):
            F.append((vid(i, 0, side), vid(i + 1, 0, side), vid(i + 1, 1, side)))
            F.append((vid(i, 0, side), vid(i + 1, 1, side), vid(i, 1, side)))
    for i in (0, k - 1):
        F.append((vid(i, 0, 0), vid(i, 0, 1), vid(i, 1, 1)))
        F.append((vid(i, 0, 0), vid(i, 1, 1), vid(i, 1, 0)))
    return trimesh.Trimesh(vertices=V, faces=np.asarray(F), process=False)


def _hub_mesh(p: Params):
    cs = m3d.CrossSection([rrect(p.hub_l, p.hub_w, 4.0)])
    m = cs.extrude(p.hub_t).translate([0, 0, p.z_floor])
    return to_trimesh(m)


def render_preview(p: Params, part: m3d.Manifold, out_png: Path):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.patches import Polygon as MplPolygon

    plt.rcParams["font.sans-serif"] = ["Microsoft YaHei", "SimHei", "DejaVu Sans"]
    plt.rcParams["axes.unicode_minus"] = False

    tm_part = to_trimesh(part)
    tm_hub = _hub_mesh(p)
    tm_strap = _strap_mesh(p)

    lo = np.array([-p.out_l / 2, -p.out_w / 2, 0.0])
    hi = np.array([p.out_l / 2, p.out_w / 2, p.z_top])
    span = hi - lo
    pad = span.max() * 0.08

    fig = plt.figure(figsize=(16, 12.5), dpi=130)
    fig.patch.set_facecolor("#f4f5f7")
    part_col = (0.60, 0.72, 0.88)
    hub_col = (0.93, 0.94, 0.97)
    strap_col = (0.95, 0.55, 0.20)

    # (1) 支架单独 · 背部/接口侧斜视
    ax = fig.add_subplot(2, 2, 1, projection="3d")
    _add(ax, tm_part, part_col)
    _setup_axes(ax, lo - pad, hi + pad, 30, -58)
    ax.set_title("① 支架本体（俯视斜视）", fontsize=13)

    # (2) 装配：支架 + Hub + 顶绑带
    ax = fig.add_subplot(2, 2, 2, projection="3d")
    _add(ax, tm_part, part_col)
    _add(ax, tm_strap, strap_col)
    _add(ax, tm_hub, hub_col)
    s_lo = np.array([-95, -22, -42])
    s_hi = np.array([95, 22, 36])
    _setup_axes(ax, s_lo, s_hi, 28, -58)
    ax.set_title("② 装配示意：Hub 包在壳里，顶绑带穿过下方通道", fontsize=13)

    # (3) 横截面（x=1.0 处，Y-Z 平面）
    axs = fig.add_subplot(2, 2, 3)
    sec = tm_part.section(plane_origin=[1.0, 0, 0], plane_normal=[1, 0, 0])
    axs.set_facecolor("white")
    for disp in sec.discrete:
        y, z = disp[:, 1], disp[:, 2]
        axs.add_patch(MplPolygon(np.column_stack([y, z]), closed=True,
                                 facecolor=(0.80, 0.87, 0.95, 0.55),
                                 edgecolor="#1d3f66", linewidth=2.0, joinstyle="round"))
    axs.add_patch(plt.Rectangle((-p.hub_w / 2, p.z_floor), p.hub_w, p.hub_t, fill=False,
                                ls="--", lw=1.8, ec="#1f5fd1"))
    axs.text(0.3, p.z_floor + p.hub_t / 2, "PHILIPS Hub 截面", color="#1f5fd1", fontsize=10.5,
             va="center", ha="left", fontweight="bold")
    axs.add_patch(plt.Rectangle((-p.strap_w / 2, p.z_t0 + 0.6), p.strap_w, 2.4,
                                facecolor=(0.95, 0.55, 0.20, 0.65), edgecolor="#b45309", lw=1.4))
    axs.text(0, p.z_t0 + 0.8, "PICO4 顶绑带", color="#7c2d12", fontsize=9.5, va="bottom", ha="center")
    axs.annotate("", xy=(p.tunnel_w / 2, -3.6), xytext=(-p.tunnel_w / 2, -3.6),
                 arrowprops=dict(arrowstyle="<->", color="#b45309", lw=1.4))
    axs.text(0, -5.2, f"绑带通道 {p.tunnel_w:.0f} 宽 · 直槽 {p.strap_slot_h:.1f} 高 · 45° 人字顶（平脊 {p.ridge_w:.0f}）",
             color="#b45309", fontsize=10, ha="center", va="top")
    axs.annotate("", xy=(-p.pocket_w / 2, p.z_floor - 1.8), xytext=(p.pocket_w / 2, p.z_floor - 1.8),
                 arrowprops=dict(arrowstyle="<->", color="#1d3f66", lw=1.4))
    axs.text(0, p.z_floor - 2.6, f"卡槽 {p.pocket_w:.1f}（宽） × {p.pocket_l:.1f}（长）",
             color="#1d3f66", fontsize=10.5, ha="center", va="top")
    axs.annotate(f"背墙卡唇 {p.lip_over:.2f}（压 Hub 顶 {p.lip_over - p.clr:.2f}）",
                 xy=(-p.pocket_w / 2 + p.lip_over, p.z_top - p.lip_th / 2),
                 xytext=(-p.out_w / 2 - 33, p.z_top + 3.0), fontsize=9.5, color="#1d3f66",
                 arrowprops=dict(arrowstyle="->", color="#1d3f66", lw=1.3), ha="center")
    axs.annotate(f"背墙厚 {p.wall:.1f}（全高）",
                 xy=(-p.out_w / 2 + p.wall / 2, 24.0),
                 xytext=(-p.out_w / 2 - 33, 23.0), fontsize=9.5, color="#1d3f66",
                 arrowprops=dict(arrowstyle="->", color="#1d3f66", lw=1.3), ha="center")
    axs.annotate(f"窗台 {p.win_sill:.1f}\n(窗区只留这么高)", xy=(p.out_w / 2 - p.wall / 2, p.z_floor + p.win_sill),
                 xytext=(p.out_w / 2 + 17, p.z_floor + 3.5), fontsize=9.0, color="#1d3f66",
                 arrowprops=dict(arrowstyle="->", color="#1d3f66", lw=1.3), ha="center")
    axs.annotate("", xy=(p.out_w / 2 + 7.0, 0), xytext=(p.out_w / 2 + 7.0, p.z_top),
                 arrowprops=dict(arrowstyle="<->", color="#333333", lw=1.4))
    axs.text(p.out_w / 2 + 8.3, p.z_top / 2, f"总高 {p.z_top:.1f}", rotation=90, va="center",
             ha="left", fontsize=10.5, color="#333333")
    axs.set_xlim(-p.out_w / 2 - 40, p.out_w / 2 + 24)
    axs.set_ylim(-14, p.z_top + 8)
    axs.set_aspect("equal")
    axs.set_xlabel("Y / mm（← 背墙卡唇侧    接口侧窗 →）", fontsize=10)
    axs.set_ylabel("Z / mm", fontsize=10)
    axs.grid(alpha=0.25, ls=":")
    axs.set_title("③ 横截面（x=1 mm，过接口窗：接口侧在窗区只留 1.2 窗台）", fontsize=13)
    for sp in axs.spines.values():
        sp.set_visible(False)

    # (4) 接口侧(+Y) 正投影视图：大窗 + 两端缺口 + 遮挡分区
    from matplotlib.collections import PolyCollection
    ax4 = fig.add_subplot(2, 2, 4)
    ax4.set_facecolor("white")
    tris = tm_part.triangles
    fn = tm_part.face_normals
    fc = tm_part.triangles_center
    proj = tris[:, :, [0, 2]]
    ax4.add_collection(PolyCollection(proj, facecolors=(0.78, 0.85, 0.93), edgecolors="none"))
    # 朝向 +Y 的前墙外露面 & 两端墙外露面：深色叠加，开口处自然留白
    front_face = (fn[:, 1] > 0.9) & (fc[:, 1] > p.out_w / 2 - 0.8)
    end_face = (np.abs(fn[:, 0]) > 0.9) & (np.abs(fc[:, 0]) > p.out_l / 2 - 0.6)
    wall_face = front_face | end_face
    ax4.add_collection(PolyCollection(proj[wall_face], facecolors=(0.30, 0.45, 0.68), edgecolors="none"))
    ax4.add_patch(plt.Rectangle((-p.hub_l / 2, p.z_floor), p.hub_l, p.hub_t, fill=False,
                                ls="--", lw=1.8, ec="#1f5fd1"))
    ax4.text(0, p.z_floor + p.hub_t / 2, "PHILIPS Hub（藏于壳内，虚线）", color="#1f5fd1",
             fontsize=10.5, va="center", ha="center", fontweight="bold")
    ax4.annotate("", xy=(p.win_x0, p.z_top + 1.4), xytext=(p.win_x1, p.z_top + 1.4),
                 arrowprops=dict(arrowstyle="<->", color="#b45309", lw=1.6))
    ax4.text((p.win_x0 + p.win_x1) / 2, p.z_top + 2.0,
             f"接口大窗 {p.win_x1 - p.win_x0:.0f} 宽（x {p.win_x0:.0f} → +{p.win_x1:.0f}）",
             color="#b45309", fontsize=10.5, ha="center", va="bottom")
    ax4.text((-p.out_l / 2 + p.win_x0) / 2, p.z_floor + p.hub_t / 2, f"角柱\n{abs(p.win_x0 + p.out_l / 2):.0f} 宽",
             color="white", fontsize=9.0, ha="center", va="center", fontweight="bold")
    ax4.text((p.out_l / 2 + p.win_x1) / 2, p.z_floor + p.hub_t / 2, f"角\n柱\n{p.out_l / 2 - p.win_x1:.0f}",
             color="white", fontsize=8.5, ha="center", va="center", fontweight="bold")
    ax4.text(-p.out_l / 2, -2.0, f"← 电源端缺口 {2 * p.slot_near_half:.0f}（USB-C）",
             color="#1d3f66", fontsize=9.5, ha="left", va="top")
    ax4.text(p.out_l / 2, -2.0, f"出线端缺口 {2 * p.slot_far_half:.0f} →",
             color="#1d3f66", fontsize=9.5, ha="right", va="top")
    ax4.axvline(p.win_x0, color="#b45309", lw=0.8, ls=":")
    ax4.axvline(p.win_x1, color="#b45309", lw=0.8, ls=":")
    ax4.set_xlim(-p.out_l / 2 - 8, p.out_l / 2 + 8)
    ax4.set_ylim(-6.5, p.z_top + 6.5)
    ax4.set_aspect("equal")
    ax4.set_xlabel("X / mm（−X 电源端  →  +X 出线端）", fontsize=10)
    ax4.set_ylabel("Z / mm", fontsize=10)
    ax4.grid(alpha=0.25, ls=":")
    ax4.set_title("④ 接口侧(+Y)正视：深色=壳壁，浅色=开口（窗/缺口）", fontsize=13)
    for sp in ax4.spines.values():
        sp.set_visible(False)

    fig.suptitle("PICO 4 顶部绑带 · USB Hub 全包壳式支架 v2（PETG，正放打印）",
                 fontsize=17, fontweight="bold", y=0.98)
    fig.tight_layout(rect=(0, 0, 1, 0.955))
    fig.savefig(out_png, facecolor=fig.get_facecolor())
    plt.close(fig)


# --------------------------------------------------------------------------- #
# 主流程
# --------------------------------------------------------------------------- #
def main():
    ap = argparse.ArgumentParser(description="PICO 4 顶部绑带 USB Hub 全包壳式支架 v2")
    for f in fields(Params):
        ap.add_argument("--" + f.name.replace("_", "-"), type=float, default=f.default,
                        help=f"{f.name}（默认 {f.default}）")
    ap.add_argument("--name", default="pico4_hub_wrap_mount", help="输出文件名前缀")
    ap.add_argument("--no-preview", action="store_true")
    ap.add_argument("--no-gauge", action="store_true", help="不输出试配切片")
    args = ap.parse_args()
    p = Params(**{f.name: getattr(args, f.name) for f in fields(Params)})

    part = build(p)
    tm = to_trimesh(part)
    assert tm.is_watertight and tm.is_volume and tm.volume > 0, "网格非水密，建模失败"
    comps = part.decompose()
    assert len(comps) == 1, f"应为单一连通实体，实际 {len(comps)} 个"

    # ---- 主 STL（即打印姿态：正放，通道在底、卡槽朝上）----
    stl_main = HERE / f"{args.name}.stl"
    tm.export(stl_main)

    # ---- 试配切片（x ∈ [-10, 10]，20 mm 长，先花 10 分钟验证 Hub/绑带松紧）----
    if not args.no_gauge:
        g = to_trimesh(part ^ box(-10, 10, -60, 60, -5, 60))
        g.export(HERE / f"{args.name}_fit_slice.stl")

    # ---- 参数快照 ----
    meta = asdict(p)
    meta.update(dict(tunnel_w=p.tunnel_w, pocket_l=p.pocket_l, pocket_w=p.pocket_w,
                     out_l=p.out_l, out_w=p.out_w, z_spring=p.z_spring, z_ridge=p.z_ridge,
                     z_floor=p.z_floor, z_top=p.z_top, volume_mm3=float(tm.volume),
                     mass_petg_g=float(tm.volume * 1.27 / 1000)))
    (HERE / f"{args.name}_params.json").write_text(json.dumps(meta, indent=2, ensure_ascii=False), "utf-8")

    bb = tm.bounds
    print(f"外廓: {bb[1][0]-bb[0][0]:.1f} × {bb[1][1]-bb[0][1]:.1f} × {bb[1][2]-bb[0][2]:.1f} mm (L×W×H)")
    print(f"体积: {tm.volume:.0f} mm³ ≈ {tm.volume*1.27/1000:.1f} g 实心 PETG")
    print(f"水密: {tm.is_watertight}  体积有效: {tm.is_volume}  连通体: {len(comps)}  欧拉数: {tm.euler_number}")

    if not args.no_preview:
        render_preview(p, part, HERE / "preview.png")
        print("预览图: preview.png")


if __name__ == "__main__":
    main()