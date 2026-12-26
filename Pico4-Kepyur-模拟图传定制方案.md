# Pico 4 跑 kepyur：RTL8812BU 接收 5.8G 模拟图传并戴在眼前看 —— 硬件 & 软件定制方案

- 日期：2026-12-25
- 基线仓库：`https://github.com/gilankpam/kepyur`（main 分支，已逐文件读过 `native/quest`、`native/jni`、`android/app`、`scripts`、`shell.nix`）
- 目标设备：Pico 4 标准版（PICO OS 5，Android 10 / API 29，arm64-v8a，Snapdragon XR2 Gen1，8GB，2160×2160/眼，72/90Hz）
- 现状：USB hub、RTL8812BU 无线网卡已就绪，且在 Android 手机上验证过整条硬件链没问题

---

## 0. 结论（先看这里）

**推荐两段式路线：**

1. **M0 · 零代码验证**：把 kepyur 官方 `kepyur-vX.Y.Z-android.apk` 直接装进 Pico 4，以 2D 面板应用运行。目的是在动代码前，确认 Pico 4 上「USB 主机 → 网卡 SuperSpeed(5Gbps) → USB 权限 → 40 MS/s 采样 → 解码 → 显示」整条链能通，并量出 CPU、延迟、稳定性。
2. **M1+ · 原生 OpenXR 沉浸式移植**：把 kepyur 现成的 `quest` flavor 复制成 `pico` flavor。Pico 4 的 OpenXR Runtime 支持 kepyur Quest 版所依赖的几乎全部扩展，**`native/quest` 里的 OpenXR 合成层代码大部分可原样复用**。真正的工作量集中在 3 件事：
   - **交互**：Pico 4 没有 `XR_FB_hand_tracking_aim / mesh`，Quest 版「手指出一条光带拖 HUD/滑块、左手摊掌开菜单」的手势交互不可用 → 换成**手柄射线/扳机**；
   - **菜单**：Pico 没有 Horizon OS 的 2D 悬浮窗口（`QuestMenuActivity` 那套走不通）→ 先做「2D 界面配好 → 进 VR 只看画面」的 MVP，再决定要不要做 overlay 内菜单；
   - **实测项**：画面上下翻转、`xrCreateSwapchainAndroidSurfaceKHR` 参数宽容度、层延迟标定、60fps 在 90Hz 下的 3:2 节奏。

**好消息（已核对证据）：**

| 事项 | 结论 | 依据 |
|---|---|---|
| Pico 4 能用标准 Khronos OpenXR Loader 吗 | 能。PICO OS ≥ 5.9.0 起支持标准安卓 OpenXR Loader（kepyur quest 用的就是 `org.khronos.openxr:openxr_loader_for_android`，不需要 PICO 定制 SDK） | PICO 官方文档《OpenXR Loader 的使用》 |
| Pico 4 支持 kepyur 用到的扩展吗 | 支持 `XR_KHR_android_surface_swapchain`、`XR_FB_composition_layer_image_layout`、`XR_FB_display_refresh_rate`、`XR_EXT_performance_settings`、`XR_EXT_hand_tracking`、`XR_BD_controller_interaction` | PICO 官方《支持的扩展》（PICO 4 系列列） |
| Pico 4 系统版本 | 5.13.x 系列（公开固件最新 5.13.7，2025-10；远高于 5.9 的 OpenXR Loader 门槛） | crx's Pico Wiki 固件版本表 |
| Pico 4 Android 版本 | Android 10（API 29），正好等于 kepyur 的 `minSdk = 29` | Pico Wiki / Wikipedia |
| Pico 4 USB-C 主机能力 | 支持 OTG 主机（接 U 盘/网卡/扩展坞）；有线串流官方要求 USB 3.2 Gen1 以上数据线，说明口是 USB 3.x | PICO 4 FAQ、Pico Wiki |
| Pico 4 对外供电 | **Type-C 输出电流被限制在 USB 2.0 规格的 500mA 以内**，官方建议接外部供电的扩展坞 | PICO 4 FAQ |

**坏消息 / 差异点（必须提前认账）：**

| 差异 | 影响 | 应对 |
|---|---|---|
| 没有 `XR_FB_hand_tracking_aim` / `XR_FB_hand_tracking_mesh` | Quest 版 `aim_ext` 为 false，手势光带（strip）、手势菜单、手模型全不可用 | 用 `XR_BD_controller_interaction`（Pico 4 手柄）+ 手柄 aim pose 射线替代 |
| 没有 Horizon 2D 窗口（`com.oculus.intent.category.2D`） | `QuestMenuActivity` 不能照搬，VR 里没法弹系统级 2D 窗口 | MVP：2D 面板应用里配好再进 VR；完整版：菜单画到 1920×1440 overlay 层 + 射线注入触摸 |
| 刷新率只有 72 / 90Hz | 模拟图传 60fps（NTSC 59.94）不能被 72/90 整除，90Hz 下是 3:2 节奏（一帧显示 1 个 vsync、下一帧 2 个），比 Quest 3S 的 120Hz（2:1）差 | 锁定 90Hz 接受轻微节奏不匀；进阶可试 Pico 也暴露的 `XR_EXT_frame_synthesis` |
| Type-C 对外 500mA | 网卡 40 MS/s 流式接收常需 400–700mA，直插会掉电复位 | hub 必须接外置供电（PD 充电器/充电宝），**不要让 Pico 给网卡供电** |

---

## 1. 目标系统 & 数据流

```
 [VTX 5.8G 模拟图传]
        │  FM 调制，NTSC/PAL
        ▼
 [网卡 2×天线]  TP-Link Archer T4U v3 / T3U / T3U Plus（RTL8812BU）
        │  USB 3.x SuperSpeed 5Gbps（必须，USB 2.0 只有 480Mbps 带不动 40MS/s）
        ▼
 [USB-C Hub：USB3.0 数据口 + PD 供电输入]──PD 充电器/充电宝（5V/2A 以上）
        │  USB-C 3.x 线
        ▼
 [Pico 4]  Android 10 / arm64
   ├─ UsbManager 授权 → fd → libusb
   ├─ wifi-sdr（fork: kepyur-android）+ devourer：网卡当 SDR，输出 40 MS/s(或 20 MS/s) 原始 IQ
   ├─ native/dsp：FM 鉴频 → 同步/场/行 → 解码 720×484(NTSC) / 720×576(PAL) RGBX
   ├─ native/radio：scan（扫频找载波）/ watch（锁频解码），带 diversity 两天线合并
   └─ native/jni Renderer：CPU 直写 ANativeWindow Surface（最新帧覆盖，丢旧帧）
        ▼
   OpenXR（Pico Runtime）XrCompositionLayerQuad × 2
        ├─ 画面层：1920×1080 Android Surface Swapchain（radio 直接画进去）
        └─ overlay 层：1920×1440 Android Surface（VirtualDisplay + Presentation 画 HUD/提示/菜单）
        ▼
   Pico 合成器 → 双眼 2160×2160 @ 72/90Hz（单目画面贴在两眼前，像眼镜一样跟着头）
```

**延迟账本**（kepyur 状态行里已有分段，移植后照抄测量即可）：
`usb queue → demod → decode(queue + core) → field → display → screen = 总延迟`
Quest 3S 参考：HDZero 60fps@120Hz ≈ 13ms；手机 fpvDROID 模拟图传玻璃到玻璃约 12–28ms。Pico 4 的 `screen` 段要重新实测（见 §3.5）。

---

## 2. 硬件方案

### 2.1 连线拓扑（只有一种正确接法）

```
天线A ─┐
       ├─ RTL8812BU 网卡 ──(USB-A 3.0)──┐
天线B ─┘                                │
                                        ├─ USB-C Hub（USB3 数据 + PD 供电）──(USB-C 3.x 线)── Pico 4
PD 充电器 ≥18W 或充电宝 ──(PD 口)───────┘
```

### 2.2 硬件逐项核对

| 部件 | 要求 | 说明 |
|---|---|---|
| 网卡 | RTL8812BU，USB ID 在 `device_filter.xml` 白名单内 | 已验证型号：T4U v3 `2357:0115`、T3U `2357:012d`、T3U Plus `2357:0138`、Realtek 公版 `0bda:b812`。你在手机上跑通过，说明 ID 没问题 |
| Hub | **USB 3.0（5Gbps）数据 + 独立 PD 供电输入**，网卡插在 3.0 口（蓝色/SS 标） | ① Pico 4 口对外只给 500mA；② Pico 用 hub 时要能同时被充电（"边充边用"）；③ 若 hub 只是 USB2.0，`Native.superspeed()` 会为 false，app 报 USB2 状态 |
| 线材 | Hub↔Pico 的 C 线要 USB 3.2 Gen1 及以上（C2C 或 C2A 3.0） | **Pico 4 原装线是 USB 2.0**（PICO 4 FAQ 明确说有线条要求 USB 3.2 Gen1+）；用错线是"手机行、Pico 不行"最常见的原因 |
| 供电 | PD 充电器 ≥18W 或充电宝接 hub 的 PD 口 | 官方 FAQ：边充边用会降低充电速度甚至停滞，属正常；不建议让 Pico 电池同时扛网卡 |
| 天线 | 两根都接 | app 里 Diversity 可选 Combine（两天线合并，更抗衰落、多耗 CPU）或 Best（择优单天线） |
| 摆放 | hub+网卡尽量靠近头显、线短 | Quest 上已知「每 1–4 分钟卡 2.5s 重开网卡」的 USB jam 与转接器强相关，hub 换好的能降到 0.26 次/分；Pico 同理，尽量选带屏蔽短 hub |
| 手机侧 | 保留手机作为对照组 | 后续排查时同一 hub/网卡插手机跑一遍，能一秒区分是「硬件/线」还是「Pico 系统」问题 |

> 注意：Pico 4 边用边充时，**充电速度会变慢或被系统限制**，长时间观赛建议用带供电的 hub + 大容量充电宝，而不是靠 Pico 自身电池。

### 2.3 Pico 4 侧的准备（一次性）

1. **开发者模式**：设置 → 通用 → 关于本机 → 光标停在「软件版本号」连点多次 → 左侧出现「开发者」→ 打开「USB 调试」。有 PICO 账号的要求（国行/海外版规则不同）。
2. **装 adb**：Windows 上用 Google platform-tools 的 `adb.exe`（脚本 `tools\pico_check.ps1` 支持 `-Adb` 指定路径）。
3. **adb 走网络**：hub 占了 Pico 的 USB-C 口后，USB adb 就没了。首次用 USB 线连电脑执行 `adb tcpip 5555`，之后 `adb connect <Pico的IP>:5555`，之后调试和拉日志都走 Wi-Fi。（也可以先 USB 配好再切网络。）
4. **2D 面板模式**：Pico 4 允许从文件管理器/`adb install` 装任意 APK，装完后在资源库里以 2D 面板窗口运行，手柄射线点击。（kepyur phone 版是横屏 UI，面板里能正常操作。）

### 2.4 M0：用官方 APK 做硬件验证（0 行代码）

工具：`tools\pico_check.ps1`（自动打印型号/系统版本/CPU 频点/USB 设备枚举速度/USB dumpsys/app 日志尾部，并存一份文本）。

```powershell
# 1) 确认设备在线（首次 USB 连接要头显里点“允许 USB 调试”）
adb devices -l

# 2) 装官方 phone APK（release 页：kepyur-vX.Y.Z-android.apk）
adb install -r .\kepyur-vX.Y.Z-android.apk
#   注意：CI 的 main 预发布包和本地自己编的包签名不同，切换前先 adb uninstall com.kepyur.app

# 3) 接好：网卡 → hub(3.0口)，hub PD 口接充电器，hub 接 Pico
tools\pico_check.ps1 -Adb "C:\platform-tools\adb.exe" -Serial "<pico-ip>:5555"

# 4) 启动 app
adb shell am start -n com.kepyur.app/.MainActivity

# 5) 在头显里：允许 USB 权限弹窗 → 允许通知 → 点 Scan；有 VTX 信号的话列表里会出现信道 → 点 Watch
# 6) 看状态栏：usb 状态、fps、bars、latency 分段、dropped、load
# 7) 拉日志（也可以直接跑 phone.sh 的 logs 子命令）
adb shell cat /sdcard/Android/data/com.kepyur.app/files/kepyur.log | Select-String "usb|status|open|scan|error"
```

**M0 通过标准：**

- `pico_check` 输出里网卡那行 `speed=5000`（或 `speed=5000M`）；日志里 `superspeed=true`（若 `usb3 switch` 出现过也算线索）
- USB 权限弹窗出现并被接受；`open(fd)` 成功，无 `open failed`
- Scan 能列出信道（有信号条），Watch 后 `locked=true`、`fps≈60`（NTSC）/`50`（PAL）、画面正常
- 连续 Watch ≥ 10 分钟：无整段重启/无长时间卡死；`dropped usb` 不持续增长
- 记录：各段延迟、`load`、进程 CPU、温度（`adb shell dumpsys thermalservice | Select-String "Thermal Status"`）

**M0 常见失败与判读：**

| 现象 | 最可能原因 | 处理 |
|---|---|---|
| 日志/状态 `USB2`、`superspeed=false` | hub 的 C 线或口是 USB2；原装线；hub 是 2.0 | 换 USB3 线、插蓝色 3.0 口 |
| 网卡反复掉、`open failed`、`dumpsys usb` 看不到设备 | 供电不足（Pico 输出只 500mA） | hub 外接 PD 电源；换更短 hub |
| 插上无反应、不弹权限 | Pico 没把它当 USB 设备 / 权限广播没到 | 看 `dumpsys usb` 设备列表（脚本已含）；把 hub 换成带 PD 的扩展坞；重插网卡；看 `adb logcat -s UsbService` |
| 有画面但 CPU 吃满、掉帧 | XR2 Gen1 比 Quest 3S 弱，40 MS/s + 两天线合并偏重 | Setting 里改 20 MS/s（`setWatchRate`）、Diversity 改 Best、先关 Stabilize/Weak signal boost |
| 每 1–4 分钟卡 2–3 秒 | USB jam（Quest 已知，与 hub 强相关） | 换短 hub/带屏蔽 hub；看 `kepyur.log` 是否 "adapter reopen" |

---

## 3. 软件方案

### 3.1 kepyur 现状（读码结论）

| 层 | 目录 | 要点 |
|---|---|---|
| DSP | `native/dsp` | 纯算法无硬件。模拟：FM 鉴频、行/场同步、梳状滤波、弱信号（fpvDROID 回移的 hold/flywheel/coast/filter）；HDZero 在 `native/dsp/hdz` |
| 电台 | `native/radio` | wifi-sdr fork 的 `Receiver` + DSP 线程；`scan`（找载波）、`watch`（锁频解码）；diversity 两天线；`watch_analog.cpp` / `watch_hdz.cpp` |
| 输出 | `native/jni` | 单线程 `Renderer`：最新帧覆盖，CPU 直写 `ANativeWindow`（`ANativeWindow_lock` + `memcpy` 行拷贝，`kepyur_jni.cpp:142-150`）；有 `EGL_KHR_mutable_render_buffer` 时走 front-buffer 直写（`front_buffer.h`，仅 2D 窗口模式用）；`kepyur_jni.cpp:184` 给 XR 层回传 screen 延迟 |
| 手机 UI | `android/app/src/main` | `MainActivity`（Kotlin + plain Views）：Scan/Watch 界面、频谱、调谐、设置、HUD；`Native.kt` 是 JNI 门面 |
| Quest 沉浸层 | `android/app/src/quest` + `native/quest` | `QuestActivity: MainActivity` + `QuestXr`(JNI) + `QuestMenuActivity`(Horizon 2D 窗口)；`xr_screen.cpp` 是 OpenXR 主体：两个 Android-surface swapchain（画面 1920×1080、overlay 1920×1440）+ `XrCompositionLayerQuad` |
| 构建 | `build.gradle.kts` + `native/CMakeLists.txt` | 两个 flavor：`phone`（默认）/ `quest`（`-DKEPYUR_QUEST=ON`，加 OpenXR loader 依赖）；同一 `applicationId=com.kepyur.app`，`minSdk=29`，`targetSdk=35`，仅 `arm64-v8a`；NDK 28.2.13676358、CMake 3.31.6、JDK17 |

**Quest 渲染的聪明之处（也是能复用的原因）：** 不写 GL 场景，画面由 radio 的 Renderer 用 CPU 直接画进 XR 层给的 Android Surface；overlay 则用 `VirtualDisplay + Presentation` 把现成的 Android View 树（HUD、状态卡片、提示）画进另一个 Surface。OpenXR 只负责「摆两个 quad、每帧 endFrame」，主循环里没有任何 GPU 拷贝。

### 3.2 Quest 版 vs Pico 4：OpenXR 扩展/能力对照

| kepyur quest 用到 | 用处（代码位置） | PICO 4 系列 | 处理 |
|---|---|---|---|
| `XR_KHR_android_create_instance` / `loader_init` / `loader_init_android` | 初始化（`xr_screen.cpp:177-183, 215-225`） | ✅ | 原样 |
| `XR_KHR_opengl_es_enable` | 仅为了建 session（不做 GL 绘制） | ✅ | 原样 |
| `XR_KHR_android_surface_swapchain` | 两个 Android Surface 层（`xr_screen.cpp:278-293`） | ✅ | 原样；若 `xrCreateSwapchainAndroidSurfaceKHR` 校验不过，补 `sampleCount=1 / format=GL_RGBA8`（见 §5 风险 R3） |
| `XR_FB_composition_layer_image_layout` | Android 生产者行序是 top-down，合成器按 bottom-up 读，需要 `VERTICAL_FLIP`（`xr_screen.cpp:584-585`） | ✅（表里列 PICO 4 支持，但行为要实测） | M1 第一眼就看画面正不正；反了就在 `Renderer::loop` 写 buffer 时整行倒序（几行代码） |
| `XR_FB_display_refresh_rate` | 让头显刷新率跟着视频帧率（`xr_screen.cpp:239-248, 570-575`） | ✅（只会返回 72 / 90） | 原样；见 §3.6 帧节奏 |
| `XR_EXT_performance_settings` | 会话开始时请求 CPU `SUSTAINED_HIGH`（`xr_screen.cpp:410-412`） | ✅ | 原样；另可用 Pico 开发者选项的 Performance Tuner 按应用锁 CPU Level |
| `XR_EXT_hand_tracking` | 手势 | ✅（只到关节数据，无 aim 射线） | 保留可选；不做主交互 |
| `XR_FB_hand_tracking_aim` / `_mesh` | 手指示意射线（光带/HUD/滑块）、手模型 | ❌ | 代码已有 `has()` 守卫：自动 `aim_ext=false`、日志 "no ray from the hands here: no strip"；**改为手柄射线**（§3.4） |
| `XR_FB_passthrough` | 画面上方透出真实房间（`xr_screen.cpp:334-356`） | ⚠️ 列表里 ✅，但 kepyur 用 `RECONSTRUCTION_FB` 用途 + 一串 `xrPassthrough*FB`，Pico 上能否整套成功未经验证 | 保持默认关；失败时已有降级（黑底），不影响主功能 |
| interaction profile `/interaction_profiles/oculus/touch_controller` + `/user/hand/left/input/menu/click` | 左手 ≡ 键开菜单（`xr_screen.cpp:319-331`） | 需换/加 `XR_BD_controller_interaction`（`/interaction_profiles/bytedance/pico4_controller`） | 同时绑定 `oculus/touch_controller` 和 Pico profile（Pico 4 手柄原生 profile 就是 `bytedance/pico4_controller`；别赌运行时会自动做 Oculus→Pico 映射）；键名以 Pico 的 XR_BD_controller_interaction 规范为准（menu、trigger、thumbstick、aim pose） |
| Metal/Quest 专有 manifest（horizonos SDK、`com.oculus.*` meta、`HAND_TRACKING` 权限） | 启动/调频 | ❌ 无意义 | 新建 `src/pico/AndroidManifest.xml` 替换 |

### 3.3 移植改动清单（按文件，可直接当 TODO）

> 总原则：**不改 DSP、不改 radio、不改 wifi-sdr/devourer**。只做「构建 flavor + manifest + XR 场景里的 Pico 适配 + 输入/菜单」。

| # | 文件 | 改动 | 说明 |
|---|---|---|---|
| 1 | `android/app/build.gradle.kts` | 新增 `productFlavors.create("pico")`：`dimension="device"`、`externalNativeBuild.cmake.arguments += "-DKEPYUR_QUEST=ON"`（或把 CMake 选项改名 `KEPYUR_XR` 后两 flavor 共用）、依赖 `"picoImplementation"("org.khronos.openxr:openxr_loader_for_android:1.1.63")`；在 `sourceSets` 里让 `pico` 复用 `src/quest/java`、`src/quest/res` | 不改 `applicationId`（与 phone 版同包名，二选一安装）；若想与 phone 版共存，改 `applicationIdSuffix=".pico"`（注意 JNI 包名 `com.kepyur.app.Native` 不变，Kotlin 包名也别动） |
| 2 | `android/app/src/pico/AndroidManifest.xml`（新建，以 `src/quest/AndroidManifest.xml` 为蓝本） | 删：`xmlns:horizonos` + `<horizonos:uses-horizonos-sdk>`、`com.oculus.*` 的 meta（supportedDevices/focusaware/trade_cpu_for_gpu_amount）、`com.oculus.permission.HAND_TRACKING` / `oculus.software.handtracking` / `com.oculus.feature.PASSTHROUGH`、`com.oculus.intent.category.VR`、`QuestMenuActivity` 声明；加：`<meta-data android:name="pvr.app.type" android:value="vr"/>`、`<meta-data android:name="pvr.display.orientation" android:value="180"/>`、`QuestActivity` 的 intent-filter 加 `<category android:name="com.picovr.intent.category.VR"/>`；保留：`LAUNCHER`、`USB_DEVICE_ATTACHED` + `device_filter.xml`、`uses-feature android.hardware.usb.host`、`android.hardware.vr.headtracking`、`renderscript`/GLES 版本声明、`tools:node="remove"` 掉 `.MainActivity`（避免桌面出现两个入口；MVP 想留 2D 配置入口就把它放回来） | `pvr.app.type=vr`、`pvr.display.orientation=180` 是 PICO 官方要求，不写会导致 Activity 显示异常 |
| 3 | `native/quest/xr_screen.cpp` | ① 扩展探测：`XR_FB_COMPOSITION_LAYER_IMAGE_LAYOUT` 不存在时不要直接 `return false`（Pico 支持，但更稳）；② `make_actions()`：加 Pico 手柄 profile 绑定（menu/trigger/aim）；③ 输入逻辑（§3.4） | 其余 OpenXR 主循环不动 |
| 4 | `native/quest/xr_screen.cpp` 或新文件 | 手柄射线 → overlay 菜单：用已有 `quest::aim_at(sheet, w_m, from, dir)`（`placement.hpp:54`）把 `grip/aim` 射线打到 overlay 平面，换算成 1920×1440 像素坐标 → 通过 `xrLocateSpace(aimSpace, ...)` 取 pose → 传给 Java 层注入触摸 | 仅「完整版菜单」需要；MVP 不做 |
| 5 | `android/app/src/quest/java/com/kepyur/app/QuestActivity.kt` | ① Quest 专属分支隔离：`QuestMenuActivity.open/close` 换成可插拔的 `menuHost`（Pico 走 overlay 内菜单或直接不显示）；② `onXrSurfaces` 里 `Native.setSurface(picture,false)` 之后照旧；③ Pico MVP 进入时直接 `Native.scan(0)` → 自动扫频并 Watch 最强信号 | 类可以原名复用（`pico` flavor 从 `src/quest/java` 读源码） |
| 6 | `android/app/src/pico/java/.../PicoMenu*.kt`（新） | 可选。把 `QuestMenuActivity` 的 4 个页面（CHANNELS/TUNE/SETTINGS/CARD）搬进 overlay 的 `Presentation` 根布局，由主线程接收射线点击 → `MotionEvent` 注入 | MVP 可先不做 |
| 7 | `native/jni/kepyur_jni.cpp`（仅当翻转不对） | `Renderer::loop()` 里 `ANativeWindow_lock` 后的行拷贝改成 `dst_row = rows-1-y`（或 `buf.bits + (rows-1-y)*stride`），并只在 `KEPYUR_XR` 且非 front-buffer 路径生效 | 先测再改；这是最廉价的兜底 |
| 8 | `native/quest/xr_screen.cpp:564` | `screen_ms = period/2 + 12.05` 是 Quest 3S 实测常数（影响状态栏"scren"数值和 `note_screen`，不影响真实延迟） | 用 Pico 4 实测替换（方法同 `docs/DEVELOPMENT.md` 里的 latency-probe 思路，或相机/高速摄像标定） |
| 9 | `scripts/` | 新增 `scripts/pico.sh`（或直接 `ANDROID_SERIAL=<pico-ip>:5555 KEPYUR_FLAVOR=pico scripts/phone.sh ...` 复用现有 phone.sh）：install / run / logs / bench | phone.sh 已支持 `ANDROID_SERIAL`，直接复用成本最低；`bench` 子命令会把 `kp_replay` 推到头显上量单核解码速度（不依赖采集卡） |
| 10 | `android/app/build.gradle.kts` 或 `shell.nix` | 无新依赖（OpenXR loader 已有）；Pico 不需要 PICO SDK | 省事 |

**不需要改的部分：** `native/dsp/**`、`native/radio/**`、`third_party/wifi-sdr`、`third_party/libusb`、`MainActivity.kt` 的逻辑（Pico 的 2D 模式直接重用它）。

### 3.4 交互方案（Pico 4 上没有 hand aim）

| 能力 | Quest（现状） | Pico 4 方案 A：MVP | Pico 4 方案 B：完整 |
|---|---|---|---|
| 选信道/调频/设置 | Horizon 2D 窗口里的 `ChannelPanel`/`SettingsScreen` | 先在 2D 面板应用（`MainActivity`）里操作 → 点「进入 VR」/或直接由 launcher 起 `QuestActivity`；VR 里进来即 `Native.scan(0)` 自动锁定最强信号；退出 VR 回 2D 界面换台 | overlay 层显示菜单，手柄射线 + 扳机点选 |
| 开/关菜单 | 左手≡键（`oculus/touch_controller` 的 `menu/click`） | 左手 menu 键：直接 `finish()` 回 2D 界面（最简单的映射） | 左手/右手 menu 键 → 切换菜单显隐 |
| HUD 位置/亮度对比度 | 手指标意在光带 slider 上拖 | 设置放在 2D 界面里；或保留 HUD 但不可拖 | 射线打到 overlay 上的 slider view（复用 `PictureSliders` / `HudDrag` 的纯逻辑），注入触摸 |
| 画面拖动/远近 | 手捏 + 拉近 | 用 2D 设置里的「跟随头/固定房间」「画面大小/距离」（`QuestView.kt` 已有 Prefs） | 手柄指向画面 + 扳机拖拽（`Drag` 类 `placement.hpp:63` 只需把「手位置」换成「手柄位置」） |
| 手掌摊开开菜单 | `MenuGesture` | 不用 | 不用 |

实现要点：
- OpenXR 标准里手柄的 `aim pose` 走 `xrLocateSpace(aimSpace, local, t)`，右/左手都在 `/user/hand/*/input/aim/pose`；点击用 `/input/trigger/value`。Pico 手柄的绑定写在 `XR_BD_controller_interaction` 里（`/interaction_profiles/bytedance/pico4_controller`）。
- `quest::aim_at()` 现在返回的是 1440×1080 单位（sheet 坐标系），overlay swapchain 是 1920×1440，`QuestActivity` 已有 `Fit(OVERLAY_W / SHEET_W)` 换算；菜单要按 overlay 实际布局（1920×1440 @ 213dpi）换算像素。
- 触摸注入：overlay 是 `Presentation` 的窗口，主线程 `presentation.window.decorView.dispatchTouchEvent(MotionEvent)` 即可（DOWN/MOVE/UP + 一个 pointerId）。不要走 `Instrumentation`。
- `strip_hands` / `hand_view` / `menu_gesture` 这些名字带 hand 的纯逻辑可以先不删，`aim_ext=false` 时自然不跑。

### 3.5 画面方向 / 延迟 / 线程的实测清单

1. **翻转**：M1 第一次出图，若上下颠倒 → 改 `kepyur_jni.cpp` 行序（改动 #7），不要动 XR 层 flag（先确认 `VERTICAL_FLIP_BIT_FB` 在 Pico 上是否被忽略）。
2. **镜像/宽高比**：模拟图传 4:3（720×484/576）或设置里 16:9；`placement.hpp` 的 `quads()` 按 `aspect` 算尺寸，Pico 与 Quest 一致。
3. **screen 延迟标定**：`xr_screen.cpp:564` 的 `12.05 ms` 是 Quest 3S 的；Pico 4 上可以先用「状态栏分段读数 + 手机高速摄影拍 VTX 灯 → 头显画面」粗标，不追求精确就只影响读数。
4. **CPU 调度**：XR2 Gen1 是 1×A77 2.84G + 3×A77 2.42G + 4×A55 1.8G（用 `pico_check.ps1` 的 CPU 表确认 Pico 实际频点）。Quest 版靠 `immersive` cpuset 把应用关在 3 个大核上；Pico 没有这个 cpuset，天然调度大概率把 radio/DSP 重线程放大核，但要实测：
   - `adb shell top -H -p <pid>` 或读 `/proc/<pid>/task/*/stat`；
   - 若发现重线程落到 cpu0-3（小核），在 `native/radio` 线程入口加 `pthread_setaffinity_np` 绑 cpu4-7；
   - 先在 Pico 开发者选项 → **Performance Tuner** 里给 `com.kepyur.app` 把 CPU Level 拉满（PICO OS 5.13 起提供按应用的刷新率/分辨率/CPU/GPU/FFR 设定）；`XR_EXT_performance_settings` 的 `SUSTAINED_HIGH` 也保留。
5. **性能基线**：`kp_replay` 在 Pico 上跑录好的 IQ（`phone.sh bench`），看 1 个大核 1 秒信号要多少 ms（手机中核参考：40 MS/s 模拟 demod 143 + decode 263 ms；Pico XR2 Gen1 大核大约同量级）。如果 40 MS/s + Combine 不够，退回 20 MS/s 或 Best。
6. **热**：Pico 4 内置风扇主动散热（拆机报告：AVC 风扇，约 2.5W），比 Quest 2 类被动散热好，但 40 MS/s 连续跑仍要盯 `dumpsys thermalservice` 与 `scaling_cur_freq` 是否被限频。

### 3.6 刷新率与 60fps 的帧节奏（Pico 4 的先天限制）

- `refresh_for(offered, fps)`（`refresh_rate.hpp:16`）逻辑：在头显给出的刷新率里挑「能整除 fps 的最大值」；Pico 4 只给 72 / 90，60fps 两者都不整除 → 落到 `top`=90Hz。
- 90Hz 放 60fps：2 帧 3 个 vsync 交替（1-2-1-2 的 hold 时长）→ 匀速运动会有轻微 judder。这是面板上限，不是代码问题；Quest 3S 能 120Hz 才有干净的 2:1。
- 可选：① 把 `follow_video` 的刷新率请求关掉、锁 90；② Pico 4 也暴露了 `XR_EXT_frame_synthesis`（补帧），可作为 M3 实验项；③ 不要锁 72Hz（72/60=1.2 更糟）。
- 注意不要让「视频帧率抖动 → 反复切刷新率」：代码已有 `RefreshHold`（3 秒稳定才切），保留。

### 3.7 构建环境（Windows 11 → WSL2）

仓库没有 gradle wrapper，`scripts/build-android.sh` 直接调 `gradle`，且 wifi-sdr 构建期要用 **mipsel binutils** 汇编 8812BU 片上流式程序；官方用 `shell.nix` 钉死全部工具链。

- **推荐：WSL2 Ubuntu 里装 Nix，直接 `nix-shell`**（和 CI 同一 nixpkgs，最省心）：自动带 Android SDK 35 / build-tools 35.0.1 / NDK 28.2.13676358 / CMake 3.31.6 / JDK17 / gradle / mipsel binutils / xxd。
- **或者手工装**（Docker/Ubuntu）：
  - Android cmdline-tools → `platforms;android-35`、`build-tools;35.0.1`、`platform-tools`、`ndk;28.2.13676358`、`cmake;3.31.6`
  - `openjdk-17-jdk`、`gradle`（或自己补 wrapper）、`xxd`（`vim-common`）
  - `binutils-mipsel-linux-gnu`（提供 `mipsel-linux-gnu-as/ld/objcopy`），并 `export KEPYUR_MIPS_PREFIX=mipsel-linux-gnu-`（`shell.nix` 里用的是 `mipsel-unknown-linux-gnu-` 前缀，按实际文件名改环境变量）
  - 环境变量：`ANDROID_HOME`、`ANDROID_NDK_ROOT`、`JAVA_HOME`、`KEPYUR_NDK_VERSION`
- 命令：
  ```bash
  git clone https://github.com/gilankpam/kepyur && cd kepyur
  git submodule update --init third_party/libusb third_party/wifi-sdr
  git -C third_party/wifi-sdr submodule update --init external/devourer
  # 新建 pico flavor 后：
  scripts/build-android.sh pico   # -> android/app/build/outputs/apk/pico/debug/app-pico-debug.apk
  adb install -r android/app/build/outputs/apk/pico/debug/app-pico-debug.apk
  ```
- 先桌面端验证工具链：`scripts/build-desktop.sh` → `build/desktop/kp_replay`（可用手机录的 IQ 回放，确认 DSP 没被改坏）。
- 电脑上如果有 WSL 但不想装 Nix：可以把仓库放在 WSL 文件系统里（不要放 `/mnt/g`，Gradle/Ninja 在 DrvFs 上会慢一个量级）。

---

## 4. 里程碑与验收

| 阶段 | 内容 | 通过标准 | 粗估 |
|---|---|---|---|
| **M0** | 官方 phone APK 装 Pico 4（2D 面板），跑 `pico_check.ps1` + 手动 Scan/Watch | `speed=5000`、`superspeed=true`、权限通过、`locked=true`、fps 对、10 分钟稳定；记下延迟分段与 CPU | 0.5 天 |
| **M0.5** | `phone.sh bench` 在 Pico 上跑 `kp_replay`（不用网卡，纯 CPU 基准） | 知道 1 个大核 40 MS/s 解码耗时 vs 预算（能否 60fps 只占 ≤1 核） | 0.5 天 |
| **M1** | 建 `pico` flavor + manifest；编出 APK；起 OpenXR session；看是否出画面、方向、大小 | 场景启动、session 进入 FOCUSED、画面正立、比例对、两眼镜像一致、无崩溃 | 1 天 |
| **M2** | 手柄 menu 键（Pico profile）、自动 scan→watch、退出回 2D；HUD/卡片 | 能戴着头显完成「进 VR 即看」；menu 键退出；2D 应用可换信道再进 | 1 天 |
| **M3** | 完整版 overlay 菜单（射线点选）、画面拖拽、CPU 绑核/性能档、刷新率策略、screen 延迟标定 | 不摘头显可换信道/改设置；延迟分段可读；长稳 30 分钟 | 3–5 天 |
| **M4** | 外场：真 VTX（NTSC/PAL）、Diversity Combine/Best、弱信号；可选 HDZero | 与手机结果同档；记录各段延迟 | 1–2 天 |

---

## 5. 风险与应对

| # | 风险 | 概率 | 应对 |
|---|---|---|---|
| R1 | Pico 4 上第三方 app 拿不到 USB 设备（权限弹窗不出现/被拒） | 中 | M0 先用 2D 模式验证（2D 应用弹窗一定走正常系统对话框）；2D 通而 VR 不通时：确认 `device_filter.xml` 匹配 → 由 `USB_DEVICE_ATTACHED` 广播拉起（android 会对声明了设备过滤的 app 自动授权）；看 `logcat -s UsbService UsbHostManager` 与 `dumpsys usb`；仍不行则降级为「2D 面板模式」也能看 |
| R2 | 供电/hub 导致 USB 掉线（Quest 已知每 1–4 分钟卡 2.5s） | 中高 | hub 必须外接 PD；短且带屏蔽的 hub；Pico 输出只有 500mA 是死限；备选：带独立供电的 USB3 hub 主板 |
| R3 | `xrCreateSwapchainAndroidSurfaceKHR` 在 Pico 上对 `format=0/sampleCount=0` 校验不过（Quest 的"只认 0"注释是 Meta 行为） | 中低 | 失败日志 `surface swapchain failed: -1/-9` 时，补 `sampleCount=1`、`format=GL_RGBA8`（或 `xrEnumerateSwapchainFormats` 取第一个）再试 |
| R4 | 画面上下颠倒 / `VERTICAL_FLIP_BIT_FB` 在 Pico 被忽略 | 中 | 改 `kepyur_jni.cpp` 行序（改动 #7），不改显存布局 |
| R5 | 无手势 aim → 手势菜单/光带/HUD 拖动全部失效 | 确定 | §3.4 方案 A/B；`xr_screen.cpp` 已有守卫不会崩 |
| R6 | 60fps@90Hz 节奏不匀，体感 judder | 确定存在 | 接受；试 `XR_EXT_frame_synthesis`；或把画面跟随模式/固定模式配合头部运动掩盖 |
| R7 | XR2 Gen1 CPU 不够（尤其 HDZero/40MS/s/Combine） | 中 | M0.5 先量；20 MS/s、Diversity Best、关 Stabilize/Weak boost；Performance Tuner 锁 CPU Level；重线程绑大核 |
| R8 | `XR_FB_passthrough` 的 `RECONSTRUCTION_FB` 在 Pico 不工作 | 中 | 默认关；失败自动 log 并黑底，不影响观赛 |
| R9 | Pico 上 `Presentation`+`VirtualDisplay` 画 overlay 层不显示（Pico 对 VirtualDisplay 的限制未知） | 低中 | 降级：overlay 层换成 GLES 画一张 HUD 纹理，或干脆先不画 HUD（画面层独立可用） |
| R10 | 调试时 hub 占了 USB 口，adb 断了 | 确定 | `adb tcpip 5555` + `adb connect ip:5555`；日志在 `/sdcard/Android/data/com.kepyur.app/files/kepyur.log`，拔下后 USB 拉也行 |

---

## 6. 备选路线对比

| 路线 | 做法 | 延迟 | 工作量 | 定位 |
|---|---|---|---|---|
| **A. 官方 phone APK 当 2D 应用** | 0 改动，装进 Pico 4 的面板窗口 | 中（多一次 2D 窗口合成，且拿不到 front-buffer 直写时走队列） | 0 | **M0 必做**；也能当临时能用的版本 |
| **B. quest → pico OpenXR 移植（推荐）** | 本文 §3 | 最低（radio CPU 直写 XR 层 Surface，无 GL 拷贝） | 中（M1 出画面约 1 天，M3 完整体验 3–5 天） | **目标形态** |
| C. kepyur Web 版 | Pico 浏览器开 WebUSB + 20 MS/s | — | 低 | 不可依赖：Pico 浏览器是否支持 WebUSB 未验证，且只有 20 MS/s |
| D. 手机/PC 接收 + 投到 Pico | 手机跑 kepyur → PICO 互联手机镜像 / PC 串流 | 最差（多一次编码 + 无线/USB 传输） | 低 | 仅兜底；且手机口被网卡占用时也无法充电 |

---

## 7. 关键源码锚点（改代码时直接跳）

- `native/quest/xr_screen.cpp:193` 扩展硬门槛（surface swapchain + image_layout）
- `native/quest/xr_screen.cpp:278-293` 两个 Android Surface swapchain 的创建
- `native/quest/xr_screen.cpp:309-332` 手柄动作集（现只绑 oculus/touch_controller 的 menu）
- `native/quest/xr_screen.cpp:397-430` 会话状态机 + CPU 性能档请求
- `native/quest/xr_screen.cpp:547-649` 每帧：`xrWaitFrame` → 组两个 `XrCompositionLayerQuad` → `xrEndFrame`（翻转 flag 在 584-585）
- `native/jni/kepyur_jni.cpp:98-161` Renderer：`ANativeWindow_lock` + 行 memcpy（翻转兜底改这里）
- `native/quest/placement.hpp:54` `aim_at()`：射线→overlay 平面坐标（手柄点选菜单可复用）
- `native/quest/refresh_rate.hpp:16` `refresh_for()`：刷新率选择
- `android/app/src/quest/java/com/kepyur/app/QuestActivity.kt:204` `onXrSurfaces()`：VirtualDisplay + Presentation 建 overlay
- `android/app/src/quest/java/com/kepyur/app/QuestMenuActivity.kt` 整个文件是 Horizon 2D 窗口方案（Pico 不能用，作为菜单 UI 的复用来源）
- `docs/DEVELOPMENT.md`（构建/Quest 性能测量/已知 USB jam 问题）

---

## 8. 参考

- kepyur 仓库：https://github.com/gilankpam/kepyur ｜ 开发笔记 `docs/DEVELOPMENT.md` ｜ Releases
- PICO《支持的扩展》：https://developer-cn.picoxr.com/document/native/about-extensions/
- PICO《OpenXR Loader 的使用》：https://developer-cn.picoxr.com/document/native/openxr-loader/
- PICO《Android Manifest 文件》（`pvr.app.type` / `pvr.display.orientation`）：https://developer-cn.picoxr.com/document/unity/android-manifest/
- PICO《配置开发环境》（开发者模式）：https://developer-cn.picoxr.com/document/unity/set-up-the-development-environment/
- PICO 4 FAQ（Type-C 500mA 限制、USB 3.2 Gen1 线材要求）：https://manuals.plus/m/6059fc98fb2267327e3a314f9ec38ba36684dd8d762908dbc582aba1e81467b0
- 映维网《关于 PICO 互联的常见问题》（原装 USB 2.0 充电线不推荐用于有线串流）：https://news.nweon.com/144653
- 天风证券 Pico 4 拆机报告（AVC 风扇风冷 2.5W；XR2 1×2.84G+3×2.42G+4×1.8G）：https://pdf.dfcfw.com/pdf/H3_AP202210141579147846_1.pdf
- NVIDIA CloudXR 文档（Pico 4 手柄交互 profile `/interaction_profiles/bytedance/pico4_controller`）：https://docs.nvidia.com/cloudxr-sdk/latest/usr_guide/cloudxr_runtime/controller_hand_tracking.html
- crx's Pico Wiki（Pico 4 规格 / 固件版本表 / 扩展清单）：https://pico.crx.moe/docs/about-pico/pico4 ｜ https://pico.crx.moe/docs/picoos-research/version-table
- SDL3 OpenXR README（Pico 的 `com.picovr.intent.category.VR` 与 `pvr.app.type`）：https://wiki.libsdl.org/SDL3/README-xr/raw
- PICO OS 更新日志（Performance Tuner）：https://www.pico-interactive.com/global/software/pico-os
- PICO Native XR SDK 3.0.0（OpenXR 1.1 / 标准 Khronos loader）：https://developer.picoxr.com/blog/native-sdk-3/