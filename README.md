# 🛡️ NENEXU Mobile & PC AI Guard (v2.7.9 · 全球差旅防漏终局版 · Claude 宁断勿污住宅铁锁 + Meta Muse 智能美区容灾 + Gemini 桌面版 + LIBVIO/港区锁 + YouTube 港陆智能直连)

专为 **多人/多设备共用 200GiB 美国纯净静态住宅专线** 安全使用 **Claude / Meta Muse / ChatGPT / Codex / Gemini (AI Ultra) / Antigravity / Cursor / Windsurf / Grok / Perplexity 及未来新出 AI** 打造的全套防封号、防偷跑止血、零 DNS 泄露与**全球多区域差旅无感分流 + 分应用实时流量对账双端面板**。

## 一、v2.7.9 核心能力（LLM Council 10-Agent 终审 · 朋友共创 100% 脱敏通用版）

- **电脑端 `pc-guard v2.5.3` 与移动端 `Mobile V5.11` 三层 AI 隔离闭环（同时原生兼容「仅单份普通 Clash Verge 订阅且无 VeloCore」的朋友极简装机）**：
  - **三层 AI 风险分级与容灾解耦（`v2.7.9` 实现 Claude 宁断勿污 + Meta Muse 到期平滑容灾）**：
    - **第 1A 层 · `Claude` 严格静态住宅铁锁（`ATT-Residential` / `🇺🇸 AI 纯净住宅铁锁仓` · 宁断勿污 Fail-Closed）**：仅将严查机房/共享 IP 的 `Claude`（桌面端 `Claude.exe`/`claude.exe`、`:7898` 专窗、Android `com.anthropic.claude` 及 `claude.ai` / `anthropic.com` + `#ATT-Residential` DoH）独占绑定在纯净静态住宅节点，**物理剔除一切普通美区大流量节点回退**——一旦静态住宅到期或掉线，内核与 `:7898` 门禁双重阻断连接，绝不偷切普通共享 IP 污染付费账号；
    - **第 1B 层 · `Meta Muse` 智能美区容灾（`Muse-US-Auto` / `🎭 Muse 美区智能容灾`）**：将 `Meta Muse` 全端（网页 `muse.ai`、核心后端 `hatch-api.meta.ai`、微软商店 Windows 原生版 `Facebook.Muse` / `Muse.Root.exe` 全进程族、Android `com.facebook.aura` 及 Meta 登录授权网关 `auth.meta.com` / `accountscenter.meta.com` / `graph.meta.com` / `ai.meta.com` + `#Muse-US-Auto` DoH）放入独立容灾组——住宅有效期内优先走静态住宅，住宅到期停机后自动无感切入大流量真美区主力池继续畅玩，互不牵连；
    - **第 2 层 · 日常全量 AI 算力池（`US-Workhorse` / `🤖 美区全量AI通杀仓`）**：将 **Google Gemini Windows 桌面版 (`Gemini.exe` 全进程族与 `gemini.google`)**、其余 90+ 全球主流 AI、第三方 OAuth/验证依赖、CLI 编程代理及**全部未来 `*.ai` 域名**统一走大流量真美区主力池；电脑端与手机端同步支持 `HK-Finance-Lock`（港区金融/交易所及 `LIBVIO` 全镜像解除美区版权地理封锁）与 `Douyin-Video` 独立双态切线。
  - **全球差旅与高铁弱网硬化（`Mobile V5.7`）**：
    - **Rule 0 酒店/机场 Wi-Fi 认证页（Captive Portal）顶置直连**：置顶放行华为/荣耀、OPPO/ColorOS、小米、Google 与 Apple 联网探针，连酒店 Wi-Fi 无需开关 VPN 秒弹登录页；
    - **蜂窝网防分片黑洞 `MTU 1280` + 禁用定期热重载防 `tsnet` 句柄泄漏**：显式锁定 `tun.mtu: 1280`（IPv6 最小标准 MTU，彻底避免 5G CGNAT + WireGuard 双层封装分片丢包），杜绝高铁切基站大包卡死，并消除内嵌 `type: tailscale` 热重载引发的 15 分钟重协商断流；
    - **跨区金融与交易所家宽铁锁 + 小红书双轨防跳**：加密交易所与港银规则组锁定受信任港区出口（海外欧美漫游亦不暴露异地 IP）；小红书原生 App 顶置直连（评论区秒开），网页版与短链走回国纯净出口防强制跳 `rednote.com`；
    - **相机直连 Wi-Fi 与游戏交易风控隔离**：利用私有网段路由挖空（`192.168.0.0/16` 等）及 `tun.exclude-package` / CMFA 客户端黑名单模式，保障相机图传（Nikon / Sony / DJI）与游戏交易 App（DD373 / 7881 / 交易猫）免受 VPN 标记干扰。
  - **PC 端 Steam《七日世界》独立双态一键跨服（`pc-guard v2.4.16`）**：将 `OnceHuman-Region` 从日常出海总仓彻底解耦至看板底栏独立一键双态按钮（`🎮 七日世界: 🏠 国服直连` ⇄ `🌏 亚太跨服`，支持 `--toggle-oncehuman` CLI 调用），切服零干扰 Claude / ChatGPT / Gemini 专线。
  - **千牛电商与国产大模型零绕美直连护栏**：置顶隔离千牛卖家工作台（`AliWorkbench.exe` 全家桶）、飞书、企微进程族及非 `.cn` 国产电商/大模型域名（`taobao.com`、`alicdn.com`、`larksuite.com`、`deepseek.com`、`kimi.com`、`doubao.com`、`tongyi.com`、`hailuoai.com`），根除电商后台误走美区 IP 风控与国产 API 绕美延迟。
  - **永久废除危险的全局「临时全走 200G」劫持开关** + **正向 Google `gl == US` 真美区门禁**。
  - **PC 端 Windows TUN `gVisor` 防黑洞自愈 + 全量国内/办公 App 毫秒直通（`pc-guard v2.4.17`）**：自动将 Clash Verge 顶层 `config.yaml` 固化为 `stack: gvisor` 与 `ipv6: false`（彻底规避 Windows 公用防火墙拦截 `mixed/system` TCP 栈导致 Antigravity 语音转写超时与假 IPv6 拖慢 DNS），自动拉长订阅更新周期至 `1440` 分钟，每 2 分钟计划任务内置 `ensure_tun_healthy()` TUN 黑洞自愈看门狗；并将微信 4.0（`Weixin.exe`）、QQ、飞书、钉钉、豆包语音输入法（`ImeService.exe`）、百度网盘、剪映、千牛、Steam、OneDrive、电子税务局等全部国内/直连进程提权至浏览器/AI 防泄露 `UDP:443 / STUN / HTTPDNS REJECT` 之上，兼顾 AI 零泄露与国内 App 毫秒秒发（**朋友机器只需双击 `一键安装流量管家.cmd` 并重启一次 Clash Verge，零手动配置**）。
  - **PC & 移动端 YouTube 港陆智能直连与内地政务税务防拦截（`v2.7.4`）**：
    - **`Global-Direct-First`（YouTube 4K 全球直连优先 + 回内地无感翻墙）**：在香港及海外欧美日韩自动走本地千兆宽带直连（绑定 `#Global-Direct-First` DoH 直连就近分配本地 Google 缓存边缘节点，`~30ms` 秒开 4K/8K 且 0 耗代理流量）；一进入内地酒店或高铁热点，`lazy: false` 主动探活自动切换至可选 `hk_home_proxy` 或 `US-Workhorse-Auto`，零手动切开关且零 GFW DNS 污染；
    - **`CN-Mainland-Geo`（内地政务、电子税务局与软著工商纯净通道）**：将 `.gov.cn`、`chinatax.gov.cn`（全国各省电子税务局及扣缴端 `Servyoubgup.exe`）、`gdzwfw.gov.cn`、`gsxt.gov.cn`、`ccopyright.com.cn`、`pbccrc.org.cn`、`singlewindow.cn`、`12306.cn` 与网页版小红书统一纳入主动 `fallback` 容灾组（热重载同步预热 `/delay` 消除冷启动窗口）。若在 `local_homelab.json` 填入个人内地纯净节点（`cn_pure_proxy`），在香港或海外出差也能以原生内地 IP 顺畅办税查工商；未配置时自动安全降级 `DIRECT`，不干扰朋友机器；
    - **抖音桌面版与国内视频流真 IP 极速直通**：将 `douyinvod.com` / `douyincdn.com` / `zjcdn.com` / `bilivideo.com` / `xhscdn.com` 加入 `fake-ip-filter`，国内 DNS 采用 `223.5.5.5` / `119.29.29.29` 高速 UDP+DoH，并对抖音视频流定向拦截跨境易丢包的 `UDP 443` QUIC，解决香港/海外宽带刷电脑版抖音转圈慢的问题。
  - **双人/朋友共用 100% 物理脱敏隔离 + 双击自动拉新**：仓库内**零私人订阅链接、零机场密码、零写死用户名或私人内网 IP**；双击 `一键安装流量管家.cmd` 自动执行 `git pull` 拉取最新无尘规则并热重载。
- **移动端 `NENEXU 专线守卫 v2.3.11` 三页签一屏差旅座舱**：
  - **三页签零滚动设计（`🌐 出口雷达` / `📊 流量与守护` / `🔗 内网速查`）**：实时巡检双重系统代理（`HttpProxy`）、系统私人 DNS（`Private DNS`）、悬浮窗红盾授权与 5 大独立源并发出口校对，并提供酒店认证 3 分钟临时暂停快捷入口与内网服务三栏速查。

## 二、仓库目录结构

```text
├── 一键安装流量管家.cmd                      # 【朋友/新电脑零命令行入口】双击自动 git pull + 部署三车道规则 + 编译桌面看板
├── pc-guard/                               # 【Windows 电脑端】原生 WPF 流量管家 v2.5.3（通用脱敏内核 + 七日世界独立切服）
│   ├── NenexuQuotaApp.cs                   # 高分屏自适应 WPF 看板源码（三车道防漏栏 + 底栏独立七日世界双态切服按钮）
│   ├── stage2_deploy_and_cutover.py        # 自适应三车道规则、OnceHuman-Region 与 :7898 顶层防漏编译器
│   ├── Patrol-QuotaGuard.py                # 流量对账 + 美区 1x 智能筛选高惯性容灾 + 动态住宅出口门禁校验
│   ├── install_pc_guard.py                 # 自动生成 NENEXU流量管家.exe + 桌面快捷键 (Ctrl+Alt+Q) + 后台静默巡检
│   ├── us_workhorse_nodes.example.json     # 可选自定义异构 TCP 备份节点模板（实装文件已 gitignore）
│   └── local_homelab.example.json          # 可选私人 Tailscale/NAS 内网加速钩子模板（默认关闭，不干扰朋友局域网）
├── config/
│   ├── NENEXU-PC-ClashVerge-StopBleed.js   # 【电脑端通用扩展脚本】零私密信息版分流与防偷跑脚本
│   └── NENEXU-3Lane-Template.yaml          # 【手机/平板端 V5.11】全域差旅多车道隔离配置模板（100% 脱敏公开版）
├── vpnguard/                               # 【安卓手机/平板端】NENEXU 专线守卫 v2.3.11 源码（三页签差旅座舱）
└── scripts/
    └── auto_deploy_android.py              # 【手机/平板端】ADB 一键装机与真机跑流闭环验收脚本
```

## 三、朋友 / 新电脑零命令行 30 秒上手步骤

0. 前置环境：Windows 10 / 11，已安装 **Python 3.10+**（仅使用 Python 标准库与系统内置 `.NET Framework 4`，零第三方 `pip` 依赖）与 **Clash Verge Rev**；
1. 先在电脑上打开 **Clash Verge Rev**（支持：① 导入单份含美区 1x 节点的普通机场订阅直接使用，无需额外安装 `v2rayN` / `VeloCore`；或 ② 同时导入静态住宅订阅 + 日常大流量订阅 / 本机 `v2rayN` 双轨隔离）；
2. 下载或克隆本仓库后，直接双击根目录的 **`一键安装流量管家.cmd`**；
3. 桌面上会自动生成 **`NENEXU 200G流量管家`** 图标（支持全局快捷键 `Ctrl+Alt+Q`）并弹出看板：
   - 日常直接保持默认的 **`🤖 智能推荐美区防断联池`** 即可（0 扣 200G 住宅额度，掉线自动切下一美区 1x 节点，平时锁死不乱跳）；
   - 需要使用 Claude 网页版或 Claude Code 时，直接点击看板右下角的 **「打开 Claude 防漏专窗」** 或 **「打开 Claude Code 终端」**。

## 四、AI 代理托管与新设备网络适配工程规范（5 槽位注入 + 9 项冷启动验收）

如果由朋友或自动化 AI 编程代理（Codex / Claude Code / Cursor / Antigravity）接手为新手机、平板或电脑做本地网络适配，请遵循以下 **零泄密净室规范**（所有真实节点与密钥仅保存在本地 gitignore 文件中，**严禁提交回公开仓库**）：

1. **准备本地私密节点槽位（共 5 项，按需填写）**：
   - **槽位 1（高敏住宅主备）**：美国静态住宅主/备节点（专供 `Claude`、`Meta Muse` 与 PC `:7898` 专窗）；
   - **槽位 2（大流量真美区主力池）**：Google `gl == US` 校验通过的大流量美区节点或内网 SOCKS5 网关（承接 `ChatGPT`、`Gemini`、`Perplexity` 及全部 `*.ai`）；
   - **槽位 3（可选 · 港区/金融可信出口）**：用于加密交易所与港银 App 固定可信家宽出口（若无独立家宽可留空回退受信任港区节点）；
   - **槽位 4（可选 · 回国纯净出口）**：用于海外/港区刷网页版小红书防强制跳 `rednote.com`；
   - **槽位 5（可选 · 组网内网与 NAS）**：`local_homelab.json`（复制自 `pc-guard/local_homelab.example.json`）与移动端 `type: tailscale` AuthKey（若使用内嵌 `tsnet`，**严禁**对配置下发 `profile-update-interval` 定时热重载响应头，切换配置后必须冷重启 Clash Meta 进程防止 `magicsock` 句柄泄漏）。
2. **移动端（Clash Meta for Android + `VPNGuard v2.3.11`）装机铁律**：
   - 保持 `tun.mtu: 1280`、系统 `Private DNS = off`、CMFA 客户端 `HttpProxy (系统代理) = 关闭`、`绕过私有网络 = 开启`，并停用独立 Tailscale App 避免双隧道抢路由；
   - 核心 `fallback` 策略组必须保持 `lazy: false` 主动探活，避免冷启动前 3 秒首跳回退 `DIRECT`；
   - 若遇到强制检测 `TRANSPORT_VPN` 标记的相机或游戏交易 App，在 CMFA 客户端 `设置 -> 网络 -> 访问控制模式 -> 黑名单模式` 中勾选对应包名并重连一次开关。
3. **9 项冷启动必过验收清单**：
   - `claude.ai/cdn-cgi/trace` 命中槽位 1 静态住宅 IP（`HTTP 200`）；
   - `chatgpt.com/cdn-cgi/trace` 命中槽位 2 大流量美区主力 IP（`HTTP 200`，零消耗静态住宅流量）；
   - `gemini.google.com` 正常返回美区页面（`HTTP 200`，且移动端 AI App 定位权限已设为 `ignore`）；
   - 金融/交易所探针（如 `api.binance.com/api/v3/ping`）命中槽位 3 可信出口（`HTTP 200`）；
   - 小红书网页探针（`www.xiaohongshu.com/explore`）不重定向至 `rednote.com`；
   - 本地直连探针（如 `api.bilibili.com/x/web-interface/zone`）显示当前真实本地运营商出口；
   - 酒店认证页 Rule 0 探针（`connectivitycheck.gstatic.com/generate_204` 或厂商探针）直连返回 `HTTP 204`；
   - 组网内网/NAS 接口（如有配置槽位 5）直通返回 `HTTP 200`；
   - `VPNGuard v2.3.11` 顶部状态栏显示绿色 `V5.11 全域守护`，且无双重代理或悬浮窗未授权告警。
## 五、Windows 端排障避坑（Microsoft Store / NCSI 地球图标 / Clash Verge TUN / Tailscale）

在 `v2.4.27` 之外，实测 Windows 终端排查还容易遇到以下 4 个底层环境问题（均为本地系统配置，不含任何节点敏感信息）：

1. **上级路由器 / DHCP DNS 污染导致任务栏反复显示「地球」（无网络）**：
   - 现象：外网实际连通，但任务栏图标卡在「地球」，`Microsoft-Windows-NCSI/Operational` 报 `SuspectDnsProbeFailed`。
   - 排查：对比直查默认网关 DNS 与公共 DNS：
     `Resolve-DnsName dns.msftncsi.com -DnsOnly -NoHostsFile`
     正常应返回 `131.107.255.255`（A）与 `fd3e:4f5a:5b81::1`（AAAA）；若默认网关 DNS 返回了 `127.0.0.1` 等错误地址，则 NCSI 必然判定失败。
   - 修复（管理员 PowerShell）：将主网卡 IPv4 DNS 显式改为可靠公共 DNS（如 `223.5.5.5`、`119.29.29.29`）并执行 `ipconfig /flushdns`。
2. **Clash Verge 服务模式缺失或 `enable_tun_mode` 与内核配置不一致**：
   - 现象：`sidecar` 日志每 30–40 秒报错 `Start TUN listening error: configure tun interface: Access is denied.`，`Get-NetAdapter` 中没有 `Mihomo`（`Meta Tunnel`）网卡。
   - 影响：`v2.4.27` 依赖 gVisor TUN 接管绕过系统代理的 UWP / Microsoft Store / WAM 流量；未真正拉起 TUN 时，Store 只会走直连而非 `US-Workhorse` / `Muse-US-Auto`。
   - 修复（管理员 PowerShell）：运行 `& "C:\Program Files\Clash Verge\resources\clash-verge-service-install.exe"` 安装并启动 `clash_verge_service`，确认 `verge.yaml` 中 `enable_tun_mode: true`，随后重启 Clash Verge。
3. **未启用 TUN 时 UWP 回环隔离导致 Microsoft Store 报 `0x80072EFD` / `0x80072F30`**：
   - 若因故无法立即开启 TUN，可在管理员 PowerShell 中给 Store 及相关组件添加回环豁免作为兜底：
     ```powershell
     CheckNetIsolation LoopbackExempt -a -n="Microsoft.WindowsStore_8wekyb3d8bbwe"
     CheckNetIsolation LoopbackExempt -a -n="Microsoft.StorePurchaseApp_8wekyb3d8bbwe"
     CheckNetIsolation LoopbackExempt -a -n="Microsoft.DesktopAppInstaller_8wekyb3d8bbwe"
     CheckNetIsolation LoopbackExempt -a -n="Facebook.Muse_8xx8rvfyw5nnt"
     ```
4. **切勿直接执行 `Restart-Service NlaSvc -Force`**：
   - `Tailscale` 服务依赖 `netprofm`，直接强制重启 `NlaSvc` 会尝试停止 `netprofm`，导致 `Tailscale` 服务被连带停止（退出码 `0`）且 `Restart-Service` 仍报无法停止 `netprofm`。
   - 若已触发，在管理员 PowerShell 中执行 `Start-Service Tailscale` 恢复即可。
