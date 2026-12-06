/**
 * NENEXU PC 端 200GiB 美国静态住宅专线「零渗水止血 + 零 DNS 泄露加固版 v2.1」全局扩展脚本
 * (Clash Verge Rev / Mihomo Party / FlClash 通用)
 * ---------------------------------------------------------------------------------------------------------
 * 解决三大核心痛点：
 *   1. 彻底堵死原厂 `MATCH,Proxy` 漏斗：抖音、豆包、微信、Steam、Windows 更新、国内网站强制直连，YouTube 视频旁路，0 扣 200G 住宅额度。
 *   2. 彻底根治中国本地运营商 DNS 泄露（如 China Mobile / Telecom DNS 泄露告警）：
 *      - 强制接管 `dns` 模块开启 `fake-ip` + `respect-rules: true`；
 *      - AI 核心域名（Claude / ChatGPT / Gemini / Grok / Perplexity）的加密 DoH 解析 100% 绑定 `🇺🇸 AI 纯净住宅 (200G专供)` 出口；
 *      - 海外未知域名加密 DoH 解析走海外代理通道，国内域名 (`geosite:cn`) 走国内 DoH，底部采用 `GEOSITE,cn` + `GEOIP,CN,no-resolve` 绝不触发本地运营商 DNS 抢答！
 *   3. 防代理死循环与 Tailscale 保护：自动放行 `v2rayN.exe` / `xray.exe` / `velocore.exe` / `sing-box.exe` / `tailscaled.exe`，支持系统代理与 TUN 模式安全切换。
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
  const aiGroupName = "🇺🇸 AI 纯净住宅 (200G专供)";
  const dailyGroupName = "🌏 日常外网分流 (0耗住宅)";
  const directGroupName = "🏠 国内与大流量直连";

  config["find-process-mode"] = "always";
  config["unified-delay"] = true;
  config["tcp-concurrent"] = true;
  config["ipv6"] = false;

  // 安全 TUN 兜底参数（保持用户在界面上的 TUN 开关状态，若开启则自动使用 mixed 栈并排除 Tailscale 网段）
  const curTunEnable = Boolean(config.tun && config.tun.enable);
  config.tun = Object.assign({}, config.tun || {}, {
    enable: curTunEnable,
    stack: "mixed",
    "auto-route": true,
    "auto-detect-interface": true,
    "dns-hijack": ["any:53", "tcp://any:53"],
    "route-exclude-address": ["100.64.0.0/10"],
  });

  // 彻底根治中国本地运营商 DNS 泄露（绝不让海外/检测域名走 China Mobile/Telecom 本地 DNS）
  const defaultOverseasDohTarget = hasDailyPool ? dailyGroupName : aiGroupName;
  const fakeIpFilter = new Set((config.dns && config.dns["fake-ip-filter"]) || []);
  [
    "*.lan",
    "*.local",
    "*.ts.net",
    "+.pool.ntp.org",
    "time.*.com",
    "ntp.*.com",
    "msftconnecttest.com",
    "msftncsi.com",
    "localhost.ptlogin2.qq.com",
  ].forEach((d) => fakeIpFilter.add(d));

  const aiDohList = [
    `https://1.1.1.1/dns-query#${aiGroupName}`,
    `https://8.8.8.8/dns-query#${aiGroupName}`,
  ];

  config.dns = {
    enable: true,
    listen: "0.0.0.0:1053",
    ipv6: false,
    "enhanced-mode": "fake-ip",
    "fake-ip-range": "198.18.0.1/16",
    "fake-ip-filter": Array.from(fakeIpFilter),
    "respect-rules": true,
    "default-nameserver": ["223.5.5.5", "119.29.29.29"],
    "proxy-server-nameserver": ["https://223.5.5.5/dns-query", "https://doh.pub/dns-query"],
    nameserver: [
      `https://1.1.1.1/dns-query#${defaultOverseasDohTarget}`,
      `https://8.8.8.8/dns-query#${defaultOverseasDohTarget}`,
    ],
    "nameserver-policy": {
      "geosite:cn,private": ["https://223.5.5.5/dns-query", "https://doh.pub/dns-query"],
      "+.anthropic.com": aiDohList,
      "+.claude.ai": aiDohList,
      "+.claude.com": aiDohList,
      "+.claudeusercontent.com": aiDohList,
      "+.openai.com": aiDohList,
      "+.chatgpt.com": aiDohList,
      "+.oaistatic.com": aiDohList,
      "+.oaiusercontent.com": aiDohList,
      "+.auth0.com": aiDohList,
      "+.arkoselabs.com": aiDohList,
      "+.gemini.google.com": aiDohList,
      "+.aistudio.google.com": aiDohList,
      "+.notebooklm.google.com": aiDohList,
      "+.generativelanguage.googleapis.com": aiDohList,
      "+.deepmind.google": aiDohList,
      "+.x.ai": aiDohList,
      "+.grok.com": aiDohList,
      "+.perplexity.ai": aiDohList,
      "+.ipinfo.io": aiDohList,
      "+.ipleak.net": aiDohList,
      "+.browserleaks.com": aiDohList,
      "+.dnsleaktest.com": aiDohList,
      "+.bash.ws": aiDohList,
      "+.ip-api.com": aiDohList,
      "+.ippure.com": aiDohList,
      "+.ping0.cc": aiDohList,
    },
  };

  config["proxy-groups"] = [
    {
      name: aiGroupName,
      type: "fallback",
      url: "https://www.gstatic.com/generate_204",
      interval: 120,
      lazy: true,
      proxies: resiNodes,
    },
    {
      name: dailyGroupName,
      type: "select",
      proxies: hasDailyPool ? [...dailyNodes, "DIRECT"] : [aiGroupName, "DIRECT"],
    },
    {
      name: directGroupName,
      type: "select",
      proxies: ["DIRECT"],
    },
  ];

  config.rules = [
    // 1. 阻断 WebRTC / STUN 端口、入站 QUIC 及 Antigravity / Google Clearcut 后台遥测防偷跑流量
    "AND,((NETWORK,udp),(DST-PORT,443)),REJECT",
    "DOMAIN-KEYWORD,stun,REJECT",
    "AND,((NETWORK,udp),(DST-PORT,3478)),REJECT",
    "AND,((NETWORK,udp),(DST-PORT,19302)),REJECT",
    "AND,((NETWORK,udp),(DST-PORT,5349)),REJECT",
    "DOMAIN-SUFFIX,play.googleapis.com,REJECT",
    "DOMAIN-SUFFIX,firebaselogging-pa.googleapis.com,REJECT",
    "DOMAIN-SUFFIX,firebaselogging.googleapis.com,REJECT",
    "DOMAIN-SUFFIX,clientmetrics-pa.googleapis.com,REJECT",
    "DOMAIN-SUFFIX,crashlyticsreports-pa.googleapis.com,REJECT",
    "AND,((PROCESS-NAME,Antigravity.exe),(DOMAIN,play.google.com)),REJECT",
    "AND,((PROCESS-NAME,language_server.exe),(DOMAIN,play.google.com)),REJECT",
    "AND,((PROCESS-NAME,language_server_windows_x64.exe),(DOMAIN,play.google.com)),REJECT",

    // 2. 防代理软件套娃死循环 + 局域网与 Tailscale 直连保护
    "PROCESS-NAME,v2rayN.exe,DIRECT",
    "PROCESS-NAME,xray.exe,DIRECT",
    "PROCESS-NAME,velocore.exe,DIRECT",
    "PROCESS-NAME,sing-box.exe,DIRECT",
    "PROCESS-NAME,tailscaled.exe,DIRECT",
    "PROCESS-NAME,tailscale.exe,DIRECT",
    "DOMAIN-SUFFIX,ts.net,DIRECT",
    "IP-CIDR,127.0.0.0/8,DIRECT,no-resolve",
    "IP-CIDR,10.0.0.0/8,DIRECT,no-resolve",
    "IP-CIDR,172.16.0.0/12,DIRECT,no-resolve",
    "IP-CIDR,192.168.0.0/16,DIRECT,no-resolve",
    "IP-CIDR,100.64.0.0/10,DIRECT,no-resolve",

    // 3. 电脑端偷跑流量重灾区进程强制直连（0 扣 200G 住宅池！）
    `PROCESS-NAME,douyin.exe,${directGroupName}`,
    `PROCESS-NAME,douyin_tray.exe,${directGroupName}`,
    `PROCESS-NAME,Doubao.exe,${directGroupName}`,
    `PROCESS-NAME,WeChat.exe,${directGroupName}`,
    `PROCESS-NAME,WeChatAppEx.exe,${directGroupName}`,
    `PROCESS-NAME,Weixin.exe,${directGroupName}`,
    `PROCESS-NAME,QQ.exe,${directGroupName}`,
    `PROCESS-NAME,quark.exe,${directGroupName}`,
    `PROCESS-NAME,BaiduNetdisk.exe,${directGroupName}`,
    `PROCESS-NAME,BaiduNetdiskHost.exe,${directGroupName}`,
    `PROCESS-NAME,aDrive.exe,${directGroupName}`,
    `PROCESS-NAME,Thunder.exe,${directGroupName}`,
    `PROCESS-NAME,steam.exe,${directGroupName}`,
    `PROCESS-NAME,steamwebhelper.exe,${directGroupName}`,
    `PROCESS-NAME,EpicGamesLauncher.exe,${directGroupName}`,
    `PROCESS-NAME,OneDrive.exe,${directGroupName}`,
    `PROCESS-NAME,OneDrive.Sync.Service.exe,${directGroupName}`,
    `PROCESS-NAME,WXWork.exe,${directGroupName}`,
    `PROCESS-NAME,WXWorkWeb.exe,${directGroupName}`,
    `DOMAIN-SUFFIX,windowsupdate.com,${directGroupName}`,
    `DOMAIN-SUFFIX,delivery.mp.microsoft.com,${directGroupName}`,
    `DOMAIN-SUFFIX,steamcontent.com,${directGroupName}`,
    `DOMAIN-SUFFIX,byteimg.com,${directGroupName}`,
    `DOMAIN-SUFFIX,bytedance.com,${directGroupName}`,
    `DOMAIN-SUFFIX,douyin.com,${directGroupName}`,
    `DOMAIN-SUFFIX,doubao.com,${directGroupName}`,
    `DOMAIN-SUFFIX,bilibili.com,${directGroupName}`,
    `DOMAIN-SUFFIX,bilivideo.com,${directGroupName}`,
    `DOMAIN-SUFFIX,qq.com,${directGroupName}`,
    `DOMAIN-SUFFIX,weixin.qq.com,${directGroupName}`,
    `DOMAIN-SUFFIX,taobao.com,${directGroupName}`,
    `DOMAIN-SUFFIX,jd.com,${directGroupName}`,
    `DOMAIN-SUFFIX,baidu.com,${directGroupName}`,

    // 4. YouTube 与 Google 非 AI 大体积下载旁路（防止看 4K 视频把共用 200G 住宅池烧穿！）
    `DOMAIN-SUFFIX,googlevideo.com,${dailyGroupName}`,
    `DOMAIN-SUFFIX,youtube.com,${dailyGroupName}`,
    `DOMAIN-SUFFIX,youtu.be,${dailyGroupName}`,
    `DOMAIN-SUFFIX,ytimg.com,${dailyGroupName}`,
    `DOMAIN-SUFFIX,gvt1.com,${dailyGroupName}`,
    `DOMAIN-SUFFIX,gvt2.com,${dailyGroupName}`,
    `DOMAIN-SUFFIX,gvt3.com,${dailyGroupName}`,
    `DOMAIN-SUFFIX,storage.googleapis.com,${dailyGroupName}`,

    // 4.5 国内域名先于 AI 客户端进程规则直连（防止 Antigravity/Cursor 内嵌浏览器访问国内 CDN 误烧 200G 住宅池）
    `GEOSITE,cn,${directGroupName}`,
    `GEOIP,CN,${directGroupName},no-resolve`,

    // 5. 【核心保护】AI 编程工具、AI 对话域名与纯净度检测页走 200GiB 美国纯净住宅专线
    `PROCESS-NAME,Claude.exe,${aiGroupName}`,
    `PROCESS-NAME,claude.exe,${aiGroupName}`,
    `PROCESS-NAME,ChatGPT.exe,${aiGroupName}`,
    `PROCESS-NAME,Codex.exe,${aiGroupName}`,
    `PROCESS-NAME,Cursor.exe,${aiGroupName}`,
    `PROCESS-NAME,Antigravity.exe,${aiGroupName}`,
    `PROCESS-NAME,language_server.exe,${aiGroupName}`,
    `PROCESS-NAME,language_server_windows_x64.exe,${aiGroupName}`,
    `DOMAIN-SUFFIX,anthropic.com,${aiGroupName}`,
    `DOMAIN-SUFFIX,claude.ai,${aiGroupName}`,
    `DOMAIN-SUFFIX,claude.com,${aiGroupName}`,
    `DOMAIN-SUFFIX,claudeusercontent.com,${aiGroupName}`,
    `IP-CIDR,160.79.104.0/21,${aiGroupName},no-resolve`,
    `DOMAIN-SUFFIX,openai.com,${aiGroupName}`,
    `DOMAIN-SUFFIX,chatgpt.com,${aiGroupName}`,
    `DOMAIN-SUFFIX,oaistatic.com,${aiGroupName}`,
    `DOMAIN-SUFFIX,oaiusercontent.com,${aiGroupName}`,
    `DOMAIN-SUFFIX,auth0.com,${aiGroupName}`,
    `DOMAIN-SUFFIX,arkoselabs.com,${aiGroupName}`,
    `DOMAIN,challenges.cloudflare.com,${aiGroupName}`,
    `DOMAIN-SUFFIX,gemini.google.com,${aiGroupName}`,
    `DOMAIN-SUFFIX,aistudio.google.com,${aiGroupName}`,
    `DOMAIN-SUFFIX,notebooklm.google.com,${aiGroupName}`,
    `DOMAIN-SUFFIX,generativelanguage.googleapis.com,${aiGroupName}`,
    `DOMAIN-SUFFIX,daily-cloudcode-pa.googleapis.com,${aiGroupName}`,
    `DOMAIN-SUFFIX,cloudcode-pa.googleapis.com,${aiGroupName}`,
    `DOMAIN-SUFFIX,aicode.googleapis.com,${aiGroupName}`,
    `DOMAIN-SUFFIX,jetski-webchannel.googleapis.com,${aiGroupName}`,
    `DOMAIN-SUFFIX,antigravity.google,${aiGroupName}`,
    `DOMAIN-SUFFIX,deepmind.google,${aiGroupName}`,
    `DOMAIN-SUFFIX,accounts.google.com,${aiGroupName}`,
    `DOMAIN-SUFFIX,x.ai,${aiGroupName}`,
    `DOMAIN-SUFFIX,grok.com,${aiGroupName}`,
    `DOMAIN-SUFFIX,perplexity.ai,${aiGroupName}`,
    `DOMAIN-SUFFIX,cursor.sh,${aiGroupName}`,
    `DOMAIN-SUFFIX,cursor-cdn.com,${aiGroupName}`,
    `DOMAIN-SUFFIX,ipinfo.io,${aiGroupName}`,
    `DOMAIN-SUFFIX,ipleak.net,${aiGroupName}`,
    `DOMAIN-SUFFIX,browserleaks.com,${aiGroupName}`,
    `DOMAIN-SUFFIX,dnsleaktest.com,${aiGroupName}`,
    `DOMAIN-SUFFIX,bash.ws,${aiGroupName}`,
    `DOMAIN-SUFFIX,ip-api.com,${aiGroupName}`,
    `DOMAIN-SUFFIX,ippure.com,${aiGroupName}`,

    // 6. 其余未命中流量兜底走日常外网分流（国内域名与 CN IP 已在第 4.5 步直连，no-resolve 根治本地运营商 DNS 抢答泄露！）
    `MATCH,${dailyGroupName}`,
  ];

  return config;
}
