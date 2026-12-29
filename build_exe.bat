@echo off
python -m pip install --upgrade pip pyinstaller
python -m PyInstaller --onefile --windowed --clean --noconfirm --name CSVDings csvdings.py
echo.
echo Fertig! CSVDings.exe liegt unter: dist\CSVDings.exe
pause
