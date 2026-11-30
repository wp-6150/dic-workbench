
$ErrorActionPreference='Stop'
$src='.scratch\tpl.doc'
$dst='.scratch\tpl.docx'
$w=New-Object -ComObject Word.Application
$w.Visible=$false
$w.DisplayAlerts=0
$doc=$w.Documents.Open($src)
$doc.SaveAs2($dst,16)
$doc.Close(0)
$w.Quit()
Write-Output ('ok ' + (Test-Path $dst))
