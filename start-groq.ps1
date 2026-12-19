param([ValidateRange(1, 65535)][int]$Port = 8011)

$url = "http://127.0.0.1:$Port"
$listeners = [System.Net.NetworkInformation.IPGlobalProperties]::GetIPGlobalProperties().GetActiveTcpListeners()
if ($listeners | Where-Object { $_.Port -eq $Port -and $_.Address.ToString() -in @('127.0.0.1', '0.0.0.0') }) {
    $running = $false
    try {
        $page = Invoke-WebRequest -UseBasicParsing -Uri "$url/" -TimeoutSec 3 -MaximumRedirection 0 -ErrorAction Stop
        if ($page.Content -match '<title>Prosody Lab</title>') {
            $settings = Invoke-RestMethod -Uri "$url/api/config" -TimeoutSec 3 -MaximumRedirection 0 -ErrorAction Stop
            $running = $settings.groq -is [bool]
        }
    } catch {
        $running = $false
    }
    if ($running) {
        Write-Host "Prosody Lab is already running. Open $url"
        if (-not $settings.groq) { Write-Warning "The running server has no Groq key configured." }
        return
    }
    throw "Port $Port is busy and Prosody Lab could not be verified. Choose another port with -Port."
}

$previousKey = $env:GROQ_API_KEY
try {
    & "$PSScriptRoot\.venv\Scripts\python.exe" "$PSScriptRoot\config.py"
    if ($LASTEXITCODE -ne 0) {
        $secret = Read-Host "Groq API key" -AsSecureString
        if ($secret.Length -eq 0) { throw "A Groq API key is required for this launcher." }
        $env:GROQ_API_KEY = [System.Net.NetworkCredential]::new("", $secret).Password
        $secret.Dispose()
    }
    & "$PSScriptRoot\.venv\Scripts\python.exe" -m uvicorn main:app --app-dir $PSScriptRoot --host 127.0.0.1 --port $Port
} finally {
    $env:GROQ_API_KEY = $previousKey
}
