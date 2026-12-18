$ErrorActionPreference="Stop"
Add-Type -AssemblyName System.Speech
$voice=New-Object System.Speech.Synthesis.SpeechSynthesizer
$voice.SelectVoiceByHints([System.Speech.Synthesis.VoiceGender]::Female,[System.Speech.Synthesis.VoiceAge]::Adult,0,[cultureinfo]'zh-CN')
$format=New-Object System.Speech.AudioFormat.SpeechAudioFormatInfo(16000,[System.Speech.AudioFormat.AudioBitsPerSample]::Sixteen,[System.Speech.AudioFormat.AudioChannel]::Mono)
$root=Join-Path $PSScriptRoot '..\.venv\speech-lab'
New-Item -ItemType Directory -Path $root -Force|Out-Null
$cases=Get-Content -Raw -Encoding utf8 -LiteralPath (Join-Path $PSScriptRoot 'speech.json')|ConvertFrom-Json
try {
  for ($i=0;$i -lt $cases.Count;$i++) {
    $voice.SetOutputToWaveFile((Join-Path $root "$i.wav"),$format)
    $voice.Speak($cases[$i])
    $voice.SetOutputToNull()
  }
  $voice.Voice.Name
} finally {$voice.Dispose()}
