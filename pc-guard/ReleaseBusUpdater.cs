using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Net;
using System.Security.Cryptography;
using System.Text;
using System.Threading;
using System.Web.Script.Serialization;

namespace NenexuReleaseBus
{
    public class ReleaseUpdateState
    {
        public bool HasUpdate { get; set; }
        public bool StagedReady { get; set; }
        public string CurrentVersion { get; set; }
        public string LatestVersion { get; set; }
        public string LatestGitSha { get; set; }
        public string LatestNotes { get; set; }
        public string StagedPath { get; set; }
        public string StagedSha256 { get; set; }
        public string ActiveBusUrl { get; set; }
        public string Error { get; set; }
    }

    /// <summary>
    /// NENEXU Release Bus v1 — Zero-Dependency .NET Framework 4.0 Self-Updater SDK for C#/WPF Desktop Apps.
    /// Silent background check + SHA-256 download + atomic PS5.1 swapper with .update_backup & auto-rollback.
    /// </summary>
    public class DesktopReleaseBusUpdater
    {
        private readonly string appId;
        private readonly string currentVersion;
        private readonly string installDir;
        private readonly string[] busUrls;
        private readonly string assetKey;
        private readonly string relaunchExePath;
        private readonly string pendingDir;
        private readonly object syncLock = new object();
        private volatile bool checking = false;
        private ReleaseUpdateState latestState;

        public DesktopReleaseBusUpdater(
            string appId,
            string currentVersion,
            string installDir,
            string[] busUrls,
            string relaunchExePath,
            string assetKey = "windows")
        {
            this.appId = (appId ?? "").Trim().ToLowerInvariant();
            this.currentVersion = (currentVersion ?? "0.0.0").Trim();
            this.installDir = Path.GetFullPath(installDir);
            this.busUrls = busUrls ?? new string[0];
            this.assetKey = string.IsNullOrEmpty(assetKey) ? "windows" : assetKey.Trim().ToLowerInvariant();
            this.relaunchExePath = relaunchExePath ?? "";
            string localApp = Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData);
            this.pendingDir = Path.Combine(localApp, "NENEXU", "pending-updates", this.appId);
            this.latestState = new ReleaseUpdateState { CurrentVersion = this.currentVersion };
        }

        public static string ReadVersionFile(string dir, string fallbackVersion)
        {
            try
            {
                string vp = Path.Combine(dir, "VERSION");
                if (File.Exists(vp))
                {
                    string v = File.ReadAllText(vp, Encoding.UTF8).Trim().TrimStart('\uFEFF');
                    if (!string.IsNullOrEmpty(v)) return v;
                }
            }
            catch { }
            return fallbackVersion;
        }

        public static int CompareSemver(string a, string b)
        {
            int[] pa = ParseSemver(a);
            int[] pb = ParseSemver(b);
            for (int i = 0; i < 4; i++)
            {
                if (pa[i] != pb[i]) return pa[i].CompareTo(pb[i]);
            }
            return 0;
        }

        private static int[] ParseSemver(string raw)
        {
            int[] res = new int[4];
            if (string.IsNullOrEmpty(raw)) return res;
            string s = raw.Trim().TrimStart('v', 'V');
            int dash = s.IndexOf('-');
            if (dash >= 0) s = s.Substring(0, dash);
            string[] parts = s.Split('.');
            for (int i = 0; i < Math.Min(4, parts.Length); i++)
            {
                int val;
                if (int.TryParse(parts[i].Trim(), out val)) res[i] = val;
            }
            return res;
        }

        public static string ComputeSha256(string filePath)
        {
            using (FileStream fs = File.OpenRead(filePath))
            using (SHA256 sha = SHA256.Create())
            {
                byte[] hash = sha.ComputeHash(fs);
                StringBuilder sb = new StringBuilder(hash.Length * 2);
                for (int i = 0; i < hash.Length; i++) sb.Append(hash[i].ToString("x2"));
                return sb.ToString();
            }
        }

        public bool IsDevGitRepo()
        {
            return Directory.Exists(Path.Combine(installDir, ".git")) || File.Exists(Path.Combine(installDir, ".git"));
        }

        public ReleaseUpdateState GetState()
        {
            lock (syncLock) { return latestState; }
        }

        public void CheckAndStageAsync(Action<ReleaseUpdateState> callback)
        {
            if (checking) return;
            checking = true;
            ThreadPool.QueueUserWorkItem(_ =>
            {
                ReleaseUpdateState st = CheckAndStageSync();
                checking = false;
                if (callback != null)
                {
                    try { callback(st); } catch { }
                }
            });
        }

        public ReleaseUpdateState CheckAndStageSync()
        {
            ReleaseUpdateState st = new ReleaseUpdateState { CurrentVersion = currentVersion };
            if (IsDevGitRepo())
            {
                st.Error = "DEV_GIT_REPO_LOCKED";
                lock (syncLock) { latestState = st; }
                return st;
            }
            try
            {
                ServicePointManager.SecurityProtocol |= (SecurityProtocolType)3072; // TLS 1.2
            }
            catch { }

            string lastErr = "no_bus_reachable";
            JavaScriptSerializer js = new JavaScriptSerializer { MaxJsonLength = 1024 * 1024 };
            foreach (string rawBase in busUrls)
            {
                if (string.IsNullOrEmpty(rawBase)) continue;
                string baseUrl = rawBase.TrimEnd('/');
                try
                {
                    string manifestJson;
                    using (WebClient wc = new WebClient())
                    {
                        wc.Encoding = Encoding.UTF8;
                        wc.Headers.Add("Accept", "application/json");
                        manifestJson = wc.DownloadString(baseUrl + "/api/apps/" + appId + "/latest");
                    }
                    Dictionary<string, object> m = js.Deserialize<Dictionary<string, object>>(manifestJson);
                    if (m == null || !m.ContainsKey("version")) continue;

                    string latestVer = Convert.ToString(m["version"] ?? "").Trim();
                    st.ActiveBusUrl = baseUrl;
                    st.LatestVersion = latestVer;
                    st.LatestGitSha = m.ContainsKey("git_sha") ? Convert.ToString(m["git_sha"] ?? "") : "";
                    st.LatestNotes = m.ContainsKey("notes") ? Convert.ToString(m["notes"] ?? "") : "";
                    st.HasUpdate = CompareSemver(latestVer, currentVersion) > 0;

                    if (!st.HasUpdate)
                    {
                        lock (syncLock) { latestState = st; }
                        return st;
                    }

                    Dictionary<string, object> assets = m.ContainsKey("assets") ? m["assets"] as Dictionary<string, object> : null;
                    Dictionary<string, object> asset = (assets != null && assets.ContainsKey(assetKey)) ? assets[assetKey] as Dictionary<string, object> : null;
                    if (asset == null)
                    {
                        lastErr = "asset_missing:" + assetKey;
                        continue;
                    }
                    string fn = Path.GetFileName(Convert.ToString(asset.ContainsKey("filename") ? asset["filename"] : "") ?? "");
                    string expectedSha = Convert.ToString(asset.ContainsKey("sha256") ? asset["sha256"] : "").Trim().ToLowerInvariant();
                    if (string.IsNullOrEmpty(fn) || expectedSha.Length != 64)
                    {
                        lastErr = "invalid_asset_meta";
                        continue;
                    }

                    string dlPath = "/api/apps/" + appId + "/download?asset=" + assetKey;
                    Dictionary<string, object> dlUrls = m.ContainsKey("download_urls") ? m["download_urls"] as Dictionary<string, object> : null;
                    if (dlUrls != null && dlUrls.ContainsKey(assetKey))
                    {
                        string u = Convert.ToString(dlUrls[assetKey] ?? "");
                        if (!string.IsNullOrEmpty(u)) dlPath = u;
                    }
                    string dlFull = (dlPath.StartsWith("http://") || dlPath.StartsWith("https://")) ? dlPath : (baseUrl + dlPath);

                    Directory.CreateDirectory(pendingDir);
                    string stagedZip = Path.Combine(pendingDir, fn);
                    string partZip = stagedZip + ".part";
                    if (!File.Exists(stagedZip) || !string.Equals(ComputeSha256(stagedZip), expectedSha, StringComparison.OrdinalIgnoreCase))
                    {
                        using (WebClient dlWc = new WebClient())
                        {
                            dlWc.DownloadFile(dlFull, partZip);
                        }
                        string actualSha = ComputeSha256(partZip);
                        if (!string.Equals(actualSha, expectedSha, StringComparison.OrdinalIgnoreCase))
                        {
                            try { File.Delete(partZip); } catch { }
                            lastErr = "SHA256_MISMATCH";
                            continue;
                        }
                        if (File.Exists(stagedZip)) File.Delete(stagedZip);
                        File.Move(partZip, stagedZip);
                        // Keep-Last-1 staged package
                        foreach (string oldFile in Directory.GetFiles(pendingDir))
                        {
                            string ext = Path.GetExtension(oldFile).ToLowerInvariant();
                            if ((ext == ".zip" || ext == ".part") && !string.Equals(oldFile, stagedZip, StringComparison.OrdinalIgnoreCase))
                            {
                                try { File.Delete(oldFile); } catch { }
                            }
                        }
                    }

                    st.StagedPath = stagedZip;
                    st.StagedSha256 = expectedSha;
                    st.StagedReady = true;
                    st.Error = "";
                    lock (syncLock) { latestState = st; }
                    return st;
                }
                catch (Exception ex)
                {
                    lastErr = ex.Message;
                }
            }
            st.Error = lastErr;
            lock (syncLock) { latestState = st; }
            return st;
        }

        private static string PsQuote(string s)
        {
            return "'" + (s ?? "").Replace("'", "''") + "'";
        }

        public bool LaunchAtomicSwapAndExit(Action closeAppAction)
        {
            ReleaseUpdateState st = GetState();
            if (IsDevGitRepo() || !st.StagedReady || string.IsNullOrEmpty(st.StagedPath) || !File.Exists(st.StagedPath))
                return false;
            if (!string.Equals(ComputeSha256(st.StagedPath), st.StagedSha256, StringComparison.OrdinalIgnoreCase))
                return false;

            string sessionDir = Path.Combine(Path.GetTempPath(), "nenexu-cs-ota-" + appId + "-" + DateTime.UtcNow.Ticks);
            Directory.CreateDirectory(sessionDir);
            string ps1Path = Path.Combine(sessionDir, "apply-ota.ps1");
            int myPid = Process.GetCurrentProcess().Id;
            string errorLog = Path.Combine(pendingDir, "last_update_error.json");

            string script = string.Join("\r\n", new string[]
            {
                "$ErrorActionPreference = 'Stop'",
                "$stagedZip = " + PsQuote(st.StagedPath),
                "$targetRoot = " + PsQuote(installDir),
                "$targetVer = " + PsQuote(st.LatestVersion),
                "$sessionDir = " + PsQuote(sessionDir),
                "$stageDir = Join-Path $sessionDir 'stage'",
                "$backupDir = Join-Path $targetRoot '.update_backup'",
                "$relaunchExe = " + PsQuote(relaunchExePath),
                "$errorLog = " + PsQuote(errorLog),
                "$waitPid = " + myPid,
                "for ($i=0; $i -lt 40; $i++) { if (-not (Get-Process -Id $waitPid -ErrorAction SilentlyContinue)) { break }; Start-Sleep -Milliseconds 150 }",
                "if (Get-Process -Id $waitPid -ErrorAction SilentlyContinue) { Stop-Process -Id $waitPid -Force -ErrorAction SilentlyContinue; Start-Sleep -Milliseconds 300 }",
                "$backed = New-Object System.Collections.Generic.List[string]",
                "$added = New-Object System.Collections.Generic.List[string]",
                "try {",
                "  Add-Type -AssemblyName System.IO.Compression.FileSystem",
                "  [System.IO.Compression.ZipFile]::ExtractToDirectory($stagedZip, $stageDir)",
                "  if (Test-Path -LiteralPath $backupDir) { Remove-Item -LiteralPath $backupDir -Recurse -Force -ErrorAction SilentlyContinue }",
                "  New-Item -ItemType Directory -Force -Path $backupDir | Out-Null",
                "  foreach ($f in (Get-ChildItem -LiteralPath $stageDir -Recurse -File)) {",
                "    $rel = $f.FullName.Substring($stageDir.Length).TrimStart('\\','/')",
                "    $low = $rel.ToLowerInvariant()",
                "    if ($low.StartsWith('private\\') -or $low.StartsWith('claude-isolated-profile\\') -or $low.EndsWith('.db') -or $low.EndsWith('.sqlite') -or $low -eq 'local_config.json') { continue }",
                "    $dst = Join-Path $targetRoot $rel",
                "    $dd = Split-Path -Parent $dst; if ($dd -and -not (Test-Path -LiteralPath $dd)) { New-Item -ItemType Directory -Force -Path $dd | Out-Null }",
                "    if (Test-Path -LiteralPath $dst -PathType Leaf) {",
                "      $bak = Join-Path $backupDir $rel; $bd = Split-Path -Parent $bak",
                "      if ($bd -and -not (Test-Path -LiteralPath $bd)) { New-Item -ItemType Directory -Force -Path $bd | Out-Null }",
                "      [System.IO.File]::Copy($dst, $bak, $true); $backed.Add($rel)",
                "    } else { $added.Add($rel) }",
                "    $ok = $false",
                "    for ($r=0; $r -lt 15; $r++) { try { [System.IO.File]::Copy($f.FullName, $dst, $true); $ok=$true; break } catch { Start-Sleep -Milliseconds 200 } }",
                "    if (-not $ok) { throw ('COPY_LOCKED: ' + $rel) }",
                "  }",
                "  if ($relaunchExe -and (Test-Path -LiteralPath $relaunchExe -PathType Leaf)) {",
                "    $stProc = Start-Process -FilePath $relaunchExe -ArgumentList '--selftest' -Wait -PassThru -WindowStyle Hidden",
                "    if ($stProc.ExitCode -ne 0) { throw ('SELFTEST_FAILED: exit=' + $stProc.ExitCode) }",
                "    Start-Process -FilePath $relaunchExe -WorkingDirectory $targetRoot | Out-Null",
                "  }",
                "  if (Test-Path -LiteralPath $backupDir) { Remove-Item -LiteralPath $backupDir -Recurse -Force -ErrorAction SilentlyContinue }",
                "  if (Test-Path -LiteralPath $stagedZip) { Remove-Item -LiteralPath $stagedZip -Force -ErrorAction SilentlyContinue }",
                "  if (Test-Path -LiteralPath $errorLog) { Remove-Item -LiteralPath $errorLog -Force -ErrorAction SilentlyContinue }",
                "} catch {",
                "  $err = $_.Exception.Message",
                "  foreach ($rel in $added) { $p = Join-Path $targetRoot $rel; if (Test-Path -LiteralPath $p) { Remove-Item -LiteralPath $p -Force -ErrorAction SilentlyContinue } }",
                "  foreach ($rel in $backed) { $bak = Join-Path $backupDir $rel; $dst = Join-Path $targetRoot $rel; if (Test-Path -LiteralPath $bak) { [System.IO.File]::Copy($bak, $dst, $true) } }",
                "  if (Test-Path -LiteralPath $backupDir) { Remove-Item -LiteralPath $backupDir -Recurse -Force -ErrorAction SilentlyContinue }",
                "  try { [System.IO.File]::WriteAllText($errorLog, (@{ ok=$false; target_version=$targetVer; error=$err; rolled_back=$true } | ConvertTo-Json -Compress), (New-Object System.Text.UTF8Encoding($false))) } catch {}",
                "  if ($relaunchExe -and (Test-Path -LiteralPath $relaunchExe -PathType Leaf)) { Start-Process -FilePath $relaunchExe -WorkingDirectory $targetRoot | Out-Null }",
                "} finally {",
                "  Remove-Item -LiteralPath $sessionDir -Recurse -Force -ErrorAction SilentlyContinue",
                "}"
            });

            byte[] utf8Bom = new byte[] { 0xEF, 0xBB, 0xBF };
            byte[] bodyBytes = Encoding.UTF8.GetBytes(script + "\r\n");
            using (FileStream fs = File.Create(ps1Path))
            {
                fs.Write(utf8Bom, 0, utf8Bom.Length);
                fs.Write(bodyBytes, 0, bodyBytes.Length);
            }

            ProcessStartInfo psi = new ProcessStartInfo("powershell.exe", "-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File \"" + ps1Path + "\"");
            psi.UseShellExecute = false;
            psi.CreateNoWindow = true;
            Process.Start(psi);

            if (closeAppAction != null) closeAppAction();
            return true;
        }
    }
}
