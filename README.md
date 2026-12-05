# 🛡️ NENEXU Mobile AI Guard (V5 · 全球双卡零感知五车道全自动分流 + v1.4.1 全品牌防杀版)

专为 **Android 手机跨国通勤（香港 / 中国内地双卡秒切 / 东南亚 / 美国）安全使用 Claude / ChatGPT / Gemini / Grok** 打造的 **单隧道五车道物理隔离配置 + 内置原生 Tailscale (`tsnet`) 免 App 内网直通 + 0.016 秒断线防误触守卫 App**。

## 一、核心原则：单隧道多车道隔离，告别手动切节点与 VPN 槽位冲突

Android 底层 `VpnService` 同一时刻仅允许 **1 个 `tun0` 虚拟网卡槽位**。同时开启第三方加速器或安卓版 Tailscale 客户端会立即踢断 Clash Meta 隧道或引发全局出口漂移。V5 架构在单一 Clash Meta (`Mihomo`) 内核内完成五车道物理隔离与双卡无感自动切换：

| 独立车道 | 管辖应用与域名 | 全球与双卡自动路由策略 | 消耗住宅流量吗？ |
|---|---|---|---|
| **1. `🇺🇸 AI 纯净住宅铁锁仓`** | Claude / ChatGPT / Gemini / Grok / Perplexity 及 OAuth 鉴权链 | **100% Fail-Closed 死锁美国纯净静态住宅**（绝不含 `DIRECT` 与机房节点，双卡切换 0 漂移） | 仅纯 AI 对话消耗 |
| **2. `🪙 加密与港区铁锁仓`** | Binance / OKX / CMC / LIHKG / 港区资讯与本地服务 | 优先锁定合规住宅出口（支持通过内置 `tsnet` + `dialer-proxy` 链式回连自有香港家宽网关，即使前往美国出差亦不暴露美国 IP） | **0 消耗** |
| **3. `🌏 全球日常出海仓`** | YouTube / Google Drive / Maps / Earth / TG / X / IG / WhatsApp / LINE / Steam / GitHub | 默认启用 **`⚡ 港陆全球智能无感切换`**（`interval: 10s`, `max-failed-times: 1`）：在港/海外/港卡漫游自动走 `DIRECT`；切内地卡或连内地 Wi-Fi 首次断连即刻熔断秒切高速代理 | **0 消耗** |
| **4. `🛍️ Play商店与谷歌选区`** | Google Play Store (`com.android.vending`) | 默认自动跟随；支持首屏一键临时锁定特定地区绑卡/下应用，且 `gvt1~3.com` 安装包下载已前置旁路至日常仓 | **0 消耗** |
| **5. `🔗 Tailscale 内网直通仓` & `🏠 本地直连仓`** | 内网 NAS (`100.64.0.0/10`) + 微信 / 支付宝 / 12306 / 港陆银行 App | Clash Meta 原生内置 `type: tailscale` (`tsnet`) 免开 Tailscale App 秒连内网；国内与本地生活 App 原生 `DIRECT` 零风控 | **0 消耗** |

## 二、v1.4.1 全品牌机型自适应后台常驻设置矩阵

**NENEXU 专线守卫 v1.4.1** 通过系统级 `NotificationListenerService` (`CR FGS`) 绑定与 `JobScheduler` 持久化自愈心跳保障常驻，并在应用内自动识别手机品牌展示对应设置向导（请对 **Clash Meta** 与 **NENEXU 专线守卫** 两个应用均完成设置）：

| 手机品牌与系统 | 关键后台与自启动设置步骤 |
|---|---|
| **荣耀 MagicOS** | 系统设置 -> 应用 -> **应用启动管理** -> 关闭【自动管理】，手动开启【允许自启动 + 允许关联启动 + 允许后台活动】+ 多任务下拉加锁 |
| **华为 HarmonyOS / EMUI** | 系统设置 -> 应用和服务 -> **应用启动管理** -> 关闭【自动管理】，开启全部 3 项允许 + 多任务下拉加锁 |
| **真我 / OPPO / 一加 ColorOS** | ① 应用详情 -> **耗电行为控制** -> 选【完全允许后台行为】；② 打开系统**设置顶部搜索框直接搜『自启动』** -> 开启两个应用的自启动开关（ColorOS 自启动不在应用详情页内，必须搜索进入）+ 多任务右上角『⋮』锁定 |
| **小米 / 红米 HyperOS / MIUI** | 应用详情 -> 开启【后台自启动】+ 省电策略设为【无限制】+ 多任务长按加锁 |
| **vivo / iQOO OriginOS** | 应用管理 -> 权限 -> 自启动 -> 开启【自启动 + 关联启动】+ 后台耗电设为【允许后台高耗电】+ 多任务加锁 |
| **三星 One UI / 原生 Android** | 应用详情 -> 电池 -> 设为【不受限制 (Unrestricted)】+ 系统 VPN 开启【始终开启的 VPN】 |

## 三、快速装机指南

1. 克隆本仓库：`git clone https://github.com/super-JM-lab/nenexu-mobile-ai-guard.git`
2. 复制 `config/NENEXU-3Lane-Template.yaml` 为本地私有配置（保存在已加入 `.gitignore` 的 `private/` 目录中），填入你自己的美国静态住宅节点、日常高速节点，以及可选的 Tailscale `tskey-auth-...` 与自有家宽网关参数。
3. 运行 `python vpnguard/build_apk.py` 编译 `v1.4.1` APK。
4. 连接手机开启 USB 调试，导入配置并在系统 VPN 设置中将 Clash Meta 设为【始终开启的 VPN】，关闭其余第三方加速器后台即可全天候零手动无感使用。
