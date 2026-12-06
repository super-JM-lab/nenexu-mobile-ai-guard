# 🛡️ NENEXU Mobile & PC AI Guard (v2.0.0 · 电脑与手机全套 200GiB 住宅专线隔离 + 实时对账看板)

专为 **多人/多设备共用 200GiB 美国纯净静态住宅专线** 安全使用 **Claude / ChatGPT / Codex / Gemini / Grok / Perplexity** 打造的全套防封号、防偷跑止血与**分应用实时流量对账桌面/手机双端面板**。

## 一、仓库完整目录结构（电脑面板 + 手机面板全内置）

```text
├── pc-guard/                               # 【Windows 电脑端】原生 WPF 可视化流量管家桌面程序
│   ├── NenexuQuotaApp.cs                   # 高分屏自适应 WPF 桌面看板源码（8秒自动刷新，零文字重叠）
│   ├── Patrol-QuotaGuard.py                # 零第三方依赖内核采集器（自动兼容 Clash Verge 命名管道与 HTTP 9090/9097）
│   └── install_pc_guard.py                 # 一键编译生成 NENEXU流量管家.exe + 桌面图标(Ctrl+Alt+Q) + 3分钟后台巡检任务
├── config/
│   ├── NENEXU-PC-ClashVerge-StopBleed.js   # 【电脑端】Clash Verge / Mihomo Party 200G 住宅防偷跑止血扩展脚本
│   └── NENEXU-3Lane-Template.yaml          # 【手机/平板端】V5.1 五车道物理隔离配置模板（100%脱敏公开版）
├── vpnguard/                               # 【安卓手机/平板端】NENEXU 专线守卫 v2.0.0 源码
│   ├── AndroidManifest.xml                 # 清单（支持本地 9090 内核明文回环统计 + 系统防杀常驻）
│   ├── build_apk.py                        # 零 Gradle 跨平台极速编译脚本
│   └── src/com/nenexu/vpnguard/            # 2秒级分应用住宅流量实时对账看板 + 0.016s 断线防误触红盾
└── scripts/
    └── auto_deploy_android.py              # 【手机/平板端】ADB 一键装机、自动开启 9090 端口与真机跑流闭环验收脚本
```

## 二、快速部署指南

### 1. Windows 电脑端：一键部署「防偷跑规则 + `NENEXU 200G流量管家.exe` 桌面看板」
1. 在 Clash Verge Rev / Mihomo Party 中将 `config/NENEXU-PC-ClashVerge-StopBleed.js` 挂载为扩展脚本（自动将抖音、豆包、微信、Steam、Windows 更新与 YouTube 视频剥离出 200G 住宅专线，仅保留 AI 核心走住宅 IP）；
2. 运行一行命令（调用 Windows 系统自带 `.NET Framework csc.exe` 原地编译，无需安装 Visual Studio）：
   ```bash
   python pc-guard/install_pc_guard.py --quota-url "<你的共用200G订阅URL>"
   ```
3. 自动生成桌面与开始菜单图标 **`NENEXU 200G流量管家`**（快捷键 `Ctrl+Alt+Q`），打开后每 **8 秒**自动刷新本机每日消耗、近 7 天可视化账单、共用总池朋友拆分与各软件 `.exe` 明细；关闭窗口后后台计划任务每 **3 分钟**静默记账。

### 2. 安卓手机 / 平板端：一键部署「五车道隔离 + `NENEXU 专线守卫 v2.0.0` 看板」
1. 复制 `config/NENEXU-3Lane-Template.yaml` 到本地 `private/my-mobile.yaml` 填入节点；
2. 手机开启 USB 调试连电脑，运行：
   ```bash
   python scripts/auto_deploy_android.py --config private/my-mobile.yaml --quota-url "<你的共用200G订阅URL>"
   ```
3. 脚本自动编译安装 `NENEXU 专线守卫 v2.0.0`、开启 Clash Meta 的 `127.0.0.1:9090` 统计口并完成 2 秒级跳字实测。
