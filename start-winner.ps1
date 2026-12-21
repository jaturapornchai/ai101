param(
    [int]$Port = 8080,
    [int]$MaxContext = 32768,
    [ValidateSet("nvfp4","int8","k8v4","fp16")]
    [string]$Kv = "nvfp4",
    [ValidateSet("ram","direct")]
    [string]$PleIo = "direct",  # วัด 2026-12-22: เร็วเท่า ram แต่ใช้ RAM เครื่องน้อยกว่าราว 14 GB (กัน Basalt หยุดคำขอเพราะ RAM critical)
    [int]$Spec = 8,
    [string]$Vision = "dynamic",
    [int]$MaxRunning = 4,  # ต้องเท่ากับ QUEUE_MAX_ACTIVE ใน web\server.py
    [bool]$FitMaxTokens = $true  # ให้ Basalt ลด max_tokens ให้พอดีกับ context ที่เหลือ แทนการตอบ 400 (เว็บส่งเพดาน 32768)
)

$ErrorActionPreference = "Stop"
$LabRoot = "C:\AI\LLM-Speed-Lab"
$Model = "D:\AI-Models\LLM-Speed-Lab\qwen4-th-nvfp4\Qwen4-35B-A3B-TH-NVFP4.basalt"
$Log = Join-Path $LabRoot "logs\winner-server.log"

Write-Host "=== Starting LLM-Speed-Lab Winner ==="
Write-Host "Engine: Basalt v0.10.0 (Windows Native) | Model: Qwen4-35B-A3B TH NVFP4 (official Basalt NVFP4 pack + Thai output head by Centillex Wisp)"
Write-Host "Config: drafter=dflash2 max-running=$MaxRunning spec=$Spec kv=$Kv ple-io=$PleIo pool-affinity=auto max-context=$MaxContext"
Write-Host "API:    http://127.0.0.1:$Port/v1  (OpenAI-compatible, localhost only)"

& "$LabRoot\start-basalt.ps1" `
    -Model $Model `
    -Port $Port `
    -MaxContext $MaxContext `
    -Kv $Kv `
    -PleIo $PleIo `
    -Drafter "dflash2" `
    -Spec $Spec `
    -PoolAffinity "auto" `
    -Vision $Vision `
    -MaxRunning $MaxRunning `
    -FitMaxTokens $FitMaxTokens `
    -LogPath $Log
