# 🛡️ NENEXU Mobile & PC AI Guard (v2.0.0 · 200GiB 住宅专线零渗水隔离 + 2秒级分应用实时对账版)

专为 **多人/多设备共用 200GiB 美国纯净静态住宅专线** 安全使用 **Claude / ChatGPT / Codex / Gemini / Grok / Perplexity** 打造的全套防封号、防偷跑止血与**秒级分应用实时流量对账方案**（同时覆盖 **Android 手机/平板** 与 **Windows/macOS 电脑**）。

## 一、核心解决的两大痛点

1. **彻底根治「原厂订阅 `MATCH,Proxy` 几天烧光上百 GB 住宅流量」**：
   静态住宅机场原始配置底部通常为 `MATCH,Proxy`，一旦直接开启默认规则，YouTube 4K 视频、Google 相册备份、Play 商店安装包、电脑端抖音/豆包/微信/Steam/系统更新会全部涌入 200GiB 住宅专线。本仓库通过 **移动端 V5.1 五车道隔离 YAML** 与 **电脑端 Clash Verge 止血扩展脚本 (`NENEXU-PC-ClashVerge-StopBleed.js`)**，确保**只有真正的 AI 对话与鉴权流量消耗 200GiB 住宅池**，其余流量 100% 自动旁路（0 扣住宅额度）。
2. **彻底解决 Android 15/16 开启 VPN (`tun0`) 后系统统计不到分应用流量的难题 (`v2.0.0`)**：
   在 Android 15/16 下开启 Clash Meta `tun0` 虚拟网卡后，系统 `NetworkStatsManager` 会将所有隧道流量记在 Clash Meta 自身名下。**`NENEXU 专线守卫 v2.0.0`** 直接轮询本机 Clash Meta 内核接口 (`http://127.0.0.1:9090/connections`)，实现 **每 2 秒自动跳字（精确到字节 / KB）**：
   - 实时区分本机 **Gemini / Claude / ChatGPT / Grok / Perplexity / 浏览器 AI 网页** 各自消耗了多少 200G 住宅额度；
   - 实时核算 **本台设备累计消耗 vs 共用套餐内其他设备/朋友消耗**；
   - 实时展示已自动旁路免流的省流金额（YouTube、相册、微信、音乐等实证 `0 耗住宅`）。

## 二、仓库目录结构

```text
├── config/
│   ├── NENEXU-3Lane-Template.yaml          # 手机/平板端：V5.1 五车道物理隔离配置模板（100%脱敏公开版）
│   └── NENEXU-PC-ClashVerge-StopBleed.js   # 电脑端：Clash Verge / Mihomo Party 200G 住宅防偷跑止血脚本
├── vpnguard/
│   ├── AndroidManifest.xml                 # NENEXU 专线守卫 v2.0.0 清单（已开启本地回环明文通信与防杀服务）
│   ├── build_apk.py                        # 零 Gradle 跨平台极速编译脚本（自动识别 JDK + Android SDK）
│   └── src/com/nenexu/vpnguard/            # 9090 内核级 2 秒实时对账看板 + 0.016s 断线防误触红盾源码
└── scripts/
    └── auto_deploy_android.py              # 供本地 AI 助手（Claude Code / Codex / Cursor）全自动装机与闭环验证脚本
```

## 三、快速部署指南（电脑端 + 手机/平板端同步止血）

### 1. 电脑端止血（Clash Verge Rev / Mihomo Party / FlClash 必做！）
如果电脑上导入了共用的 200GiB 住宅订阅，**严禁直接裸跑原始订阅**：
1. 若电脑上同时有普通日常机场节点，可在 Clash Verge 中通过 `Merge` 合并日常节点，并在住宅订阅上挂载 `config/NENEXU-PC-ClashVerge-StopBleed.js` 扩展脚本；
2. 该脚本会自动废除 `MATCH,Proxy` 漏斗，将抖音、豆包、微信、Steam、Windows 更新、国内网站与 YouTube 视频全部剥离出 200G 住宅专线，仅保留 Claude / ChatGPT / Codex / Gemini / Cursor 走美国住宅 IP；
3. 在 Clash Verge 的「连接 (Connections)」面板可随时按进程名查看实时流量去向。

### 2. 安卓手机 / 平板一键全自动部署（推荐交给 Claude Code / Codex 执行）
1. 手机或平板开启「开发者选项」与「USB 调试」连接电脑（手机已安装 **Clash Meta for Android v2.11+**）；
2. 复制 `config/NENEXU-3Lane-Template.yaml` 到本地 `private/` 目录，填入你自己的 **美国静态住宅节点** 与 **日常高速节点**（内地用户必填日常出海节点，香港/海外用户日常仓会自动走 `DIRECT`）；
3. 运行全自动部署与真机闭环实测脚本：
   ```bash
   python scripts/auto_deploy_android.py --config private/my-mobile.yaml --quota-url "<你的订阅进度查询URL>"
   ```
4. 脚本会自动完成：编译并安装 `v2.0.0` 守卫 App、授予悬浮窗与 `system_server` 防杀常驻权限、关闭 AI 应用定位权限、导入五车道配置、**自动开启 Clash Meta `设置 → 覆写 → External Controller = 127.0.0.1:9090`**，并发起真实 AI 流量测试验证屏幕 2 秒跳字！

### 3. 全品牌后台防杀设置要点
- **荣耀 MagicOS / 华为 HarmonyOS**：系统设置搜【应用启动管理】→ 将 **Clash Meta** 与 **NENEXU 专线守卫** 关掉【自动管理】，勾选全部 3 项允许，并在多任务卡片下拉加锁。
- **真我 / OPPO / 一加 ColorOS**：① 应用详情 →【耗电行为控制】→ 选【完全允许后台行为】；② 系统【设置】最顶部搜索框搜【自启动】→ 开启两个应用，并在多任务右上角点『⋮』选【锁定】。
- **小米 HyperOS / vivo OriginOS / 三星 One UI**：电池设为【无限制 / 允许后台高耗电】，开启自启动并多任务加锁。
- **唯一 VPN 槽位铁律**：严禁在手机上同时打开 Tailscale App 或其他加速器抢占 `tun0` 槽位。
