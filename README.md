# 🛡️ NENEXU Mobile AI Guard (v1.4.0 · 港陆通勤三车道隔离 + 全品牌机型自适应保活版)

专为 **Android 手机安全使用 Claude / ChatGPT / Gemini / Grok** 打造的 **单隧道三车道物理隔离配置 + 0.016 秒断线防误触红盾 + 全品牌自适应后台保活向导 App**。

## 一、核心红线：为什么绝对不能同时开「Tailscale App（含 Exit Node）」或「第三方加速器」？

Android 底层 `VpnService` 有一个铁律：**整台手机同一时刻只有 1 个 `tun0` 虚拟网卡槽位**，绝对不存在两个 VPN 软件井水不犯河水、同时运行的情况：
1. **手机开 Tailscale App（无论开不开 Exit Node）= 当场踢断 Clash Meta**：只要在手机上打开 Tailscale 客户端开关，安卓系统会瞬间强行断开 Clash Meta 的 `tun0` 隧道。
2. **手机开 Tailscale Exit Node = AI 流量全部走错出口（极高封号风险）**：若你暂停红盾、在手机上开启 Tailscale Exit Node（如香港或国内节点），你手机上 Claude / ChatGPT / Gemini 的所有对话与后台心跳请求都会瞬间涌入该 Exit Node 的 IP，之前做好的美国住宅 IP 隔离会**100% 失效**，极易触发 Claude 封号！
3. **正确姿势（免 Tailscale App 接入同一隧道）**：手机上保持 Tailscale App 关闭；把你原本做 Exit Node 的那台香港/海外服务器开一个轻量 `Hysteria2` / `VLESS-Reality` / `WireGuard` 节点，填进 Clash Meta 的 **第 2 车道「🌏 日常出海娱乐仓」**。这样既能走香港服务器刷无广告 YouTube / TG，又和第 1 车道的美国住宅 AI 流量 100% 物理隔离！

## 二、港陆通勤三车道物理隔离架构

| 独立车道 | 管辖应用与网站 | 走的出口线路 | 回内地频繁切节点会影响 AI 吗？ | 消耗住宅流量吗？ |
|---|---|---|---|---|
| **1. 🔒 AI 纯净住宅铁锁仓** | Claude / ChatGPT / Gemini / Grok 及 OAuth 登录验证链 | **100% 死锁美国纯净静态住宅**（Fail-Closed 熔断设计：绝不含 `DIRECT` 与机房节点） | **0 影响**（与下方车道完全物理隔离） | 仅纯 AI 对话消耗 |
| **2. 🌏 日常出海娱乐仓** | YouTube / Telegram（含原生 DC IP 段）/ X / IG / Reddit / Play 商店 | 首屏一键任选：① 在港/港卡漫游选 `DIRECT`；② 回内地连 Wi-Fi 选 `高速日常机` 或 `自建香港服务器` | **随便切！** 绝不碰车道 1 的 AI 流量，也不触发红盾报警 | **0 消耗** |
| **3. 🏠 本地与国内直连仓** | 微信 / 抖音 / 淘宝 / 高德 / 12306 / 港陆银行 App | 始终走手机当前本地原生网络（`DIRECT`） | **0 影响**（扫码乘车、银行 App 零延迟零风控） | **0 消耗** |

## 三、v1.4.0 全品牌机型自适应防杀后台矩阵

不同国产与海外安卓系统的杀后台入口完全不同。**NENEXU 专线守卫 v1.4.0** 除了在系统底层挂载 `system_server` (`CR FGS`) 常驻绑定与 `JobScheduler` 持久化自愈心跳外，还会在启动时自动识别手机品牌（`Build.MANUFACTURER` / `Build.BRAND`），动态展示对应机型的图文指引并一键直跳对应隐藏设置页：

| 手机品牌与系统 | 自动识别跳转目标 | 必做手动开关（对『专线守卫』与『Clash Meta』均执行） |
|---|---|---|
| **荣耀 MagicOS** | `StartupAppControlActivity`（应用启动管理） | 关掉【自动管理】，勾选【允许自启动 + 允许关联启动 + 允许后台活动】+ 多任务下拉加锁 |
| **华为 HarmonyOS / EMUI** | `StartupNormalAppListActivity`（应用启动管理） | 关掉【自动管理】，勾选全部 3 项允许 + 多任务下拉加锁 |
| **真我 / OPPO / 一加 ColorOS** | `PowerControlActivity` / 耗电管理 | 开启【允许完全后台行为】+【允许应用自启动】+ 多任务右上角『⋮』锁定 |
| **小米 / 红米 HyperOS / MIUI** | `OP_AUTO_START`（自启动管理） | 开启【后台自启动】+ 省电策略设为【无限制】+ 多任务长按加锁 |
| **vivo / iQOO OriginOS** | `BgStartUpManagerActivity` | 开启【自启动 + 关联启动】+ 后台耗电设为【允许后台高耗电】+ 多任务加锁 |
| **三星 One UI / 原生 Android** | 应用电池详情页 | 电池设为【不受限制 (Unrestricted)】+ 多任务保持打开 |

## 四、快速装机指南

1. 克隆本仓库：`git clone https://github.com/super-JM-lab/nenexu-mobile-ai-guard.git`
2. 复制 `config/NENEXU-3Lane-Template.yaml` 为本地私有配置，填入你自己的美国静态住宅节点与日常高速节点。
3. 运行 `python vpnguard/build_apk.py` 编译 `v1.4.0` APK（脚本已自动查找本机 Android SDK 与 JDK）。
4. 连接手机开启 USB 调试，运行 `python scripts/auto_deploy_android.py --config <你的配置路径>` 一键完成安装、授权、系统防杀绑定与三车道分流验证。
