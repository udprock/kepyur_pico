# Kepyur PICO 4 · 0.1.0-pico.8
2026-12-26　|　ARM64　|　Android 10 起　|　非官方实验版

本移植基于 [Kepyur v0.1.0](https://github.com/gilankpam/kepyur/releases/tag/v0.1.0)。用于地面调试、显示校准和观飞。已在 PICO 4（A8110，OS 5.13.7）实测进入 OpenXR 会话、两层成功合成（72 Hz、LayerCnt=2），显示方向正向；USB Hub + RTL8812BU 网卡接收模拟图传并显示已跑通。请保留独立的模拟接收设备，不要把实验版本作为唯一飞行视野。

## 相对 0.1.0-pico.7 的变更（下移改 5° + 非画面页停录 + 回放停在最后一帧）

| 改动 | 说明 | 落点 |
|---|---|---|
| 画面下移 10° → 5° | `kTiltDeg=5`；overlay 顶部对齐与射线命中偏移仍由 `layer_fit` 随距离自动换算 | `native/pico/xr_screen.cpp`、`xr_screen.hpp` |
| 非画面页停止录像并隐藏 REC | `PicoActivity.autoRecord` 增加 `picturePage = settings == null && tune == null && !preview`：打开设置页、调频页、测试画面（以及任何非画面状态）立即 `stopRecord()` 并隐藏 `● REC`；回到画面且仍在接收时自动开新的一段 | `PicoActivity.kt` |
| 回放结束停在最后一帧 | `RecordingsPage` 的 `MediaPlayer` 不再循环：`setOnCompletionListener` 置 `finished=true`，停在最后一帧并显示「播放结束」，按钮变「重播」，按一下 `seekTo(0)` 从头再播；不自动退出、不关闭播放器 | `RecordingsPage.kt` |
| 版本号 | `versionCode=108`、`versionName=0.1.0-pico.8`；`Install-*.cmd` 指向 p8 | `pico/build.py`、`pico/verify.py`、`pico/windows/*` |

## 相对 0.1.0-pico.6 的变更（状态栏下移 + 画面下移 10° + 自动录像与回放）

| 改动 | 说明 | 落点 |
|---|---|---|
| 状态信息搬到画面下方（界面层 1280×840） | overlay 交换链 1280×720 → 1280×840，底部多出 120 px 状态带：界面层 16:9 区域仍在画面之上，状态带位于画面 quad 下方，不与模拟图传自己的 OSD 重叠。`MainActivity` 新增 `bottomBandPx` / `readoutPlacement` 钩子：band>0 时画面区加 `bottomMargin=band`，Readout 走 `BOTTOM_LINE`，Stats 放左下角（行高缩到 13 dp，最多 6 行放进带内），Controls 居中于画面；命中测试 `hit()` 支持 overlay 的垂直中心偏移。VirtualDisplay 同步改为 1280×840@240dpi | `native/pico/xr_screen.cpp`（`kOvW/kOvH`、`layer_fit`、`hit(cy)`）、`xr_screen.hpp`、`PicoActivity.kt`（`H=840`、`BAND`、`bottomBandPx`、`readoutPlacement`）、`MainActivity.kt` |
| 画面整体下移 10° | 画面层 quad 的 y 位置下移 `distance·tan(10°)`（`kTiltDeg=10`），overlay 顶部与画面顶部对齐、随距离一起换算（`layer_fit`），射线命中用同一偏移 | `native/pico/xr_screen.cpp` |
| 收到图像自动录像 + 1 GB 环形覆盖 | 接收库不再直接画 XR 画面层，而是画进 `PicoVideoPipe` 的 `SurfaceTexture`；GL 线程每帧用 OES 贴图画到 XR picture 画面层（960×540）并同时喂给 `MediaCodec`（H.264 3 Mbit/s、60 fps、GOP 1 s）→ `MediaMuxer` 写 `Android/data/com.kepyur.pico/files/recordings/rec-yyyyMMdd-HHmmss.mp4`，每 60 s 切一段。自动录像由 `videoFps(rs)>0`（锁定且有帧率）触发，断 3 s 后停止；`RecordingStore` 保证目录总大小 ≤ 1 GiB，超出先删最旧文件（纯逻辑 `planDeletions` 有单测）。录像只含画面，不含界面；状态带右下角显示 `● REC`。若 GL 管道初始化失败自动回退为旧的直连 `Native.setSurface(picture)`（不录像但能看画面）；校准测试图改画成 960×540 Bitmap 经 GL 贴上去 | `pico/java/.../PicoVideoPipe.kt`、`main/java/.../Recording.kt`、`Prefs.kt`（`auto_record`）、`PicoActivity.kt`（`onXrSurfaces`/`rendered`/`autoRecord`/`onDestroy`） |
| App 内回放 | 设置新增「录像」分页：自动录像开关、已保存段数与总占用（x / 1.0 GB）、每页 5 段的文件列表（时间、大小、播放、删除）、上一页/下一页；点播放后用内嵌 `TextureView` + `MediaPlayer` 循环回放（播放/暂停/删除/关闭），离开分页自动停播 | `main/java/.../RecordingsPage.kt`、`SettingsScreen.kt` |
| 版本号 | `versionCode=107`、`versionName=0.1.0-pico.7`；`Install-*.cmd` 指向 p7 | `pico/build.py`、`pico/verify.py`、`pico/windows/*` |

## 相对 0.1.0-pico.5 的变更（画面层 960×540 + 画幅上限 45°）

| 改动 | 说明 | 落点 |
|---|---|---|
| 画面层(picture)纹理 1920×1080 → 960×540 | 模拟源只有 720×484(NTSC)/720×576(PAL)，1920×1080 只是放大；45° 画幅下 960 px 约 21 px/°，与眼缓冲密度接近，不再被合成器缩小 2–3 倍，大画幅也清晰。接收库按窗口自身尺寸绘制（`front_buffer.h` 用 `eglQuerySurface` + glViewport），自动跟随新尺寸；校准图 `calibrate()` 按 `c.width/c.height` 缩放，不变形 | `native/pico/xr_screen.cpp`（`kW/kH`）、`xr_screen.hpp` |
| 画幅上限 60° → 45° | `SIZE_STEPS=30`、`sizeAt(s)=15+s`（15°–45°）、`sizeStep(deg)=deg-15`；原生 `set_view` 夹取 `std::clamp(size_deg,15.f,45.f)`；单测断言同步（15/45/40→25） | `QuestView.kt`、`native/pico/xr_screen.cpp`、`QuestViewTest.kt`、`SettingsScreen.kt` 文案 |
| 版本号 | `versionCode=106`、`versionName=0.1.0-pico.6`；`Install-*.cmd` 指向 p6 | `pico/build.py`、`pico/verify.py`、`pico/windows/*` |

## 相对 0.1.0-pico.4 的变更（PICO 4 页重排 + 更小画幅）

真机反馈：p4 字和边框清晰了，但「高级 · 距离」折叠行在底部被截断、无法设置；画幅越小画面越清晰，想要 30° 以下。

| 改动 | 说明 | 落点 |
|---|---|---|
| PICO 4 页一屏放下 | 去掉折叠行，**Distance 滑块重新常驻可见**；「垂直翻转」「CPU 翻转」两个开关合并进一行（小标签 + 开关）；PICO 页副标题、各说明缩为一行，行内边距 12→8 dp、页面上下边距收窄、滑块条高 48→44 dp。整页约 606 px < 629 px 可视高度，两行滑块不用滚动即可操作（ScrollView 仍保留兜底） | `main/java/.../SettingsScreen.kt` |
| Picture size 范围扩到 15°–60° | 滑块步数 30→45，`sizeAt(s)=15+s`、`sizeStep(deg)=deg-15`；原生 `set_view` 夹取下限 30→15。15° 时画面纹理密度更高、占眼缓冲像素更少，比 30° 更清晰；默认仍 45° | `main/java/.../QuestView.kt`、`native/pico/xr_screen.cpp`、单测 `QuestViewTest.kt` |
| Distance 文案 | 「只缩放和汇聚：1.5 m 内才略感靠近，3–5 m 差不多，不用调。」；Picture size 文案「画面大小主要看这一项，越小越清晰（15°–60°）。」 | `SettingsScreen.kt` |
| 版本号 | `versionCode=105`、`versionName=0.1.0-pico.5` | `pico/build.py`、`pico/verify.py` |

## 0.1.0-pico.4 的变更（设置页与显示体验）

针对真机反馈的三点：设置界面文字/按钮发虚、3–5 m 调距无感、默认画幅偏小。

| 改动 | 说明 | 落点 |
|---|---|---|
| 设置 UI 放大 1.5 倍 | UI 的 VirtualDisplay 从 1920×1080 改为 1280×720，DPI 保持 240（画布 853×480 dp）。每 dp 像素数不变，字号与 1 px 描边像素大小不变，但整体在视野里变大 1.5 倍；指针坐标与 `root.pivotY` 仍按 `W/H` 走，自动一致 | `android/app/src/pico/.../PicoActivity.kt` |
| 界面层纹理降为 1280×720 | 画面(picture)交换链仍为 1920×1080；界面(overlay)交换链单独建 1280×720，`overlay.subImage.imageRect` 同步改为 `kOvW×kOvH`。在约 33.75° 高的界面 Quad 上纹理密度约 21 px/°，不再被合成器缩小 2.8 倍，文字和描边明显变实 | `native/pico/xr_screen.cpp`（`kOvW/kOvH`、`make_surfaces()`、`frame()`） |
| 默认画幅 45° | `Prefs.pictureDeg` 默认 40→45，并改用新 key `picture_deg_v4`（旧的 36°/40° 存储值不再沿用，升级后直接是新默认；之后自己拖动会保存） | `main/java/.../Prefs.kt` |
| 「Distance」收进高级项并说明 | PICO 4 页面保留「Picture size」并注明它是主要大小开关；「Distance」折叠到「高级 · 距离（一般不用调）」，展开后给出说明：视角由画幅决定，距离只等比缩放并改变双眼汇聚，1.5 m 以内才略有靠近感，3–5 m 看起来差不多。Quest 版保留原 Distance 滑块 | `main/java/.../SettingsScreen.kt` |
| 版本号 | `versionCode=104`、`versionName=0.1.0-pico.4` | `pico/build.py`、`pico/verify.py` |

## 相对 0.1.0-pico.2 的变更（真机实测修正）

真机日志：`xr: layout 1 PICO interaction 1`、`layer flip available`、`picture/overlay surface swapchain ok (width/height only)`——PICO 4 提供 `XR_FB_composition_layer_image_layout` 扩展，但给图层挂上 `VERTICAL_FLIP_BIT_FB` 后画面反而上下倒立；关掉翻转位后图和界面均正向。

| 改动 | 说明 | 落点 |
|---|---|---|
| 图层翻转默认关闭（PICO） | `Prefs.picoFlip` 默认 `false`，并改用新 key `pico_layer_flip`（旧 `pico_flip` 存储值不再生效，避免升级后仍倒立） | `main/java/.../Prefs.kt` |
| 「CPU 翻转（兜底）」改为独立开关 | `cpuFlipWanted() = xrUp && picoFlipCpu`，不再依赖 `layout()` 是否存在；打开后关闭图层翻转，由自编库 `setRowFlip` 倒行 + 界面 `scaleY=-1` 镜像（官方库下仅写日志） | `PicoActivity.kt` |
| 启动日志补全状态 | `PICO: overlay and picture attached (layer flip ext …, layerFlip=…, cpuFlip=…)` | `PicoActivity.kt` |
| 设置页文案更新 | 「垂直翻转」注明 PICO 4 默认关闭、打开反而倒立；「CPU 翻转（兜底）」注明仅自编库有效 | `SettingsScreen.kt` |
| 版本号 | `versionCode=103`、`versionName=0.1.0-pico.3`，`build.py`/`verify.py` 增加版本号断言 | `pico/build.py`、`pico/verify.py` |

## 0.1.0-pico.2 的变更（融合方案 P0 兜底补丁，保留）

| 编号 | 改动 | 落点 |
|---|---|---|
| P0-1 | 清单补 PICO 专有线：`pvr.display.orientation=180`、`com.picovr.intent.category.VR`（与 `IMMERSIVE_HMD` 共存） | `android/app/src/pico/AndroidManifest.xml` |
| P0-2 | `xrCreateSwapchainAndroidSurfaceKHR` 首次调用失败时，用显式 format（`GL_RGBA8`/单采样/单层/单 mip/`COLOR_ATTACHMENT\|SAMPLED`）重试一次，并把两次错误日志都打出来（真机首次即成功，重试未触发） | `native/pico/xr_screen.cpp` `make_surfaces()` |
| P0-3 | 行序兜底：`PicoXr.layout()` 查询 `XR_FB_composition_layer_image_layout`；「CPU 翻转（兜底）」走自编 `libkepyur.so`（`setRowFlip`）+ Surface 镜像。当前包默认嵌官方库，官方库下该开关只写日志不翻转 | `native/pico/{xr_screen.*,pico_jni.cpp}`、`main/java/.../{Native,Prefs,SettingsScreen}.kt`、`PicoActivity.kt`、`pico/patches/kepyur-rowflip.patch` |

另：签名与 p1/p2 相同，可直接 `adb install -r` 覆盖升级。

## 首次安装

| 文件 | 用途 | 应用包名 |
|---|---|---|
| Kepyur-PICO4-OpenXR-0.1.0-p6.apk | 主版本。PICO 4 头部跟随画面、手柄操作和接收 | com.kepyur.pico |
| Kepyur-PICO4-2D-0.1.0-p6.apk | 排查用。普通 Android 横屏窗口，无 OpenXR 依赖 | com.kepyur.pico.flat |

两个版本使用同一个本地测试证书，包名不同，可与官方版本共存。配置各自保存，一次只打开一个接收应用。若安装多个版本，首次插网卡时建议先不勾选默认打开，以便切换测试。

1. PICO 4 接入电脑，先不要插网卡。在头显设置中连续点击软件版本号，显示开发者选项后开启 USB 调试，允许电脑连接。PICO 官方从 OS 5.9.0 起支持 Khronos Android Loader。此版本还要有 XR_KHR_android_surface_swapchain，建议使用支持该扩展的较新稳定固件。
2. Windows 解压安装包，双击 Install-OpenXR.cmd。脚本只安装主版本，找不到 ADB 时可下载 [Platform-Tools](https://developer.android.com/tools/releases/platform-tools)，把解压后的 platform-tools 文件夹放在安装脚本旁。也可自行把 APK 复制进头显，若系统允许，直接在文件管理器中安装。
3. 在应用库找到 Kepyur PICO。若没有网卡，看到等待接收网卡的提示即说明已进入菜单。按左手 Y 看标有 TEST 的圆形校准图，确认双眼看到同一张图、圆形正常、TOP 在上、边框完整。再按 Y 返回。这个测试只验证显示层，不能验证射频接收。
4. 若 OpenXR 启动失败或黑屏，先退出主版本，用 Install-2D.cmd 安装诊断版。诊断版使用系统指针点击，不提供 Y 键校准图。先验证普通窗口和 USB，再定位运行时或图层问题。

手动安装命令如下。在解压目录运行，前提是 adb 在 PATH。

```powershell
adb devices -l
adb install -r .\Kepyur-PICO4-OpenXR-0.1.0-p6.apk
adb shell am start -W -n com.kepyur.pico/com.kepyur.app.PicoActivity
```

## 操作

| 操作 | 功能 |
|---|---|
| 右手柄指向窗口 | 移动光标 |
| 右摇杆 | 移动光标，最后一次拨动后 2.5 秒内优先于指向 |
| 右扳机或 A | 点击，按住并移动可拖动滑块或滚动列表 |
| B | 关闭设置、返回频道列表或切换面板 |
| 左 X | 打开或关闭设置 |
| 左 Y | 正常接收时打开频道面板。未接网卡的等待页切换校准画面 |
| Settings → PICO 4 | 调画幅、距离、垂直方向和统计信息。「垂直翻转」PICO 4 默认关闭（实测默认即正向，打开反而倒立）；「CPU 翻转（兜底）」仅在图层翻转无效时用，需自编库（见 `pico/patches/README.md`） |

初始水平视角 40°，可调 30°–60°，距离 0.5–5 m。视频保持 4∶3，单目摄像头不会产生真实立体深度。使用黑底，无透视或手势依赖。控件大部分沿用上游的英文，新增提示有中文。刷新率按照 OpenXR 实际提供的档位请求，无法调节时沿用系统设置。

## 验证接收及外部供电

1. 断开电脑。网卡接到 5 Gbps USB-A 数据口，Hub 上行 USB-C 插到头显。若使用 PD 扩展坞，先接匹配的 PD 电源，再接头显和网卡。PD 充电和 USB 主机模式由硬件、系统协商，软件不能强制开启。先用 USB 3 短 OTG 直连作为对照。
2. 支持 Archer T3U（2357:012d）、T4U v3（2357:0115）、T3U Plus（2357:0138）。通用 0bda:b812 仍属待验证。允许 USB 访问。切换 USB 3 重新枚举时可能二次授权。
3. 在 Settings → About 查看 Adapter 显示 USB 3，展开 Developer tools，点击 Run test。40 MS/s 和 20 MS/s 各 60 秒。测试暂停视频，结束后页面列出两段统计。gaps 是该段采样序列缺口，restarts 和 dropped 可能是会话累计计数，要结合日志看增量。不要把两段的累计值相加。
4. 建议 20 MS/s 时无持续掉块、重启。主版本首次默认 Best、20 MS/s、低延迟开、颜色滤波关。若 40 MS/s 不稳，关掉 Analog at 40 MS/s，使用 Tune 选发射机的准确频率。自动扫描仍会短暂使用 40 MS/s。USB 2 无法满足正常观看带宽。
5. 地面测试拆下桨叶，VTX 先装好天线再上电，保持散热。检查 PAL 彩色画面、四角 OSD 和计时。异常时关闭 Low latency，对照 2D 版。试验期间更换供电或插拔前应先停止观看。独立检查头显是否充电、网卡是否保持 USB 3。
6. 观看时每约 250 ms 检查一次采样计数，持续约 500 ms 不变会显示红色告警和雪花。该检测不能覆盖所有显示冻结。建议连续检查运动画面 20 分钟，验证断流及恢复。应用里的 ms 不等于摄像头到眼睛的完整延迟。

## 日志和已知边界

拔掉网卡，重新连接同一台电脑。双击 Collect-Logs.cmd 拉取应用日志及带有接收器、OpenXR 标签的系统日志。日志留在本机，请检查后再分享。也可手动执行以下命令。

```powershell
adb pull /sdcard/Android/data/com.kepyur.pico/files/kepyur.log .\pico-receiver.log
adb pull /sdcard/Android/data/com.kepyur.pico.flat/files/kepyur.log .\flat-receiver.log
adb logcat -d -s KepyurPico:V kepyur:V OpenXR-Loader:V > .\pico-xr.log
```

- 找不到网卡时先核对 VID/PID、USB 权限和线材。若重复出现 USB 2，尝试不用 Hub。供电增加不会提高 USB 2 的带宽。
- 仅 VR 版失败时检查系统版本和 pico-xr.log 中的 loader、surface swapchain、session 状态。运行时缺少 Android Surface 交换链时该版本不会启动。未实现另一套 GLES 纹理回退渲染器，可用独立 2D APK。
- 如果上下颠倒，按三级顺序排查：① X → PICO 4 →「垂直翻转」（L1，图层翻转位）。**PICO 4（OS 5.13.7）上默认就是正向的，这个开关平时应保持关闭，打开反而倒立**；只有在某版固件默认倒立时才打开。② 开关无效（运行时忽略该位）时，装自编库变体后打开「CPU 翻转（兜底）」（L2：`setRowFlip` 视频倒行 + 界面 `scaleY=-1` 镜像，需 `pico/patches/kepyur-rowflip.patch`）。③ 仍不行则查 logcat 里的 `PICO: overlay and picture attached (layer flip ext …, layerFlip=…, cpuFlip=…)` 与 `kepyur.log`。若控制器当前仅支持简单交互配置，优先用右手瞄准和扳机。系统对虚拟显示透明度、按键映射和 USB 权限弹窗的行为仍需实测。

## 源码与复现

源码包解压后，进入 Kepyur-PICO4 目录。Windows x64、Python 3.11 或更新版本。建议使用短路径。首次下载前阅读 Android SDK/NDK、JDK 等各自许可。构建脚本不会修改全局环境。工具约需下载 1.2 GB，并预留至少 5 GB 磁盘空间。

```powershell
python -X utf8 pico/bootstrap.py
python -X utf8 pico/build.py
python -X utf8 pico/verify.py
```

- 默认使用项目同级 work/tools 和 outputs。bootstrap.py 下载依赖并按 dependencies.json 校验 SHA-256。可以把已下载的同名文件放进 work/tools 后再运行。如用已有工具目录，设置 KEPYUR_TOOLS。输出目录可用 KEPYUR_OUT 修改。
- 构建参数 vr、flat、test 可分开执行。Windows 构建用 Kotlin 2.1.21、JDK 17、Android SDK 35、NDK r28c、Khronos Loader 1.1.63，直接编译打包。此分支的 PICO 入口是 pico/build.py，原项目 Gradle 默认任务仍然面向 phone 和 quest。
- 使用本地生成的测试密钥，私钥和密码只保存在构建机 work 目录，未打包。重新编译的新签名无法覆盖本次签名，若需要替换先保留需要的数据。自有发布版本请自行管理证书。
- android/app/src/pico 为头显入口、校准和交互，native/pico 为新编译的 ARM64 OpenXR 图层和手柄代码。android/app/src/main 中加入 API 29 防护、USB 状态告警和测试结果。编译时用 PICO 控制器配置，保留通用简单控制器兼容路径。
- 预编译射频库 libkepyur.so 直接从 SHA-256 已固定的官方 Android 版 APK 提取，没有修改（0.1.0-pico.3 默认仍如此）。若要用到 P0-3 的 CPU 行翻转，需要按 `pico/patches/README.md` 在 Linux/WSL 用上游工具链给 v0.1.0 打 `pico/patches/kepyur-rowflip.patch` 编出 `libkepyur.so`，再设 `KEPYUR_LIB=<路径>` 重跑 `pico/build.py vr`；`verify.py` 会强制校验 `setRowFlip` 导出。
- 基线 gilankpam/kepyur aa1d4ef9c52c40589cb1e29ce98d954dcafedbb0，libusb 15a7ebb4d426c5ce196684347d2b7cafad862626，wifi-sdr a79f7010d1dcbfcae50a0ea06d918a926a5d96a5，devourer aa669e87aee57629516e8daf8a09a2035e2151e2。参见 LICENSE、THIRD_PARTY_NOTICES.md、pico/NOTICE.txt。

