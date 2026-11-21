# **Commands to activate (Powershell):**



### For going to /shorts:

###### cd C:\\AI\_Studio\\Projects\\Tools\\shorts

###### $old = "runtime\\runs\\20261024\_explain-the-main-parts-of-the-hu\_7b13fc\\shared\_context.json"

###### **(To set $old for runs)**



### For web search service:

###### Set-ExecutionPolicy -Scope Process Bypass -Force

###### \& "C:\\AI\_Studio\\Projects\\Tools\\venv\\Scripts\\Activate.ps1"

###### Set-Location "C:\\AI\_Studio\\Projects\\ResearchAssistant"; python search\_service.py



###### **or**



###### Set-ExecutionPolicy -Scope Process Bypass -Force

###### \& "C:\\AI\_Studio\\Projects\\Tools\\venv\\Scripts\\Activate.ps1"

###### Set-Location "C:\\AI\_Studio\\Projects\\ResearchAssistant"

###### python -m uvicorn search\_service:app --host 127.0.0.1 --port 8000



### For venv in /Tools:

###### Set-ExecutionPolicy -Scope Process Bypass -Force

###### \& "C:\\AI\_Studio\\Projects\\Tools\\venv\\Scripts\\Activate.ps1"

###### cd C:\\AI\_Studio\\Projects\\Tools\\shorts



### For venv in /Tools for PowerShell:

###### PS C:\\AI\_Studio\\Projects\\Tools> Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass

###### PS C:\\AI\_Studio\\Projects\\Tools> C:\\AI\_Studio\\Projects\\Tools\\venv\\Scripts\\Activate.ps1



## For kestrel\_quant:

###### Set-ExecutionPolicy -Scope Process Bypass -Force

###### \& "C:\\AI\_Studio\\Projects\\Tools\\venv\\Scripts\\Activate.ps1"

###### Set-Location 'C:\\AI\_Studio\\Projects\\Tools\\kestrel\_quant'

###### $env:PYTHONPATH = (Join-Path $PWD 'src')

