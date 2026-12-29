@echo off
python -m pip install --upgrade pip pyinstaller pillow
python -m PyInstaller --onefile --windowed --clean --noconfirm --name CSVDings --icon=csvpiep.ico --add-data "csvpiep.ico;." --add-data "repositorys.txt;." csvdings.py
echo.
echo Fertig! CSVDings.exe liegt unter: dist\CSVDings.exe
pause
