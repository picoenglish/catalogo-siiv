@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo ============================================================
echo   Instalador: tandas de SIIV Tecnologias para WhatsApp, 10:00 y 18:00
echo ============================================================
echo.

rem 1) Python
python --version >nul 2>&1
if errorlevel 1 (
  echo [X] No encontre Python.
  echo     Instalalo desde https://www.python.org/downloads/
  echo     IMPORTANTE: marca la casilla "Add python.exe to PATH" al instalar.
  echo     Luego vuelve a ejecutar este instalador.
  pause
  exit /b 1
)
echo [OK] Python encontrado.

rem 2) Libreria de imagenes
python -m pip install --quiet --upgrade pillow
if errorlevel 1 (
  echo [X] No se pudo instalar Pillow. Revisa tu conexion a internet.
  pause
  exit /b 1
)
echo [OK] Libreria de imagenes instalada.

rem 3) config.json
if not exist config.json (
  copy config.example.json config.json >nul
  echo [!] Cree config.json. Abrelo con el Bloc de notas y llena:
  echo     syscom_token, tienda_url_producto y carpeta_tandas.
) else (
  echo [OK] config.json ya existe.
)

rem 4) Tareas programadas
schtasks /Create /F /SC DAILY /ST 10:00 /TN "SIIV WhatsApp - 10am" /TR "\"%~dp0tanda_tienda.bat\"" >nul
schtasks /Create /F /SC DAILY /ST 18:00 /TN "SIIV WhatsApp - 6pm" /TR "\"%~dp0tanda_tienda.bat\"" >nul
if errorlevel 1 (
  echo [X] No se pudieron crear las tareas programadas.
) else (
  echo [OK] Tareas programadas: todos los dias a las 10:00 y a las 18:00.
)

echo.
echo Siguientes pasos:
echo   1. Llena config.json (ver LEEME.md).
echo   2. Revisa un link:      python tienda_whatsapp.py link 197091
echo   3. Prueba una tanda:    python tienda_whatsapp.py grupo
echo.
pause
