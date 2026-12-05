# 🛡️ NENEXU Mobile AI Guard (v1.3.0 · 港陆通勤三车道物理隔离版)

专为 **Android 手机安全使用 Claude / ChatGPT / Gemini / Grok** 打造的 **单隧道三车道物理隔离配置 + 0.016 秒断线防误触红盾与流量守卫 App**。

---

## 一、核心痛点：为什么绝对不能同时开「第 2 个加速器」或「Tailscale App」？

Android 底层 `VpnService` 有一个内核级铁律：**整台手机同一时刻只有 1 个 `tun0` 虚拟网卡槽位**，不存在两个 VPN 软件同时独立运行的情况：
1. **顶号死循环**：一旦点开第三方加速器或手机端 Tailscale App，系统会强行掐断 Clash Meta 连接；专线守卫在 `0.016s` 内检测到断联弹出红盾并自动反抢重连，引发来回顶号。
2. **极高封号风险**：若强行挂着公共加速器并在里面切节点，Claude / ChatGPT / Gemini 的后台心跳与对话请求会瞬间涌入千人共用的机房 IP 或香港 IP，触发风控封号。

---

## 二、终极解法：同一个 Clash Meta 内建「港陆通勤三车道物理隔离」

利用 **Clash Meta (Mihomo 内核)** 单 `tun0` 多策略组并行能力，在同一个 VPN 隧道内划分 3 条完全物理隔离的车道：

| 独立车道 | 管辖应用与网站 | 走的出口线路 | 回内地频繁切节点会影响 AI 吗？ | 消耗住宅流量吗？ |
|---|---|---|---|---|
| **1. 🔒 AI 纯净住宅铁锁仓** | Claude / ChatGPT / Gemini / Grok 及 OAuth 登录验证链 | **100% 死锁美国纯净静态住宅**（Fail-Closed 熔断设计：绝不含 `DIRECT` 与机房节点） | **0 影响**（与下方车道完全物理隔离） | 仅纯 AI 对话消耗（极省） |
| **2. 🌏 日常出海娱乐仓** | YouTube / Telegram / X / Instagram / Reddit / Play 商店 | 面板首屏一键任选：<br>① 在港/港卡漫游选 `DIRECT`<br>② 回内地连 Wi-Fi 选 `高速日常机 (HY2)` 或 `自建香港/海外节点` | **随便切！** 反复切香港/美国日常节点绝不碰车道 1 的 AI 流量，也不触发红盾报警 | **0 消耗** |
| **3. 🏠 本地与国内直连仓** | 微信 / 抖音 / 淘宝 / 高德 / 12306 / 港陆银行 App | 始终走手机当前本地原生网络（`DIRECT`） | **0 影响**（扫码乘车、收发微信、银行 App 零延迟零风控） | **0 消耗** |

---

## 三、NENEXU 专线守卫 App v1.3.0（解决荣耀 MagicOS / 华为 EMUI 锁后台仍被杀问题）

### 为什么「多任务下拉加锁」在荣耀/华为手机上还会掉后台？
实测荣耀 MagicOS `dumpsys activity exit-info` 表明：多任务卡片加锁仅防止手动点「垃圾桶」清掉卡片；当系统内存吃紧时，荣耀底层 `iAwareF[LowMem](fg-service)` 与 `PowerGenie` 仍会对普通前台服务发送 `SIGKILL (status=9)`，且若「应用启动管理」处于默认的「自动管理」，系统会拦截 `START_STICKY` 自愈重启。

### v1.3.0 四重不死金身架构
1. **内核级断线拦截 (`0.016s`) + 自动重连 (`~0.27s`)**：直接注册 `TRANSPORT_VPN` Binder 回调，VPN 意外断开瞬间弹出全屏防误触红盾物理锁死屏幕点击（防止误点 Claude 发送按钮暴露本地 IP），并在 `120ms` 后自动拉起 Clash Meta 重连。
2. **`system_server` 系统级常驻绑定 (`KeepAliveNotificationService`)**：零隐私读取（`onNotificationPosted` 纯空实现，绝不读取任何通知内容），仅利用系统 `uid 1000` 的 `BIND_AUTO_CREATE | BIND_FOREGROUND_SERVICE` 强绑定将进程优先级抬升至系统级免疫区；即便极端情况进程退出，`system_server` 也会在数秒内自动重绑拉起。
3. **`JobScheduler` 持久化自愈心跳 (`GuardJobService`) + `onTaskRemoved` 秒级闹钟自救**：跨重启持久化守护。
4. **一键直达荣耀/华为「应用启动管理」**：App 内置快捷按钮直跳 `StartupAppControlActivity`，关掉「自动管理」并开启三项允许，配合自动冻结第三方抢槽位加速器后台权限。

---

## 四、目录结构

```text
├── config/
│   └── NENEXU-3Lane-Template.yaml   # 100% 脱敏的三车道物理隔离配置模板（填入你自己的节点即可）
├── vpnguard/
│   ├── AndroidManifest.xml          # NENEXU 专线守卫 v1.3.0 清单（零第三方依赖）
│   ├── build_apk.py                 # 跨平台纯 Android SDK 极速编译签名脚本（无需 Gradle 下载）
│   └── src/com/nenexu/vpnguard/     # 核心守护服务、系统绑定锚点、Job 自愈与流量看板源码
└── scripts/
    └── auto_deploy_android.py       # 供 AI 助手（Claude Code / Codex / Gemini）全自动装机与实证测试脚本
```

---

## 五、一分钟装机指南

### 方式 A：让你的本地 AI（Claude Code / Codex / Cursor / Antigravity）全自动装机（推荐）
1. 手机开启「开发者选项」与「USB 调试」，用数据线连接电脑（弹窗点允许调试）。
2. 准备好你自己的 **美国静态住宅节点**（用于 AI 铁锁仓）和 **日常高速节点**（如 Hysteria2 / VLESS-Reality / WireGuard，用于日常出海仓）。
3. 把仓库地址与节点发给你的本地 AI 助手，它会自动克隆本仓库、填入节点、编译并安装 `NENEXU 专线守卫 v1.3.0`、通过 ADB 授予悬浮窗与 `system_server` 常驻防杀权限、导入 Clash Meta 并完成三车道分流实测！

### 方式 B：纯手机手动三步装机
1. 复制 `config/NENEXU-3Lane-Template.yaml`，将 `proxies:` 下的示例节点替换为你自己的美国静态住宅节点与日常高速节点。
2. 安装 **Clash Meta for Android**（关闭 `设置 -> 网络 -> 允许应用绕过`）并导入该 YAML 启动；关闭 Claude / ChatGPT / Gemini 的手机定位（GPS）权限。
3. 编译安装 `vpnguard` APK，开启「悬浮窗权限」、「通知使用权（系统级常驻防杀绑定）」，并在荣耀/华为「电池 -> 应用启动管理」中将 **Clash Meta** 与 **NENEXU 专线守卫** 设为手动管理（允许自启动 / 关联启动 / 后台活动）。
