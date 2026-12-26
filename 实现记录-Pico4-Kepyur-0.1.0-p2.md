# Pico 4 · Kepyur 0.1.0-pico.2 实现与构建记录

2026-12-25　|　基线：融合方案《融合方案-Pico4-Kepyur-落地与验证.md》（乙实现为基线 + 甲 P0-1/P0-2/P0-3）

本轮把三项 P0 兜底补丁写进了源码，并用原 p1 那套 Windows 工具链（Kotlin 2.1.21 / JDK 17 / SDK 35 / NDK r28c / apksigner）重新编译打包出两个可直接安装的 APK。**尚未上 Pico 4 真机验证**，下面是实现明细、校验结果和验机顺序。

## 1. 交付物

| 文件 | 包名 | 大小 | SHA-256 |
|---|---|---|---|
| `dist\Kepyur-PICO4-OpenXR-0.1.0-p2.apk` | `com.kepyur.pico` | 3,660,712 B | `1372dee3f52bee0fb8626af0dfa643a06182fc48a0abfc216d55adf82650f704` |
| `dist\Kepyur-PICO4-2D-0.1.0-p2.apk` | `com.kepyur.pico.flat` | 3,033,872 B | `2d554bc7f08b98bb5dfa2003a96f8fa4cc9485691d87d792391aa9b5b8d80db1` |

- 两者 `versionCode=102`、`versionName=0.1.0-pico.2`；minSdk 29，targetSdk 35，ARM64。
- 签名证书与 p1 相同（`CN=Kepyur PICO Local Test`，SHA-256 `b62beeb257da96ffea0beb3fd8521323d08311f0bc15e97a1c368607bc961dc4`）→ 可直接 `adb install -r` 覆盖 p1，不用先卸载。
- 源码：`Kepyur-PICO4\`（本次改动的完整工作树，可直接 `pico/build.py` 重建）。
- 自编射频库补丁与说明：`Kepyur-PICO4\pico\patches\kepyur-rowflip.patch`、`pico\patches\README.md`。

## 2. P0 补丁实现明细

| 编号 | 原方案要求 | 实际改动 | 文件 |
|---|---|---|---|
| P0-1 | 清单补 PICO 专有线，与 `IMMERSIVE_HMD` 共存 | `<meta-data android:name="pvr.display.orientation" android:value="180"/>`；launcher intent-filter 加 `<category android:name="com.picovr.intent.category.VR"/>`（保留 `IMMERSIVE_HMD` 与 `org.khronos.openxr.intent.category.IMMERSIVE_HMD` 检查） | `android\app\src\pico\AndroidManifest.xml` |
| P0-2 | swapchain 创建失败自动用显式 format 重试 | `make_surfaces()` 先按 width/height 调 `xrCreateSwapchainAndroidSurfaceKHR`；失败则用 `sampleCount=1, format=GL_RGBA8, faceCount=1, arraySize=1, mipCount=1, usageFlags=COLOR_ATTACHMENT\|SAMPLED` 重试一次，两次失败错误码都进 logcat | `native\pico\xr_screen.cpp`、`xr_screen.hpp` |
| P0-3 | CPU 行翻转兜底（自编库 + 镜像） | 新增 `xr_screen::layout()` 读取 `XR_FB_composition_layer_image_layout` 实际值 → `PicoXr.layout()` JNI（第 5 个导出）→ Kotlin `PicoXr.layout(): Boolean`；`PicoActivity` 在 `onXrSurfaces` 后记录 `layer flip available / NOT available`，`applyView()` 里按 `Prefs.picoFlipCpu` + `cpuFlipWanted()` 走 `Native.setRowFlip(true)`（catch `UnsatisfiedLinkError`）并在 Surface 不可垂直翻转时用 `root.scaleY=-1 + pivotY=H/2` 镜像；Settings → PICO 4 增加「CPU 翻转（兜底）」开关（key `cpu_flip`） | `native\pico\{xr_screen.hpp,xr_screen.cpp,pico_jni.cpp}`、`android\app\src\pico\java\com\kepyur\app\PicoActivity.kt`、`android\app\src\main\java\com\kepyur\app\{Native.kt,Prefs.kt,SettingsScreen.kt}` |
| P0-3 库侧 | 编解码库把整帧倒置后再交 Surface | `pico/patches/kepyur-rowflip.patch`（已对上游 v0.1.0 worktree `git apply --check` 通过）：`g_row_flip` 原子量 + `ANativeWindow_lock` 分支 `flip ? rows-1-y : y` + 导出 `Java_com_kepyur_app_Native_setRowFlip` | 见 `pico\patches\README.md` |

**库的选择（重要）**：p2 主交付 APK **默认仍嵌入官方 v0.1.0 `libkepyur.so`**（SHA-256 锁定不变）。官方库没有 `setRowFlip` 导出，`PicoActivity` 里该调用被 try/catch 包住为安全空操作；`layout()` 为 false 时日志会写 `NOT available` 并提示需要自编库。**注意：在官方库包上打开「CPU 翻转（兜底）」开关不会翻转成功（`flipped=false`，连图层翻转也会被关掉，画面反而倒置），该开关只配合自编库变体使用，stock 包请保持关闭。** 也就是说：**P0-1/P0-2 在 p2 里已经生效，P0-3 只有在装「自编库变体」（或真机上 `XR_FB_composition_layer_image_layout` 直接生效走 L1）时才真正起作用。**

## 3. 构建与校验结果

环境：`KEPYUR_TOOLS=C:\Users\yinyan\Documents\Codex\2026-12-19\new-chat-6\work\tools`，`KEPYUR_OUT=G:\Documents\Codex\projects\pico4fpv\dist`，不设 `KEPYUR_LIB`（stock 库）。在 `Kepyur-PICO4` 目录依次执行：

```
python -X utf8 pico/build.py test   -> OK (64 tests，JUnit 4.13.2，0.053 s)
python -X utf8 pico/build.py vr     -> Kepyur-PICO4-OpenXR-0.1.0-p2.apk  1372dee3…f704
python -X utf8 pico/build.py flat   -> Kepyur-PICO4-2D-0.1.0-p2.apk     2d554bc7…0db1
python -X utf8 pico/verify.py       -> exit 0（下面逐项全绿）
```

`verify.py` 通过项（含本次新增断言）：

- 两个 APK：`signature v2/v3, manifest and ZIP alignment OK`；`API 29 newer class references (guarded)` 仍仅 `WindowInsets` 白名单。
- **P0-1 新断言**：APK 清单里同时存在 `pvr.display.orientation` 与 `com.picovr.intent.category.VR`（`aapt2 dump xmltree` 已复核确实在二进制清单里）。
- **P0-2/P0-3 新导出**：`PicoXr 5 JNI exports verified`（`start / stop / setView / followVideo / layout`，`llvm-nm -D` 复核 `Java_com_kepyur_app_PicoXr_layout` 已在 `libpico_xr.so` 导出）。
- stock 库路径：`Native JNI exports verified (setRowFlip optional on the stock library)`，`libkepyur.so` / `libopenxr_loader.so` / `libpico_xr.so` 的 API 29 强依赖缺失均为 `[]`，`same signer b62beeb2…`。
- `aapt2 dump badging` 复核：`package: name='com.kepyur.pico' versionCode='102' versionName='0.1.0-pico.2'`，`launchable-activity: com.kepyur.app.PicoActivity`。
- 自编库打包分支已冒烟（用官方库当替身、输出到临时目录）：`build.py vr` 打印 `libkepyur.so: self-built -> …` 并成功出包；`verify.py` 如期报 `AssertionError: {'Java_com_kepyur_app_Native_setRowFlip'}` 拦截（因为替身是官方库、确实没有该导出）。临时目录与产物已清理，`dist\` 未受影响。

## 4. 安装与验机顺序（真机）

```powershell
adb devices -l
adb install -r .\dist\Kepyur-PICO4-OpenXR-0.1.0-p2.apk      # 可覆盖 p1，同签名
adb install -r .\dist\Kepyur-PICO4-2D-0.1.0-p2.apk          # 诊断版（包名不同，互不覆盖）
adb shell am start -W -n com.kepyur.pico/com.kepyur.app.PicoActivity
adb logcat -c; adb logcat | Select-String "KepyurPico|kepyur|pico_xr|OpenXR"
```

或双击 `Kepyur-PICO4\pico\windows\Install-OpenXR.cmd`（已更新为自动找 p2 包：先同目录、再 `..\..\..\dist\`）。

验机按《融合方案》§3 的 6 阶段表，重点看这几条日志/现象：

1. **P0-1 是否被系统认**：点「库 → Kepyur PICO」能起来、不是普通 2D 窗口而是头显空间；若仍被当平面窗口，看 logcat 是否有 OpenXR runtime 未绑定/`IMMERSIVE_HMD` 被拒；对照 2D 版确认 USB 链路正常。
2. **P0-2 是否触发**：搜索 `xrCreateSwapchainAndroidSurfaceKHR` 首次失败 + 重试成功两条；若一次成功则说明首次参数已被接受，兜底分支未被走到。
3. **P0-3 走哪层**：进 XR 后看 `PicoXr layout` 与 `layer flip available / NOT available`；先试 Settings → PICO 4 → 垂直翻转（L1，`XR_FB_composition_layer_image_layout`）。若日志 `NOT available` 且画面上下颠倒，再换自编库变体 +「CPU 翻转（兜底）」开关（L2 `setRowFlip`；L3 Surface 镜像）。
4. **接收链路**：确认 Adapter 显示 USB 3，Developer tools → Run test 40 MS/s 和 20 MS/s 各 60 秒，再看 PAL 彩色画面、四角 OSD 与计时。Pico 4 对外供电限 500 mA，Hub 必须先接 PD 电源再插头显；原装线是 USB 2.0，需换 USB 3 线/短 OTG 对照。

## 5. 未完成 / 已知边界

- **P0-3 的「OpenXR-flip」自编库变体未在本机编出**：`libkepyur.so` 依赖上游 Nix + Gradle + MIPS 工具链，Windows 本机工具缓存被裁剪（无完整 NDK/CMake、无 mipsel binutils）。需要时按 `pico\patches\README.md` 在 Linux/WSL2 编出 `libkepyur.so`，回到 Windows 设 `KEPYUR_LIB=<路径>` 重跑 `pico\build.py vr`（`verify.py` 会自动切换到强制校验 `setRowFlip`）。
- **未上真机**：P0-1 新增两条 PICO 专有线是否与 `IMMERSIVE_HMD` 和平共存、P0-2 显式 format 重试是否被当前固件接受、`XR_FB_composition_layer_image_layout` 是否生效，都需按第 4 节实机确认。
- 如果系统升级后签名策略变化：仍用 `local-test.p12` 签的包属于测试证书，换正式发布前需自己管理证书。
- 上游 v0.1.0 的 `libkepyur.so` 官方二进制保持不变；老 p1 包（`C:\Users\yinyan\Documents\Codex\2026-12-19\new-chat-6\outputs\`）仍可回退。

## 6. 复现命令

```powershell
$env:KEPYUR_TOOLS = "C:\Users\yinyan\Documents\Codex\2026-12-19\new-chat-6\work\tools"
$env:KEPYUR_OUT   = "G:\Documents\Codex\projects\pico4fpv\dist"
# 不要设 KEPYUR_LIB -> stock 官方库；设了 -> 打包自编库（需先有 libkepyur.so）
Set-Location "G:\Documents\Codex\projects\pico4fpv\Kepyur-PICO4"
python -X utf8 pico/build.py test
python -X utf8 pico/build.py vr
python -X utf8 pico/build.py flat
python -X utf8 pico/verify.py
```

---

# 7. 0.1.0-pico.3：真机首测与倒立修正（2026-12-26）

首次在真机 PICO 4（型号 A8110 / Phoenix，PICO OS 5.13.7，Android 10，Runtime versionCode 200112252）安装 p2 实测：

- p2 安装成功、OpenXR 会话建立、两层合成 72 Hz（`PxrMetric ... LayerCnt=2`），但画面上下倒立。
- 关键日志（logcat tag `KepyurPico`）：
  - `xr: layout 1 PICO interaction 1` —— 运行时**提供** `XR_FB_composition_layer_image_layout`（与 Khronos OpenXR Inventory 一致）。
  - `xr: picture surface swapchain ok (width/height only)` / `xr: overlay surface swapchain ok (width/height only)` —— P0-2 重试分支未触发。
  - `PICO: overlay and picture attached (layer flip available)` —— p2 默认 `pico_flip=true`，图层已挂 `VERTICAL_FLIP_BIT_FB`。
  - 另一条 `No implementation found for void com.kepyur.app.Native.setRowFlip(boolean)` 是 stock 库缺 `setRowFlip` 的正常提示（`cpuFlipWanted()` 在 `layout=1` 时返回 false，不影响显示）。
- 诊断实验（E-A）：临时把 `picture.next` 恒置 `nullptr`（不挂 FB 翻转位），重编安装后画面与界面全部变正。结论：**PICO 4 的合成器对 Android Surface 图层默认就是正向，挂上 `VERTICAL_FLIP_BIT_FB` 反而倒立**（与 Quest 相反；`pvr.display.orientation=180` 与倒立无关）。

## 7.1 修正内容（0.1.0-pico.3）

| 文件 | 改动 |
|---|---|
| `android/app/src/main/java/com/kepyur/app/Prefs.kt` | `picoFlip` 改存新 key `pico_layer_flip`、默认 `false`（旧 `pico_flip` 存储值不再生效，防止升级后仍倒立）；`picoFlipCpu` 保持默认 `false` |
| `android/app/src/pico/java/com/kepyur/app/PicoActivity.kt` | `cpuFlipWanted() = xrUp && prefs.picoFlipCpu`（独立开关，不再依赖 `layout()`）；`applyView()` 中 `PicoXr.setView(picoFlip && !cpu, …)`，仅当 CPU 翻转真正成功（自编库 `setRowFlip` 返回）才 `root.scaleY=-1`；启动日志打印 `layer flip ext …, layerFlip=…, cpuFlip=…`；`PicoXr.layout()` 注释更新为诊断用途 |
| `android/app/src/main/java/com/kepyur/app/SettingsScreen.kt` | PICO 4 页文案：「垂直翻转」注明 PICO 4 默认关闭、打开反而倒立；「CPU 翻转（兜底）」改为“上面开关无效时打开” |
| `pico/build.py` | `ver="0.1.0-pico.3"`、`tag="0.1.0-p3"`、`vc="103"` |
| `pico/verify.py` | 新增版本号断言 `versionCode='103' versionName='0.1.0-pico.3'` |
| `pico/windows/Install-*.cmd`、`PICO.md` | APK 文件名 p2→p3；操作/排障说明按真机结论更新 |

未改动：`native/pico/xr_screen.cpp` 渲染逻辑（保留 FB 翻转代码路径，供「垂直翻转」开关在其它固件上使用）、`pico/patches/kepyur-rowflip.patch`、官方 `libkepyur.so`。

## 7.2 构建与校验（0.1.0-p3）

- `build.py test` → OK (64 tests)；`build.py vr` / `flat` → 出包；`verify.py` → exit 0（含新版本号断言、P0-1 清单断言、5 个 PicoXr 导出、同签名 `b62beeb2…`）。

| 文件 | 大小 | SHA-256 |
|---|---|---|
| `dist\Kepyur-PICO4-OpenXR-0.1.0-p3.apk`（`com.kepyur.pico`，vc 103） | 3,660,712 B | `d236d79872cec5632938d77c1e744f78780083c8ade5a4b1c00d75ac9ae7a181` |
| `dist\Kepyur-PICO4-2D-0.1.0-p3.apk`（`com.kepyur.pico.flat`，vc 103） | 3,033,872 B | `78648189309aa0fcbc2c3138c8335a2f369e7f46dcfbe5d2553fc737a5055535` |

- 升级说明：p2 包及其 `pico_flip=true` 旧值不再影响 p3（key 已换）；真机上当时装的是诊断实验包（vc 102、同签名），`adb install -r` 装 p3 即可覆盖为正式包（当时头显已断开，尚未代装）。
- p3 预期行为：默认 `layerFlip=false、cpuFlip=false` → 与实验 E-A 相同的显示路径（不挂 FB 翻转位），实测正向。
- 后续仍需真机确认：设置界面文字正向可读、手柄指针点击正常（实验 E-A 已顺带验证界面正向）；再接 USB 网卡验证射频链路（30 帧/雪花告警、USB 3 协商）。
## 8. 0.1.0-pico.4：设置页与显示体验改进

真机反馈（已接通 USB Hub + RTL8812BU 网卡，画面与设置可操作）：① 3–5 m 调距基本无感；② 设置页边界/按钮发虚；③ 画面默认偏小、显得偏 2D。

根因：`quads()` 固定了视角（`w = 2·d·tan(画幅/2)`），距离只把画面等比缩放，且图层在 VIEW 空间；设置界面是 1920×1080 的 VirtualDisplay 贴到约 46.5°×27.5° 的 Quad，被合成器缩小 2–2.8 倍，Android Surface 交换链没有 mipmap，1 px 描边与小字最先发虚。

### 8.1 改动

| 项 | 改动 | 落点 |
|---|---|---|
| UI 放大 1.5× | `W/H` 1920×1080 → 1280×720，`DPI=240` 不变（画布 853×480 dp）；每 dp 像素不变，整体视角尺寸 ×1.5；指针像素坐标、`root.pivotY`、`createVirtualDisplay` 均随 `W/H` 一致 | `android/app/src/pico/.../PicoActivity.kt` |
| overlay 纹理 1280×720 | 新增 `kOvW=1280,kOvH=720`；`make_surfaces()` 的 `make()` 改为按层传宽高（picture 1920×1080、overlay 1280×720）；`frame()` 中 `overlay.subImage.imageRect={{0,0},{kOvW,kOvH}}` | `native/pico/xr_screen.cpp`、`xr_screen.hpp` |
| 默认画幅 45° | `Prefs.pictureDeg` 默认 40→45，新 key `picture_deg_v4`（旧 36°/40° 存储值不沿用） | `main/java/.../Prefs.kt` |
| Distance 高级化 | PICO 版：Picture size 说明改为"主要靠这一项调大小（建议 45°–55°）"；Distance 折叠进「高级 · 距离（一般不用调）」，展开含原因说明；Quest 版不变 | `main/java/.../SettingsScreen.kt` |
| 版本 | `0.1.0-pico.4` / tag `0.1.0-p4` / vc 104；`Install-*.cmd`、`PICO.md` 同步 | `pico/build.py`、`pico/verify.py`、`pico/windows/*`、`PICO.md` |

### 8.2 构建与校验

- `python -X utf8 pico/build.py test vr flat` → 全绿（单测 64 项通过）；`verify.py` → exit 0（版本号断言 vc 104 / 0.1.0-pico.4、同签名 `b62beeb2…`、v2/v3、zipalign OK）。

| 文件 | 大小 | SHA-256 |
|---|---|---|
| `dist\Kepyur-PICO4-OpenXR-0.1.0-p4.apk`（`com.kepyur.pico`，vc 104） | 3,664,808 B | `75ba823176f8d27d996910bcb10ff7f7947184f1707b6f55dfeb12ba8672dbdf` |
| `dist\Kepyur-PICO4-2D-0.1.0-p4.apk`（`com.kepyur.pico.flat`，vc 104） | 3,033,872 B | `b2f2547b8cda7b86fde41c2cd0beff40f86a18da6a54a06c47de9b6123d6f439` |

### 8.3 升级与待真机确认

- 同签名，`adb install -r` 覆盖 p3 即可；`picture_deg_v4` 为新 key，升级后画幅直接是 45°。
- 待真机目视确认：853×480 dp 画布下各页面是否有文字换行拥挤/截断（尤其"Link status"分段按钮行与 PICO 4 页折叠行）；overlay 落到 1280×720 后文字与描边是否变实；「高级 · 距离」展开/收起与滑块拖动是否正常。

## 9. 0.1.0-pico.5：PICO 4 页一屏放下 + 画幅下限 15°

p4 真机反馈：字和边框清晰了；但「高级 · 距离」折叠行在页面底部被截断、点不开/设不了；另发现画幅越小越清晰，希望支持 30° 以下。

原因是 PICO 4 页内容总高约 800 px，超过 853×480 dp 画布下的可视高度约 629 px，折叠行展开后的滑块落在可视区外，又依赖 ScrollView 拖动，手柄指针下不可靠。

### 9.1 改动

| 项 | 改动 | 落点 |
|---|---|---|
| PICO 4 页一屏 | 去掉折叠行，Distance 滑块恢复常驻；两个翻转开关合并一行（`miniToggle` 小标签+Toggle，各 60×48 dp）；副标题缩为「扳机/A 确认 · B 返回 · X 设置 · Y 频道」；说明全部压到 1 行；PICO 版行内边距 12→8 dp、页上下边距 12/16→8/8 dp、滑块条 48→44 dp。整页约 606 px，两行滑块无需滚动 | `SettingsScreen.kt` |
| 画幅 15°–60° | `SIZE_STEPS=45`、`SIZE_MIN=15`、`sizeAt=15+s`、`sizeStep=deg-15`；原生 `set_view` 夹取 `std::clamp(size_deg,15.f,60.f)`；单测更新（SIZE_STEPS 45、sizeAt(0)=15、sizeAt(45)=60、sizeAt(25)=40、sizeStep(40)=25）；默认仍 45°（`picture_deg_v4` key 不变，不覆盖用户现值） | `QuestView.kt`、`native/pico/xr_screen.cpp`、`QuestViewTest.kt` |
| 文案 | Picture size：「画面大小主要看这一项，越小越清晰（15°–60°）。」；Distance：「只缩放和汇聚：1.5 m 内才略感靠近，3–5 m 差不多，不用调。」；翻转：「默认都关即正向（PICO 4 图层翻转打开反而倒立）；CPU 翻转需自编接收库。」 | `SettingsScreen.kt` |
| 版本 | `0.1.0-pico.5` / `0.1.0-p5` / vc 105；`Install-*.cmd`、`PICO.md` 同步 | `pico/build.py`、`pico/verify.py`、`pico/windows/*`、`PICO.md` |

### 9.2 构建与校验

- `build.py test vr flat` 全绿；`verify.py` exit 0（vc 105 / 0.1.0-pico.5、同签名 `b62beeb2…`、v2/v3、zipalign OK）。

| 文件 | 大小 | SHA-256 |
|---|---|---|
| `dist\Kepyur-PICO4-OpenXR-0.1.0-p5.apk`（`com.kepyur.pico`，vc 105） | 3,660,712 B | `f15b084dd5f872d4554028dcb8b974074238a472ab821daf040eeafa85e4c7fe` |
| `dist\Kepyur-PICO4-2D-0.1.0-p5.apk`（`com.kepyur.pico.flat`，vc 105） | 3,033,872 B | `1be8bf76f6bdab46b648760f4e20313029e330ad1983a641cd5bbe97598ba0bf` |

- 已通过 adb 推到真机（2026-12-26 01:22:44，vc 105）。
- 关于"越小越清晰"：画面层固定 1920×1080 纹理、界面层固定 1280×720 纹理，贴到随画幅等比缩放的 Quad 上；画幅越小，纹理角密度越高、占眼缓冲像素越少，合成时采样损失越小，主观越清晰，所以下限放到 15°。进一步可做：把 picture 纹理也降到 960×540 左右（45° 时约 21 px/°，与眼缓冲匹配），大画幅下也能清晰，待用户确认后再做。

## 10. 0.1.0-pico.6：画面层 960×540 + 画幅范围 15°–45°

用户要求：画面层纹理也降到 960×540 左右，视角上限 45° 就够。

### 10.1 改动

| 项 | 改动 | 落点 |
|---|---|---|
| picture 纹理 1920×1080 → 960×540 | `kW/kH` 改为 960×540（overlay 仍 1280×720）；`make_surfaces()` 的 picture 交换链与 `picture.subImage.imageRect` 随之变化。模拟源仅 720×484/720×576，1920×1080 只是放大；45° 下 960 px ≈ 21 px/°，接近眼缓冲密度，采样损失小。接收库 `front_buffer.h` 用 `eglQuerySurface(EGL_WIDTH/HEIGHT)` + `glViewport` 按窗口自身尺寸绘制，自动适配；`calibrate()` 按 `c.width/height` 缩放不受影响 | `native/pico/xr_screen.cpp`、`xr_screen.hpp` |
| 画幅上限 60° → 45° | `SIZE_STEPS=30`、`SIZE_MIN=15`、`sizeAt(s)=15+s`（15–45）、`sizeStep(deg)=deg-15`；原生 `std::clamp(size_deg,15.f,45.f)`；单测更新：SIZE_STEPS 30、sizeAt(0)=15、sizeAt(30)=45、sizeAt(25)=40、sizeStep(40)=25、sizeStep(75)=30；PICO/Quest 文案改 15°–45° | `QuestView.kt`、`native/pico/xr_screen.cpp`、`QuestViewTest.kt`、`SettingsScreen.kt` |
| 版本 | `0.1.0-pico.6` / `0.1.0-p6` / vc 106；`Install-*.cmd`、`PICO.md` 同步 | `pico/build.py`、`pico/verify.py`、`pico/windows/*`、`PICO.md` |

### 10.2 构建与校验

- `build.py test vr flat` 全绿；`verify.py` exit 0（vc 106 / 0.1.0-pico.6、同签名 `b62beeb2…`、v2/v3、zipalign OK）。

| 文件 | 大小 | SHA-256 |
|---|---|---|
| `dist\Kepyur-PICO4-OpenXR-0.1.0-p6.apk`（`com.kepyur.pico`，vc 106） | 3,660,712 B | `e295134efb882d4704c3aff666f1e21703ed7351296f57a50f14a62197e18c89` |
| `dist\Kepyur-PICO4-2D-0.1.0-p6.apk`（`com.kepyur.pico.flat`，vc 106） | 3,033,872 B | `7b28b55600039b051d9d9f9581724b301ea1f60d61e85f8e1258a8dbd36fd9ee` |

- 已 adb 推到真机（2026-12-26 01:28:03，vc 106）。
- 待真机确认：画面层 960×540 下 45° 画幅是否比之前清晰、有无几何变形或偏色（如出现异常可回退 `kW/kH` 到 1920×1080）；画幅滑块上限是否为 45°、下限 15°。

## 11. 0.1.0-pico.7：状态栏下移到画面外 + 画面下移 10° + 自动录像与回放

用户要求：状态信息从画面顶部挪到底部画面外（避免与图传 OSD 重合）；画面整体向下调 10°；收到图像即自动录像、总占用最多 1 GB（超出覆盖最旧），并可在 App 内回放。

### 11.1 改动

| 项 | 改动 | 落点 |
|---|---|---|
| 界面层纹理 1280×720 → 1280×840 | 底部留 120 px 状态带：界面层 16:9 可见区与画面顶部对齐，带子在画面 quad 下方。`kOvW=1280,kOvH=840`；新增 `LayerFit{shift, ovH, ovCy}` 与 `layer_fit(size_deg,distance)`；`hit()` 增加 `cy` 参数。VirtualDisplay 改 1280×840@240dpi（`W=1280,H=840,BAND=120`） | `native/pico/xr_screen.cpp`、`xr_screen.hpp`、`PicoActivity.kt` |
| Readout / Stats 进底部带 | `MainActivity` 新钩子 `bottomBandPx`（PICO=120）与 `readoutPlacement`（PICO 固定 `BOTTOM_LINE`）；band>0 时 `pictureLayer` 内加 `stage`（`bottomMargin=band`）承载 4:3 画面与 overlay，`controls.translationY=-band/2`，Stats 左下角、行高 13 dp（≤6 行放进带内） | `MainActivity.kt`、`PicoActivity.kt` |
| 画面下移 10° | `kTiltDeg=10`，画面 quad 下移 `distance·tan(10°)`，overlay 以 `ovCy = -shift + pic_h/2 - ovH/2` 跟随，射线命中同一偏移 | `native/pico/xr_screen.cpp` |
| 录像管线 | 新增 `PicoVideoPipe`（pico/java）：`SurfaceTexture→GL(OES)→XR picture Surface` + 按需 `→MediaCodec(H.264 960×540, 3 Mbit/s, 60 fps, GOP 1 s)→MediaMuxer`；每 60 s 切一段 `rec-yyyyMMdd-HHmmss.mp4`，写 `files/recordings/`；初始化失败回退旧直连路径；`showStill()` 用 Bitmap 画校准图（960×540） | `pico/java/.../PicoVideoPipe.kt`、`PicoActivity.kt` |
| 1 GB 环形覆盖 | `Recording.kt`（main/java，纯逻辑可单测）：`planDeletions`（按修改时间最旧优先删除直到 现有+预留 ≤ 1 GiB）、`RecordingStore`（list/sort/prune/newFile/delete）、`recFileName/recTimeText/recSizeText`；启动每段前预留 32 MB，停段后再按实际大小修剪一次 | `main/java/.../Recording.kt`、单测 `pico/tests/RecordingTest.kt` |
| 自动录像触发 | `PicoActivity.rendered(fps)` 每 250 ms：`state==RUNNING && videoFps(rs)>0` 即 `startRecord()`，断流 3 s 后 `stopRecord()`；`prefs.autoRecord`（key `auto_record`，默认 true）；底部带右侧显示 `● REC` | `PicoActivity.kt`、`Prefs.kt` |
| App 内回放 | 设置新增「录像」分页（`RecordingsPage`）：自动录像 Toggle、`已保存 N 段 · x MB / 1.0 GB`、每页 5 段带 播放/删除 与 上一页/下一页 的文件行；点播放后用内嵌 `TextureView`(480×270 dp)+`MediaPlayer` 循环回放（播放/暂停、删除、关闭），切页/关设置自动停播 | `main/java/.../RecordingsPage.kt`、`SettingsScreen.kt` |
| 版本 | `0.1.0-pico.7` / `0.1.0-p7` / vc 107；`Install-*.cmd`、`PICO.md` 同步 | `pico/build.py`、`pico/windows/*`、`PICO.md` |

### 11.2 构建、校验与真机

- `python -X utf8 pico/build.py test` → OK (69 tests，含 RecordingTest 5 条)；`vr`、`flat` 构建 exit 0；`python -X utf8 pico/verify.py` exit 0（vc 107 / 0.1.0-pico.7、同签名 `b62beeb2…`、v2/v3、zipalign OK）。

| 文件 | 大小 | SHA-256 |
|---|---|---|
| `dist\Kepyur-PICO4-OpenXR-0.1.0-p7.apk`（`com.kepyur.pico`，vc 107） | 3,681,192 B | `3125fce223768815cdc463ffeee1fd8be79556c63346bb2b147f44616093960` |
| `dist\Kepyur-PICO4-2D-0.1.0-p7.apk`（`com.kepyur.pico.flat`，vc 107） | 3,042,064 B | `91db586d29a9bcd434364d196d8c7675740afb1708a2e5ee235228b0c42411e5` |

- 已 adb 安装到真机（2026-12-26 01:48:46，vc 107）；冷启动日志确认：`PICO pipe: GL ready (960x540, display surface ok)`、`PICO: video pipe active (960x540, recordings in .../files/recordings)`、VirtualDisplay 1280×840/240dpi，进程稳定无 EGL 报错。启动时未接网卡，校准图经 `showStill()` 绘制无报错。
- 待真机确认（需接网卡收到图传）：① 画面落到顶部对齐、底部状态带显示 Readout/Stats 且不压图传 OSD；② 画面整体下移约 10°、射线命中仍准；③ 收到画面后右下出现 `● REC`、`files/recordings/` 生成 mp4 且 60 s 切段；④ 设置 › 录像 能列出并内嵌回放、删除；⑤ 若黑屏或卡顿，看 `kepyur.log` 中 `PICO pipe:` / `PICO rec:` 行，必要时可将 `onXrSurfaces` 回退为直连 `Native.setSurface(picture,false)`（不录像看画面）。

## 12. 0.1.0-pico.8：画面下移改 5° + 非画面页停录 + 回放停在最后一帧

用户反馈：下调 10° 太多，5° 就够；切到设置页等非画面页面时自动停止录像，也不用显示 REC；回放播完不要直接退出，停在最后一帧。

### 12.1 改动

| 项 | 改动 | 落点 |
|---|---|---|
| 画面下移 10° → 5° | `kTiltDeg = 5.f`；`layer_fit` 的 overlay 对齐与 `hit()` 命中偏移沿用同一 `shift = distance·tan(5°)` | `native/pico/xr_screen.cpp`、`xr_screen.hpp` |
| 非画面页停录 + 隐藏 REC | `autoRecord` 增加 `picturePage = settings == null && tune == null && !preview`；非 picturePage 时立即 `stopRecord()` 且 `recTag` 置 GONE；回到画面且 `state==RUNNING && fps>0` 时自动开新段（每次回到画面就是新文件） | `pico/java/.../PicoActivity.kt` |
| 回放播完停在最后一帧 | `MediaPlayer.isLooping=false`，新增 `finished` 标志与 `setOnCompletionListener`：播完不退出、不关闭播放器，画面停在最后一帧，状态栏显示「播放结束」，按钮变「重播」，点击 `seekTo(0)+start()` 从头播放；暂停/继续逻辑保持不变 | `main/java/.../RecordingsPage.kt` |
| 版本 | `0.1.0-pico.8` / `0.1.0-p8` / vc 108；`Install-*.cmd`、`PICO.md` 同步 | `pico/build.py`、`pico/windows/*`、`PICO.md` |

### 12.2 构建、校验与真机

- `build.py test` → OK (69 tests)；`vr`、`flat` exit 0；`verify.py` exit 0（vc 108 / 0.1.0-pico.8、同签名 `b62beeb2…`、v2/v3、zipalign OK）。

| 文件 | 大小 | SHA-256 |
|---|---|---|
| `dist\Kepyur-PICO4-OpenXR-0.1.0-p8.apk`（`com.kepyur.pico`，vc 108） | 3,681,192 B | `0a7d3a2d425356cf38654936ceb0f71a5a5455ea5e1a08021a72d65ea3bbeb1f` |
| `dist\Kepyur-PICO4-2D-0.1.0-p8.apk`（`com.kepyur.pico.flat`，vc 108） | 3,042,064 B | `1bca33bc2828f5ab8a1ff012f07bf7d388d9337bf248c783aa4ac06709c2d821` |

- 已 adb 安装到真机（2026-12-26 02:00:26，vc 108）；冷启动日志：`PICO pipe: GL ready (960x540, display surface ok)`、`PICO: video pipe active`，进程稳定无 FATAL。
- 待真机确认（需接网卡）：① 下移 5° 的位置是否合适；② 收到画面录一段后按 X 打开设置应立即停录、`● REC` 消失、录像页能看到刚生成的段；③ 回放到结尾停在最后一帧、按钮为「重播」、再点从头播。
