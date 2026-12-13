@echo off
rem Tanda de productos de tu tienda SIIV para WhatsApp (10:00 y 18:00)
cd /d "%~dp0"
if not exist logs mkdir logs
python tienda_whatsapp.py grupo >> logs\tareas.log 2>&1
