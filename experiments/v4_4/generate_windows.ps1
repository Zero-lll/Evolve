param([Parameter(Mandatory=$true)][string]$Out,[Parameter(Mandatory=$true)][string]$Ffmpeg)
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Speech
$labels = Get-Content (Join-Path $PSScriptRoot 'validation.json') -Raw -Encoding utf8 | ConvertFrom-Json
if (Test-Path $Out) {throw 'Use a new directory'}
New-Item -ItemType Directory -Path $Out | Out-Null
$Out = (Resolve-Path $Out).Path
$seen = @{}
foreach ($name in @('Huihui','Kangkang','Yaoyao')) {
 $synth = New-Object System.Speech.Synthesis.SpeechSynthesizer
 try {
  $synth.SelectVoice("Microsoft $name")
  if ($synth.Voice.Name -ne "Microsoft $name") {throw 'Missing local voice'}
  $hashes = [ordered]@{}
  for ($i=0; $i -lt $labels.Count; $i++) {
   $file = "$name$i.mp3"
   $wav = Join-Path $Out "$name$i.wav"
   $mp3 = Join-Path $Out $file
   $synth.Rate = @(-1,0,1)[$i % 3]
   $synth.SetOutputToWaveFile($wav)
   $synth.Speak($labels[$i][1])
   $synth.SetOutputToNull()
   $params = @('-v','error','-i',$wav)
   if ($labels[$i][0] -eq 'noise') {
    $params += @('-f','lavfi','-i',"anoisesrc=color=white:amplitude=0.035:seed=$i",'-filter_complex','[0:a][1:a]amix=inputs=2:duration=first:normalize=0')
   }
   & $Ffmpeg @params -ar 16000 -ac 1 -b:a 48k $mp3
   if ($LASTEXITCODE) {throw 'Encoding failed'}
   $hashes[$file] = (Get-FileHash $mp3 -Algorithm SHA256).Hash.ToLowerInvariant()
  }
  $hashes | ConvertTo-Json | Set-Content (Join-Path $Out "$name.json") -Encoding ascii
  $unique = 0
  foreach ($hash in $hashes.Values) {
   if (!$seen.ContainsKey($hash)) { $unique++ }
   $seen[$hash] = $true
  }
  Write-Output "$name $($hashes.Count), new audio $unique"
 } finally {$synth.Dispose()}
}
