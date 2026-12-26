# Kepyur PICO 4 · 模拟图传接收器（OpenXR 定制版）

在 PICO 4 上接收 5.8 GHz 模拟图传（FPV 摄像头 / VTX）并在眼前以 2D 画面显示的 OpenXR 应用。基于开源项目 [Kepyur v0.1.0](https://github.com/gilankpam/kepyur)（gilankpam/kepyur）做 PICO 4 移植与定制，当前版本 **0.1.0-pico.8**（versionCode 108）。

> 非官方实验版，仅用于地面调试、显示校准与观飞；请保留独立的模拟接收设备（眼镜/屏幕），不要把本应用作为唯一飞行视野。

---

## 1. 目录结构

```
pico4fpv/
├─ README.md                              ← 本文件
├─ dist/                                  可安装 APK（p8 为当前版本）
│   ├─ Kepyur-PICO4-OpenXR-0.1.0-p8.apk   主版本：PICO 4 头显 OpenXR（com.kepyur.pico）
│   └─ Kepyur-PICO4-2D-0.1.0-p8.apk       排查版：普通 2D 窗口（com.kepyur.pico.flat）
├─ Kepyur-PICO4/                          源码工作树（Kepyur v0.1.0 fork）
│   ├─ android/app/src/main/java/…        共享逻辑与 UI（Video 设置、频道、Readout、Recording、RecordingsPage…）
│   ├─ android/app/src/pico/java/…        PICO 入口 PicoActivity、XR 交互、PicoVideoPipe（显示桥接 + 录像）
│   ├─ native/pico/                       OpenXR 会话与两层合成（xr_screen.cpp）、JNI（pico_jni.cpp）
│   ├─ pico/                              构建/校验脚本（build.py、verify.py、windows/*.cmd）、单测
│   └─ PICO.md                            版本变更史与详细操作说明
├─ 实现记录-Pico4-Kepyur-0.1.0-p2.md      各版本改动明细、构建校验结果、真机结论（§1–§12）
├─ Pico4-Kepyur-模拟图传定制方案.md       早期方案调研
├─ 对比-两版Pico4软件方案.md / 融合方案-Pico4-Kepyur-落地与验证.md   方案对比与融合
└─ Kepyur-PICO4-Guide-p1.md               p1 首次上手引导
```

---

## 2. 硬件组成

| 部件 | 要求 / 已验证型号 | 说明 |
|---|---|---|
| 头显 | PICO 4（A8110，OS 5.13.7，Android 10，ARM64） | 需要支持 Khronos Android Loader 与 `XR_KHR_android_surface_swapchain` 的较新稳定固件 |
| USB 扩展 | USB 3 OTG / USB-C Hub（带 5 Gbps USB-A 口） | **必须 USB 3**；USB 2 带宽不够正常观看（应用会提示 "The adapter is running at USB 2"） |
| 无线网卡 | RTL8812BU：Archer T4U v3（`2357:0115`）、T3U（`2357:012d`）、T3U Plus（`2357:0138`）；通用 `0bda:b812` 待验证 | 工作在 5.8 GHz 接收模式；已在 Android 手机上验证该网卡 + Hub 可正常接收 |
| 供电 | Hub 的 PD 口接匹配的 PD 电源（若为 PD 扩展坞） | PD 充电与 USB 主机模式由硬件/系统协商，软件不能强制开启；建议先直连 USB 3 短 OTG 做对照 |
| 图传源 | 5.8 GHz 模拟 VTX + 摄像头/飞控 OSD（PAL 720×576 或 NTSC 720×484） | 地面测试**务必拆桨**、VTX 先装天线再上电、保持散热 |

硬件链路：`VTX（5.8G 模拟） → RTL8812BU 网卡 → USB 3 Hub/OTG → PICO 4 USB-C`。

---

## 3. 软件核心设计

### 3.1 组件构成

| 层 | 位置 | 职责 |
|---|---|---|
| 接收库 `libkepyur.so` | 从官方 v0.1.0 Android APK 提取（SHA-256 锁定 `b1621b55…fa763b`，未修改） | USB 驱动 RTL8812BU、5.8G 采样、模拟解调/PAL·NTSC 解码，把画面画进传入的 `Surface`（按 `ANativeWindow` 自身尺寸绘制） |
| 原生 XR 层 `libpico_xr.so` | `native/pico/xr_screen.cpp`、`pico_jni.cpp` | 建立 OpenXR 会话（PICO 运行时）、创建两层 `XrCompositionLayerQuad` 的 Android Surface 交换链、每帧提交、手柄输入读取与射线命中 |
| PICO 入口 `PicoActivity` | `android/app/src/pico/java/.../PicoActivity.kt` | 管理 XR 画面层/界面层、把 Android View 树放进 `Presentation` 经 `VirtualDisplay` 渲染到 overlay Surface、把右手柄射线/按键注入为触摸事件、录像触发与 `● REC` 标记 |
| 显示/录像管道 `PicoVideoPipe` | `android/app/src/pico/java/.../PicoVideoPipe.kt` | 独立 GL 线程：`接收库 → SurfaceTexture → OES 贴图 → XR picture Surface`，录像时同一帧再画进 `MediaCodec` 输入 Surface |
| 共享 UI 与逻辑 | `android/app/src/main/java/com/kepyur/app/*.kt` | 设置页（Video / Link status / PICO 4 / 录像 / About）、频道面板、Readout/Stats、`RecordingStore`（1 GiB 环形覆盖）、回放页 `RecordingsPage`；同一套代码同时编出 OpenXR 版与 2D 排查版 |

### 3.2 显示链路（OpenXR 版）

```
libkepyur.so ──写帧──▶ SurfaceTexture(960×540) ──GL(OES)──▶ XR picture Surface(960×540) ──┐
                                                                                        ├─▶ PICO 合成器 → 双眼
Android View 树 ─▶ VirtualDisplay 1280×840@240dpi ─▶ Presentation ─▶ XR overlay Surface ──┘
```

- **画面层（picture）**：`960×540` 纹理，4:3 实际画面区域（模拟源只有 720×484/576），4:3 比例锁定在 XR 空间中的 Quad 上。
- **界面层（overlay）**：`1280×840` 纹理（240 dpi，853×560 dp）。顶部 16:9 区域（1280×720）与画面顶部对齐覆盖画面；**底部 120 px 是画面之外的状态带**，Readout（频道/信号条/FPS/LAT）居中单行、Stats 在左下角，不会压住图传自带的 OSD。
- **画面下移 5°**：整块画面层 quad 在视野中下移 `距离 × tan5°`，overlay 顶部跟着画面对齐，手柄射线命中用同一偏移（`kTiltDeg=5`，`layer_fit`）。
- **画幅与距离**：Picture size 15°–45°（默认 45°，越小越清晰）；Distance 0.5–5 m（默认 1.0 m，只缩放和改变双眼汇聚，3–5 m 差不多，一般不用调）。
- **方向**：PICO 4（OS 5.13.7）默认即正向，「垂直翻转」应保持关闭（打开反而倒立）；「CPU 翻转（兜底）」只在图层翻转无效时用，需自编带 `setRowFlip` 的 `libkepyur.so`，官方库下只写日志。
- **兜底**：`PicoVideoPipe` GL 管道初始化失败时自动回退为接收库直连 XR picture Surface（能看画面、不录像）；未接网卡时的校准测试图（Bitmap 960×540）经 GL 贴到画面层。

### 3.3 录像与回放

- **自动录像**：当处于画面页（未打开设置/调频/测试画面）且正在接收（频道锁定、FPS>0）时自动开始；断流 3 秒后停止。**打开设置页等非画面页面立即停止录像并隐藏 `● REC`**，回到画面且仍在接收时自动开新的一段。
- **编码**：H.264（960×540，3 Mbit/s，60 fps，GOP 1 s），只录纯视频画面（不含 UI/字幕/OSD 叠加），**每 60 秒切一段**。
- **存储**：`/sdcard/Android/data/com.kepyur.pico/files/recordings/rec-yyyyMMdd-HHmmss.mp4`。总占用上限 **1 GiB**：开新段前预留 32 MB 并删除最早的录像，停段后再按实际大小修剪一次，保证不超限。
- **回放**：设置 ›「录像」页列出已保存段（时间、大小，每页 5 段，可翻页），支持播放 / 删除。播放用内嵌 `TextureView + MediaPlayer`，不循环：**播完停在最后一帧**，状态显示「播放结束」、按钮变「重播」，点击从头再播；切页或离开设置自动停播。
- 2D 排查版没有 `PicoVideoPipe`，不会产生录像（录像页仅能查看/回放其自身目录中的文件）。

### 3.4 稳定性与安全设计

- 接收库、XR 原生层、UI 层解耦：只有 VR 版依赖 OpenXR；OpenXR 失败时可用 2D 版定位 USB/接收器问题。
- 每约 250 ms 检查接收采样计数，连续约 500 ms 不变显示红色告警与雪花（不能覆盖所有显示冻结场景）。
- `verify.py` 强制校验：版本号、PICO 清单项、API 29 类引用、arm64 仅允许 `libkepyur.so / libopenxr_loader.so / libpico_xr.so`、v2/v3 签名与 zipalign、两版同签名。
- 单测覆盖 `planDeletions`（1 GiB 环形删除顺序）、画幅步进、Readout 布局等纯逻辑（`pico/tests/…`、`android/app/src/test/…`）。

### 3.5 版本演进摘要（详见 `PICO.md`）

| 版本 | vc | 关键改动 |
|---|---|---|
| p2 | 102 | PICO 4 OpenXR 移植落地：清单 PICO 线、swapchain 重试、行翻转兜底、2D 排查版 |
| p3 | 103 | 真机实测：默认不挂图层翻转（正向）；CPU 翻转兜底 |
| p4 | 104 | 界面 VirtualDisplay/overlay 1280×720@240dpi（字和边框变清晰）；默认画幅 45° |
| p5 | 105 | PICO 4 设置页一屏放下；画幅 15°–60° |
| p6 | 106 | 画面层纹理 1920×1080 → 960×540；画幅上限 45° |
| p7 | 107 | overlay 1280×840 底部 120 px 状态带（Readout/Stats 移出画面）；画面下移；自动录像 + 1 GiB 环形覆盖 + 应用内回放 |
| p8 | 108 | 画面下移改 5°；非画面页立即停录并隐藏 REC；回放播完停在最后一帧 |

---

## 4. APK 安装方法

### 4.1 当前版本（0.1.0-pico.8）

仓库地址：<https://github.com/udprock/kepyur_pico>　|　直接下载：<https://github.com/udprock/kepyur_pico/releases/tag/v0.1.0-pico.8>

| 文件 | 包名 | 大小 | SHA-256 | 说明 |
|---|---|---|---|---|
| `dist\Kepyur-PICO4-OpenXR-0.1.0-p8.apk` | `com.kepyur.pico` | 3,681,192 B | `0a7d3a2d425356cf38654936ceb0f71a5a5455ea5e1a08021a72d65ea3bbeb1f` | 主版本（OpenXR，含录像/回放） |
| `dist\Kepyur-PICO4-2D-0.1.0-p8.apk` | `com.kepyur.pico.flat` | 3,042,064 B | `1bca33bc2828f5ab8a1ff012f07bf7d388d9337bf248c783aa4ac06709c2d821` | 2D 排查版（普通横屏窗口） |

两版用同一个本地测试证书，包名不同，可与官方 Kepyur 共存；配置各自保存，**一次只运行一个接收应用**。

### 4.2 安装步骤

1. **开启 USB 调试**：PICO 4 设置中连续点击软件版本号开启开发者选项 → 打开 USB 调试 → 连电脑并允许调试授权。
2. **方式 A（脚本，Windows）**：把 `dist` 里的 APK 放到 `Kepyur-PICO4\pico\windows\` 脚本旁，或保持在 `dist`（脚本会回退到 `..\..\..\dist`），双击 `Install-OpenXR.cmd`（主版本）或 `Install-2D.cmd`（排查版）。需要 adb 在 PATH，或把 platform-tools 放到脚本旁。
3. **方式 B（adb 手动）**：

```powershell
adb devices -l
adb install -r .\dist\Kepyur-PICO4-OpenXR-0.1.0-p8.apk
# 启动（一般直接戴头显在应用库点图标即可）
adb shell am start -W -n com.kepyur.pico/com.kepyur.app.PicoActivity
```

4. **升级**：p2–p8 同一签名，直接 `adb install -r` 覆盖，设置项（画幅/距离/自动录像开关等）保留。
5. 首次在头显内启动后，若弹出 USB 访问权限请求请点允许（USB 3 重新枚举时可能再问一次）。
6. 若 OpenXR 启动失败或黑屏：退出主版本，安装并运行 2D 排查版，先用普通窗口验证 USB 与接收是否正常。

---

## 5. 使用说明

### 5.1 手柄操作（OpenXR 版）

| 操作 | 功能 |
|---|---|
| 右手柄指向 | 移动光标 |
| 右摇杆 | 移动光标（最后一次拨动后 2.5 秒内优先于指向） |
| 右扳机 / A | 点击；按住并移动可拖动滑块 |
| B | 关闭设置 / 返回频道面板 / 切换面板 |
| 左 X | 打开或关闭设置 |
| 左 Y | 正常接收时打开/关闭频道面板；未接网卡的等待页切换校准测试图 |

### 5.2 首次校验（不接图传）

1. 启动后未接网卡会停在等待页；按 **Y** 显示 TEST 校准图，确认双眼同一张图、圆正常、`TOP ↑` 在上、边框完整，再按 Y 返回。校准图只验证显示层，不验证射频接收。
2. 接上 USB 3 Hub + 网卡（Hub 的 PD 口接好供电），允许 USB 权限。加载完成后默认回到上次频道（首次无记录则显示频道面板）。
3. 在 **Settings → About** 确认 `Adapter · USB 3`；可展开 `Developer tools → Run test` 做 40/20 MS/s 各 60 秒的吞吐测试（测试期间暂停视频）。

### 5.3 正常接收与调参

- **选台**：Y 打开频道面板，可看到扫描到的频道/信号强度，选择即开始接收；拖动右扳机滚动列表。若扫描不准，可用 Tune 手动输入发射机频率。
- **Settings → PICO 4**：
  - 「翻转」：「垂直翻转」默认关（正向），不要打开；「CPU 翻转」仅自编库兜底时用。
  - 「Picture size」15°–45°：画面大小主要看这一项，**越小越清晰**（默认 45°）。
  - 「Distance」0.5–5 m：只缩放和汇聚，1.5 m 内才略感靠近，3–5 m 差不多，一般不用调。
  - 「Stats」：接收/解码统计（CPU、丢帧、各阶段延迟、增益）显示在**底部状态带左下角**。
- **Settings → Video**：Low latency（默认开）、Colour filter（默认关）、Diversity（默认 Best）、Analog at 40 MS/s（若不稳定保持关闭，使用 20 MS/s）。画面掉帧先关这些高 CPU 选项。
- **底部状态带**：中间单行为链路 Readout（频道、信号条 A/B、FPS、LAT）；右侧出现红色 `● REC` 表示正在录像。
- **语言**：控件沿用上游英文，PICO 页与新增提示为中文。

### 5.4 自动录像与回放

- 接收画面后自动开始录像：每 60 秒切段，存到 `Android/data/com.kepyur.pico/files/recordings/`，总占用最多 1 GiB，超出自动覆盖最旧录像。
- 打开设置/X 等非画面页面会立即停止当前录像并保存分段。
- **Settings → 录像**：顶部「自动录像」开关（默认开）；下面显示 `已保存 N 段 · x MB / 1.0 GB`，每页 5 段（时间、大小、播放、删除、上一页/下一页）；点「播放」在内嵌窗口回放，播完停在最后一帧、按「重播」从头播放；「删除」删当前段；「关闭」退出播放器。
- 导出到电脑：`adb pull /sdcard/Android/data/com.kepyur.pico/files/recordings/ .\recordings`

### 5.5 日志

```powershell
adb pull /sdcard/Android/data/com.kepyur.pico/files/kepyur.log .\pico-receiver.log
adb pull /sdcard/Android/data/com.kepyur.pico.flat/files/kepyur.log .\flat-receiver.log
adb logcat -d -s KepyurPico:V kepyur:V OpenXR-Loader:V > .\pico-xr.log
```

或双击 `pico\windows\Collect-Logs.cmd` 一键拉取。关注关键字：`PICO pipe:`（GL 管道/录像启动与失败）、`PICO rec:`（分段起停与淘汰）、`PICO: overlay and picture attached …`。

---

## 6. 注意事项与已知边界

**安全**
- 仅地面调试/观飞辅助；**地面测试拆桨**，VTX 先装天线再上电并散热；不要把本应用作为唯一飞行视野。
- 飞行/观看中不要插拔供电或网卡；实验期间更换供电前先停止观看。

**硬件与供电**
- 网卡必须跑在 **USB 3（SuperSpeed）**；USB 2 会提示不达标且无法正常观看。反复出现 USB 2 时换 USB 3 短 OTG 直连、检查 Hub 与线材（需标 SS / 蓝色口）。
- 找不到网卡先核对 VID/PID、USB 权限、线材；PD 供电协商依赖硬件与 Hub，软件无法强制。

**显示**
- PICO 4 上默认即正向；若某固件出现倒立，按三级排查：① 设置里打开「垂直翻转」试；② 装自编库后用「CPU 翻转（兜底）」；③ 看日志 `PICO: overlay and picture attached (layer flip ext …, layerFlip=…, cpuFlip=…)`。
- 模拟图传是单目 4:3 画面，无真实立体深度；距离/画幅只改变观感大小与清晰度。
- 应用内显示的 ms 是接收/解码各阶段耗时，**不等于摄像头到眼睛的端到端延迟**。
- 采样停滞检测只针对 USB 采样计数，不覆盖所有显示冻结，建议用运动画面连续观察约 20 分钟验证断流与恢复。
- PICO 4 设置页按 853×560 dp 一屏设计，录像列表分页显示，以免在头显里滚动操作不便。

**录像与存储**
- 录像只含图传画面（不含 OSD 之外的任何 UI 叠加/标记）；每段 60 s，断流 3 s 停录，所以一段可能短于 60 s。
- 上限 1 GiB 为硬上限：写新段前预留 32 MB，空间不足时优先删最旧文件，旧录像会被静默覆盖（应用内可手动删除）。
- 录像在应用进程内编码（软件层面无硬件硬保证），极端掉帧时录像可能短于实际时长；打开设置/调频/测试画面期间不录像。
- 2D 排查版不录像；录像页只显示该包名自身目录下的文件。

**升级与签名**
- 当前 APK 用本地测试证书签名（SHA-256 `b62beeb2…`），与官方 Kepyur 不冲突；更换签名后无法覆盖安装，需先卸载或保留数据。
- 重装/换版本前先停止接收；卸载会清除该包名下的配置与录像文件，请先 `adb pull` 备份。

---

## 7. 从源码构建与校验（可选）

需要 Windows x64、Python 3.11+、短路径，工具链（Kotlin 2.1.21、JDK 17、Android SDK 35、NDK r28c、Khronos OpenXR Loader 1.1.63）由 `bootstrap.py` 下载到 `work/tools`（约 1.2 GB，需 ≥5 GB 磁盘）。

```powershell
cd Kepyur-PICO4
python -X utf8 pico/bootstrap.py            # 首次：下载并校验依赖
$env:KEPYUR_TOOLS = '<work>\tools'          # 或使用默认 ../work/tools
$env:KEPYUR_OUT   = '<项目>\dist'
python -X utf8 pico/build.py test           # JVM 单测（69 条）
python -X utf8 pico/build.py vr             # OpenXR 主版本
python -X utf8 pico/build.py flat           # 2D 排查版
python -X utf8 pico/verify.py               # 版本/清单/ABI/签名/zipalign 校验
```

- 设置 `KEPYUR_LIB=<path\libkepyur.so>` 可换用自编接收库（仅 CPU 行翻转兜底需要，见 `pico/patches/README.md`）；不设置则使用官方库（SHA-256 校验）。
- 版本号、APK 名在 `pico/build.py`（`ver / tag / vc`）和 `pico/windows/Install-*.cmd` 中同步维护。
- 详细版本说明见 `Kepyur-PICO4/PICO.md`，改动与验证记录见 `实现记录-Pico4-Kepyur-0.1.0-p2.md`。
---

## 8. License 与再分发

本项目是基于开源项目 [gilankpam/kepyur](https://github.com/gilankpam/kepyur) v0.1.0（`aa1d4ef9c52c40589cb1e29ce98d954dcafedbb0`）的**非官方 PICO 4 移植修改版**，整体沿用上游许可 **GPL-2.0**（`Kepyur-PICO4/LICENSE` 为 GPL v2 全文；因上游 wifi-sdr 为 GPL-2.0-only，本衍生作品按 **GPL-2.0-only** 处理）。上游作者与本项目无任何隶属或背书关系，「Kepyur」「PICO」名称仅用于说明来源与运行平台。

### 8.1 各组件许可

| 组件 | 许可 | 说明 / 声明文件 |
|---|---|---|
| Kepyur 本体（`android/`、`native/`、`web/`、`scripts/` 等）及其衍生修改 | GPL-2.0-only | `Kepyur-PICO4/LICENSE`、`pico/NOTICE.txt` |
| 本移植新增的 PICO 4 代码（`android/app/src/pico/`、`native/pico/`、`Recording.kt`、`RecordingsPage.kt`、`pico/` 构建与校验脚本等） | GPL-2.0-only（文件头带 `SPDX-License-Identifier` 与修改日期） | `PICO.md`、`实现记录-Pico4-Kepyur-0.1.0-p2.md` |
| wifi-sdr（`libkepyur.so` 的来源，`third_party/wifi-sdr` 子模块） | GPL-2.0-only | 上游仓库子模块；`libkepyur.so` 自官方 v0.1.0 APK 原样提取（SHA-256 `b1621b55…fa763b`） |
| libusb（`third_party/libusb` 子模块） | LGPL-2.1-or-later | 保留声明，与 GPL-2.0 兼容 |
| IBM Plex 字体 | SIL OFL-1.1 | `Kepyur-PICO4/THIRD_PARTY_NOTICES.md` |
| OpenXR Loader 1.1.63、Kotlin stdlib 2.1.21 | Apache-2.0（独立组件） | `pico/NOTICE.txt`、`THIRD_PARTY_NOTICES.md` |
| coi-serviceworker（`web/`，PICO 版未使用） | MIT | `THIRD_PARTY_NOTICES.md` |

### 8.2 再分发（开源分享 APK）时的义务

GPL-2.0 允许修改、使用、再分发乃至收费，但分发编译产物（APK）时必须同时满足：

1. **继续以 GPL-2.0 许可发布**，不得改为 MIT / Apache / 闭源；保留 `LICENSE`、源文件版权与许可声明。
2. **提供完整对应源码**：随每个 release 给出能编译出该 APK 的完整源码（本仓库 tag 或压缩包），至少包含上游 v0.1.0 基线 + PICO 4 全部改动 + `third_party/wifi-sdr`、`third_party/libusb` 子模块源码，以及 `pico/` 构建脚本；`libkepyur.so` 未修改，其对应源码即上游 v0.1.0 + wifi-sdr。
3. **保留第三方声明**：`LICENSE`、`THIRD_PARTY_NOTICES.md`、`pico/NOTICE.txt`（含 OpenXR Loader / Kotlin 的 Apache-2.0 声明与字体 OFL 文本）。
4. **标注修改**：新增文件已带 `SPDX-License-Identifier: GPL-2.0-only` 与日期；修改过的上游文件头部已加修改说明（2026-12-19..2026-12-26，详见 `PICO.md` 与 `实现记录`）；`pico/NOTICE.txt` 写明 `libkepyur.so` 未修改及来源。
5. **不提供担保**：保留 GPL 的 “AS IS” 免责条款；不得使用原作者名义做背书或暗示官方发布。
6. **不要公开本机构建密钥**：`work/local-test.p12`、`local-test.password` 仅用于本机测试签名，已被 `.gitignore` 排除，不应进入仓库或发布包。

### 8.3 源码发布自查清单

- [x] 根目录 `LICENSE`（GPL-2.0）、`THIRD_PARTY_NOTICES.md`、`pico/NOTICE.txt` 存在
- [x] 新文件与修改过的上游文件带有 GPL-2.0-only 标识与修改说明
- [x] `.gitignore` 排除构建产物、工具链目录、keystore/密码、日志与 APK
- [ ] 每个 release 附件旁标注对应源码仓库地址 / tag，并确认该 tag 可用 `pico/build.py vr|flat` + `pico/verify.py` 复现
- [ ] 发布 APK 由你自己的发布证书签名（本地测试证书仅作调试；更换证书后无法覆盖安装旧版）
