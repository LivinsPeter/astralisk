# One offline dictation turn. The parent starts another after playback ends.
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false)
function Send-EventLine($eventData) {
    [Console]::WriteLine((ConvertTo-Json -Compress -InputObject $eventData))
    [Console]::Out.Flush()
}
Add-Type -AssemblyName System.Speech
$engine = [System.Speech.Recognition.SpeechRecognitionEngine]::new()
try {
    $engine.LoadGrammar([System.Speech.Recognition.DictationGrammar]::new())
    $engine.SetInputToDefaultAudioDevice()
    Register-ObjectEvent $engine SpeechDetected -SourceIdentifier started | Out-Null
    Register-ObjectEvent $engine RecognizeCompleted -SourceIdentifier completed | Out-Null
    $engine.InitialSilenceTimeout = [TimeSpan]::Zero
    $engine.RecognizeAsync([System.Speech.Recognition.RecognizeMode]::Single)
    Send-EventLine @{event='listening'}
    while ($true) {
        $item = Wait-Event
        Remove-Event -EventIdentifier $item.EventIdentifier
        if ($item.SourceIdentifier -eq 'started') {
            Send-EventLine @{event='start'}
        } elseif ($item.SourceIdentifier -eq 'completed') {
            if ($item.SourceEventArgs.Error) { throw $item.SourceEventArgs.Error }
            $result = $item.SourceEventArgs.Result
            Send-EventLine @{event='result'; text=[string]$result.Text; confidence=[double]$result.Confidence}
            break
        }
    }
} finally {
    $engine.Dispose()
}
