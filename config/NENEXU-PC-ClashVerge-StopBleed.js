/**
 * NENEXU PC 端 200GiB 美国静态住宅专线「三车道顶层防漏 + 美区 1x 智能推荐容灾池 v2.4.12」全局扩展脚本
 * (Clash Verge Rev / Mihomo Party / FlClash 通用 · 100% 脱敏零私密信息公开版)
 * ---------------------------------------------------------------------------------------------------------
 * 核心安全保障（LLM Council 10-Agent 终审版）：
 *   1. 永久废除危险的全局「临时全走 200G」劫持组与全局 UDP 黑洞，杜绝忘记关开关烧穿共用 200GiB 住宅池；
 *   2. 端口 :7898 与 Claude 独立进程置顶焊死在所有国内/网易/应用规则之上，确保 Claude Web 专窗与 Claude Code 100% 锁定美国纯净静态住宅；
 *   3. 安全 Meta TUN (`stack: gvisor`, `strict-route: false`) 接管 Go/Rust 底层进程（如 Antigravity `language_server.exe` 与语音流），避免 Windows 公用防火墙拦截 `mixed/system` TCP 栈；
 *      豁免 Tailscale (`100.64.0.0/10`)、标准局域网 (`192.168.0.0/16`) 与原生内核 DNS (`223.5.5.5/32`, `119.29.29.29/32`)；
 *   4. 统一接管 IP 检测站子探针 (`ip138.com` / `ipip.net` / `net.coffee` / `ping0.cc`) 至美区日常池，消除双栈探测虚惊；
 *   5. 日常车道 (`US-Workhorse`) 仅收纳非住宅 1x 真美区节点（自动剔除送中与欧洲广播伪美区节点）与本机原生回环桥 (`127.0.0.1:30808`)，物理级杜绝回退烧穿 200G 住宅池。
 */
function main(config) {
  if (!config || !Array.isArray(config.proxies)) {
    return config;
  }

  const resiRegex = /resip|住宅|att|at&t|isp|static|vimovox|200g/i;
  const badMultRegex = /(\d+\s*倍|[2-9]\d*x|[2-9]x|倍率)/i;
  const nonUsRegex = /(香港|台湾|新加坡|日本|韩国|英国|德国|土耳其|印度|马来|亚洲|俄罗斯|法国|加拿大|澳大利亚|爱沙尼亚|\bHK\b|\bSG\b|\bTW\b|\bJP\b|\bKR\b|\bEE\b)/i;
  const usRegex = /(美国|\bUS\b|United States)/i;
  const poisonedNodeRegex = /(1060sk|1061sk|1072原生|bluevps)/i;
  const poisonedServerRegex = /^(154\.83\.|182\.16\.69\.|38\.143\.109\.|62\.204\.)/;

  const origProxies = config.proxies.filter(
    (p) => p && p.name && !p.name.startsWith("NENEXU-Residential") && !p.name.startsWith("NENEXU-Quota")
  );

  let attNodes = origProxies.filter((p) => resiRegex.test(p.name)).map((p) => p.name);
  if (attNodes.length === 0 && origProxies.length > 0) {
    attNodes = origProxies.map((p) => p.name);
  }

  const bridgeName = "US-VeloCore-Bridge";
  if (!origProxies.some((p) => p.name === bridgeName)) {
    origProxies.push({
      name: bridgeName,
      type: "socks5",
      server: "127.0.0.1",
      port: 30808,
      udp: false,
    });
  }

  const extraUsDaily = origProxies
    .filter(
      (p) =>
        p.name !== bridgeName &&
        !resiRegex.test(p.name) &&
        usRegex.test(p.name) &&
        !nonUsRegex.test(p.name) &&
        !badMultRegex.test(p.name) &&
        !poisonedNodeRegex.test(p.name) &&
        !poisonedServerRegex.test(String(p.server || ""))
    )
    .map((p) => p.name);

  const whNames = [bridgeName, ...extraUsDaily];
  config.proxies = origProxies;
  delete config["sub-rules"];

  config.listeners = [
    {
      name: "claude-att-7898",
      type: "mixed",
      port: 7898,
      listen: "127.0.0.1",
      udp: false,
    },
  ];

  config["find-process-mode"] = "always";
  config["unified-delay"] = true;
  config["tcp-concurrent"] = true;
  config["ipv6"] = false;

  config.tun = Object.assign({}, config.tun || {}, {
    enable: true,
    stack: "gvisor",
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

  const fif = new Set(
    ((config.dns && config.dns["fake-ip-filter"]) || []).filter((d) => !/xiaohongshu|xhslink|gov\.cn|chinatax|gdzwfw|gsxt|ccopyright/i.test(String(d)))
  );
  [
    "*.lan",
    "*.local",
    "*.ts.net",
    "+.ts.net",
    "+.tailscale.com",
    "+.tailscale.io",
    "controlplane.tailscale.com",
    "log.tailscale.io",
    "login.tailscale.com",
    "+.nenexu.com",
    "+.nip.io",
    "*.docker.internal",
    "+.pool.ntp.org",
    "time.*.com",
    "ntp.*.com",
    "msftconnecttest.com",
    "msftncsi.com",
    "localhost.ptlogin2.qq.com",
    "*.weixin.qq.com",
    "+.weixin.qq.com",
    "+.wechat.com",
    "+.wx.qq.com",
    "+.qpic.cn",
    "+.qlogo.cn",
    "+.servicewechat.com",
    "+.gtimg.cn",
    "+.tenpay.com",
    "+.douyin.com",
    "+.douyinvod.com",
    "+.douyincdn.com",
    "+.douyinpic.com",
    "+.douyinstatic.com",
    "+.douyinliving.com",
    "+.douyinec.com",
    "+.douyinact.com",
    "+.douyinfe.com",
    "+.idouyinvod.com",
    "+.iesdouyin.com",
    "+.zjcdn.com",
    "+.zijieapi.com",
    "+.snssdk.com",
    "+.amemv.com",
    "+.byteimg.com",
    "+.bytedance.com",
    "+.bytegecko.com",
    "+.bytegoofy.com",
    "+.bytescm.com",
    "+.bytetos.com",
    "+.bytefcdnrd.com",
    "+.bytecdntp.com",
    "+.bytedcdn.com",
    "+.byted-static.com",
    "+.byteeffecttos.com",
    "+.bytehwm.com",
    "+.bytetcc.com",
    "+.bytednsdoc.com",
    "+.bytevcloudapi.com",
    "+.ibytedapm.com",
    "+.smtcdns.com",
    "+.jomodns.com",
    "+.ctcdn.com.cn",
    "+.yhgfb-cn-static.com",
    "+.applogcdn.com",
    "+.ecombdimg.com",
    "+.ecombdstatic.com",
    "+.ecombdapi.com",
    "+.toutiaostatic.com",
    "+.toutiaoimg.com",
    "+.toutiaovod.com",
    "+.huoshanvod.com",
    "+.huoshanimg.com",
    "+.huoshanstatic.com",
    "+.ixigua.com",
    "+.ixiguavod.com",
    "+.bdxiguavod.com",
    "+.bdxiguastatic.com",
    "+.bdxiguaimg.com",
    "+.volcvideo.com",
    "+.volccdn.com",
    "+.volcimagex.com",
    "+.ndcpp.com",
    "+.feelgood.cn",
    "+.bdurl.net",
    "+.pstatp.com",
    "+.searchpstatp.com",
    "+.bilivideo.com",
    "+.hdslb.com",
    "+.xhscdn.com",
    "+.alicdn.com",
    "+.yximgs.com",
  ].forEach((d) => fif.add(d));

  config.dns = Object.assign({}, config.dns || {}, {
    enable: true,
    "use-hosts": true,
    listen: "0.0.0.0:1053",
    ipv6: false,
    "enhanced-mode": "fake-ip",
    "fake-ip-range": "198.18.0.1/16",
    "fake-ip-filter": Array.from(fif),
    "respect-rules": false,
    "default-nameserver": ["119.29.29.29", "223.5.5.5"],
    nameserver: ["119.29.29.29", "223.5.5.5", "https://doh.pub/dns-query"],
    "proxy-server-nameserver": ["119.29.29.29", "223.5.5.5"],
    "nameserver-policy": Object.assign({}, (config.dns && config.dns["nameserver-policy"]) || {}, {
      "+.ts.net": ["100.100.100.100", "119.29.29.29"],
      "+.nenexu.com": ["119.29.29.29", "223.5.5.5"],
      "+.nip.io": ["119.29.29.29", "223.5.5.5"],
      "geosite:cn,private": ["119.29.29.29", "223.5.5.5"],
      "+.youtube.com": ["https://1.1.1.1/dns-query#Global-Direct-First", "https://8.8.8.8/dns-query#Global-Direct-First"],
      "+.googlevideo.com": ["https://1.1.1.1/dns-query#Global-Direct-First", "https://8.8.8.8/dns-query#Global-Direct-First"],
      "+.ytimg.com": ["https://1.1.1.1/dns-query#Global-Direct-First", "https://8.8.8.8/dns-query#Global-Direct-First"],
      "+.youtu.be": ["https://1.1.1.1/dns-query#Global-Direct-First", "https://8.8.8.8/dns-query#Global-Direct-First"],
      "+.gvt1.com": ["https://1.1.1.1/dns-query#Global-Direct-First", "https://8.8.8.8/dns-query#Global-Direct-First"],
      "+.gvt2.com": ["https://1.1.1.1/dns-query#Global-Direct-First", "https://8.8.8.8/dns-query#Global-Direct-First"],
      "+.gvt3.com": ["https://1.1.1.1/dns-query#Global-Direct-First", "https://8.8.8.8/dns-query#Global-Direct-First"],
      "+.ggpht.com": ["https://1.1.1.1/dns-query#Global-Direct-First", "https://8.8.8.8/dns-query#Global-Direct-First"],
      "+.youtubei.googleapis.com": ["https://1.1.1.1/dns-query#Global-Direct-First", "https://8.8.8.8/dns-query#Global-Direct-First"],
    }),
  });

  config["proxy-groups"] = [
    {
      name: "Proxy",
      type: "select",
      proxies: ["US-Workhorse", "ATT-Residential", "DIRECT"],
    },
    {
      name: "ATT-Residential",
      type: "fallback",
      url: "https://www.gstatic.com/generate_204",
      interval: 120,
      lazy: false,
      proxies: attNodes,
    },
    {
      name: "US-Workhorse",
      type: "select",
      proxies: ["US-Workhorse-Auto", ...whNames],
    },
    {
      name: "US-Workhorse-Auto",
      type: "fallback",
      url: "https://www.gstatic.com/generate_204",
      interval: 180,
      lazy: false,
      proxies: whNames,
    },
    {
      name: "Global-Direct-First",
      type: "fallback",
      url: "https://www.youtube.com/generate_204",
      interval: 60,
      lazy: false,
      proxies: ["DIRECT", "US-Workhorse-Auto"],
    },
    {
      name: "CN-Domestic",
      type: "select",
      proxies: ["DIRECT"],
    },
    {
      name: "CN-Mainland-Geo",
      type: "fallback",
      url: "http://connect.rom.miui.com/generate_204",
      interval: 60,
      lazy: false,
      proxies: ["DIRECT"],
    },
    {
      name: "Douyin-Video",
      type: "select",
      proxies: ["DIRECT"],
    },
  ];

  config.rules = [
    // 0. Rule 0 Tailscale Anti-Deadlock Bypass (never trapped by TUN / Fake-IP at boot)
    "PROCESS-NAME,tailscaled.exe,DIRECT",
    "PROCESS-NAME,tailscale.exe,DIRECT",
    "PROCESS-NAME,tailscale-ipn.exe,DIRECT",
    "DOMAIN-SUFFIX,tailscale.com,DIRECT",
    "DOMAIN-SUFFIX,tailscale.io,DIRECT",
    "IP-CIDR,100.64.0.0/10,DIRECT,no-resolve",

    // 1. Core Proxy/Mesh Anti-Loop & Standard RFC1918 Direct Protection
    "PROCESS-NAME,velocore.exe,DIRECT",
    "PROCESS-NAME,v2rayN.exe,DIRECT",
    "PROCESS-NAME,xray.exe,DIRECT",
    "PROCESS-NAME,sing-box.exe,DIRECT",
    "DOMAIN,localhost,DIRECT",
    "DOMAIN-SUFFIX,lan,DIRECT",
    "DOMAIN-SUFFIX,local,DIRECT",
    "DOMAIN-SUFFIX,ts.net,DIRECT",
    "DOMAIN-SUFFIX,nenexu.com,DIRECT",
    "DOMAIN-SUFFIX,nip.io,DIRECT",
    "IP-CIDR,127.0.0.0/8,DIRECT,no-resolve",
    "IP-CIDR,10.0.0.0/8,DIRECT,no-resolve",
    "IP-CIDR,172.16.0.0/12,DIRECT,no-resolve",
    "IP-CIDR,192.168.0.0/16,DIRECT,no-resolve",

    // 1.8 Quota Shield: Bypass 370MB Claude Desktop MSIX installer updates (downloads.claude.ai) & telemetry to US-Workhorse / REJECT
    "DOMAIN,downloads.claude.ai,US-Workhorse",
    "DOMAIN,downloads.anthropic.com,US-Workhorse",
    "DOMAIN,a-cdn.anthropic.com,US-Workhorse",
    "DOMAIN-SUFFIX,sentry.io,REJECT",
    "DOMAIN-SUFFIX,datadoghq.com,REJECT",

    // 2. Lane 1 TOP-PRIORITY HERMETIC CAGE: Port 7898 & Standalone Claude -> ATT-Residential
    "IN-PORT,7898,ATT-Residential",
    "PROCESS-NAME,Claude.exe,ATT-Residential",
    "PROCESS-NAME,claude.exe,ATT-Residential",

    // 3. Remote Desktop Streaming Direct / Domestic Bypass
    "PROCESS-NAME,parsecd.exe,DIRECT",
    "PROCESS-NAME,pservice.exe,DIRECT",
    "PROCESS-NAME,ToDesk.exe,DIRECT",
    "DOMAIN-SUFFIX,todesk.com,DIRECT",
    "PROCESS-NAME,GameViewer.exe,CN-Domestic",
    "PROCESS-NAME,GameViewerService.exe,CN-Domestic",
    "PROCESS-NAME,GameViewerServer.exe,CN-Domestic",
    "PROCESS-NAME,GameViewerLauncher.exe,CN-Domestic",
    "PROCESS-NAME,GameViewerHealthd.exe,CN-Domestic",
    "DOMAIN-SUFFIX,uuremote.com,CN-Domestic",

    // 3.5 Domestic Seller / Office / IM / Drive / Direct Process Fast-Lane
    // Block broken cross-border QUIC (UDP:443) specifically on Douyin/PCDN video & live streams so player uses instant multi-stream TCP TLS 1.3
    "AND,((OR,((PROCESS-NAME,douyin.exe),(PROCESS-NAME,douyin_tray.exe),(DOMAIN-SUFFIX,douyinvod.com),(DOMAIN-SUFFIX,douyincdn.com),(DOMAIN-SUFFIX,douyinliving.com),(DOMAIN-SUFFIX,bytefcdnrd.com),(DOMAIN-SUFFIX,smtcdns.com),(DOMAIN-SUFFIX,zjcdn.com),(DOMAIN-SUFFIX,ctcdn.com.cn))),(NETWORK,udp),(DST-PORT,443)),REJECT",
    // Placed ABOVE browser/AI anti-leak UDP:443 QUIC + STUN + HTTPDNS REJECT rules so WeChat/QQ/Feishu/DingTalk/Doubao/Netdisk/Steam/OneDrive
    // achieve millisecond latency while browsers & overseas AI apps remain strictly protected below.
    "PROCESS-NAME,OneDrive.exe,DIRECT",
    "PROCESS-NAME,OneDrive.Sync.Service.exe,DIRECT",
    "PROCESS-NAME,steam.exe,DIRECT",
    "PROCESS-NAME,steamwebhelper.exe,DIRECT",
    "PROCESS-NAME,douyin.exe,Douyin-Video",
    "PROCESS-NAME,douyin_tray.exe,Douyin-Video",
    "PROCESS-NAME,douyin_guard.exe,Douyin-Video",
    "PROCESS-NAME,webcast_mate.exe,Douyin-Video",
    "PROCESS-NAME,MediaSDK_Server.exe,Douyin-Video",
    "PROCESS-NAME,AliWorkbench.exe,CN-Domestic",
    "PROCESS-NAME,AliRender.exe,CN-Domestic",
    "PROCESS-NAME,AliApp.exe,CN-Domestic",
    "PROCESS-NAME,Qianniu.exe,CN-Domestic",
    "PROCESS-NAME,AlibabaProtect.exe,CN-Domestic",
    "PROCESS-NAME,AlibabaProtectCon.exe,CN-Domestic",
    "PROCESS-NAME,AliProtectUpdate.exe,CN-Domestic",
    "PROCESS-NAME,Feishu.exe,CN-Domestic",
    "PROCESS-NAME,Lark.exe,CN-Domestic",
    "PROCESS-NAME,DingTalk.exe,CN-Domestic",
    "PROCESS-NAME,Doubao.exe,CN-Domestic",
    "PROCESS-NAME,ImeService.exe,CN-Domestic",
    "PROCESS-NAME,jimeng-novel.exe,CN-Domestic",
    "PROCESS-NAME,JianyingPro.exe,CN-Domestic",
    "PROCESS-NAME,BaiduNetdisk.exe,CN-Domestic",
    "PROCESS-NAME,BaiduNetdiskHost.exe,CN-Domestic",
    "PROCESS-NAME,baidunetdiskhost.exe,CN-Domestic",
    "PROCESS-NAME,BaiduNetdiskUnite.exe,CN-Domestic",
    "PROCESS-NAME,YunDetectService.exe,CN-Domestic",
    "PROCESS-NAME,WeChat.exe,CN-Domestic",
    "PROCESS-NAME,WeChatAppEx.exe,CN-Domestic",
    "PROCESS-NAME,Weixin.exe,CN-Domestic",
    "PROCESS-NAME,WXWork.exe,CN-Domestic",
    "PROCESS-NAME,WXWorkWeb.exe,CN-Domestic",
    "PROCESS-NAME,WXDrive.exe,CN-Domestic",
    "PROCESS-NAME,wecom-agent.exe,CN-Domestic",
    "PROCESS-NAME,WeMail.exe,CN-Domestic",
    "PROCESS-NAME,WeMailNode.exe,CN-Domestic",
    "PROCESS-NAME,wetype_renderer.exe,CN-Domestic",
    "PROCESS-NAME,wetype_server.exe,CN-Domestic",
    "PROCESS-NAME,wetype_update.exe,CN-Domestic",
    "PROCESS-NAME,QQ.exe,CN-Domestic",
    "PROCESS-NAME,TIM.exe,CN-Domestic",
    "PROCESS-NAME,cloudmusic.exe,CN-Domestic",
    "PROCESS-NAME,quark.exe,CN-Domestic",
    "PROCESS-NAME,quark_swap_util.exe,CN-Domestic",
    "PROCESS-NAME,Thunder.exe,CN-Domestic",
    "PROCESS-NAME,HnOfficeCenterTray.exe,CN-Domestic",
    "PROCESS-NAME,HnCloudService.exe,CN-Domestic",
    "PROCESS-NAME,Servyoubgup.exe,CN-Mainland-Geo",
    "PROCESS-NAME,ntax.exe,CN-Mainland-Geo",
    "PROCESS-NAME,etax.exe,CN-Mainland-Geo",
    "PROCESS-NAME,ChinaportClient.exe,CN-Mainland-Geo",

    // 4. Anti-QUIC, Anti-WebRTC STUN & Google Telemetry Hard-Block (Browsers & Overseas AI clients only)
    "AND,((NETWORK,udp),(DST-PORT,443)),REJECT",
    "DOMAIN-KEYWORD,stun,REJECT",
    "AND,((NETWORK,udp),(DST-PORT,3478)),REJECT",
    "AND,((NETWORK,udp),(DST-PORT,19302)),REJECT",
    "AND,((NETWORK,udp),(DST-PORT,5349)),REJECT",
    "DOMAIN,play.googleapis.com,REJECT",
    "DOMAIN,firebaselogging-pa.googleapis.com,REJECT",
    "DOMAIN,clientmetrics-pa.googleapis.com,REJECT",
    "DOMAIN,crashlyticsreports-pa.googleapis.com,REJECT",
    "DOMAIN,httpdns.baishancloud.com,REJECT",
    "DOMAIN,httpdns-sc.aliyuncs.com,REJECT",
    "IP-CIDR,119.29.29.98/32,REJECT,no-resolve",
    "IP-CIDR,119.29.29.99/32,REJECT,no-resolve",

    // 5.5 Antigravity, Coding Harnesses & Strict Residential AI Domains (Claude & Meta Muse)
    "PROCESS-NAME,Antigravity.exe,US-Workhorse",
    "PROCESS-NAME,language_server.exe,US-Workhorse",
    "PROCESS-NAME,language_server_windows_x64.exe,US-Workhorse",
    "PROCESS-NAME,ChatGPT.exe,US-Workhorse",
    "PROCESS-NAME,Codex.exe,US-Workhorse",
    "PROCESS-NAME,codex.exe,US-Workhorse",
    "PROCESS-NAME,opencode.exe,US-Workhorse",
    "PROCESS-NAME,openclaw.exe,US-Workhorse",
    "PROCESS-NAME,amp.exe,US-Workhorse",
    "PROCESS-NAME,omp.exe,US-Workhorse",
    "PROCESS-NAME,copilot-runtime.exe,US-Workhorse",
    "PROCESS-NAME,Cursor.exe,US-Workhorse",
    "PROCESS-NAME,Windsurf.exe,US-Workhorse",
    "PROCESS-NAME,Zed.exe,US-Workhorse",
    "DOMAIN-SUFFIX,anthropic.com,ATT-Residential",
    "DOMAIN-SUFFIX,claude.ai,ATT-Residential",
    "DOMAIN-SUFFIX,claude.com,ATT-Residential",
    "DOMAIN-SUFFIX,claudeusercontent.com,ATT-Residential",
    "DOMAIN-SUFFIX,usefathom.com,ATT-Residential",
    "DOMAIN-SUFFIX,muse.ai,ATT-Residential",
    "IP-CIDR,160.79.104.0/21,ATT-Residential,no-resolve",

    // 6. IP Diagnostic Sub-Probes -> US-Workhorse (prevents split-probe false alarms on ip.net.coffee)
    "DOMAIN-SUFFIX,ip138.com,US-Workhorse",
    "DOMAIN-SUFFIX,ip.cn,US-Workhorse",
    "DOMAIN-SUFFIX,ipw.cn,US-Workhorse",
    "DOMAIN-SUFFIX,ipip.net,US-Workhorse",
    "DOMAIN-SUFFIX,cip.cc,US-Workhorse",
    "DOMAIN-SUFFIX,ping0.cc,US-Workhorse",
    "DOMAIN-SUFFIX,ipchaxun.com,US-Workhorse",
    "DOMAIN-SUFFIX,speedtest.cn,US-Workhorse",
    "DOMAIN-SUFFIX,realip.cc,US-Workhorse",
    "DOMAIN-SUFFIX,vore.top,US-Workhorse",
    "DOMAIN-SUFFIX,ip.sb,US-Workhorse",
    "DOMAIN-SUFFIX,ipwho.is,US-Workhorse",
    "DOMAIN-SUFFIX,net.coffee,US-Workhorse",
    "DOMAIN-SUFFIX,cleanip.io,US-Workhorse",

    // 6.5 Mainland-GeoIP Signaling & Statutory Government/E-Tax Portals
    "DOMAIN-SUFFIX,xiaohongshu.com,CN-Mainland-Geo",
    "DOMAIN-SUFFIX,xiaohongshu.net,CN-Mainland-Geo",
    "DOMAIN-SUFFIX,xhslink.com,CN-Mainland-Geo",
    "DOMAIN-SUFFIX,gov.cn,CN-Mainland-Geo",
    "DOMAIN-SUFFIX,chinatax.gov.cn,CN-Mainland-Geo",
    "DOMAIN-SUFFIX,gdzwfw.gov.cn,CN-Mainland-Geo",
    "DOMAIN-SUFFIX,gsxt.gov.cn,CN-Mainland-Geo",
    "DOMAIN-SUFFIX,creditchina.gov.cn,CN-Mainland-Geo",
    "DOMAIN-SUFFIX,ccopyright.com.cn,CN-Mainland-Geo",
    "DOMAIN-SUFFIX,ccopyright.com,CN-Mainland-Geo",
    "DOMAIN-SUFFIX,pbccrc.org.cn,CN-Mainland-Geo",
    "DOMAIN-SUFFIX,singlewindow.cn,CN-Mainland-Geo",
    "DOMAIN-SUFFIX,12306.cn,CN-Mainland-Geo",
    "DOMAIN-SUFFIX,12306.com,CN-Mainland-Geo",
    "DOMAIN-SUFFIX,chsi.com.cn,CN-Mainland-Geo",
    "DOMAIN-SUFFIX,chsi.cn,CN-Mainland-Geo",
    "DOMAIN-SUFFIX,neea.edu.cn,CN-Mainland-Geo",
    "DOMAIN-SUFFIX,chinacourt.org,CN-Mainland-Geo",

    // 6.8 Dedicated Douyin Video/Live/PCDN Lane (cleanroom default DIRECT; homelab routes via Douyin-GZ-Auto -> DIRECT fallback)
    "DOMAIN-SUFFIX,douyin.com,Douyin-Video",
    "DOMAIN-SUFFIX,iesdouyin.com,Douyin-Video",
    "DOMAIN-SUFFIX,douyinvod.com,Douyin-Video",
    "DOMAIN-SUFFIX,douyincdn.com,Douyin-Video",
    "DOMAIN-SUFFIX,douyinpic.com,Douyin-Video",
    "DOMAIN-SUFFIX,douyinstatic.com,Douyin-Video",
    "DOMAIN-SUFFIX,douyinliving.com,Douyin-Video",
    "DOMAIN-SUFFIX,douyinec.com,Douyin-Video",
    "DOMAIN-SUFFIX,douyinact.com,Douyin-Video",
    "DOMAIN-SUFFIX,douyinfe.com,Douyin-Video",
    "DOMAIN-SUFFIX,idouyinvod.com,Douyin-Video",
    "DOMAIN-SUFFIX,zjcdn.com,Douyin-Video",
    "DOMAIN-SUFFIX,bytefcdnrd.com,Douyin-Video",
    "DOMAIN-SUFFIX,smtcdns.com,Douyin-Video",
    "DOMAIN-SUFFIX,ctcdn.com.cn,Douyin-Video",
    "DOMAIN-SUFFIX,jomodns.com,Douyin-Video",
    "DOMAIN-SUFFIX,toutiaovod.com,Douyin-Video",
    "DOMAIN-SUFFIX,huoshanvod.com,Douyin-Video",
    "DOMAIN-SUFFIX,ixiguavod.com,Douyin-Video",
    "DOMAIN-SUFFIX,bdxiguavod.com,Douyin-Video",
    "DOMAIN-SUFFIX,volcvideo.com,Douyin-Video",

    // 7. Lane 2: Domestic E-Commerce, Chinese LLMs (.com) & High-Bandwidth Downloads -> CN-Domestic / DIRECT
    "DOMAIN-SUFFIX,taobao.com,CN-Domestic",
    "DOMAIN-SUFFIX,tmall.com,CN-Domestic",
    "DOMAIN-SUFFIX,alicdn.com,CN-Domestic",
    "DOMAIN-SUFFIX,alibaba.com,CN-Domestic",
    "DOMAIN-SUFFIX,1688.com,CN-Domestic",
    "DOMAIN-SUFFIX,aliyun.com,CN-Domestic",
    "DOMAIN-SUFFIX,aliyuncs.com,CN-Domestic",
    "DOMAIN-SUFFIX,alibabacloud.com,CN-Domestic",
    "DOMAIN-SUFFIX,mmstat.com,CN-Domestic",
    "DOMAIN-SUFFIX,tbcache.com,CN-Domestic",
    "DOMAIN-SUFFIX,alipay.com,CN-Domestic",
    "DOMAIN-SUFFIX,alipayobjects.com,CN-Domestic",
    "DOMAIN-SUFFIX,dingtalk.com,CN-Domestic",
    "DOMAIN-SUFFIX,feishu.cn,CN-Domestic",
    "DOMAIN-SUFFIX,feishu.net,CN-Domestic",
    "DOMAIN-SUFFIX,larksuite.com,CN-Domestic",
    "DOMAIN-SUFFIX,larkoffice.com,CN-Domestic",
    "DOMAIN-SUFFIX,jd.com,CN-Domestic",
    "DOMAIN-SUFFIX,360buyimg.com,CN-Domestic",
    "DOMAIN-SUFFIX,pinduoduo.com,CN-Domestic",
    "DOMAIN-SUFFIX,yangkeduo.com,CN-Domestic",
    "DOMAIN-SUFFIX,zijieapi.com,CN-Domestic",
    "DOMAIN-SUFFIX,amemv.com,CN-Domestic",
    "DOMAIN-SUFFIX,bdurl.net,CN-Domestic",
    "DOMAIN-SUFFIX,snssdk.com,CN-Domestic",
    "DOMAIN-SUFFIX,pstatp.com,CN-Domestic",
    "DOMAIN-SUFFIX,searchpstatp.com,CN-Domestic",
    "DOMAIN-SUFFIX,byteimg.com,CN-Domestic",
    "DOMAIN-SUFFIX,bytedance.com,CN-Domestic",
    "DOMAIN-SUFFIX,bytegecko.com,CN-Domestic",
    "DOMAIN-SUFFIX,bytegoofy.com,CN-Domestic",
    "DOMAIN-SUFFIX,bytescm.com,CN-Domestic",
    "DOMAIN-SUFFIX,bytetos.com,CN-Domestic",
    "DOMAIN-SUFFIX,bytecdntp.com,CN-Domestic",
    "DOMAIN-SUFFIX,bytedcdn.com,CN-Domestic",
    "DOMAIN-SUFFIX,byted-static.com,CN-Domestic",
    "DOMAIN-SUFFIX,byteeffecttos.com,CN-Domestic",
    "DOMAIN-SUFFIX,bytehwm.com,CN-Domestic",
    "DOMAIN-SUFFIX,bytetcc.com,CN-Domestic",
    "DOMAIN-SUFFIX,bytednsdoc.com,CN-Domestic",
    "DOMAIN-SUFFIX,bytevcloudapi.com,CN-Domestic",
    "DOMAIN-SUFFIX,ibytedapm.com,CN-Domestic",
    "DOMAIN-SUFFIX,yhgfb-cn-static.com,CN-Domestic",
    "DOMAIN-SUFFIX,applogcdn.com,CN-Domestic",
    "DOMAIN-SUFFIX,ecombdimg.com,CN-Domestic",
    "DOMAIN-SUFFIX,ecombdstatic.com,CN-Domestic",
    "DOMAIN-SUFFIX,ecombdapi.com,CN-Domestic",
    "DOMAIN-SUFFIX,toutiaostatic.com,CN-Domestic",
    "DOMAIN-SUFFIX,toutiaoimg.com,CN-Domestic",
    "DOMAIN-SUFFIX,huoshanimg.com,CN-Domestic",
    "DOMAIN-SUFFIX,huoshanstatic.com,CN-Domestic",
    "DOMAIN-SUFFIX,ixigua.com,CN-Domestic",
    "DOMAIN-SUFFIX,bdxiguastatic.com,CN-Domestic",
    "DOMAIN-SUFFIX,bdxiguaimg.com,CN-Domestic",
    "DOMAIN-SUFFIX,volccdn.com,CN-Domestic",
    "DOMAIN-SUFFIX,volcimagex.com,CN-Domestic",
    "DOMAIN-SUFFIX,ndcpp.com,CN-Domestic",
    "DOMAIN-SUFFIX,feelgood.cn,CN-Domestic",
    "DOMAIN-SUFFIX,jianying.com,CN-Domestic",
    "DOMAIN-SUFFIX,xhscdn.com,CN-Domestic",
    "DOMAIN-SUFFIX,kuaishou.com,CN-Domestic",
    "DOMAIN-SUFFIX,yximgs.com,CN-Domestic",
    "DOMAIN-SUFFIX,qq.com,CN-Domestic",
    "DOMAIN-SUFFIX,gtimg.com,CN-Domestic",
    "DOMAIN-SUFFIX,myqcloud.com,CN-Domestic",
    "DOMAIN-SUFFIX,weibo.com,CN-Domestic",
    "DOMAIN-SUFFIX,zhihu.com,CN-Domestic",
    "DOMAIN-SUFFIX,baidu.com,CN-Domestic",
    "DOMAIN-SUFFIX,bdstatic.com,CN-Domestic",
    "DOMAIN-SUFFIX,deepseek.com,CN-Domestic",
    "DOMAIN-SUFFIX,kimi.com,CN-Domestic",
    "DOMAIN-SUFFIX,doubao.com,CN-Domestic",
    "DOMAIN-SUFFIX,volces.com,CN-Domestic",
    "DOMAIN-SUFFIX,volcengine.com,CN-Domestic",
    "DOMAIN-SUFFIX,tongyi.com,CN-Domestic",
    "DOMAIN-SUFFIX,qianwen.com,CN-Domestic",
    "DOMAIN-SUFFIX,minimaxi.com,CN-Domestic",
    "DOMAIN-SUFFIX,hailuoai.com,CN-Domestic",
    "DOMAIN-SUFFIX,baichuan-ai.com,CN-Domestic",
    "DOMAIN-SUFFIX,bilibili.com,CN-Domestic",
    "DOMAIN-SUFFIX,bilivideo.com,CN-Domestic",
    "DOMAIN-SUFFIX,hdslb.com,CN-Domestic",
    "DOMAIN-SUFFIX,cn,CN-Domestic",
    "DOMAIN-SUFFIX,steamcontent.com,DIRECT",
    "DOMAIN-SUFFIX,windowsupdate.com,DIRECT",
    "DOMAIN-SUFFIX,delivery.mp.microsoft.com,DIRECT",
    "DOMAIN-SUFFIX,binance.com,DIRECT",
    "DOMAIN-SUFFIX,okx.com,DIRECT",
    "DOMAIN-SUFFIX,lihkg.com,DIRECT",
    "GEOSITE,cn,CN-Domestic",
    "GEOIP,CN,CN-Domestic,no-resolve",

    // 8. Lane 3: Global Direct-First YouTube (0ms direct in HK/Overseas, auto-failover inside Mainland) + US-Workhorse AI
    "DOMAIN-SUFFIX,youtube.com,Global-Direct-First",
    "DOMAIN-SUFFIX,googlevideo.com,Global-Direct-First",
    "DOMAIN-SUFFIX,ytimg.com,Global-Direct-First",
    "DOMAIN-SUFFIX,youtu.be,Global-Direct-First",
    "DOMAIN-SUFFIX,gvt1.com,Global-Direct-First",
    "DOMAIN-SUFFIX,gvt2.com,Global-Direct-First",
    "DOMAIN-SUFFIX,gvt3.com,Global-Direct-First",
    "DOMAIN-SUFFIX,ggpht.com,Global-Direct-First",
    "DOMAIN-SUFFIX,youtubei.googleapis.com,Global-Direct-First",
    "DOMAIN-SUFFIX,openai.com,US-Workhorse",
    "DOMAIN-SUFFIX,chatgpt.com,US-Workhorse",
    "DOMAIN-SUFFIX,oaistatic.com,US-Workhorse",
    "DOMAIN-SUFFIX,oaiusercontent.com,US-Workhorse",
    "DOMAIN-SUFFIX,sora.com,US-Workhorse",
    "DOMAIN-SUFFIX,auth0.com,US-Workhorse",
    "DOMAIN-SUFFIX,arkoselabs.com,US-Workhorse",
    "DOMAIN-KEYWORD,arkose,US-Workhorse",
    "DOMAIN-SUFFIX,gemini.google.com,US-Workhorse",
    "DOMAIN-SUFFIX,aistudio.google.com,US-Workhorse",
    "DOMAIN-SUFFIX,notebooklm.google.com,US-Workhorse",
    "DOMAIN-SUFFIX,antigravity.google,US-Workhorse",
    "DOMAIN-SUFFIX,generativelanguage.googleapis.com,US-Workhorse",
    "DOMAIN-SUFFIX,google.com,US-Workhorse",
    "DOMAIN-SUFFIX,googleapis.com,US-Workhorse",
    "DOMAIN-SUFFIX,gstatic.com,US-Workhorse",
    "DOMAIN-SUFFIX,googleusercontent.com,US-Workhorse",
    "DOMAIN-SUFFIX,github.com,US-Workhorse",
    "DOMAIN-SUFFIX,githubusercontent.com,US-Workhorse",
    "DOMAIN-SUFFIX,npmjs.org,US-Workhorse",
    "DOMAIN-SUFFIX,pypi.org,US-Workhorse",
    "DOMAIN-SUFFIX,pythonhosted.org,US-Workhorse",
    "DOMAIN-SUFFIX,x.ai,US-Workhorse",
    "DOMAIN-SUFFIX,grok.com,US-Workhorse",
    "DOMAIN-SUFFIX,perplexity.ai,US-Workhorse",
    "DOMAIN-SUFFIX,meta.ai,US-Workhorse",
    "DOMAIN-SUFFIX,ai,US-Workhorse",
    "MATCH,US-Workhorse",
  ];

  return config;
}
