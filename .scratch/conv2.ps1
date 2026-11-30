
$ErrorActionPreference='Stop'
$src='D:\daxue\毕设\DIC课设工作台\.scratch\tpl.doc'
$dst='D:\daxue\毕设\DIC课设工作台\.scratch\tpl.docx'
$w=New-Object -ComObject Word.Application
$w.Visible=$false
$w.DisplayAlerts=0
$doc=$w.Documents.Open($src)
$doc.SaveAs2($dst,16)
$doc.Close(0)
$w.Quit()
Write-Output ('ok ' + (Test-Path $dst))
