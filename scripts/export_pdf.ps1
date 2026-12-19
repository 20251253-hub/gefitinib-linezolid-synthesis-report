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

$existingIds = @(Get-Process -Name WINWORD -ErrorAction SilentlyContinue | Select-Object -ExpandProperty Id)
$word = $null
$documents = $null
$document = $null
$ownsWord = $false
try {
    # Word is a single-use COM server. Use fresh activation and verify a new process appeared.
    $word = New-Object -ComObject Word.Application
    $newIds = @(Get-Process -Name WINWORD | Where-Object { $_.Id -notin $existingIds })
    if ($newIds.Count -ne 1) {
        throw 'Could not establish an isolated Word automation process.'
    }
    $ownsWord = $true
    $word.AutomationSecurity = 3 # msoAutomationSecurityForceDisable
    $word.DisplayAlerts = 0     # wdAlertsNone
    $word.Visible = $false
    $documents = $word.Documents
    $missing = [Type]::Missing
    # ConfirmConversions=False, ReadOnly=True, AddToRecentFiles=False, Visible=False.
    $document = $documents.Open($source.FullName, $false, $true, $false,
        $missing, $missing, $false, $missing, $missing, $missing, $missing, $false)
    if (-not $document.ReadOnly) {
        throw 'Word did not open the source read-only.'
    }
    $document.ExportAsFixedFormat($destination, 17, $false) # wdExportFormatPDF
    if (-not (Test-Path -LiteralPath $destination -PathType Leaf)) {
        throw 'Word did not produce a PDF.'
    }
}
finally {
    try {
        if ($null -ne $document) {
            try { $document.Close([ref]0) } # wdDoNotSaveChanges
            finally { [void][Runtime.InteropServices.Marshal]::ReleaseComObject($document) }
        }
    }
    finally {
        if ($null -ne $documents) {
            [void][Runtime.InteropServices.Marshal]::ReleaseComObject($documents)
        }
        if ($null -ne $word) {
            try {
                if ($ownsWord) { $word.Quit([ref]0) } # wdDoNotSaveChanges
            }
            finally { [void][Runtime.InteropServices.Marshal]::ReleaseComObject($word) }
        }
    }
}
