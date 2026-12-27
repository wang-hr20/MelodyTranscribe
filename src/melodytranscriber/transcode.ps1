# Windows PowerShell 5.1 bridge to the OS media codecs.
param([string]$Source, [string]$Destination)
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$FileType = [Windows.Storage.StorageFile,Windows.Storage,ContentType=WindowsRuntime]
$ResultType = [Windows.Media.Transcoding.PrepareTranscodeResult,Windows.Media.Transcoding,ContentType=WindowsRuntime]
$ProfileType = [Windows.Media.MediaProperties.MediaEncodingProfile,Windows.Media.MediaProperties,ContentType=WindowsRuntime]
$Converter = [Windows.Media.Transcoding.MediaTranscoder,Windows.Media.Transcoding,ContentType=WindowsRuntime]::new()
$Methods = [System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
    $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1
}
function Wait-WinRtOperation($Operation, $Type, $Interface = 'IAsyncOperation`1') {
    $Method = $Methods | Where-Object { $_.GetParameters()[0].ParameterType.Name -eq $Interface } | Select-Object -First 1
    $Task = $Method.MakeGenericMethod($Type).Invoke($null, @($Operation))
    $Task.GetAwaiter().GetResult()
}
$InputFile = Wait-WinRtOperation ($FileType::GetFileFromPathAsync($Source)) $FileType
$OutputFile = Wait-WinRtOperation ($FileType::GetFileFromPathAsync($Destination)) $FileType
$Profile = $ProfileType::CreateWav('High')
$Profile.Audio.BitsPerSample = 16
$Profile.Audio.ChannelCount = 1
$Profile.Audio.SampleRate = 22050
$Profile.Audio.Bitrate = 352800
$Plan = Wait-WinRtOperation ($Converter.PrepareFileTranscodeAsync($InputFile,$OutputFile,$Profile)) $ResultType
if (-not $Plan.CanTranscode) { throw $Plan.FailureReason }
$null = Wait-WinRtOperation ($Plan.TranscodeAsync()) ([double]) 'IAsyncActionWithProgress`1'
