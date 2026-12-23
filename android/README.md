# ADHD Shell · Android 原生薄壳原型

小米 Android 原生壳的第一版原型，聚焦产品方案里**原生不可替代的两件事**：
**悬浮窗强提醒** + **锁屏全屏提醒**；其余可见交互仍由 H5（`/app`）承担，随服务端更新。
**范围**：只适配 Xiaomi HyperOS / MIUI（国内、大陆），**个人自用、不上架应用商店**，不做通用 Android / iOS。

> ✅ **本地编译环境已搭建并验证**：2026-12-14 在 macOS arm64 上装好 JDK 17 + Android SDK 35 + Gradle 8.9，
> `./gradlew assembleDebug` 编译通过，`app/build/outputs/apk/debug/app-debug.apk`（约 6.3M）已产出。
> 工具链位置见 `setup-local-env.sh`；编译前先 `source setup-local-env.sh` 注入环境变量。

> ⚠️ **真机适配必读**：小米对「后台弹页面」「后台发本地通知」默认拒绝。自用可在自己手机的系统设置里手动给本应用开这些权限；若当前 HyperOS 版本已无开关或仍被拦，`FullscreenAlarmActivity` 从后台直接拉起会失败（"锁屏不弹"），退路是**通知全屏意图（`USE_FULL_SCREEN_INTENT`）**。提醒兜底用 ntfy，不接小米推送、无需开发者认证。完整调研与自用改造清单见 `../docs/hyperos-adaptation.md`。

## 功能清单（原型）

| 能力 | 实现位置 | 说明 |
| --- | --- | --- |
| 灵动球 + 提醒卡片 | `overlay/OverlayService.kt` | 前台服务常驻灵动球，`TYPE_APPLICATION_OVERLAY`；其它 APP 在前台时仍可见。可拖动、吸边半隐藏，点击回待办。提醒时球旁弹出卡片 |
| 锁屏全屏强提醒 | `reminder/FullscreenAlarmActivity.kt` | 锁屏之上显示、点亮屏幕、响铃+震动、查看待办/推迟/忽略 |
| 精确闹钟 | `reminder/AlarmReceiver.kt` | `setExactAndAllowWhileIdle`，支持推迟10分钟重排 |
| 提醒决策引擎 | `reminder/ReminderEngine.kt` | 专注期顺延、静默期降级、2次未回应静默、强/弱渠道分流 |
| 静默期 | `reminder/QuietHours.kt` | 21:00后 / 10:00前 / 12:00–14:00，与服务端一致 |
| WebSocket 长连接 | `sync/WsClient.kt` | OkHttp WS，心跳+指数退避重连，接收 reminder/task_updated |
| 开机自启恢复 | `reminder/BootReceiver.kt` | 重启后恢复灵动球与长连接 |
| 权限引导 | `permission/PermissionGuideActivity.kt` | 悬浮窗/通知/精确闹钟/电池白名单/小米自启动 |
| JS Bridge | `bridge/WebAppInterface.kt` | H5 调原生：setToken/startFocus/endFocus/scheduleReminder/openPermissionGuide |
| WebView 壳 | `MainActivity.kt` | 加载 `${SERVER_BASE_URL}/app`，外链交系统浏览器 |

## 编译与安装

真机直接安装（不需要 USB 调试）：

```bash
cd android
./build-phone-apk.sh
```

得到 `dist/adhd-helper.apk`。用微信、网盘或数据线拷到小米手机，在文件管理里点开安装。HyperOS 若提示纯净模式拦截，到「设置 → 应用设置 → 纯净模式」关掉，并允许文件管理安装未知应用。

真机安装包默认不写死服务器地址；第一次打开会让你填，例如 `http://域名:8443` 或 `http://IP:8443`。本机打包若要预填，可加 `-PADHD_SERVER_BASE_URL=http://…`。

模拟器调试包仍默认连 `http://10.0.2.2:8000`：

```bash
source setup-local-env.sh
./gradlew assembleDebug
```

签名文件在 `android/keystore/`，只留在本机。以后覆盖安装同一台手机，必须用同一份签名，不要删。

## 小米必开的权限（否则强提醒不工作）

- **悬浮窗**：应用设置 → 悬浮窗 → 允许（授权后显示常驻灵动球）
- **自启动**：应用设置 → 自启动 → 打开（重启后提醒不丢）
- **省电策略**：改为「无限制」或加入电池优化白名单（否则后台被杀）
- **通知**：允许（锁屏提醒依赖）
- **精确闹钟**：允许（保证准时）
- **锁屏显示**：部分 MIUI 版本需在通知设置里额外允许「锁屏显示 / 悬浮通知」

> 原型用 `FOREGROUND_SERVICE_SPECIAL_USE` 类型保活悬浮窗服务；上架 Google Play 需额外声明，自侧载测试无影响。

## 与 H5 的协作契约

H5 侧（`/static/js/native.js`）在浏览器里自动降级为 no-op，可独立调试；在壳里才真正调原生：
- 登录成功 → `NativeBridge.setToken(access_token)`（token 由登录响应体给出，也在 httpOnly Cookie 中，壳会从 Cookie 兜底提取）
- 开始/结束番茄 → `startFocus(min)` / `endFocus()`，原生据此顺延提醒
- 提醒可由服务端 WS 推送直达原生，不经 H5

## 本地编译（已验证可用）

```bash
cd android
source setup-local-env.sh                 # 注入 JAVA_HOME / ANDROID_HOME / PATH
./build-phone-apk.sh                      # 真机：dist/adhd-helper.apk
./gradlew assembleDebug                   # 模拟器：app/build/outputs/apk/debug/app-debug.apk
adb install -r app/build/outputs/apk/debug/app-debug.apk
```

工具链位置（本机）：
- JDK 17：`~/.adhd-tools/jdk-17/Contents/Home`（Temurin，tar 解压，绕开 brew sandbox 问题）
- Gradle 8.9：`~/.adhd-tools/gradle-8.9`
- Android SDK：`~/Library/Android/sdk`（platform 35 + build-tools 35.0.0 + platform-tools + emulator + arm64 镜像）

> 模拟器仅用于"能装能启动"自检；锁屏亮屏响铃、悬浮窗覆盖、厂商权限开关必须用**真机**验证。

## 验证状态

- ✅ `./gradlew assembleDebug` **编译通过**（BUILD SUCCESSFUL，35 tasks），仅有若干 deprecated API 警告（不影响运行）
- ✅ APK 产出：`app-debug.apk`（6.3M），含 `USE_FULL_SCREEN_INTENT` 等权限
- ✅ 全部 XML well-formed；`R.*` 引用与定义一致；H5 JS 语法检查通过
- ⏳ 需在真机验证悬浮窗显示、锁屏亮屏响铃、后台弹页面开关、WS/ntfy 推送触达

## 后续（非本原型范围）

- 后台专注计时放原生服务并上报服务端（当前计时仍在 H5，`startFocus` 只标记专注窗口）
- **ntfy 兜底接入**（P0）：自托管 ntfy，进程被杀后经系统通知唤醒；无额度/无审核/无需认证
- 锁屏全屏提醒真机验证：先试后台直接拉起，被拦则改通知全屏意图（P0）
- 权限引导强化：做成"自用手动授权清单"给 HyperOS 精确路径（P0）
- **MiPush 接入**（按需）：仅当 ntfy 送达不可靠时升级，届时需开发者认证 + channel/模板，详见 `../docs/hyperos-adaptation.md`
- 小米超级岛跳过；小部件「今日一件事」P2 可选；网页秒开引擎需审核、自用不接，WebView 保底
- 灵动球小动物皮肤、静默期/工作时段的可视化配置
