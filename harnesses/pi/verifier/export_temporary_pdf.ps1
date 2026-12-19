[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)][string]$Docx,
    [Parameter(Mandatory = $true)][string]$Pdf
)

$ErrorActionPreference = 'Stop'
$source = Get-Item -LiteralPath $Docx
$destination = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($Pdf)
if ($source.PSIsContainer -or $source.Extension -ne '.docx') {
    throw 'The source must be a .docx file.'
}
if ([IO.Path]::GetExtension($destination) -ne '.pdf' -or (Test-Path -LiteralPath $destination)) {
    throw 'Provide a new .pdf output path.'
}
if (-not (Test-Path -LiteralPath ([IO.Path]::GetDirectoryName($destination)) -PathType Container)) {
    throw 'The PDF output directory does not exist.'
}

. (Join-Path $PSScriptRoot 'word_window_pid.ps1')
$existingIds = @(Get-Process -Name WINWORD -ErrorAction SilentlyContinue | Select-Object -ExpandProperty Id)
$candidateProcess = $null
$ownedWordPid = 0
$word = $null
$documents = $null
$protectedWindows = $null
$document = $null
$ownsWord = $false
$closeTemporary = $false
$postQuit = $null
$exited = $false
$waitError = $null

function Close-TemporaryWordDocument {
    param($Document, [bool]$CloseTemporary)
    try {
        if ($CloseTemporary) { $Document.Close([ref]0) } # wdDoNotSaveChanges
    }
    finally {
        Release-WordComReference $Document
    }
}

try {
    try {
        # Word is a single-use COM server. Use fresh activation and verify a new process appeared.
        $word = New-Object -ComObject Word.Application
        $newProcesses = @(Get-Process -Name WINWORD -ErrorAction SilentlyContinue |
            Where-Object { $_.Id -notin $existingIds })
        if ($newProcesses.Count -ne 1) {
            [Console]::Error.WriteLine("Word activation did not yield exactly one new PID.")
            exit 75
        }
        $candidateProcess = $newProcesses[0]
        $candidateWordPid = $candidateProcess.Id
        try {
            # Process.Handle caches a handle. The later wait uses this instance.
            if ($candidateProcess.Handle -eq [IntPtr]::Zero) { throw 'Empty process handle.' }
        }
        catch {
            [Console]::Error.WriteLine("Could not pin the process handle for new Word PID $candidateWordPid.")
            exit 75
        }
        $documents = $word.Documents
        $protectedWindows = $word.ProtectedViewWindows
        if ($null -eq $documents -or $null -eq $protectedWindows -or
            $documents.Count -ne 0 -or $protectedWindows.Count -ne 0) {
            [Console]::Error.WriteLine("The Word application did not expose an empty document collection.")
            exit 75
        }

        # The caller generated this macro-free DOCX in private scratch. Open it without
        # changing application settings or visibility before the window identity check.
        $filename = $source.FullName
        $falseValue = $false
        $trueValue = $true
        $missing = [Type]::Missing
        $document = $documents.Open($filename, $falseValue, $trueValue, $falseValue,
            $missing, $missing, $falseValue, $missing, $missing, $missing, $missing, $falseValue)
        if ($null -eq $document -and $documents.Count -eq 1) {
            $document = $documents.Item(1)
        }
        if ($null -eq $document) {
            throw "Word did not return the temporary document (Documents.Count=$($documents.Count))."
        }
        if ($document.FullName -ne $source.FullName) {
            throw 'Word opened a different file.'
        }
        $closeTemporary = $true

        $activeWindow = $document.ActiveWindow
        try {
            $windowWordPid = Get-WordWindowProcessId -Application $activeWindow
        }
        finally {
            Release-WordComReference $activeWindow
        }
        if ($windowWordPid -ne $candidateWordPid) {
            $windowWordPid = Get-WordWindowProcessId -Application $word
        }
        if ($windowWordPid -ne $candidateWordPid -or $candidateProcess.HasExited) {
            [Console]::Error.WriteLine("The exact temporary DOCX opened, but its Word window did not bind to new PID $candidateWordPid.")
            exit 75
        }
        $ownedWordPid = $candidateWordPid
        $ownsWord = $true
        [Console]::WriteLine("OwnedWordPid=$ownedWordPid")
        $document.ExportAsFixedFormat($destination, 17, $false) # wdExportFormatPDF
        if (-not (Test-Path -LiteralPath $destination -PathType Leaf)) {
            throw 'Word did not produce a PDF.'
        }
    }
    finally {
        try {
            Close-TemporaryWordDocument $document $closeTemporary
        }
        finally {
            try {
                try {
                    $canQuit = $ownsWord -and $documents.Count -eq 0 -and $protectedWindows.Count -eq 0
                }
                finally {
                    try { Release-WordComReference $protectedWindows }
                    finally { Release-WordComReference $documents }
                }
                if ($canQuit) {
                    $word.Quit([ref]0) # wdDoNotSaveChanges
                    $postQuit = [Diagnostics.Stopwatch]::StartNew()
                }
            }
            finally {
                try { Release-WordComReference $word }
                finally {
                    if ($null -ne $postQuit) {
                        try { $exited = $candidateProcess.WaitForExit(20000) }
                        catch { $waitError = $_ }
                        [Console]::WriteLine("WordPostQuitElapsedMs=$($postQuit.ElapsedMilliseconds)")
                    }
                }
            }
        }
    }

    if ($null -eq $postQuit) {
        [Console]::Error.WriteLine("Quit was skipped for owned Word PID ${ownedWordPid}: documents or Protected View windows remained.")
        exit 75
    }
    # An export exception already propagating from the try block takes priority.
    if ($null -ne $waitError) { throw $waitError }
    if (-not $exited) {
        [Console]::Error.WriteLine("Owned Word PID $ownedWordPid remained after Quit (20-second grace).")
        exit 75
    }
}
finally {
    if ($null -ne $candidateProcess) { $candidateProcess.Dispose() }
}
