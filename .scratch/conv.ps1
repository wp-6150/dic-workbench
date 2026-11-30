
$ErrorActionPreference='Stop'
$src='课程设计\桥梁工程课程设计\重庆交通大学本科毕业论文(设计)模板 (1).doc'
$dst='.scratch\tpl.docx'
$w=New-Object -ComObject Word.Application
$w.Visible=$false
$doc=$w.Documents.Open($src,$false,$true)
$doc.SaveAs2($dst,16)
$doc.Close($false)
$w.Quit()
Write-Output ('saved: ' + (Test-Path $dst))
