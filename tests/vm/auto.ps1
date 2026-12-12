# VM ichida: vm_auto.py ni joriy foydalanuvchi nomidan ishga tushirish
param([Parameter(ValueFromRemainingArguments = $true)] $Rest)
$env:PYTHONIOENCODING = 'utf-8'
$d = "$env:TEMP\hpdiag"
New-Item -ItemType Directory -Force $d | Out-Null
Invoke-WebRequest "http://10.211.55.2:8051/vm_auto.py" -OutFile "$d\vm_auto.py" -UseBasicParsing
& C:\HPBuild\venv\Scripts\python.exe "$d\vm_auto.py" @Rest 2>&1 | Out-File -Encoding utf8 "$d\auto_out.txt"
Get-Content "$d\auto_out.txt" -Encoding UTF8
