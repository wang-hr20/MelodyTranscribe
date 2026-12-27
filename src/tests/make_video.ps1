# Make a genuine H.264/AAC MP4 locally from a short test tone WAV on Windows.
param([string]$Source, [string]$Destination)
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$FileType = [Windows.Storage.StorageFile,Windows.Storage,ContentType=WindowsRuntime]
$TrackType = [Windows.Media.Editing.BackgroundAudioTrack,Windows.Media.Editing,ContentType=WindowsRuntime]
$ClipType = [Windows.Media.Editing.MediaClip,Windows.Media.Editing,ContentType=WindowsRuntime]
$Composition = [Windows.Media.Editing.MediaComposition,Windows.Media.Editing,ContentType=WindowsRuntime]::new()
$ProfileType = [Windows.Media.MediaProperties.MediaEncodingProfile,Windows.Media.MediaProperties,ContentType=WindowsRuntime]
$FailType = [Windows.Media.Transcoding.TranscodeFailureReason,Windows.Media.Transcoding,ContentType=WindowsRuntime]
$Color = [Windows.UI.Colors,Windows.UI,ContentType=WindowsRuntime]::Black
function Wait-Result($Operation, $Type, $Progress=$false) {
    $Interface = if ($Progress) { 'IAsyncOperationWithProgress`2' } else { 'IAsyncOperation`1' }
    $Method = [System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
        $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq $Interface
    } | Select-Object -First 1
    $Generic = if ($Progress) { $Method.MakeGenericMethod($Type, [double]) } else { $Method.MakeGenericMethod($Type) }
    $Generic.Invoke($null, @($Operation)).GetAwaiter().GetResult()
}
$SourceFile = Wait-Result ($FileType::GetFileFromPathAsync($Source)) $FileType
$Target = Wait-Result ($FileType::GetFileFromPathAsync($Destination)) $FileType
$Track = Wait-Result ($TrackType::CreateFromFileAsync($SourceFile)) $TrackType
$Clip = $ClipType::CreateFromColor($Color, $Track.OriginalDuration)
[System.Collections.Generic.ICollection`1].MakeGenericType($ClipType).GetMethod("Add").Invoke($Composition.Clips,@($Clip))
[System.Collections.Generic.ICollection`1].MakeGenericType($TrackType).GetMethod("Add").Invoke($Composition.BackgroundAudioTracks,@($Track))
$Profile = $ProfileType::CreateMp4('Wvga')
$Reason = Wait-Result ($Composition.RenderToFileAsync($Target, 'Precise', $Profile)) $FailType $true
if ($Reason -ne 'None') { throw $Reason }

