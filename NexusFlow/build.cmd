@echo off
cd /d "%~dp0"
python -m venv .build || exit /b 1
.build\Scripts\python.exe -m pip install -r requirements-build.txt || exit /b 1
.build\Scripts\python.exe -m unittest discover -s tests -v || exit /b 1
.build\Scripts\python.exe -m PyInstaller --clean --noconfirm --onefile --windowed --name NexusFlow NexusFlow.pyw || exit /b 1
start /wait "" dist\NexusFlow.exe --self-test
exit /b %errorlevel%
