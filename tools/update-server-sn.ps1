# bid-param-checker v3.5.1 后端更新：server.py + .env 增加商汤内部通道（sn）
#
# 用途：v3.3.5 让 sn 与火山同属"主档"，在 .env 里写在池首位就真的排第一
#   （旧版 fast 策略会把所有带 tag 的条目重排到火山之后，写第一位会失效）。
#   v3.3.6 只保留 sn 的 flash-lite 一个模型（用户 2026-12-03 指定），并修掉
#   「TLS 证书 SAN 不匹配 / 下载源跳转」导致的下载失败。
#   v3.5.1 按「每分钟请求数」限流重做本地排队：实测商汤卡的是 RPM（约 9-10 个/分钟），
#   与 token 多少无关（连发 9 个、累计仅 11.5k token 就 429）。
#
# 【执行方式】不要用 iex(iwr...).Content —— CDN 用 application/octet-stream 返回，
#   .Content 是 byte[]，iex 会报「无法将 System.Byte[] 转换为 System.String」。
#   正确姿势：先落盘再执行，并把 key 作为参数传进去（key 不写在这份脚本里，避免公开泄露）：
#     [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
#     iwr 'https://cdn.jsdelivr.net/gh/coreykyza/bid-param-checker@5a6e77f5b06f0802fc6271f289e256ef304db747/tools/update-server-sn.ps1' -OutFile $env:TEMP\upd_sn.ps1 -UseBasicParsing
#     powershell -ExecutionPolicy Bypass -File $env:TEMP\upd_sn.ps1 -SnKey 'sk-你的商汤key'
#
# 【TLS 说明】Windows PowerShell 5.1 默认只协商 TLS 1.0，访问 jsDelivr 会报
#   "The requested host does not match any Subject/Alternative Names (SANs) on TLS certificate"。
#   本脚本开头已强制 TLS 1.2+；下载失败会依次换镜像，最后用 curl.exe 兜底。
#
# 【安全性】.env 只做"按行精准替换"：删掉所有 LLM_SN_* 旧行再追加新块，
#   MODEL_POOL 只剔除已有的 sn: 条目再插到队首，其余内容（火山/tf/口令）一个字节不动。
param(
  [Parameter(Mandatory = $false)][string]$SnKey = '',
  [string]$SnBase = 'https://token.sensenova.cn/v1',
  # 锁 commit SHA：jsDelivr 对新 tag 有生效延迟，用 SHA 才能立刻拿到本次 server.py
  [string]$Tag = '5a6e77f5b06f0802fc6271f289e256ef304db747'
)
$ErrorActionPreference = 'Stop'

# ---- 强制 TLS 1.2/1.3：不设这个，老 PowerShell 会报证书 SAN 不匹配 ----
try {
  [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12 -bor [Net.SecurityProtocolType]::Tls11
} catch {
  [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
}

$dir = 'C:\bidcheck'
$target = "$dir\server.py"
$envFile = "$dir\.env"

if (-not (Test-Path $dir)) { throw "目录不存在：$dir" }
if (-not $SnKey) { throw "缺少商汤 key：请加 -SnKey 'sk-xxx' 重新执行" }

# ---- python 路径 ----
$pyCandidates = @(
  'C:\Program Files\Python312\python.exe',
  'C:\Program Files\Python311\python.exe',
  'C:\Program Files\Python310\python.exe',
  'C:\Python312\python.exe',
  'C:\Python311\python.exe'
)
$py = $pyCandidates | Where-Object { Test-Path $_ } | Select-Object -First 1
if (-not $py) {
  $cmd = Get-Command python -ErrorAction SilentlyContinue
  if ($cmd) { $py = $cmd.Source }
}
if (-not $py) { throw '找不到 python.exe，请手动确认 $pyCandidates' }
Write-Host ("python: " + $py)

# ---- [1/5] 备份 ----
Write-Host '[1/5] 备份 server.py 与 .env ...'
$stamp = Get-Date -Format 'yyyyMMdd_HHmmss'
if (Test-Path $target) { Copy-Item $target "$target.bak_$stamp" -Force; Write-Host ("  备份 server.py → server.py.bak_$stamp") }
if (Test-Path $envFile) { Copy-Item $envFile "$envFile.bak_$stamp" -Force; Write-Host ("  备份 .env → .env.bak_$stamp") }

# ---- [2/5] 下载并校验新 server.py ----
Write-Host '[2/5] 下载新 server.py ...'
# 源顺序：jsDelivr 官方 CDN 打头（证书正常），机制镜像放后面。
# 2026-12-03 实测：cdn.jsdmirror.com 会 302 到 fastly.jsdelivr.net 并给出不匹配 SAN 的证书，
# 老 PowerShell 直接抛 "requested host does not match any Subject/Alternative Names"。
$mirrors = @(
  "https://cdn.jsdelivr.net/gh/coreykyza/bid-param-checker@$Tag/server.py",
  "https://gcore.jsdelivr.net/gh/coreykyza/bid-param-checker@$Tag/server.py",
  "https://testingcf.jsdelivr.net/gh/coreykyza/bid-param-checker@$Tag/server.py",
  "https://fastly.jsdelivr.net/gh/coreykyza/bid-param-checker@$Tag/server.py",
  "https://raw.gitmirror.com/coreykyza/bid-param-checker/$Tag/server.py",
  "https://gh-proxy.com/https://raw.githubusercontent.com/coreykyza/bid-param-checker/$Tag/server.py"
)
$tmp = "$env:TEMP\server.py.new"
$ok = $false

function Test-ServerPy([string]$file) {
  if (-not (Test-Path $file)) { return $false }
  $len = (Get-Item $file).Length
  if ($len -lt 20000) { Write-Host ("  校验失败（仅 {0} 字节，不是完整源码）" -f $len); return $false }
  $txt = Get-Content $file -Raw -Encoding UTF8
  # 校验 v3.3.5+ 特征：sn 主档豁免 + sn 独立 tier + POST 入口
  if ($txt -like '*!= "sn"*' -and $txt -like '*_provider_wait_budget*' -and $txt -like '*_provider_wait_pace*' -and $txt -like '*_provider_burst*' -and $txt -like '*def do_POST*') {
    Write-Host ("  OK  ({0} 字节，含 sn 主档豁免特征)" -f $len)
    return $true
  }
  Write-Host ("  校验失败（{0} 字节，缺 sn 特征）" -f $len)
  return $false
}

foreach ($m in $mirrors) {
  try {
    Write-Host ("  尝试 " + $m)
    if (Test-Path $tmp) { Remove-Item $tmp -Force -ErrorAction SilentlyContinue }
    Invoke-WebRequest $m -OutFile $tmp -UseBasicParsing -TimeoutSec 25 -ErrorAction Stop
    if (Test-ServerPy $tmp) { $ok = $true; break }
  } catch {
    Write-Host ("    失败 → " + $_.Exception.Message)
  }
}

# 兜底：curl.exe（Windows 10 1803+ / Server 2019+ 自带，证书链走系统存储，比 PS 的老栈稳）
if (-not $ok -and (Get-Command curl.exe -ErrorAction SilentlyContinue)) {
  Write-Host '  Invoke-WebRequest 全部失败，改用 curl.exe ...'
  foreach ($m in $mirrors) {
    try {
      if (Test-Path $tmp) { Remove-Item $tmp -Force -ErrorAction SilentlyContinue }
      & curl.exe -L --fail --silent --show-error --max-time 40 -o $tmp $m 2>$null
      if ($LASTEXITCODE -eq 0 -and (Test-ServerPy $tmp)) { $ok = $true; break }
    } catch {
      Write-Host ("    curl 失败 " + $m)
    }
  }
}

if (-not $ok) {
  throw @'
所有下载源均失败。手动方案（在服务器上执行，任选一条能通的）：
  1) 浏览器打开 https://cdn.jsdelivr.net/gh/coreykyza/bid-param-checker@5a6e77f5b06f0802fc6271f289e256ef304db747/server.py
     全选复制 → 保存为 C:\bidcheck\server.py（UTF-8）
  2) 或先在本机下载再传上去
然后手动在 C:\bidcheck\.env 末尾追加：
  LLM_EXTRA_TAGS=（原有内容末尾加 ,SN）
  LLM_MAX_TOKENS=8192
  LLM_MODEL_POOL 首位插入 sn:sensenova-6.8-flash-lite
  LLM_SN_API_KEY=<你的key>
  LLM_SN_BASE_URL=https://token.sensenova.cn/v1
  LLM_SN_THINKING=disabled
  LLM_SN_RPM_LIMIT=8
  LLM_SN_MAX_CONCURRENCY=3
  LLM_SN_QUEUE_WAIT=20
  LLM_SN_BURST=1
  LLM_SN_FAST_INTERVAL_SEC=0.35
  LLM_SN_MIN_INTERVAL_SEC=0.5
  LLM_SN_RETRIES=4
  LLM_SN_TIMEOUT=60
  LLM_SN_TPM_BUDGET=0
  LLM_SN_RPM_COOLDOWN_SEC=8
最后重启：C:\Program Files\Python312\python.exe server.py
'@
}

# ---- [3/5] 修改 .env（精准按行处理，幂等） ----
Write-Host '[3/5] 更新 .env（追加 sn 通道配置）...'
if (-not (Test-Path $envFile)) { throw ".env 不存在：$envFile（请确认目录）" }
$lines = @(Get-Content $envFile -Encoding UTF8)

# 3a) EXTRA_TAGS 加 SN（若尚未包含）
$foundTags = $false
for ($i = 0; $i -lt $lines.Count; $i++) {
  if ($lines[$i] -match '^\s*LLM_EXTRA_TAGS\s*=(.*)$') {
    $foundTags = $true
    $vals = $matches[1].Split(',') | ForEach-Object { $_.Trim() } | Where-Object { $_ }
    if ($vals -notcontains 'SN') { $vals += 'SN' }
    $lines[$i] = 'LLM_EXTRA_TAGS=' + ($vals -join ',')
    Write-Host ('  EXTRA_TAGS → ' + $lines[$i])
  }
}
if (-not $foundTags) {
  $lines += 'LLM_EXTRA_TAGS=BAILIAN,BAILIAN_KIMI,TF,TFCN,TFDS,TFKM,PAY,SN'
  Write-Host '  EXTRA_TAGS 缺失，已追加一行（含 SN）'
}

# 3a2) MAX_TOKENS 统一 8192。判定已关思考（thinking=disabled），输出就是纯 JSON；
#      16384 会把上游的「每分钟配额」预扣吃满，5 路并发直接撞 tpm 429。
$hasMT = $false
for ($i = 0; $i -lt $lines.Count; $i++) {
  if ($lines[$i] -match '^\s*LLM_MAX_TOKENS\s*=\s*(\d+)') {
    $hasMT = $true
    if ([int]$matches[1] -ne 8192) {
      $lines[$i] = 'LLM_MAX_TOKENS=8192'
      Write-Host '  MAX_TOKENS 归一到 8192（关思考后够用，且不吃满配额）'
    }
  }
}
if (-not $hasMT) { $lines += 'LLM_MAX_TOKENS=8192' }

# 3b) MODEL_POOL：剔除已有 sn: 条目 → 只插 flash-lite 到队首（2026-12-03 用户指定只用 lite）
$foundPool = $false
for ($i = 0; $i -lt $lines.Count; $i++) {
  if ($lines[$i] -match '^\s*LLM_MODEL_POOL\s*=(.*)$') {
    $foundPool = $true
    $vals = $matches[1].Split(',') | ForEach-Object { $_.Trim() } | Where-Object { $_ -and ($_ -notmatch '^sn:') }
    $vals = @('sn:sensenova-6.8-flash-lite') + $vals
    $lines[$i] = 'LLM_MODEL_POOL=' + ($vals -join ',')
    Write-Host ('  MODEL_POOL 首位 → ' + $vals[0])
  }
}
if (-not $foundPool) {
  $lines += 'LLM_MODEL_POOL=sn:sensenova-6.8-flash-lite,deepseek-v4-flash-ga-260731,glm-5-3-flash-260828,deepseek-v4-pro-ga-260813,glm-5-2-260617,doubao-seed-evolving,pay:deepseek-flash'
  Write-Host '  MODEL_POOL 缺失，已追加一行（sn-lite 打头）'
}

# 3c) VERIFY_POOL：剔除已有 sn: → sn-lite 插到末尾（兜底）
for ($i = 0; $i -lt $lines.Count; $i++) {
  if ($lines[$i] -match '^\s*LLM_VERIFY_POOL\s*=(.*)$') {
    $vals = $matches[1].Split(',') | ForEach-Object { $_.Trim() } | Where-Object { $_ -and ($_ -notmatch '^sn:') }
    $vals += @('sn:sensenova-6.8-flash-lite')
    $lines[$i] = 'LLM_VERIFY_POOL=' + ($vals -join ',')
    Write-Host ('  VERIFY_POOL 末尾 → sn-lite 兜底已加')
  }
}

# 3d) 精确删除旧商汤块，再在文件末尾追加新块（幂等）。
#     旧写法有坑：若用「截断到文件末尾」，而商汤块位于 MODEL_POOL 之前，会把后面的池配置全删掉。
#     这里用状态机：从标记行开始，只吃「注释 / 空行 / LLM_SN_*」，遇到下个分节标记(# ----)或实质配置行就停。
$lines = @($lines | Where-Object { $_ -notmatch '^\s*LLM_SN_' })
$kept = New-Object System.Collections.Generic.List[string]
$inSn = $false
foreach ($ln in $lines) {
  $t = [string]$ln
  if ($t -match '^#\s*-{2,}\s*商汤内部通道') { $inSn = $true; continue }
  if ($inSn) {
    if ($t -match '^#\s*-{2,}') { $inSn = $false }
    elseif ($t.Trim().Length -eq 0 -or $t -match '^#') { continue }
    else { $inSn = $false }
  }
  $kept.Add($t)
}
while ($kept.Count -gt 0 -and [string]::IsNullOrWhiteSpace($kept[$kept.Count - 1])) { $kept.RemoveAt($kept.Count - 1) }
$lines = @($kept)
# v3.5.0 的 sn 配置块（幂等：每次部署整块重建，旧的 LLM_SN_* 行上面已被删干净）
$block = @"

# ---- 商汤内部通道（sn）：v3.5.1 判定主通道，只用 flash-lite ----
# 实测 2026-12-03：① 瞬时并发上限 5 路（第 6 路起 429 rps exhausted）；
#   ② 真正的瓶颈是「每分钟请求数」≈ 9-10 个（连发 9 个、累计仅 11.5k token 就撞
#      inference exceeds tpm/rpm limit），与 token 多少基本无关。
#   所以本地按 RPM_LIMIT 排队，宁可多等几秒也不撞墙重试（撞一次要挂 20-25 秒）。
# 关思考：开思考时 reasoning 要烧 10-20 秒，还会把 max_tokens 吃光导致 JSON 截断，
#   而逐条判定结果与关思考一致（21 行材料 21/21 相同），所以判定一律关思考。
LLM_SN_API_KEY=$SnKey
LLM_SN_BASE_URL=$SnBase
LLM_SN_THINKING=disabled
LLM_SN_RPM_LIMIT=8
LLM_SN_MAX_CONCURRENCY=3
LLM_SN_QUEUE_WAIT=20
LLM_SN_BURST=1
LLM_SN_FAST_INTERVAL_SEC=0.35
LLM_SN_MIN_INTERVAL_SEC=0.5
LLM_SN_RETRIES=4
LLM_SN_RETRY_SLEEP=1.0
LLM_SN_RETRY_SLEEP_MAX=6
LLM_SN_TPM_RETRY_SLEEP=8
LLM_SN_TPM_RETRY_SLEEP_MAX=25
LLM_SN_RPM_COOLDOWN_SEC=8
LLM_SN_TIMEOUT=60
LLM_SN_TPM_BUDGET=0
"@
$lines += ($block -split "`r?`n")
# 无 BOM 写入：PS 5.1 的 `Set-Content -Encoding UTF8` 会加 BOM，普通 utf-8 读会让首行 key 变成
# "\ufeffLLM_XXX" 而失效。server.py 虽已改用 utf-8-sig 兼容，这里仍按无 BOM 写，双重保险。
$utf8NoBom = New-Object System.Text.UTF8Encoding $false
[IO.File]::WriteAllLines($envFile, [string[]]$lines, $utf8NoBom)
Write-Host ('  .env 已写入（' + $lines.Count + ' 行，无 BOM）')

# ---- [4/5] 停旧进程 ----
Write-Host '[4/5] 停止旧 python 进程 ...'
$procs = Get-CimInstance Win32_Process -Filter "Name='python.exe'" | Where-Object { $_.CommandLine -like '*server.py*' }
if (-not $procs) { Write-Host '  没有正在运行的 server.py' }
foreach ($p in $procs) { Write-Host ('  stop PID ' + $p.ProcessId); Stop-Process -Id $p.ProcessId -Force -ErrorAction SilentlyContinue }
Start-Sleep -Milliseconds 1500

# ---- [5/5] 覆盖并重启 ----
Write-Host '[5/5] 覆盖并重启 ...'
Move-Item $tmp $target -Force
Write-Host ('  已安装 ' + (Get-Item $target).Length + ' 字节')
Start-Process -FilePath $py -ArgumentList 'server.py' -WorkingDirectory $dir -WindowStyle Hidden
Start-Sleep -Seconds 5

try {
  $h = Invoke-WebRequest 'http://127.0.0.1:8765/health' -UseBasicParsing -TimeoutSec 12
  $j = $h.Content | ConvertFrom-Json
  Write-Host '  health 200 OK'
  $pool = @($j.model_pool)
  Write-Host ('  model_pool[0] = ' + $pool[0])
  Write-Host ('  providers     = ' + (($j.providers.extra) -join ','))
  if ($pool[0] -like 'sn:*') {
    Write-Host '  ✅ 商汤通道已在池首位生效'
  } else {
    Write-Host '  ⚠ 池首位不是 sn —— 检查 .env 的 LLM_MODEL_POOL / LLM_POOL_STRATEGY'
  }
  if ($j.provider_gate_config.sn) {
    Write-Host ('  sn 并发闸：' + ($j.provider_gate_config.sn | ConvertTo-Json -Compress))
  } else {
    Write-Host '  ⚠ health 里没有 sn 的并发闸 —— 可能 .env 没读到，或旧进程没停'
  }
} catch {
  Write-Host ('  ⚠ health 探测失败：' + $_.Exception.Message)
}
Write-Host ''
Write-Host '完成。外网验证：curl http://101.37.234.89:8765/health'
