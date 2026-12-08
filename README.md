# 🛡️ NENEXU Mobile & PC AI Guard (v2.5 · 多源防 DNS 故障出口雷达 + 组网 IP 速查 + 内置节点切换双端看板)

专为 **多人/多设备共用 200GiB 美国纯净静态住宅专线** 安全使用 **Claude / ChatGPT / Codex / Gemini / Antigravity / Grok / Perplexity** 打造的全套防封号、防偷跑止血、零 DNS 泄露与**内置日常节点切换 + 分应用实时流量对账双端面板**。

## 一、v2.5 核心能力

- **移动端 `NENEXU 专线守卫 v2.1.0` 新增「多源出口定时雷达 + 固定组网 IP 速查卡」**：
  - **5 大独立源每 30 秒并发校对（规避 DNS 解析污染或单站抽风）**：同时探测 Claude 专线（`claude.ai`）、ChatGPT（`chatgpt.com`）、海外通用（`cloudflare` / `ipify`）、**免 DNS 纯 IP 直探（`1.0.0.1` / `1.1.1.1`）** 与国内直连（B站 / IPIP），若纯 IP 通而域名超时自动亮灯提示 DNS 故障；点击任意一行即复制公网 IP。
  - **免开 Tailscale App 组网固定 IP 速查簿**：自动显示本机 `tun` / `wlan` 局域网 IP，支持剪贴板一键粘贴导入或 ADB 自动下发全屋设备固定 `100.x` IP（点击即复制，彻底告别安卓双 VPN 抢槽位冲突）。
- **安全 `Meta` TUN 全进程接管（根治 Go/Rust 后端裸连）**：全面接管不读 Windows 系统代理的底层进程（如 Antigravity `language_server.exe`），豁免 Tailscale（`100.64.0.0/10`）、Parsec/UU 远程串流与本机原生内核 DNS（`223.5.5.5/32`, `119.29.29.29/32`），阻断四大 Google 遥测上报，去香港或回内地零感知漫游。
- **看板内按订阅原名直接切换日常节点**：无需打开 `v2rayN` 界面，直接在 `NENEXU流量管家.exe` 面板下拉框中按原始节点名称（如 `美国98优化 [MASQUE]`、`美国50优化 [MASQUE]`、常规 `VLESS/Hysteria2/Mieru` 节点）一键切换，读取双内核状态确认生效、核验真实出口 IP，并自动持久化记忆上次选择。
- **开机 `AtLogOn` + 后台 `--daemon` 静默守护**：`install_pc_guard.py` 自动注册登录即触发任务与无窗口后台守护进程，即使彻底退出 `v2rayN` 界面或重启电脑，也会自动恢复系统代理、拉起无界面回环内核并重申记忆的日常节点。
- **通用引擎与私有配置 100% 物理隔离**：GitHub 仓库仅存放 100% 脱敏通用的核心脚本与 UI 源码；每位用户的订阅链接、密码、节点记忆及可选私有局域网盘符自愈配置（`auto_mount_shares` / `auto_tray_exes`）均保存在 `.gitignore` 忽略的本地 `local_config.json` 中，绝不上传凭据或私人拓扑。

## 二、仓库目录结构

```text
├── pc-guard/                               # 【Windows 电脑端】原生 WPF 流量管家 v2.3
│   ├── NenexuQuotaApp.cs                   # 高分屏自适应 WPF 看板源码（含节点选择下拉框、8秒自动刷新）
│   ├── QuotaRouteControls.cs               # 临时 200G 模式和恢复日常分流的操作入口
│   ├── quota_route.py                     # 向本机 Clash 切换模式并核验住宅出口
│   ├── Patrol-QuotaGuard.py                # 流量采集 + 日常节点切换 (--list-daily / --switch-daily) + 无界面 velocore 自愈
│   └── install_pc_guard.py                 # 一键编译生成 NENEXU流量管家.exe + 桌面图标(Ctrl+Alt+Q) + 3分钟后台巡检任务
├── config/
│   ├── NENEXU-PC-ClashVerge-StopBleed.js   # 【电脑端 v2.2】零 DNS 泄露 + MASQUE 本机回环桥 + 三车道严格止血扩展脚本
│   └── NENEXU-3Lane-Template.yaml          # 【手机/平板端】V5.1 五车道物理隔离配置模板（100%脱敏公开版）
├── vpnguard/                               # 【安卓手机/平板端】NENEXU 专线守卫 v2.1.0 源码（多源防DNS雷达 + 组网IP速查 + 9090秒级对账）
└── scripts/
    └── auto_deploy_android.py              # 【手机/平板端】ADB 一键装机、自动开启 9090 端口与真机跑流闭环验收脚本
```

## 三、电脑端安装与命令行切换验收示例

看板中的 **临时全走 200G** 会让 Clash 接管的公网 TCP 流量使用共用住宅额度。局域网和现有远程连接沿用原规则，住宅线不支持的公网 UDP 会被拦截。核验住宅出口失败时，看板会尝试恢复日常分流并显示结果。用完请点击 **恢复日常分流**，关闭看板不会恢复。

1. 将 `config/NENEXU-PC-ClashVerge-StopBleed.js` 更新至 Clash Verge 扩展脚本并重载；
2. 重新编译并更新桌面看板：
   ```bash
   python pc-guard/install_pc_guard.py --quota-url "<你的共用200G订阅URL>"
   ```
3. 除直接在看板界面下拉切换外，也支持命令行精确切换与自动化验收：
   ```bash
   python pc-guard/Patrol-QuotaGuard.py --list-daily
   python pc-guard/Patrol-QuotaGuard.py --switch-daily "美国98优化"
   python pc-guard/Patrol-QuotaGuard.py --switch-daily "美国50优化"
   ```
