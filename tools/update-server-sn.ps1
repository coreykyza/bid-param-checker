# bid-param-checker v3.3.5 后端更新：server.py + .env 增加商汤内部通道（sn）
#
# 用途：v3.3.5 让 sn 与火山同属"主档"，在 .env 里写在池首位就真的排第一
#   （旧版 fast 策略会把所有带 tag 的条目重排到火山之后，写第一位会失效）。
#   顺手把 sn 通道所需的三类 .env 变量补上。
#
# 【执行方式】不要用 iex(iwr...).Content —— CDN 用 application/octet-stream 返回，
#   .Content 是 byte[]，iex 会报「无法将 System.Byte[] 转换为 System.String」。
#   正确姿势：先落盘再执行，并把 key 作为参数传进去（key 不写在这份脚本里，避免公开泄露）：
#     iwr 'https://cdn.jsdmirror.com/gh/coreykyza/bid-param-checker@v3.3.5/tools/update-server-sn.ps1' -OutFile $env:TEMP\upd_sn.ps1 -UseBasicParsing
#     powershell -ExecutionPolicy Bypass -File $env:TEMP\upd_sn.ps1 -SnKey 'sk-你的商汤key'
#
# 【安全性】.env 只做"按行精准替换"：删掉所有 LLM_SN_* 旧行再追加新块，
#   MODEL_POOL 只剔除已有的 sn: 条目再插到队首，其余内容（火山/tf/口令）一个字节不动。
param(
  [Parameter(Mandatory = $false)][string]$SnKey = '',
  [string]$SnBase = 'https://token.sensenova.cn/v1',
  [string]$Tag = 'v3.3.5'
)
$ErrorActionPreference = 'Stop'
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
$mirrors = @(
  "https://cdn.jsdmirror.com/gh/coreykyza/bid-param-checker@$Tag/server.py",
  "https://cdn.jsdelivr.net/gh/coreykyza/bid-param-checker@$Tag/server.py",
  "https://fastly.jsdelivr.net/gh/coreykyza/bid-param-checker@$Tag/server.py",
  "https://testingcf.jsdelivr.net/gh/coreykyza/bid-param-checker@$Tag/server.py"
)
$tmp = "$env:TEMP\server.py.new"
$ok = $false
foreach ($m in $mirrors) {
  try {
    Invoke-WebRequest $m -OutFile $tmp -UseBasicParsing -TimeoutSec 25 -ErrorAction Stop
    $len = (Get-Item $tmp).Length
    $txt = Get-Content $tmp -Raw -Encoding UTF8
    # 校验 v3.3.5 特征：sn 主档豁免 + sn 独立 tier
    if ($len -gt 20000 -and $txt -like '*!= "sn"*' -and $txt -like '*return "sn"*' -and $txt -like '*def do_POST*') {
      Write-Host ("  OK  {0}  ({1} 字节，含 sn 主档豁免特征)" -f $m, $len)
      $ok = $true
      break
    } else {
      Write-Host ("  校验失败（{0} 字节，缺 sn 特征）→ 换镜像" -f $len)
    }
  } catch {
    Write-Host ("  失败 {0} → {1}" -f $m, $_.Exception.Message)
  }
}
if (-not $ok) { throw '所有镜像均下载失败或校验不通过，已中止（未覆盖 server.py，服务仍在运行）' }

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

# 3b) MODEL_POOL：剔除已有 sn: 条目 → sn 插到队首
$foundPool = $false
for ($i = 0; $i -lt $lines.Count; $i++) {
  if ($lines[$i] -match '^\s*LLM_MODEL_POOL\s*=(.*)$') {
    $foundPool = $true
    $vals = $matches[1].Split(',') | ForEach-Object { $_.Trim() } | Where-Object { $_ -and ($_ -notmatch '^sn:') }
    $vals = @('sn:sensenova-6.8-flash-lite', 'sn:sensenova-6.8-flash') + $vals
    $lines[$i] = 'LLM_MODEL_POOL=' + ($vals -join ',')
    Write-Host ('  MODEL_POOL 首位 → ' + $vals[0] + ', ' + $vals[1])
  }
}
if (-not $foundPool) {
  $lines += 'LLM_MODEL_POOL=sn:sensenova-6.8-flash-lite,sn:sensenova-6.8-flash,deepseek-v4-flash-ga-260731,glm-5-3-flash-260828,deepseek-v4-pro-ga-260813,glm-5-2-260617,doubao-seed-evolving,pay:deepseek-flash'
  Write-Host '  MODEL_POOL 缺失，已追加一行（sn 打头）'
}

# 3c) VERIFY_POOL：剔除已有 sn: → sn 插到末尾（兜底）
for ($i = 0; $i -lt $lines.Count; $i++) {
  if ($lines[$i] -match '^\s*LLM_VERIFY_POOL\s*=(.*)$') {
    $vals = $matches[1].Split(',') | ForEach-Object { $_.Trim() } | Where-Object { $_ -and ($_ -notmatch '^sn:') }
    $vals += @('sn:sensenova-6.8-flash', 'sn:sensenova-6.8-flash-lite')
    $lines[$i] = 'LLM_VERIFY_POOL=' + ($vals -join ',')
    Write-Host ('  VERIFY_POOL 末尾 → sn 兜底已加')
  }
}

# 3d) 删掉旧的 LLM_SN_* 行及其说明注释，再追加新块（幂等：注释行也要一起清，否则每次多 3 行）
$lines = @($lines | Where-Object {
    $_ -notmatch '^\s*LLM_SN_' -and
    $_ -notmatch '^# ---- 商汤内部通道' -and
    $_ -notmatch '^# thinking 只能'
  })
$block = @(
  '# ---- 商汤内部通道（v3.3.5）----',
  '# thinking 只能 enabled，写 disabled 会 400 → 故意不配 LLM_SN_THINKING（留空=不发该参数）',
  'LLM_SN_API_KEY=' + $SnKey,
  'LLM_SN_BASE_URL=' + $SnBase,
  'LLM_SN_MAX_CONCURRENCY=2',
  'LLM_SN_QUEUE_WAIT=2'
)
$lines += $block
Set-Content -Path $envFile -Value $lines -Encoding UTF8
Write-Host ('  .env 已写入（' + $lines.Count + ' 行）')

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
