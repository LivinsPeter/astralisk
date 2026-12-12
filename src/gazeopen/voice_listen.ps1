# One local grammar and microphone stream for the entire pointer session.
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)
Add-Type -AssemblyName System.Speech
function Send-Packet($packet) {
    [Console]::WriteLine((ConvertTo-Json -Compress -InputObject $packet))
}
$recognizers = [System.Speech.Recognition.SpeechRecognitionEngine]::InstalledRecognizers()
$recognizer = $recognizers | Where-Object { $_.Culture.TwoLetterISOLanguageName -eq 'en' } | Select-Object -First 1
if (-not $recognizer) { throw 'Install an English Windows desktop speech recognizer.' }
$engine = [System.Speech.Recognition.SpeechRecognitionEngine]::new($recognizer)
$verifier = [System.Speech.Recognition.SpeechRecognitionEngine]::new($recognizer)
try {
    $choices = [System.Speech.Recognition.Choices]::new([string[]]($env:GAZEOPEN_COMMANDS | ConvertFrom-Json))
    $builder = [System.Speech.Recognition.GrammarBuilder]::new()
    $builder.Culture = $recognizer.Culture
    $builder.Append($choices)
    $pointerGrammar = [System.Speech.Recognition.Grammar]::new($builder)
    $pointerGrammar.Name = 'pointer'
    $engine.LoadGrammar($pointerGrammar)
    # Give ordinary sentences a competing grammar instead of forcing a command match.
    $verifyGrammar = [System.Speech.Recognition.Grammar]::new($builder)
    $verifyGrammar.Name = 'pointer'
    $verifier.LoadGrammar($verifyGrammar)
    $engine.LoadGrammar([System.Speech.Recognition.DictationGrammar]::new())
    $threshold = [double]::Parse($env:GAZEOPEN_CONFIDENCE, [Globalization.CultureInfo]::InvariantCulture)
    $engine.SetInputToDefaultAudioDevice()
    foreach ($eventName in 'SpeechDetected','SpeechRecognized','SpeechRecognitionRejected','RecognizeCompleted') {
        Register-ObjectEvent $engine $eventName -SourceIdentifier $eventName | Out-Null
    }
    $engine.RecognizeAsync([System.Speech.Recognition.RecognizeMode]::Multiple)
    Send-Packet @{event='ready'}
    while ($true) {
        $item = Wait-Event
        Remove-Event -EventIdentifier $item.EventIdentifier
        switch ($item.SourceIdentifier) {
            'SpeechDetected' { Send-Packet @{event='start'} }
            'SpeechRecognized' {
                $result = $item.SourceEventArgs.Result
                $candidate = $result.Grammar.Name -eq 'pointer'
                $confidence = $result.Confidence
                $accepted = $candidate -and $confidence -ge $threshold
                if ($candidate -and -not $accepted) {
                    # Retry an uncertain command locally. Dictation always vetoes an action.
                    $audio = [IO.MemoryStream]::new()
                    try {
                        $result.Audio.WriteToWaveStream($audio)
                        $audio.Position = 0
                        $verifier.SetInputToWaveStream($audio)
                        $check = $verifier.Recognize()
                        $accepted = $null -ne $check -and $check.Text -eq $result.Text -and $check.Confidence -ge $threshold
                        if ($accepted) { $confidence = $check.Confidence }
                    } finally {
                        $verifier.SetInputToNull()
                        $audio.Dispose()
                    }
                }
                if ($accepted) {
                    Send-Packet @{event='command'; text=$result.Text; confidence=$confidence}
                } else {
                    Send-Packet @{event='rejected'}
                }
            }
            'SpeechRecognitionRejected' { Send-Packet @{event='rejected'} }
            'RecognizeCompleted' {
                if ($item.SourceEventArgs.Error) { throw $item.SourceEventArgs.Error }
                return
            }
        }
    }
} finally {
    $verifier.Dispose()
    $engine.Dispose()
}
