@echo off
pip install -r requirements.txt pyinstaller
pyinstaller --onefile --noconsole --name AleievPlayLamp --collect-all customtkinter --collect-all pystray app.pyw
echo Готово: dist\AleievPlayLamp.exe
pause
