# 🛡️ NENEXU Mobile & PC AI Guard (v2.5.1 · 三车道顶层防漏 + 美区 1x 智能推荐容灾池 + 零命令行一键装机)

专为 **多人/多设备共用 200GiB 美国纯净静态住宅专线** 安全使用 **Claude / ChatGPT / Codex / Gemini / Antigravity / Grok / Perplexity** 打造的全套防封号、防偷跑止血、零 DNS 泄露与**内置美区智能推荐容灾池 + 分应用实时流量对账双端面板**。

## 一、v2.5.1 核心能力（LLM Council 终审 · 朋友共创 100% 脱敏通用版）

- **电脑端 `pc-guard v2.4.1` 彻底根除误烧穿与乱跳 IP 隐患**：
  - **永久废除危险的全局「临时全走 200G」劫持开关**：杜绝忘记关闭开关把 200GiB 共用住宅池烧干或切换时强杀 TCP 连接断流。
  - **Top-6 美区 1x 智能推荐容灾池 + 高惯性防乱跳自动容灾**：自动识别本机 `v2rayN`（`velocore` MASQUE 回环）或 `Clash Verge` 日常美区订阅，**100% 剔除死节点、非美区节点与高倍率（2x/10x）陷阱**；默认处于 `🤖 智能推荐美区防断联池`，平时锁定最优美国原生节点不乱跳 IP，仅当当前节点连续 2 次探测断死时才秒级平滑切换至下一美区热备。
  - **顶部三车道实时出口防漏状态栏 + `:7898` Claude 顶层焊死**：端口 `:7898` 与 `Claude` 规则置于所有国内/应用规则之上，并在启动 Claude 专窗或终端前动态核验本机静态住宅出口，同时统一接管 `ip138` / `net.coffee` 子探针消除双栈检测虚惊。
  - **双人/朋友共用 100% 物理脱敏隔离**：仓库内**零私人订阅链接、零机场密码、零写死用户名或局域网 IP**；每位用户的订阅地址、节点缓存及可选私有内网扩展（`local_homelab.json` / `us_workhorse_nodes.json`）均仅保存在本机并由 `.gitignore` 严格排除，朋友克隆仓库即可零冲突安全运行。
- **移动端 `NENEXU 专线守卫 v2.2.0` 多源防 DNS 雷达 + 全量 Tailscale 内网应用与设备 IP 总表**：
  - **5 大独立源每 30 秒并发校对**：同时探测 `claude.ai`、`chatgpt.com`、`cloudflare`、**免 DNS 纯 IP 直探（`1.0.0.1` / `1.1.1.1`）** 与国内直连，纯 IP 通而域名超时自动预警 DNS 故障；点任意行一键复制公网 IP。
  - **全量 Tailscale 应用端口 + 固定设备 IP 三栏速查卡（免开 Tailscale App）**：支持打包内置离线目录并自动从内网中轴（`http://nas:8096/api/nav`）实时同步全部内网应用 `100.x:端口`，分设「⭐ 常用应用 / 🖥️ 全部应用 / 📡 设备纯 IP」三栏，点行即复制链接，点右侧「🌐 打开」一键直达内网应用；同时对 `+.nenexu.com` 豁免 Fake-IP 直连，彻底消除绕道美国延迟。

## 二、仓库目录结构

```text
├── 一键安装流量管家.cmd                      # 【朋友/新电脑零命令行入口】双击一键部署三车道规则 + 编译桌面看板 + 开机自愈
├── pc-guard/                               # 【Windows 电脑端】原生 WPF 流量管家 v2.4.1（通用脱敏内核）
│   ├── NenexuQuotaApp.cs                   # 高分屏自适应 WPF 看板源码（三车道实时出口防漏栏 + 智能美区推荐下拉框）
│   ├── stage2_deploy_and_cutover.py        # 自适应三车道规则与 :7898 顶层防漏编译器（自动识别本机 Clash Verge 配置）
│   ├── Patrol-QuotaGuard.py                # 流量对账 + 美区 1x 智能筛选高惯性容灾 + 动态住宅出口门禁校验
│   ├── install_pc_guard.py                 # 自动生成 NENEXU流量管家.exe + 桌面快捷键 (Ctrl+Alt+Q) + 后台静默巡检
│   ├── us_workhorse_nodes.example.json     # 可选自定义异构 TCP 备份节点模板（实装文件已 gitignore）
│   └── local_homelab.example.json          # 可选私人 Tailscale/NAS 内网加速钩子模板（默认关闭，不干扰朋友局域网）
├── config/
│   ├── NENEXU-PC-ClashVerge-StopBleed.js   # 【电脑端通用扩展脚本】零私密信息版三车道物理隔离脚本
│   └── NENEXU-3Lane-Template.yaml          # 【手机/平板端】五车道物理隔离配置模板（100% 脱敏公开版）
├── vpnguard/                               # 【安卓手机/平板端】NENEXU 专线守卫 v2.2.0 源码（全量 Tailscale 应用端口自动同步）
└── scripts/
    └── auto_deploy_android.py              # 【手机/平板端】ADB 一键装机与真机跑流闭环验收脚本
```

## 三、朋友 / 新电脑零命令行 30 秒上手步骤

1. 先在电脑上打开 **Clash Verge Rev**（导入共用的 200GiB 静态住宅订阅）以及你自己的日常机场客户端（`v2rayN` 或在 Clash Verge 内导入另一份日常机场订阅均可）；
2. 下载或克隆本仓库后，直接双击根目录的 **`一键安装流量管家.cmd`**；
3. 桌面上会自动生成 **`NENEXU 200G流量管家`** 图标（支持全局快捷键 `Ctrl+Alt+Q`）并弹出看板：
   - 日常直接保持默认的 **`🤖 智能推荐美区防断联池`** 即可（0 扣 200G 住宅额度，掉线自动切下一美区 1x 节点，平时锁死不乱跳）；
   - 需要使用 Claude 网页版或 Claude Code 时，直接点击看板右下角的 **「打开 Claude 防漏专窗」** 或 **「打开 Claude Code 终端」**。
