# 两版 Pico 4 × kepyur 软件方案对比

- 对比日期：2026-12-25
- 甲：我上一轮给的方案 → `Pico4-Kepyur-模拟图传定制方案.md` §3（**预研型**：还没写代码，按上游 `main` 读码给出移植设计）
- 乙：附件 `Kepyur-PICO4-Guide-p1.md`（**落地型**：`v0.1.0-pico.1` 的移植说明）
- 为免只比"文档文字"，我把同目录的 `Kepyur-PICO4-Source-0.1.0-p1.zip` 解包、拉上游 `v0.1.0` 做了真实 diff，并核对了两份 APK 里打包的原生库

---

## 0. 一句话结论

- **骨架完全一致**：都选了「复用上游接收库 + 两张 Android Surface 的 OpenXR Quad 层 + 手柄射线注入触摸事件」，不是"谁对谁错"的分歧。
- **工程落地上乙明显更合理、更完整**：它已经是可安装、可验证的实现，而且几个关键决策（双 APK 共存与诊断版、完整手柄触控、采样停滞告警、无网卡校准图、Windows 零依赖构建、对上游零侵入）都做对了。
- **甲在 5 个具体点上比乙更稳/更全**（翻转的 CPU 兜底、交换链参数回退、PICO 专有 manifest 项、60fps@90Hz 节奏预期、CPU/热/bench 量测），可作为乙真机验机时的补丁清单。两者不冲突，是"实施"与"实施时最容易踩的坑"的互补。

---

## 1. 先核对事实：乙的源码包相对上游到底改了什么

基于上游 `v0.1.0`（tag），做了忽略换行的逐文件 diff：

| 类别 | 文件 |
|---|---|
| 修改（仅 3 个，均为小改、带 `isPico` 判断或默认参数，phone/quest 行为不变） | `android/.../main/java/.../MainActivity.kt`、`Prefs.kt`、`SettingsScreen.kt` |
| 纯新增：Pico 入口 | `android/app/src/pico/AndroidManifest.xml`、`src/pico/java/com/kepyur/app/PicoActivity.kt` |
| 纯新增：Pico 原生层 | `native/pico/pico_jni.cpp`、`xr_screen.cpp`、`xr_screen.hpp`（独立 `libpico_xr.so`，约 0.40 MB） |
| 纯新增：诊断逻辑 | `android/.../main/java/.../PicoLink.kt`（`SampleGuard`、`testSummary`）+ `pico/tests/PicoLinkTest.kt` |
| 纯新增：构建工具 | `pico/bootstrap.py`、`build.py`、`verify.py`、`dependencies.json`、`windows/*.cmd`、`PICO.md` |
| **0 改动** | `native/dsp/**`、`native/radio/**`、`third_party/**`、`native/CMakeLists.txt`、`android/app/build.gradle.kts`、`native/quest/**`（原样复用 `refresh_rate.hpp`、`view_size.hpp`） |

APK 实测（解压 `outputs\` 里的两个包）：

| 包 | 大小 | `lib/arm64-v8a/` 内容 |
|---|---|---|
| `Kepyur-PICO4-OpenXR-0.1.0-p1.apk` | 3.66 MB | `libkepyur.so`(3.64 MB) + `libpico_xr.so`(0.40 MB) + `libopenxr_loader.so`(1.66 MB) |
| `Kepyur-PICO4-2D-0.1.0-p1.apk` | 3.03 MB | `libkepyur.so` 一个 |

`libkepyur.so` 与官方 `kepyur-v0.1.0-android.apk` 里的逐字节一致（`build.py` 里写死了 SHA-256 校验）——所以乙**没有重编接收库**，只重编了 Pico 适配层；Gradle 根本没参与，`build.py` 用 `kotlinc + aapt2 + d8 + apksigner` 手工拼 APK，工具链由 `bootstrap.py` 按 `dependencies.json` 下载并校验哈希。

乙文档里的细节我逐条对过代码，**文档与实现一致**（`hit()` 的 6 条 `static_assert`、0.17 死区、速度 ∝ 偏转²、2.5 s 摇杆优先、指针 2.5 s 隐藏、`onDestroy` 先摘解码输出再拆 OpenXR、`RefreshHold` 首次立即/后续 3 s 稳定等都对得上）。

---

## 2. 逐项对比

| # | 维度 | 甲（预研方案） | 乙（已落地实现） | 更合理 | 说明 |
|---|---|---|---|---|---|
| 1 | 总体架构 | 复用 `libkepyur` 解调/解码；`XR_KHR_android_surface_swapchain` 两张 Android Surface（视频层 + overlay 层）；`XrCompositionLayerQuad` 放 VIEW 空间头锁；CPU 直写、无 GL 拷贝 | 同左 | 平手 | 都读过同一份 `xr_screen.cpp`，殊途同归 |
| 2 | 打包与共存 | `pico` Gradle flavor，`com.kepyur.app`（或加 `.pico` 后缀），与 phone/quest 二选一；切换要卸载 | 独立包名 `com.kepyur.pico` 与 `com.kepyur.pico.flat`，**可共存**；USB 权限回调 action 改成 `"$packageName.USB_PERMISSION"`，两包互不串扰 | **乙** | 更利于"VR 挂了就装 2D 版"的诊断法 |
| 3 | 2D 基线 / 诊断版 | 用**官方 phone APK**（0 改动、第三方 ground truth）当 M0 | 自建 **flat 版**：同一个 `libkepyur.so` + 停滞告警 + 分档测试 + 校准图 | **乙**（甲那条保留） | 官方 APK 仍值得先跑一遍当对照组；flat 版是更贴身的诊断工具 |
| 4 | 原生代码组织 | 复用 `native/quest`，`-DKEPYUR_QUEST=ON` 原地改，改动用 `has()` 守卫 | 复制出 `native/pico` 独立实现 + 独立 JNI（`PicoXr`），`quest` 一行不动 | **乙** | 对上游零回归风险；甲的好处是随上游更新自动跟随（代价是冲突面大） |
| 5 | 构建 | Gradle + WSL2/Nix + NDK 全量编（含 wifi-sdr 固件、libkepyur） | **Windows 原生**：Python 脚本直编 `libpico_xr.so`，`libkepyur.so` 取官方 APK 并哈希锁定，零 Gradle/Studio/WSL | **乙** | 对 Windows 用户友好得多；代价见 #12 |
| 6 | 菜单 / 交互 | MVP「2D 配好再进 VR、自动 scan→watch 最佳」；完整版「overlay 内菜单 + 射线注入触摸」只给了方向（`aim_at`、`MotionEvent`、`Fit` 换算） | 直接做完整版且细节扎实：constexpr 射线-平面求交 + 6 条编译期断言；摇杆接管（0.17 死区、∝偏转²、2.5 s 优先）；DOWN/MOVE/UP/CANCEL；指针 2.5 s 隐藏；A 确认 / B 逐级返回 / X 设置 / Y 测试图与频道面板；`khr/simple_controller` 兜底 | **乙** | 甲只剩"没时间做菜单时"的兜底价值，乙既然已实现，MVP 已无必要 |
| 7 | 校准 / 隔离手段 | 只有 `tools\pico_check.ps1` 的 adb 自检（USB 速度/属性/日志） | 无网卡时把 1440×1080 校准图（正圆、边框、TOP↑）**直接画进真实视频 Surface**；15 s 启动超时；`LinkageError` 捕获；`onXrEnded` 路径 | **乙** | "不插网卡先验显示、插网卡再验链路"的两段隔离很聪明 |
| 8 | 采样停滞告警 | 未提 | `SampleGuard`：watch 中 `banks` 计数 ~500 ms 不变 → 红色「USB 采样中断」+ 雪花，恢复即解除 | **乙** | 抓住 kepyur 真实故障模式：USB 卡死时旧帧仍可能显示 `locked` |
| 9 | 分档测试 / 日志 | 未提（只在 M0 拉日志） | 40/20 MS/s 各 60 s 体检 + `gaps/restarts/dropped` 报告（提示比较增量）；日志 `getExternalFilesDir` 回退 `filesDir` | **乙** | 用来对比"直连 vs Hub"很顺手 |
| 10 | Android 10 / 12 兼容 | 未提 | API<30 跳过 `WindowInsetsController`；`PendingIntent.FLAG_MUTABLE` 按 API≥31 条件；用 android-10 `android.jar` 做 API 29 符号检查 | **乙** | 上游面向较新系统写的代码，乙把 PICO 4（API 29）的坑都填了 |
| 11 | 画幅 / 几何 | 沿用 Quest 的 1920×1440 overlay + 1440×1080 sheet 换算 | 两层都 **1920×1080**；画面 4:3、默认 40°(30–60°)、距离 1 m(0.5–5 m)；overlay 16:9 与画面等高、中间 75% 对齐视频（`quads()`） | **乙**（略优） | 甲不算错，乙更简洁一致 |
| 12 | **画面翻转** | 依赖 `XR_FB_composition_layer_image_layout`，**若运行时忽略 flag 或无该扩展 → 改 `kepyur_jni.cpp` 行序兜底**（因为甲能编 `libkepyur.so`） | 只靠 `layout && flip_image` 传 FB 翻转 flag（Settings 里有"垂直翻转"开关）；复用的 `libkepyur.so` 是预编译的，**没有 CPU 兜底** | **甲** | PICO 官方扩展表把该扩展列在 PICO 4 系列下，大概率生效；但一旦 Pico 运行时"声明了却不吃 flag"，乙就只能重编接收库 |
| 13 | 交换链被拒风险 | 明确写了 fallback：`xrCreateSwapchainAndroidSurfaceKHR` 失败时补 `sampleCount=1` / `format=GL_RGBA8`（或枚举格式） | `ci` 只填 `width/height`（注释：KHR surface swapchain 只用宽高），无 fallback | **甲** | 这是两边共同的第一号未知数（上游只在 Meta 运行时上验过），甲的兜底更周全 |
| 14 | PICO manifest | `pvr.app.type=vr` + `pvr.display.orientation=180` + `com.picovr.intent.category.VR` | `pvr.app.type=vr` + `controller=1` + `org.khronos.openxr.intent.category.IMMERSIVE_HMD`（Khronos 标准类别）+ OpenXR 权限/`<queries>`；**没有** `pvr.display.orientation` 和 PICO 类别 | **未知，乙需真机确认** | 两者都未上机；`IMMERSIVE_HMD` 是否足以让 PICO OS 以 VR 模式拉起，是 01 步第一眼要看的事；甲的 PICO 专有项留作备选 |
| 15 | 刷新率 / 帧节奏 | 复用 `refresh_for`+`RefreshHold`，并**指出 72/90 都整除不了 60 fps → 90 Hz 下是 3:2 节奏**，给 `XR_EXT_frame_synthesis` 备选 | 复用 `refresh_for`+`RefreshHold`；文档没提 cadence 现象 | **甲**（预期管理） | 乙代码正确，只是缺这条"做不到 120Hz 的先天限制"的说明 |
| 16 | 性能 / CPU / 热 | 列了 XR2 Gen1 1+3+4 大小核核对、重线程绑大核、PICO Performance Tuner、热与限频监测、`kp_replay` bench | 代码里有 `XR_EXT_performance_settings` 的 `SUSTAINED_HIGH` 请求 + 默认 20 MS/s + Best（文档未写）；无绑核/Tuner/热/bench | **甲** | 起步策略两边一致（20 MS/s + Best），甲多了"不够时怎么量、怎么调" |
| 17 | 延迟标定 | 提醒 `screen_ms = period/2 + 12.05` 是 Quest 3S 常数要重标，给了粗标法 | 明确"应用内数字≠全链路"，给高速摄影法（光源与镜片画面帧差 ÷ 拍摄帧率 × 1000，记中位数+最大值） | **乙** | 更严谨 |
| 18 | 失败兜底 | 备选路线表（2D 面板 / Web / 手机投屏） | VR 起不来 → 手动装 2D APK（不自动切）；2D 出 OSD 而 VR 黑 → 查 OpenXR 会话与图层；两版都停滞 → 查 USB/供电；计数增长但画面不动 → 查解码/显示 | **乙** | 诊断决策树更可执行 |

---

## 3. 甲比乙多出来的 5 条（建议作为补丁保留）

1. **翻转的 CPU 兜底**：若 Pico 上 `XR_FB_composition_layer_image_layout` 不生效（画面上下颠倒、Settings 开关无效），乙需要重编 `libkepyur.so`——上游 `native/jni/kepyur_jni.cpp` 的 `Renderer::loop()` 里只改一行：`dst_row = rows-1-y`（或 `bits + (rows-1-y)*stride`）。这是乙方案唯一真正丢失的兜底能力，其余都能低成本补。
2. **交换链参数回退**：`xrCreateSwapchainAndroidSurfaceKHR` 在 Pico 上若对 `format=0/sampleCount=0` 校验失败（日志 `surface swapchain failed: -1/-9`），补 `sampleCount=1`、`format=GL_RGBA8` 再试。
3. **PICO manifest 专有项**：若 `IMMERSIVE_HMD` 没能让系统按 VR 应用启动 `PicoActivity`（表现为以 2D 卡片启动 / 无 session），补 `<meta-data android:name="pvr.display.orientation" android:value="180"/>` 和 `<category android:name="com.picovr.intent.category.VR"/>`。
4. **60 fps @ 90 Hz 的节奏预期**：90 Hz 放 60 fps 是 1-2-1-2 的 hold 节奏（轻微 judder），是 Pico 4 面板上限所致；验收时别当 bug；进阶可试 Pico 4 也暴露的 `XR_EXT_frame_synthesis`。
5. **CPU/热/bench 量测清单**：`pico_check.ps1` 看 USB 速度与 CPU 频点表；重线程是否落在大核（`top -H` / `/proc/<pid>/task/*/stat`），必要时 `pthread_setaffinity_np`；PICO 开发者选项的 Performance Tuner 按应用锁 CPU Level；`dumpsys thermalservice`、`scaling_cur_freq` 看限频；`kp_replay` 单核基准。

---

## 4. 乙方案里我会重点留意的 3 个点（不是错误，是验证重点）

1. **翻转单点依赖**：`picture.next = layout && flip_image ? &flip : nullptr`——扩展不存在或 flag 被忽略时画面不可救（只能重编 so，见 §3.1）。
2. **VR 启动类别**：manifest 用的是 Khronos 标准 `IMMERSIVE_HMD` 而非 PICO 专有类别；01 步先看 `adb logcat -s KepyurPico` 里 `xr: session state` 能否到 `3(READY)→4(SYNCED)→5(FOCUSED)`，以及 `xr: layout 1 PICO interaction 1`、`refresh rates offered: 72.00 90.00`。
3. **预编译 so 的 ABI 锁定**：上游若改 `Native` 的 JNI 签名，两个 APK 都得重取官方 so 重编；`build.py` 的 SHA-256 断言会第一时间报错（这是好事，可复现）。

---

## 5. 合成一份执行清单（以乙为基线 + 甲的兜底）

| 顺序 | 做什么 | 用谁的工具 | 不过时按哪条查 |
|---|---|---|---|
| 01 | 不插网卡，装 OpenXR 版，按 Y 看校准图（正圆、边框、TOP↑、双眼） | 乙的 01 步 | 黑屏/未起 VR → §3.3；方向反 → §3.1；先跑 `logcat -s KepyurPico` |
| 02 | 直连 OTG 网卡，看 USB 速率 → Tune 手动选频 → 看画面 | 乙的 02 步 + 甲 `pico_check.ps1`（看 `speed=5000`、`open failed`） | 两版都停滞 → USB/供电；2D 有 OSD、VR 黑 → OpenXR 层 |
| 03 | 换 PD Hub 复测，记录电量趋势、掉速、重连 | 乙的 03 步 | 只 Hub 异常 → 数据口/短线/恢复直连 |
| 04 | 连续看运动画面 20 分钟，记冻结次数与恢复时间 | 乙的 SampleGuard + 甲的热/频点观察 | 导出日志比 `banks/restarts/dropped` 增量 |
| 05 | 性能调优 | 甲的 §3.5/3.6：Performance Tuner 锁 CPU、频点/绑核核对、90 Hz cadence 主观评估、必要时 frame synthesis | — |