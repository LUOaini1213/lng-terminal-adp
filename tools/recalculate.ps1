# Opens the workbook in WPS Spreadsheets (or Excel), recalculates, saves, and closes only the program it started.
param([Parameter(Mandatory)][string]$Path)
$before = @(Get-Process et, excel, wps, wpscloudsvr -ErrorAction SilentlyContinue | ForEach-Object Id)
if (Get-Process et, excel -ErrorAction SilentlyContinue) { throw "Close WPS Spreadsheets / Excel first; this script does not touch windows you have open." }
$app = $null
foreach ($id in 'Ket.Application', 'Excel.Application') { try { $app = New-Object -ComObject $id; break } catch { } }
if (-not $app) { throw "Neither WPS nor Excel is installed." }
try {
    $app.Visible = $false; $app.DisplayAlerts = $false
    $book = $app.Workbooks.Open((Resolve-Path $Path).Path)
    $app.CalculateFull(); $book.Save(); $book.Close($false)
    "$($app.Name) $($app.Version)"
} finally {
    $app.Quit(); [void][Runtime.InteropServices.Marshal]::ReleaseComObject($app)
    Start-Sleep 1
    Get-Process et, excel, wps, wpscloudsvr -ErrorAction SilentlyContinue | Where-Object { $_.Id -notin $before } | Stop-Process -Force -Confirm:$false
}
