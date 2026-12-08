/**
 * NENEXU PC 端 200GiB 美国静态住宅专线「零渗水止血 + 零 DNS 泄露 + 安全 TUN 接管 + 日常节点独立切换版 v2.4」全局扩展脚本
 * (Clash Verge Rev / Mihomo Party / FlClash 通用 · 100% 通用零私密信息公开版)
 * ---------------------------------------------------------------------------------------------------------
 * 核心能力：
 *   1. 安全开启 Mihomo TUN (`stack: mixed`) + 原生内核 DNS 路由豁免 (`223.5.5.5/32`, `119.29.29.29/32`)：
 *      - 彻底接管不读 Windows 系统代理的 Go/Rust 进程（如 Antigravity `language_server.exe`），根绝香港/内地真实 IP 裸连风控与回内地断连；
 *      - 豁免 Tailscale (`100.64.0.0/10`)、局域网与原生内核 DNS，杜绝 `MASQUE` 回环与 TUN `Fake-IP` 互咬死循环（严禁在 `nameserver-policy` 中裸配 `100.100.100.100` 以防物理网卡路由黑洞）。
 *   2. 内置本机原生内核回环桥接 (`🔗 本机原生内核回环 (MASQUE)` -> 127.0.0.1:30808)：
 *      - 标准协议日常节点直接由 Mihomo 承载；
 *      - `MASQUE flow` 等专有协议节点通过本机 127.0.0.1:30808 回环接入无界面原生内核 (`velocore.exe`)，支持在 `NENEXU流量管家` 面板内按订阅原名一键切换并核验真实出口！
 *   3. 严格三车道隔离（绝不串流、绝不冒充、绝不回退住宅线）：
 *      - `🇺🇸 AI 纯净住宅 (200G专供)`：Claude / ChatGPT / Codex / Gemini / Cursor / Antigravity 锁死住宅主备组；
 *      - `🌏 日常外网分流 (0耗住宅)`：仅包含日常节点与本机 MASQUE 回环桥，**严禁包含住宅组**（彻底杜绝日常流量回退烧穿 200G 住宅线）；
 *      - `🏠 国内与大流量直连`：B站、Steam、抖音、豆包、微信、Windows 更新与 `GEOSITE,cn` / `GEOIP,CN,no-resolve` 强制直连。
 */
function main(config) {
  if (!config || !Array.isArray(config.proxies) || config.proxies.length === 0) {
    return config;
  }

  const resiRegex = /resip|住宅|att|at&t|isp|static|vimovox/i;
  const origProxies = [...config.proxies];
  let resiNodes = origProxies.filter((p) => p && resiRegex.test(p.name)).map((p) => p.name);
  const hasResidentialOverride = resiNodes.length > 0;
  let dailyNodes = origProxies
    .filter((p) => p && !resiRegex.test(p.name) && p.name !== "🔗 本机原生内核回环 (MASQUE)")
    .map((p) => p.name);

  if (resiNodes.length === 0) {
    resiNodes = origProxies.map((p) => p.name);
    dailyNodes = [];
  }

  const loopbackBridgeName = "🔗 本机原生内核回环 (MASQUE)";
  if (!origProxies.some((p) => p && p.name === loopbackBridgeName)) {
    origProxies.push({
      name: loopbackBridgeName,
      type: "socks5",
      server: "127.0.0.1",
      port: 30808,
      udp: false,
    });
  }
  config.proxies = origProxies;

  const aiGroupName = "🇺🇸 AI 纯净住宅 (200G专供)";
  const dailyGroupName = "🌏 日常外网分流 (0耗住宅)";
  const directGroupName = "🏠 国内与大流量直连";

  config["find-process-mode"] = "always";
  config["unified-delay"] = true;
  config["tcp-concurrent"] = true;
  config["ipv6"] = false;

  // 默认启用安全 TUN 模式（通过 Clash Verge Service 运行），全面接管不读系统代理的 Go/Rust 后端（如 Antigravity language_server.exe）
  // 排除 Tailscale (100.64.0.0/10)、局域网及原生内核 DNS (223.5.5.5/32, 119.29.29.29/32)，杜绝 Fake-IP 回环死锁
  const curTunEnable = config.tun && typeof config.tun.enable === "boolean" ? config.tun.enable : true;
  config.tun = Object.assign({}, config.tun || {}, {
    enable: curTunEnable,
    stack: "mixed",
    "auto-route": true,
    "strict-route": false,
    "auto-detect-interface": true,
    "dns-hijack": ["any:53", "tcp://any:53"],
    "route-exclude-address": [
      "100.64.0.0/10",
      "192.168.0.0/16",
      "127.0.0.0/8",
      "10.0.0.0/8",
      "172.16.0.0/12",
      "223.5.5.5/32",
      "119.29.29.29/32",
    ],
  });

  const fakeIpFilter = new Set((config.dns && config.dns["fake-ip-filter"]) || []);
  [
    "*.lan",
    "*.local",
    "*.ts.net",
    "+.cybergalaxy.me",
    "+.younai-ytl.shop",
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
      `https://1.1.1.1/dns-query#${dailyGroupName}`,
      `https://8.8.8.8/dns-query#${dailyGroupName}`,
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

  // 日常分流组严禁混入住宅组，杜绝日常大流量意外回退至 200G 住宅专线
  const dailyCandidates = [loopbackBridgeName, ...dailyNodes, "DIRECT"];

  config["proxy-groups"] = [
    {
      name: aiGroupName,
      type: "fallback",
      url: "https://www.gstatic.com/generate_204",
      interval: 120,
      lazy: false,
      proxies: resiNodes,
    },
    {
      name: dailyGroupName,
      type: "select",
      proxies: dailyCandidates,
    },
    {
      name: directGroupName,
      type: "select",
      proxies: ["DIRECT"],
    },
  ];

  config.rules = [
    // 1. 最高优先级：防代理内核套娃死循环 + 局域网与 Tailscale 直连保护（必须置于 UDP 443 REJECT 之上，确保 TUN 开启时 velocore MASQUE HTTP/3 不被误杀！）
    "PROCESS-NAME,velocore.exe,DIRECT",
    "PROCESS-NAME,v2rayN.exe,DIRECT",
    "PROCESS-NAME,xray.exe,DIRECT",
    "PROCESS-NAME,sing-box.exe,DIRECT",
    "PROCESS-NAME,tailscaled.exe,DIRECT",
    "PROCESS-NAME,tailscale.exe,DIRECT",
    "PROCESS-NAME,tailscale-ipn.exe,DIRECT",
    "PROCESS-NAME,parsecd.exe,DIRECT",
    "PROCESS-NAME,pservice.exe,DIRECT",
    "PROCESS-NAME,GameViewer.exe,DIRECT",
    "DOMAIN-SUFFIX,ts.net,DIRECT",
    "IP-CIDR,127.0.0.0/8,DIRECT,no-resolve",
    "IP-CIDR,10.0.0.0/8,DIRECT,no-resolve",
    "IP-CIDR,172.16.0.0/12,DIRECT,no-resolve",
    "IP-CIDR,192.168.0.0/16,DIRECT,no-resolve",
    "IP-CIDR,100.64.0.0/10,DIRECT,no-resolve",

    // 2. 阻断浏览器/应用 QUIC、WebRTC STUN 侧漏与 Google 高频遥测上报
    "AND,((NETWORK,udp),(DST-PORT,443)),REJECT",
    "DOMAIN-KEYWORD,stun,REJECT",
    "AND,((NETWORK,udp),(DST-PORT,3478)),REJECT",
    "AND,((NETWORK,udp),(DST-PORT,19302)),REJECT",
    "AND,((NETWORK,udp),(DST-PORT,5349)),REJECT",
    "DOMAIN,play.googleapis.com,REJECT",
    "DOMAIN,firebaselogging-pa.googleapis.com,REJECT",
    "DOMAIN,clientmetrics-pa.googleapis.com,REJECT",
    "DOMAIN,crashlyticsreports-pa.googleapis.com,REJECT",

    // 3. 国内与大流量进程/域名强制直连（B站、Steam、抖音、豆包、微信 0 扣住宅池）
    `PROCESS-NAME,douyin.exe,${directGroupName}`,
    `PROCESS-NAME,douyin_tray.exe,${directGroupName}`,
    `PROCESS-NAME,Doubao.exe,${directGroupName}`,
    `PROCESS-NAME,WeChat.exe,${directGroupName}`,
    `PROCESS-NAME,WeChatAppEx.exe,${directGroupName}`,
    `PROCESS-NAME,Weixin.exe,${directGroupName}`,
    `PROCESS-NAME,WXWork.exe,${directGroupName}`,
    `PROCESS-NAME,WXWorkWeb.exe,${directGroupName}`,
    `PROCESS-NAME,Feishu.exe,${directGroupName}`,
    `PROCESS-NAME,JianyingPro.exe,${directGroupName}`,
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
    `DOMAIN-SUFFIX,windowsupdate.com,${directGroupName}`,
    `DOMAIN-SUFFIX,delivery.mp.microsoft.com,${directGroupName}`,
    `DOMAIN-SUFFIX,steamcontent.com,${directGroupName}`,
    `DOMAIN-SUFFIX,steamserver.net,${directGroupName}`,
    `DOMAIN-SUFFIX,byteimg.com,${directGroupName}`,
    `DOMAIN-SUFFIX,bytedance.com,${directGroupName}`,
    `DOMAIN-SUFFIX,douyin.com,${directGroupName}`,
    `DOMAIN-SUFFIX,doubao.com,${directGroupName}`,
    `DOMAIN-SUFFIX,bilibili.com,${directGroupName}`,
    `DOMAIN-SUFFIX,bilivideo.com,${directGroupName}`,
    `DOMAIN-SUFFIX,hdslb.com,${directGroupName}`,
    `DOMAIN-SUFFIX,qq.com,${directGroupName}`,
    `DOMAIN-SUFFIX,weixin.qq.com,${directGroupName}`,
    `DOMAIN-SUFFIX,feishu.cn,${directGroupName}`,
    `DOMAIN-SUFFIX,larksuite.com,${directGroupName}`,
    `DOMAIN-SUFFIX,taobao.com,${directGroupName}`,
    `DOMAIN-SUFFIX,jd.com,${directGroupName}`,
    `DOMAIN-SUFFIX,baidu.com,${directGroupName}`,

    // 4. YouTube 与 Google 非 AI 大体积下载走日常外网分流（支持按节点切换，0 扣 200G 住宅池）
    `DOMAIN-SUFFIX,googlevideo.com,${dailyGroupName}`,
    `DOMAIN-SUFFIX,youtube.com,${dailyGroupName}`,
    `DOMAIN-SUFFIX,youtu.be,${dailyGroupName}`,
    `DOMAIN-SUFFIX,ytimg.com,${dailyGroupName}`,
    `DOMAIN-SUFFIX,gvt1.com,${dailyGroupName}`,
    `DOMAIN-SUFFIX,gvt2.com,${dailyGroupName}`,
    `DOMAIN-SUFFIX,gvt3.com,${dailyGroupName}`,

    // 5. 【核心保护】AI 编程工具与 AI 对话域名锁死 200GiB 美国纯净住宅专线（含 Antigravity Go 后端 language_server.exe）
    `PROCESS-NAME,Claude.exe,${aiGroupName}`,
    `PROCESS-NAME,claude.exe,${aiGroupName}`,
    `PROCESS-NAME,ChatGPT.exe,${aiGroupName}`,
    `PROCESS-NAME,Codex.exe,${aiGroupName}`,
    `PROCESS-NAME,Cursor.exe,${aiGroupName}`,
    `PROCESS-NAME,Antigravity.exe,${dailyGroupName}`,
    `PROCESS-NAME,language_server.exe,${dailyGroupName}`,
    `PROCESS-NAME,language_server_windows_x64.exe,${dailyGroupName}`,
    `PROCESS-NAME,Telegram.exe,${dailyGroupName}`,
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
    `DOMAIN-SUFFIX,generativelanguage.googleapis.com,${dailyGroupName}`,
    `DOMAIN-SUFFIX,antigravity.google,${dailyGroupName}`,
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

    // 6. 国内直连 + 日常外网兜底（严禁本地运营商 DNS 抢答泄露）
    `GEOSITE,cn,${directGroupName}`,
    `GEOIP,CN,${directGroupName},no-resolve`,
    `MATCH,${dailyGroupName}`,
  ];

  if (hasResidentialOverride) {
    config.proxies.push({
      name: "NENEXU-Residential-Mode", type: "rematch",
      "target-rematch-name": "nenexu-quota", "target-sub-rule": "nenexu-quota-residential",
    });
    config["proxy-groups"].push(
      { name: "NENEXU-Quota-Mode", type: "select", proxies: ["PASS", "NENEXU-Residential-Mode"] },
      { name: "NENEXU-Quota-Residential", type: "select", proxies: [aiGroupName] },
    );
    config["sub-rules"] = Object.assign({}, config["sub-rules"], {
      "nenexu-quota-residential": ["NETWORK,udp,REJECT", "MATCH,NENEXU-Quota-Residential"],
    });
    const beforePublicTraffic = config.rules.indexOf(`PROCESS-NAME,douyin.exe,${directGroupName}`);
    config.rules.splice(beforePublicTraffic, 0,
      "DOMAIN,localhost,DIRECT", "DOMAIN-SUFFIX,lan,DIRECT", "DOMAIN-SUFFIX,local,DIRECT",
      "MATCH,NENEXU-Quota-Mode",
    );
  }

  return config;
}
