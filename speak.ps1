$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Speech
$voice = New-Object System.Speech.Synthesis.SpeechSynthesizer
try {
    if ($voice.GetInstalledVoices().VoiceInfo.Name -contains 'Microsoft Zira Desktop') {
        $voice.SelectVoice('Microsoft Zira Desktop')
    }
    while ($null -ne ($line = [Console]::In.ReadLine())) {
        $text = [Text.Encoding]::UTF8.GetString([Convert]::FromBase64String($line))
        $stream = New-Object System.IO.MemoryStream
        try {
            $voice.SetOutputToWaveStream($stream)
            $voice.Speak($text)
            $voice.SetOutputToNull()
            [Console]::WriteLine([Convert]::ToBase64String($stream.ToArray()))
            [Console]::Out.Flush()
        } finally {
            $stream.Dispose()
        }
    }
} finally {
    $voice.Dispose()
}
