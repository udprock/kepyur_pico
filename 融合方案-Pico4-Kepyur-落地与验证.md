# Pico 4 × kepyur 融合方案 v2 —— 以已落地移植为基线 + 兜底加固

- 日期：2026-12-25
- 输入：① 甲 = 预研方案 `Pico4-Kepyur-模拟图传定制方案.md`；② 乙 = 已落地移植 `Kepyur-PICO4-Guide-p1.md` + 源码包 `Kepyur-PICO4-Source-0.1.0-p1.zip`（v0.1.0-pico.1，已核对源码与 APK 内容）；③ 对比结论 `对比-两版Pico4软件方案.md`
- 一句话：**代码基线、交互、诊断、构建全用乙；把甲的 5 条兜底/度量做成"P0 三项硬补丁 + P1 验收阶段"，不再另起炉灶。**

---

## 0. 融合决策表（每条只选一个，不叠床架屋）

| 议题 | 最终决定 | 来源 | 理由 |
|---|---|---|---|
| 代码基线 | `Kepyur-PICO4` v0.1.0-pico.1：`src/pico`（VR）+ `main`（2D flat）+ `native/pico`（独立 `libpico_xr.so`），`libkepyur.so` 取官方 v0.1.0 APK 并 SHA-256 锁定 | 乙 | 对上游 v0.1.0 只改 3 个 Kotlin 文件，其余全新增，零回归风险 |
| 构建 | Windows 原生 `python pico/bootstrap.py → build.py → verify.py`（kotlinc + aapt2 + d8 + apksigner，依赖全哈希）；不动 Gradle | 乙 | app 可直接开发；甲要 WSL/Nix + 全量 NDK，收益只有"可改 renderer"，而那条做成按需分支即可（见 P0-3） |
| 分发 | 双 APK 共存：`com.kepyur.pico` / `com.kepyur.pico.flat`，USB 权限回调按包名隔离 | 乙 | 诊断隔离 + 可并行安装 |
| 2D 基线 | 主力用乙的 flat 版；**官方 phone APK 仅作可选对照组**（10 分钟） | 乙为主，甲为可选 | flat 版 = 同一 `libkepyur.so` + 停滞告警/分档测试/校准图，比官方 APK 更贴身；官方 APK 只用来在"两边都异常"时排除移植问题 |
| 显示几何 | 两层 1920×1080；画面 4:3 默认 40°（30–60°）、距离 1 m（0.5–5 m）；overlay 16:9 与画面等高、中间 75% 对齐视频 | 乙 | 比甲沿用 Quest 的 1920×1440 + 1440×1080 sheet 换算更简洁一致 |
| 翻转 | L1：`XR_FB_composition_layer_image_layout` 的 `flip_image` 开关（现状）；L2 兜底：**自编 `libkepyur.so` 源行倒序 + overlay 层 Java 侧镜像**（按需启用，见 P0-3） | 甲兜底 + 乙主干 | PICO 4 系列官方扩展表列了该扩展，L1 大概率够用；但复用的预编译 so 改不了，必须先准备 L2 |
| 交换链创建 | 现状只填 `width/height`；**失败自动重试**：补 `sampleCount=1`、`format=GL_RGBA8` 等（P0-2） | 甲 | 上游只在 Meta 运行时验过，Pico 第一号未知数 |
| manifest | 保留乙的 `pvr.app.type=vr` + `controller=1` + `IMMERSIVE_HMD` + OpenXR 权限/`<queries>`；**再加** `pvr.display.orientation=180` 与 `com.picovr.intent.category.VR`（P0-1） | 乙 + 甲 | 两个声明都是幂等的，先写上省一轮真机来回；异常时再二分 |
| 交互 | 乙的完整手柄方案（射线求交、摇杆接管 0.17 死区/∝偏转²/2.5 s 优先、DOWN/MOVE/UP/CANCEL、A/B/X/Y、`khr/simple_controller` 兜底）；**放弃甲的"MVP 2D 配好再进 VR"** | 乙 | 已实现，无需降级路线 |
| 诊断 | 乙的校准图 / `SampleGuard` 采样停滞告警 / 40-20 MS/s 分档体检 / Android 10·12 兼容 / 15 s 超时 / 日志路径回退；**外加甲 PC 侧 `tools\pico_check.ps1`**（sysfs USB 速度、CPU 频点、dumpsys usb、日志判读） | 乙 + 甲 | app 内视角 + PC 外部视角互补，不重叠 |
| 刷新率 | 沿用 `refresh_for` + `RefreshHold`；**把 60 fps@90 Hz 的 3:2 cadence 写进"已知限制"**，`XR_EXT_frame_synthesis` 仅列 P1 实验项 | 乙机制 + 甲预期 | 面板上限所致，不是 bug |
| 性能 | 保留乙的 `SUSTAINED_HIGH` + 默认 20 MS/s + Best；验收时用甲的 Performance Tuner / 频点 / 落核 / 热监测（P1） | 乙起步 + 甲度量 | 起步策略两边原本一致 |
| 延迟 | 用乙的高速摄影法（光源与镜片帧差 ÷ 拍摄帧率 × 1000，取中位数+最大值）；**不接** `kepyur_layer_screen`（应用内无 screen 段），不追求复刻 Quest 3S 的 12.05 ms 常数 | 乙 | 乙的 `pico_jni.cpp` 没上报 screen 段，如实说明即可 |
| 单核 bench | 默认不做；只有"40 MS/s 帧率/负载存疑"时才用 NDK 另编 arm64 的 `kp_replay`（P2，可选） | 甲降级 | 40/20 分档体检已覆盖实时负载，bench 只是加分项 |

---

## 1. 架构与数据流（不变）

```
VTX 5.8G → 双天线 → RTL8812BU → USB-C Hub(PD 供电) → Pico 4 USB-C/USB 3
  → libkepyur.so（官方 v0.1.0，SHA-256 锁定）：wifi-sdr/devourer → libusb → radio + DSP → 解码画面
  → 视频 Surface 1920×1080（Native.setSurface(picture,false)，分条更新 setLayerStrips(true)）
  → libpico_xr.so：XR_KHR_android_surface_swapchain 两张 Surface + XrCompositionLayerQuad（VIEW 空间，头锁，双眼）
  ↕ 另一层 overlay Surface 1920×1080 ← VirtualDisplay + Presentation ← 同一套 MainActivity View 树（频道/设置/调谐/卡片/校准图）
  ← XR_BD_controller_interaction（pico4_controller / touch_controller / khr simple 兜底）右手指向+扳机 → onXrInput → MotionEvent 注入
```

---

## 2. 相对乙的增量改动（按优先级；每项都能独立回退）

### P0-1 · manifest 一次性补齐 PICO 专有声明

- 文件：`android/app/src/pico/AndroidManifest.xml`
- 加：`<meta-data android:name="pvr.display.orientation" android:value="180"/>`；`PicoActivity` 的 intent-filter 里加 `<category android:name="com.picovr.intent.category.VR"/>`
- 保留：`pvr.app.type=vr`、`controller=1`、`org.khronos.openxr.intent.category.IMMERSIVE_HMD`、`OPENXR/OPENXR_SYSTEM` 权限、`<queries>`、`USB_DEVICE_ATTACHED` + `device_filter`
- 风险：低（都是幂等声明）；若出现"装完起不来/被当 2D 启动"，逐一去掉二分即可

### P0-2 · 交换链创建失败自动回退

- 文件：`native/pico/xr_screen.cpp` → `XrScreen::Impl::make_surfaces()`（当前只填 `width/height`）
- 改法：先按现状调 `xrCreateSwapchainAndroidSurfaceKHR`；返回失败或 `surface==nullptr` 时，日志 `xr: surface swapchain failed: %d, retry with explicit format`，再补全字段重试一次：
  `sampleCount=1`、`format=GL_RGBA8`（或 `xrEnumerateSwapchainFormats` 取第一个）、`faceCount=1`、`arraySize=1`、`mipCount=1`、`usageFlags=XR_SWAPCHAIN_USAGE_COLOR_ATTACHMENT_BIT|XR_SWAPCHAIN_USAGE_SAMPLED_BIT`
- 判读：日志里第一次失败第二次成功 → 说明 Pico 校验更严，记进 `PICO.md`；两次都失败 → 查扩展/权限，走 flat 版

### P0-3 · 翻转兜底分支（默认不启用，只在 L1 失效时启用）

触发条件（二选一）：`logcat -s KepyurPico` 里 `xr: layout 0`（运行时没暴露 `XR_FB_composition_layer_image_layout`）；或 `layout 1` 但校准图上下颠倒、X→"垂直翻转"开关无效。

- 接收库侧（需要自编 `libkepyur.so`，在 `build.py` 加 `--kepyur` 开关，默认仍用官方 so）：
  - `native/jni/kepyur_jni.cpp` 加 `std::atomic<bool> g_row_flip{false};` + JNI `Java_com_kepyur_app_Native_setRowFlip`
  - `Renderer::loop()` 的 `ANativeWindow_lock` 分支（上游 v0.1.0 的第 141–148 行）：**只把源行倒过来**——
    `std::memcpy(dst + y*buf.stride, px.data() + static_cast<size_t>(rows-1-y)*w*4, cols*4)`（`bool flip = g_row_flip.load()` 时）。不要同时改 dst 行号，否则负负得正
- Kotlin 侧：`Native.kt` 加 `@JvmStatic external fun setRowFlip(on: Boolean)`；`PicoActivity.applyView()` 里 `if (buildHasRowFlip) Native.setRowFlip(prefs.picoFlip && xrLayoutUnavailable)` 之类的一行同步
- overlay 层（Android 自己画的，CPU 改不了）：`PicoActivity.onXrSurfaces()` 里在 Presentation 的 `root` 上 `scaleY = -1f; pivotY = H/2f`；`onXrInput()` 注入前 `y = H - y`
- 干净做法：`build.py` 产出两个 VR 变体——`OpenXR`（官方 so，L1）与 `OpenXR-flip`（自编 so，L2），文件名/包相同即可（签名一致可覆盖安装）
- 验证：校准图的正圆、边框、TOP↑ 恢复即可

### P1-1 · 性能 / 热 / 帧节奏验收（不改代码，除非需要绑核）

1. 打开 PICO 开发者选项 → Performance Tuner → 给 `com.kepyur.pico` 把 CPU Level 拉满（`XR_EXT_performance_settings` 的 `SUSTAINED_HIGH` 代码已有，作为双保险）
2. `tools\pico_check.ps1` 看 CPU 频点表（应见 2.84 / 2.42 / 1.8 GHz 三档）；`adb shell top -H -p <pid>` 看 radio/DSP 线程是否落在大核；若落小核（cpu0–3）→ 在 `native/radio` 线程入口加 `pthread_setaffinity_np` 绑 cpu4–7（唯一可能需要动 radio 的补丁，先量再改）
3. 长稳 20 分钟：`adb shell dumpsys thermalservice`、`cat /sys/devices/system/cpu/cpu7/cpufreq/scaling_cur_freq` 每 60 s 记一次，看是否被限频
4. 90 Hz + 60 fps 的 3:2 cadence：主观评分 + 记录（预期轻微 judder）。只有在明显不可接受时才试 `XR_EXT_frame_synthesis`（P2）
5. 延迟：高速摄影法标定，记录中位数和最大值；应用内只报 display 段，属预期

### P2 · 可选加分项（不做也不影响验收）

- 官方 phone APK 在 Pico 当 2D 面板跑 10 分钟，与 flat 版对比 USB 速率/画面/掉帧（"官方能跑、flat 不能"才有信息量）
- NDK 另编 arm64 `kp_replay` 做单核解码基准（`native/tools/kp_replay.cpp`）
- `XR_EXT_frame_synthesis` 实验

---

## 3. 融合后的验机清单（只看这一张表就够）

| 阶段 | 动作 | 通过标准 / 关键日志 | 不过时按哪条查 |
|---|---|---|---|
| 00 构建 | `python -X utf8 pico/bootstrap.py` → `build.py` → `verify.py` | 两个 APK 生成、v2/v3 签名、`verify.py` 全绿 | 哈希/网络/杀软；不动 Gradle |
| 01 显示 | 不插网卡，装 OpenXR 版，按左手 Y，看校准图（正圆、完整边框、TOP↑、双眼一致） | `logcat -s KepyurPico`：`xr: layout 1 PICO interaction 1`、`refresh rates offered: 72.00 90.00`、`xr: session state … 5(FOCUSED)`、`PICO: overlay and picture attached` | 没起 VR → P0-1；初始化超时/`surface swapchain failed` → P0-2；方向反/镜像 → P0-3；`layout 0` → 直接 P0-3 |
| 02 直连接收 | 短 OTG 直连网卡；先装 flat 版看 USB 授权与实时 OSD；再装 VR 版，设置默认 20 MS/s + Best，Tune 手动选频；跑一次 Run test（40/20 各 60 s） | `pico_check.ps1`：网卡行 `speed=5000`、`dumpsys usb` 可见设备；flat 有画面；VR 有画面；gaps/restarts/dropped 记增量 | 两版都没图 → USB 授权/线/频点；`USB2` → hub 口/线；flat 有 VR 黑 → 回 01；采样停滞提示 → 供电/线/重插 |
| 03 PD Hub 复测 | PD 电源接 hub PD IN，网卡插 5 Gbps 口，重复 02；记录充电状态、电量趋势、速率、掉块 | 仍 `speed=5000`；分档结果不比直连差；电量不掉 | 只 Hub 异常 → 换数据口/短线/换 hub；`open failed` → 供电不足 |
| 04 稳定 20 分钟 | 运动画面（或 Tune 抖动的源）连续看 20 分钟，记 SampleGuard 提示次数、冻结次数、恢复时间 | 0 次红警示/雪花；无冻结 | 导出日志比 `banks/restarts/dropped` 增量；`Collect-Logs.cmd` |
| 05 性能/热 | P1-1 的 5 条 | 大核占用合理、无明显限频、cadence 可接受、延迟有中位数/最大值 | 掉帧 → 20 MS/s、Best、关 Stabilize/Weak boost、Tuner 锁 CPU、必要时绑核 |
| 06 翻转兜底（按需） | 仅 01/02 触发时：`build.py --kepyur` 出 OpenXR-flip 变体装上去 | 校准图与画面都正立 | 见 P0-3 |

---

## 4. 风险登记（融合后）

| # | 风险 | 概率 | 方案内处置 |
|---|---|---|---|
| R1 | PICO OS 不认 `IMMERSIVE_HMD`，不以 VR 模式起 PicoActivity | 低中 | P0-1 已同时写入 PICO 类别与方向；异常时二分 |
| R2 | `xrCreateSwapchainAndroidSurfaceKHR` 拒 `format=0/sampleCount=0` | 中 | P0-2 自动重试；日志可判 |
| R3 | `XR_FB_composition_layer_image_layout` 声明了但不生效 / 没声明 | 低（官方表列 PICO 4 系列支持） | P0-3 自编 so 源行倒序 + overlay 镜像 |
| R4 | VR 模式下 USB 权限弹窗不出现/被拒 | 低中 | 先用 flat 版授权与验证；`dumpsys usb`、`USB_DEVICE_ATTACHED` 广播拉起；仍不行降级 flat 使用 |
| R5 | USB 供电不足 / 卡死（jam） | 中高 | hub 必须外接 PD；Pico 口输出仅 500mA；SampleGuard 会报"USB 采样中断"；短屏蔽 hub |
| R6 | 60 fps @ 90 Hz 的 3:2 cadence | 确定 | 写为已知限制；P2 才试 frame synthesis |
| R7 | XR2 Gen1 CPU 吃紧（40 MS/s 或 Combine） | 中 | 默认 20 MS/s + Best；05 阶段量测后再调；Performance Tuner / 绑核 |
| R8 | `VirtualDisplay + Presentation` 画 overlay 在 Pico 上不显示 | 低中 | `PICO: 初始化图层失败` 会明确报错；先 flat 版兜底，再考虑 GLES 画 HUD |
| R9 | 预编译 `libkepyur.so` ABI 锁定，上游换版要同步 | 低 | `build.py` 的 SHA-256 断言会第一时间报错；升级时同时重打 P0-3 的 3 行补丁 |

---

## 5. 最终文件地图（乙原有 = 不改；甲增量 = 本方案新增）

```
Kepyur-PICO4/
├─ android/app/src/pico/AndroidManifest.xml          [乙] + P0-1 两行
├─ android/app/src/pico/java/.../PicoActivity.kt     [乙] + P0-3 按需（rowFlip 同步、overlay scaleY）
├─ android/.../main/java/.../{MainActivity,Prefs,SettingsScreen,PicoLink}.kt   [乙，不动]
├─ android/.../main/java/.../Native.kt               [乙] + P0-3 setRowFlip 声明
├─ native/pico/xr_screen.cpp                         [乙] + P0-2 重试分支
├─ native/pico/{pico_jni.cpp, xr_screen.hpp}         [乙]
├─ pico/build.py                                     [乙] + P0-3 --kepyur 开关（默认关）
└─ (可选) 上游源码树 patch：native/jni/kepyur_jni.cpp  [P0-3 才用，3 处小改]
docs: PICO.md（乙）
外部工具：tools/pico_check.ps1（甲，独立于 app）
```

---

## 6. 落地顺序（最短路径）

1. **今天**：把 P0-1、P0-2 打进 `Kepyur-PICO4`（总共 ~15 行），重跑 `build.py` + `verify.py` → 得到 `OpenXR` / `2D` 两个 APK。
2. **真机第 1 小时**：按验机清单 01 → 02（先 flat 再 VR）+ `pico_check.ps1`。
3. **01 或 02 只要有一处说不通**：按表里"不过时按哪条查"走；只有触发 P0-3 才动 `--kepyur` 分支。
4. **跑通后第 2 小时**：03 → 04 → 05；把日志和数字填进一张结果表，再决定要不要 P2。