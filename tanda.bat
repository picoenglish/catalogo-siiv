@echo off
rem Prepara la tanda de los 10 más vendidos. Lo ejecuta el Programador de tareas a las 10:00 y 18:00.
cd /d "%~dp0"
if not exist logs mkdir logs
python mas_vendidos.py tanda >> logs\tareas.log 2>&1
