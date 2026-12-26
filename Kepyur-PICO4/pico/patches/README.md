# 0.1.0-pico.2 P0 补丁与自编库说明

> 2026-12-26 真机实测（PICO 4 A8110，OS 5.13.7）：App 默认不再挂 `XR_FB_composition_layer_image_layout` 的垂直翻转位（PICO 合成器默认正向，挂上反而倒立）；「CPU 翻转（兜底）」自 0.1.0-pico.3 起是独立开关、默认关闭，只在某版固件图层翻转无效时才需要本目录的自编库。平时无需使用本补丁。

本目录的 `kepyur-rowflip.patch` 是《融合方案-Pico4-Kepyur-落地与验证.md》中 **P0-3（行序兜底）** 的内核侧改动，针对上游 **gilankpam/kepyur v0.1.0**（aa1d4ef9c52c40589cb1e29ce98d954dcafedbb0）的 `libkepyur.so` 源码。

## 补丁内容（3 处）

| 位置 | 改动 | 作用 |
|---|---|---|
| `android/app/src/main/cpp/kepyur_decode.cpp` 顶部 | 加 `std::atomic<bool> g_row_flip{false};` | 运行期可切的整帧行翻转开关（默认关，行为与官方库完全一致） |
| `ANativeWindow_lock` 分支的行拷贝 | 源行号 `flip ? rows - 1 - y : y`（只在 CPU copy 路径生效，零额外拷贝） | 编解码库把整帧上下倒置后再交给 Surface |
| 文件末尾 | 导出 `Java_com_kepyur_app_Native_setRowFlip(JNIEnv*, jclass, jboolean)` | 供 `Native.setRowFlip(Boolean)` 调用（`Native.kt` 已加 `@JvmStatic external fun setRowFlip(on: Boolean)`） |

> 不动 `g_row_flip=false` 时的任何代码路径；不涉及 GPU 路径（`libkepyur.so` 在 Android 上走 `ANativeWindow_lock` 软拷贝路径）。

## 为什么不在 Windows 上编

官方 `libkepyur.so` 是上游用 Nix + Gradle + NDK + MIPS 工具链在 Linux 上构建的（见 `docs/DEVELOPMENT.md` / `shell.nix`，含 `wifi-sdr`/`devourer` 子模块与 MIPS 交叉编译）。Windows 上重编需要 WSL2 或 Linux 机，并准备完整 NDK/CMake 与上游工具链；本机未具备该条件，因此 p2 主交付 APK **默认仍嵌入官方 v0.1.0 `libkepyur.so`**（SHA-256 锁定不变）。

## 如何产出「OpenXR-flip」变体（需要时再做）

在 Linux 或 WSL2（Ubuntu 22.04+，约 20 GB 磁盘）：

```bash
git clone https://github.com/gilankpam/kepyur
cd kepyur
git checkout v0.1.0
git submodule update --init --recursive
git apply /path/to/Kepyur-PICO4/pico/patches/kepyur-rowflip.patch

# 上游的 Nix 开发环境 + phone 口味（Android 构建）
nix-shell --run "scripts/build-android.sh"
# 产物: android/app/build/outputs/apk/phone/debug/app-phone-debug.apk（或 release/）
# 从 APK 里取出 arm64-v8a 的 libkepyur.so：
unzip -p android/app/build/outputs/apk/phone/debug/app-phone-debug.apk lib/arm64-v8a/libkepyur.so > libkepyur.so
# 确认补丁符号已导出：
llvm-nm -D --defined-only libkepyur.so | grep setRowFlip
```

把 `libkepyur.so` 拷回 Windows，然后在 `Kepyur-PICO4` 目录：

```powershell
$env:KEPYUR_TOOLS = "<已有工具目录>"
$env:KEPYUR_LIB   = "D:\path\to\libkepyur.so"     # 设了就跳过官方 APK 提取与 SHA 校验，直接打包此库
$env:KEPYUR_OUT   = "G:\Documents\Codex\projects\pico4fpv\dist"
python -X utf8 pico/build.py vr
python -X utf8 pico/verify.py                      # 此时会强制校验 setRowFlip 导出与 JNI 导出
```

输出仍是 `Kepyur-PICO4-OpenXR-0.1.0-p2.apk`（建议改名加 `-flip` 后缀保存，避免与 stock 库版本混淆）。

## 验证脚本的差异行为

- `KEPYUR_LIB` 未设置（stock 库）：`verify.py` 允许 `libkepyur.so` 缺少 `setRowFlip`，并在日志里提示 `Native JNI exports verified (setRowFlip optional on the stock library)`。
- `KEPYUR_LIB` 设了（自编库）：`verify.py` 断言 `setRowFlip` 必须导出，否则失败（本次已用官方库做替身冒烟验证：build 走 `libkepyur.so: self-built -> ...` 分支成功，verify 如期报 `{'Java_com_kepyur_app_Native_setRowFlip'}` 失败）。