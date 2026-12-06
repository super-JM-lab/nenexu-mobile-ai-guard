# 🛡️ NENEXU Mobile & PC AI Guard (v2.2 · 内置日常节点切换 + MASQUE 本机回环自愈 + 双端实时对账看板)

专为 **多人/多设备共用 200GiB 美国纯净静态住宅专线** 安全使用 **Claude / ChatGPT / Codex / Gemini / Grok / Perplexity** 打造的全套防封号、防偷跑止血、零 DNS 泄露与**内置日常节点切换 + 分应用实时流量对账双端面板**。

## 一、v2.2 新增核心能力：内置「日常节点切换」与无界面 MASQUE 原生内核自愈

- **看板内按订阅原名直接切换日常节点**：无需打开 `v2rayN` 界面，直接在 `NENEXU流量管家.exe` 面板下拉框中按原始节点名称（如 `美国98优化 [MASQUE]`、`美国50优化 [MASQUE]`、常规 `VLESS/Hysteria2/Mieru` 节点）一键切换，读取双内核状态确认生效、核验真实出口 IP，并自动持久化记忆上次选择。
- **支持 `MASQUE flow` 本机回环无界面自启动**：对 Mihomo 原生支持的协议直接切换；对 `MASQUE` 等专有协议仅通过本机回环（`127.0.0.1:30808` / `30813`）连接原生 `velocore.exe` 内核，即使彻底关闭 `v2rayN` 界面，管家也会在后台无窗口自动拉起与失效恢复。
- **严格隔离与防冒充熔断**：切换仅操作 `🌏 日常外网分流 (0耗住宅)` 组；AI 始终锁死 `🇺🇸 AI 纯净住宅 (200G专供)` 主备组；B 站、Steam、抖音、微信始终直连；遇到不存在或不可达节点明确弹窗报错，绝不用其他节点冒充，也绝不把日常流量回退到 200G 住宅线路。

## 二、仓库目录结构

```text
├── pc-guard/                               # 【Windows 电脑端】原生 WPF 流量管家 v2.2（含日常节点切换器）
│   ├── NenexuQuotaApp.cs                   # 高分屏自适应 WPF 看板源码（含节点选择下拉框、8秒自动刷新）
│   ├── Patrol-QuotaGuard.py                # 流量采集 + 日常节点切换 (--list-daily / --switch-daily) + 无界面 velocore 自愈
│   └── install_pc_guard.py                 # 一键编译生成 NENEXU流量管家.exe + 桌面图标(Ctrl+Alt+Q) + 3分钟后台巡检任务
├── config/
│   ├── NENEXU-PC-ClashVerge-StopBleed.js   # 【电脑端 v2.2】零 DNS 泄露 + MASQUE 本机回环桥 + 三车道严格止血扩展脚本
│   └── NENEXU-3Lane-Template.yaml          # 【手机/平板端】V5.1 五车道物理隔离配置模板（100%脱敏公开版）
├── vpnguard/                               # 【安卓手机/平板端】NENEXU 专线守卫 v2.0.0 源码（9090 内核级 2秒实时对账）
└── scripts/
    └── auto_deploy_android.py              # 【手机/平板端】ADB 一键装机、自动开启 9090 端口与真机跑流闭环验收脚本
```

## 三、电脑端安装与命令行切换验收示例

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
