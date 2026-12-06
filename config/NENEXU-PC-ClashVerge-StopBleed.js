/**
 * NENEXU PC 端 200GiB 美国静态住宅专线「零渗水止血」全局扩展脚本 (Clash Verge Rev / Mihomo Party / FlClash 通用)
 * ---------------------------------------------------------------------------------------------------------
 * 解决痛点：
 *   RESIP 等静态住宅订阅原始配置底部默认为 `MATCH,Proxy`，在电脑端直接开启系统代理会导致：
 *   YouTube 视频、Steam/Windows 更新、抖音/豆包/微信文件、网盘下载全部走 200GiB 住宅专线，几天烧光上百 GB！
 *
 * 使用方法（Clash Verge Rev）：
 *   1. 打开 Clash Verge ->「订阅 (Profiles)」-> 新建或编辑全局「Script (扩展脚本)」
 *   2. 将本文件内容完整粘贴保存并启用（或右键住宅订阅卡片 -> 编辑扩展脚本）
 *   3. 效果：
 *      - 仅 AI 核心应用与网站（Claude / ChatGPT / Codex / Gemini / Cursor / Antigravity / Grok / Perplexity）走 200GiB 住宅专线
 *      - 若已合并日常机场节点，YouTube/GitHub/海外日常网页自动走日常节点（0 扣 200G）
 *      - 抖音、豆包、微信、B站、百度、淘宝、Steam 国内 CDN、Windows 更新与全部中国大陆流量 100% 强制 DIRECT 直连（0 扣 200G）
 */
function main(config) {
  if (!config || !Array.isArray(config.proxies) || config.proxies.length === 0) {
    return config;
  }

  const allNames = config.proxies.map((p) => p.name);

  // 自动识别住宅节点 vs 日常节点（若整份订阅全是住宅节点，则全部归入住宅池）
  const resiRegex = /resip|住宅|att|at&t|isp|static|vimovox/i;
  let resiNodes = allNames.filter((n) => resiRegex.test(n));
  let dailyNodes = allNames.filter((n) => !resiRegex.test(n));
  if (resiNodes.length === 0) {
    resiNodes = [...allNames];
    dailyNodes = [];
  }

  const hasDailyPool = dailyNodes.length > 0;

  config["find-process-mode"] = "always";
  config["unified-delay"] = true;
  config["tcp-concurrent"] = true;

  const groups = [
    {
      name: "🇺🇸 AI 纯净住宅 (200G专供)",
      type: "fallback",
      url: "https://www.gstatic.com/generate_204",
      interval: 120,
      lazy: true,
      proxies: resiNodes,
    },
    {
      name: "🌏 日常外网分流 (0耗住宅)",
      type: "select",
      proxies: hasDailyPool ? [...dailyNodes, "DIRECT"] : ["DIRECT", "🇺🇸 AI 纯净住宅 (200G专供)"],
    },
    {
      name: "🏠 国内与大流量直连",
      type: "select",
      proxies: ["DIRECT"],
    },
  ];

  config["proxy-groups"] = groups;

  const stopBleedRules = [
    // 1. 阻断 WebRTC / STUN 端口与入站 QUIC 防真实 IP 侧漏
    "AND,((NETWORK,udp),(DST-PORT,443)),REJECT",
    "DOMAIN-KEYWORD,stun,REJECT",
    "AND,((NETWORK,udp),(DST-PORT,3478)),REJECT",
    "AND,((NETWORK,udp),(DST-PORT,19302)),REJECT",

    // 2. 局域网与 Tailscale 直连（绝不断远控与 NAS）
    "PROCESS-NAME,tailscaled.exe,DIRECT",
    "PROCESS-NAME,tailscale.exe,DIRECT",
    "IP-CIDR,127.0.0.0/8,DIRECT,no-resolve",
    "IP-CIDR,10.0.0.0/8,DIRECT,no-resolve",
    "IP-CIDR,172.16.0.0/12,DIRECT,no-resolve",
    "IP-CIDR,192.168.0.0/16,DIRECT,no-resolve",
    "IP-CIDR,100.64.0.0/10,DIRECT,no-resolve",

    // 3. 电脑端偷跑流量重灾区进程强制直连（0 扣 200G 住宅池！）
    "PROCESS-NAME,douyin.exe,🏠 国内与大流量直连",
    "PROCESS-NAME,douyin_tray.exe,🏠 国内与大流量直连",
    "PROCESS-NAME,Doubao.exe,🏠 国内与大流量直连",
    "PROCESS-NAME,WeChat.exe,🏠 国内与大流量直连",
    "PROCESS-NAME,WeChatAppEx.exe,🏠 国内与大流量直连",
    "PROCESS-NAME,Weixin.exe,🏠 国内与大流量直连",
    "PROCESS-NAME,QQ.exe,🏠 国内与大流量直连",
    "PROCESS-NAME,quark.exe,🏠 国内与大流量直连",
    "PROCESS-NAME,BaiduNetdisk.exe,🏠 国内与大流量直连",
    "PROCESS-NAME,aDrive.exe,🏠 国内与大流量直连",
    "PROCESS-NAME,Thunder.exe,🏠 国内与大流量直连",
    "PROCESS-NAME,steam.exe,🏠 国内与大流量直连",
    "PROCESS-NAME,steamwebhelper.exe,🏠 国内与大流量直连",
    "PROCESS-NAME,EpicGamesLauncher.exe,🏠 国内与大流量直连",
    "PROCESS-NAME,OneDrive.exe,🏠 国内与大流量直连",
    "DOMAIN-SUFFIX,windowsupdate.com,🏠 国内与大流量直连",
    "DOMAIN-SUFFIX,delivery.mp.microsoft.com,🏠 国内与大流量直连",
    "DOMAIN-SUFFIX,steamcontent.com,🏠 国内与大流量直连",
    "DOMAIN-SUFFIX,akamaized.net,🏠 国内与大流量直连",
    "DOMAIN-SUFFIX,byteimg.com,🏠 国内与大流量直连",
    "DOMAIN-SUFFIX,bytedance.com,🏠 国内与大流量直连",
    "DOMAIN-SUFFIX,douyin.com,🏠 国内与大流量直连",
    "DOMAIN-SUFFIX,doubao.com,🏠 国内与大流量直连",
    "DOMAIN-SUFFIX,bilibili.com,🏠 国内与大流量直连",
    "DOMAIN-SUFFIX,bilivideo.com,🏠 国内与大流量直连",
    "DOMAIN-SUFFIX,qq.com,🏠 国内与大流量直连",
    "DOMAIN-SUFFIX,weixin.qq.com,🏠 国内与大流量直连",
    "DOMAIN-SUFFIX,taobao.com,🏠 国内与大流量直连",
    "DOMAIN-SUFFIX,jd.com,🏠 国内与大流量直连",
    "DOMAIN-SUFFIX,baidu.com,🏠 国内与大流量直连",

    // 4. YouTube 与 Google 非 AI 大体积下载旁路（防止看 4K 视频把共用 200G 住宅池烧穿！）
    "DOMAIN-SUFFIX,googlevideo.com,🌏 日常外网分流 (0耗住宅)",
    "DOMAIN-SUFFIX,youtube.com,🌏 日常外网分流 (0耗住宅)",
    "DOMAIN-SUFFIX,youtu.be,🌏 日常外网分流 (0耗住宅)",
    "DOMAIN-SUFFIX,ytimg.com,🌏 日常外网分流 (0耗住宅)",
    "DOMAIN-SUFFIX,gvt1.com,🌏 日常外网分流 (0耗住宅)",
    "DOMAIN-SUFFIX,gvt2.com,🌏 日常外网分流 (0耗住宅)",
    "DOMAIN-SUFFIX,gvt3.com,🌏 日常外网分流 (0耗住宅)",

    // 5. 【核心保护】仅真正的 AI 编程工具与 AI 对话域名走 200GiB 美国纯净住宅专线
    "PROCESS-NAME,Claude.exe,🇺🇸 AI 纯净住宅 (200G专供)",
    "PROCESS-NAME,claude.exe,🇺🇸 AI 纯净住宅 (200G专供)",
    "PROCESS-NAME,ChatGPT.exe,🇺🇸 AI 纯净住宅 (200G专供)",
    "PROCESS-NAME,Codex.exe,🇺🇸 AI 纯净住宅 (200G专供)",
    "PROCESS-NAME,Cursor.exe,🇺🇸 AI 纯净住宅 (200G专供)",
    "PROCESS-NAME,Antigravity.exe,🇺🇸 AI 纯净住宅 (200G专供)",
    "DOMAIN-SUFFIX,anthropic.com,🇺🇸 AI 纯净住宅 (200G专供)",
    "DOMAIN-SUFFIX,claude.ai,🇺🇸 AI 纯净住宅 (200G专供)",
    "DOMAIN-SUFFIX,claude.com,🇺🇸 AI 纯净住宅 (200G专供)",
    "DOMAIN-SUFFIX,claudeusercontent.com,🇺🇸 AI 纯净住宅 (200G专供)",
    "IP-CIDR,160.79.104.0/21,🇺🇸 AI 纯净住宅 (200G专供),no-resolve",
    "DOMAIN-SUFFIX,openai.com,🇺🇸 AI 纯净住宅 (200G专供)",
    "DOMAIN-SUFFIX,chatgpt.com,🇺🇸 AI 纯净住宅 (200G专供)",
    "DOMAIN-SUFFIX,oaistatic.com,🇺🇸 AI 纯净住宅 (200G专供)",
    "DOMAIN-SUFFIX,oaiusercontent.com,🇺🇸 AI 纯净住宅 (200G专供)",
    "DOMAIN-SUFFIX,auth0.com,🇺🇸 AI 纯净住宅 (200G专供)",
    "DOMAIN-SUFFIX,arkoselabs.com,🇺🇸 AI 纯净住宅 (200G专供)",
    "DOMAIN,challenges.cloudflare.com,🇺🇸 AI 纯净住宅 (200G专供)",
    "DOMAIN-SUFFIX,gemini.google.com,🇺🇸 AI 纯净住宅 (200G专供)",
    "DOMAIN-SUFFIX,aistudio.google.com,🇺🇸 AI 纯净住宅 (200G专供)",
    "DOMAIN-SUFFIX,notebooklm.google.com,🇺🇸 AI 纯净住宅 (200G专供)",
    "DOMAIN-SUFFIX,generativelanguage.googleapis.com,🇺🇸 AI 纯净住宅 (200G专供)",
    "DOMAIN-SUFFIX,antigravity.google,🇺🇸 AI 纯净住宅 (200G专供)",
    "DOMAIN-SUFFIX,deepmind.google,🇺🇸 AI 纯净住宅 (200G专供)",
    "DOMAIN-SUFFIX,accounts.google.com,🇺🇸 AI 纯净住宅 (200G专供)",
    "DOMAIN-SUFFIX,x.ai,🇺🇸 AI 纯净住宅 (200G专供)",
    "DOMAIN-SUFFIX,grok.com,🇺🇸 AI 纯净住宅 (200G专供)",
    "DOMAIN-SUFFIX,perplexity.ai,🇺🇸 AI 纯净住宅 (200G专供)",
    "DOMAIN-SUFFIX,cursor.sh,🇺🇸 AI 纯净住宅 (200G专供)",
    "DOMAIN-SUFFIX,cursor-cdn.com,🇺🇸 AI 纯净住宅 (200G专供)",
    "DOMAIN-SUFFIX,ipinfo.io,🇺🇸 AI 纯净住宅 (200G专供)",

    // 6. 大陆网站与 IP 全部直连，彻底废除原厂 MATCH,Proxy 全量漏斗！
    "GEOIP,CN,🏠 国内与大流量直连",
    "MATCH,🌏 日常外网分流 (0耗住宅)",
  ];

  config.rules = stopBleedRules;
  return config;
}
