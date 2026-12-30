# 🛡️ NENEXU Mobile & PC AI Guard (电脑端 `pc-guard v2.5.9` · 移动端 `Mobile V5.13` / `VPNGuard v2.3.11`)

专为 **多设备 / 朋友独立接入防连坐** 安全使用 **Claude / Meta Muse / ChatGPT / Codex / Gemini (AI Ultra) / Antigravity / Cursor / Windsurf / Grok / Perplexity 及全部 `*.ai`** 打造的三车道防封号、零 DNS/WebRTC 泄露、全球验证码/国际邮件秒收与分应用流量对账套件（100% Python 标准库 + 系统内置 `.NET Framework 4`，零第三方依赖，公开仓零私网 IP / 零凭据）。

## 一、核心架构与三层 AI 风险隔离

- **第 1A 层 · `Claude` 静态住宅铁锁（`ATT-Residential` / `:7898` 专窗 · 宁断勿污 Fail-Closed）**：`Claude.exe`、`claude.exe`、`:7898` 专窗、Android `com.anthropic.claude` 及 `claude.ai / anthropic.com` 置顶锁定纯净静态住宅节点，物理剔除共享大流量回退；住宅到期或离线时双重阻断，零污染账号。
- **第 1B 层 · `Meta Muse` 智能美区容灾（`Muse-US-Auto`）**：`muse.ai`、`hatch-api.meta.ai`、`Facebook.Muse / Muse.Root.exe`、Android `com.facebook.aura`、Meta 授权网关及 PC 端微软辅邮验证页（防跨地双 IP Cookie 分裂）优先走住宅，住宅停机后无感切入真美区主力池。
- **第 2 层 · 日常全量 AI 算力池（`US-Workhorse` + `:30819` 零泄漏隔离探针沙箱）**：承接 `Gemini.exe`、`ChatGPT`、90+ 主流 AI 与 `*.ai`；采用 `ipinfo -> ipwho -> ipapi` 三源 ASN 兜底（已知纯净锚点遇瞬时超时免误杀），候选切换与解锁一律先在 `127.0.0.1:30819/:30823` 隔离沙箱验真后再原子提交生产口，拦截 57+ 家云机房与保留假 ASN。
- **国内、香港与全球差旅全场景无感直通（`v2.5.9 / Mobile V5.13`）**：
  - **`Global-Direct-First`（`youtube.com/generate_204` GFW 感知探针）**：YouTube 4K、`github.com`、Docker/npm、Canva/Figma/Notion、Nikon 相机固件、游戏攻略维基、**Orca 跨端协同（`orca.dev` / `onorca.dev`）**及移动端 **Google FCM (`mtalk.google.com:5228`) / RCS 推送、Outlook / Gmail / iCloud / Proton 国际邮件 IMAP/SMTP** 在香港与海外走本地千兆直连（0ms 零绕路、0 耗代理流量），回内地自动无感切入纯净海外节点防卡信；
  - **移动端 `*.ts.net` 直通与开机并行冷启提速**：移动端补齐 `DOMAIN-SUFFIX,ts.net -> 🔗 Tailscale 内网直通仓`（置于 `100.64.0.0/10` 酒店门户兜底之前），PC 端注册无延迟 `NENEXU-BootGuard-Daemon` (`AtLogOn`) 并行拉起 Clash Verge 与 VeloCore 缩短开机 AI 联网等待；
  - **`HK-Finance-Lock`（港区网银/政务/求职/生活锁）**：全量 `*.hk`（排除 `jd.hk` / `google.com.hk`）、汇丰/中银香港/恒生/ZA/Mox、富途/长桥、币安/OKX、JobsDB/HKSTP/HKTVmall/OpenRice 等在港走本地原生家宽，离港自动回港防异地风控；
  - **国内全场景直连与解耦**：置顶放行酒店 Wi-Fi 认证页（Rule 0）、163/126/QQ/腾讯企业邮、PingPong/法大大/e签宝、微信 4.0、飞书、企微、千牛/生意参谋、WPS/金山文档、荣耀互联、Steam 等；内置 `CN-Mainland-Geo`（内地政务/电子税务局/网页小红书防跳 `rednote.com`）及底栏独立《七日世界》/抖音双态切线按钮；
  - **Windows `gVisor` TUN 自愈与写前二进制门禁**：自动固化 `stack: gvisor` 与 `ipv6: false`，所有生成的 Clash Verge 配置在写盘前强制通过 `verge-mihomo.exe -t` 校验（失败零污染中止）。

## 二、仓库目录结构

```text
├── 一键安装流量管家.cmd                      # 【零命令行入口】双击自动 git pull + 编译三车道规则 + 生成桌面看板
├── pc-guard/                               # 【Windows 电脑端】原生 WPF 流量管家 v2.5.9
│   ├── ai_exit_policy.py                   # 出口 ASN/地区准入、公网 IP 校验与版本号唯一真源 (SSOT)
│   ├── lint_architecture_gates.py          # pre-commit 架构硬门禁（禁重复正则、禁过期版本号、禁绕过 30819 沙箱）
│   ├── stage2_deploy_and_cutover.py        # 自适应三车道编译器（无损多行 YAML 提取 + Script.js 保序去重 + Mihomo -t 预检）
│   ├── Patrol-QuotaGuard.py                # 流量对账 + :30819 隔离沙箱容灾 + TUN/DNS 看门狗 + 断连黑匣子
│   ├── NenexuQuotaApp.cs                   # 高分屏自适应 WPF 桌面看板源码 (Ctrl+Alt+Q)
│   ├── serve_standby_18989_relay.py        # 可选低功耗 Windows 二级弹性热备 (:18989) 零硬编码源码
│   └── install_pc_guard.py                 # 一键编译 EXE、创建桌面快捷方式与注册后台静默巡检任务
├── config/
│   └── NENEXU-3Lane-Template.yaml          # 【手机/平板端 V5.13】全域差旅多车道隔离配置模板（MTU 1280 防分片）
├── nas-dual-gateway/                       # 【可选 NAS 双舱网关】主备 TrueNAS 按用户分舱与源 IP 白名单隔离守护
├── vpnguard/                               # 【Android 端】NENEXU 专线守卫 v2.3.11 源码（三页签差旅座舱）
└── scripts/auto_deploy_android.py          # 【Android 端】ADB 一键装机与真机跑流验收脚本
```

## 三、新电脑 / 朋友 30 秒开箱与「双向零连坐」三铁律

1. **双击即用（30 秒）**：安装 **Python 3.10+** 与 **Clash Verge Rev**，在 Clash Verge 导入个人订阅后，双击仓库根目录 **`一键安装流量管家.cmd`** 即可自动编译规则并在桌面生成 **`NENEXU 200G流量管家`**（`Ctrl+Alt+Q`）。
2. **朋友接入双向零连坐三铁律（消除人为封号关联）**：
   - **一人一订阅，严禁共用订阅链接或同一固定住宅 IP**：公开版软件无 `local_homelab.json` 时零外发请求（100% 物理独立）；朋友必须使用自己单独注册购买的订阅链接，凭证、配额与出口公网 IP 完全隔离，互不连坐；
   - **动态家宽 `MASQUE` 协议需配 `v2rayN`**：普通标准订阅（VLESS / Trojan / SS）仅装 Clash Verge 即可；若购买基于 HTTP/3 `MASQUE` 协议的美国动态家宽池订阅，需同时用 `v2rayN`（含 `velocore.exe`）拉取订阅，流量管家会自动接管 `:30808`；
   - **重度养号一键开启严格纯家宽过滤**：若订阅内混有 AWS/机房线且只允许走 AT&T/Verizon/Comcast 等真实家宽，在 `pc-guard/local_config.json` 中加入 `"strict_residential_only": true` 即可自动屏蔽 57+ 家云机房 ASN。

## 四、Windows 与移动端常见环境排障速查

- **任务栏显示「地球」图标（NCSI 误报）**：路由器 DHCP DNS 污染 `dns.msftncsi.com` 所致；将主网卡 IPv4 DNS 改为 `223.5.5.5` / `119.29.29.29` 并 `ipconfig /flushdns`，切勿执行 `Restart-Service NlaSvc -Force`（会连带停掉 `Tailscale`）。
- **Clash Verge 虚拟网卡（TUN）未拉起**：以管理员运行 `clash-verge-service-install.exe` 启动服务模式并开启 `enable_tun_mode: true`（接管 Microsoft Store / UWP 流量）。
- **Android 端（Clash Meta + `VPNGuard v2.3.11`）**：保持 `tun.mtu: 1280`、系统私人 DNS 关闭、CMFA 客户端内 `HttpProxy` 关闭并停用独立 Tailscale App 防双隧道抢路由。
