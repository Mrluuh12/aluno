@echo off
REM ====================================================================
REM  Gera o Cobertura Estimada no Windows.
REM
REM  O programa de cobertura: voce poe o TIF e o LAS/LAZ de cada area,
REM  a planilha das ERB/ERM e (se tiver) o MeshMapper, e ve o mapa ao
REM  vivo, mexendo em altura, potencia, ganho e antena de cada uma.
REM
REM  Rode a partir da pasta do projeto:  build\gerar_exe_cobertura.bat
REM  Pode dar duplo clique: a janela NAO fecha sozinha, nem no erro.
REM
REM  Sai em  dist\CoberturaEstimada\  com o instalar.bat dentro.
REM  Log completo em  build\log_build_cobertura.txt
REM ====================================================================
setlocal enabledelayedexpansion
cd /d "%~dp0.."
set "LOG=%~dp0log_build_cobertura.txt"
set "PASSO=inicio"

echo ==================================================== > "%LOG%"
echo Build iniciado em %DATE% %TIME% >> "%LOG%"
echo Pasta: %CD% >> "%LOG%"
echo ==================================================== >> "%LOG%"
echo.
echo  Log completo em: %LOG%
echo.

REM ---------------------------------------------------------------- 1
set "PASSO=conferir o Python"
echo [1/5] Conferindo o Python...
python --version >> "%LOG%" 2>&1
if errorlevel 1 (
    echo   ERRO: 'python' nao encontrado no PATH.
    echo   Instale marcando "Add Python to PATH" e abra um Prompt NOVO.
    goto :erro
)
for /f "delims=" %%v in ('python --version 2^>^&1') do echo   %%v

REM ---------------------------------------------------------------- 2
set "PASSO=instalar as dependencias"
echo.
echo [2/5] Instalando dependencias... ^(alguns minutos^)
python -m pip install --upgrade pip >> "%LOG%" 2>&1
python -m pip install pyinstaller numpy scipy pillow matplotlib python-pptx openpyxl lxml rasterio "laspy[lazrs]" >> "%LOG%" 2>&1
if errorlevel 1 (
    echo   ERRO ao instalar as dependencias.
    goto :erro
)
echo   ok

REM ---------------------------------------------------------------- 3
set "PASSO=compilar com o PyInstaller"
echo.
echo [3/5] Compilando com o PyInstaller...
echo.
echo       ISTO DEMORA. De 3 a 10 minutos, dependendo da maquina.
echo       A tela fica parada nesse tempo - e normal, NAO travou.
echo.
python -m PyInstaller --noconfirm --clean "build\cobertura_estimada.spec" >> "%LOG%" 2>&1
if errorlevel 1 (
    echo   ERRO na compilacao.
    goto :erro
)
if not exist "dist\CoberturaEstimada\CoberturaEstimada.exe" (
    echo   ERRO: o PyInstaller terminou sem erro, mas o .exe nao apareceu.
    goto :erro
)
echo   ok

REM ---------------------------------------------------------------- 4
set "PASSO=copiar o instalador"
echo.
echo [4/5] Copiando o instalador para junto do programa...
copy /Y "build\instalar_cobertura.bat" "dist\CoberturaEstimada\instalar.bat" >> "%LOG%" 2>&1
copy /Y "build\desinstalar_cobertura.bat" "dist\CoberturaEstimada\desinstalar.bat" >> "%LOG%" 2>&1
if exist LEIAME_COBERTURA.md copy /Y LEIAME_COBERTURA.md "dist\CoberturaEstimada\" >> "%LOG%" 2>&1
echo   ok

REM ---------------------------------------------------------------- 5
REM  O exe nao tem console: o --verificar grava o resultado em arquivo.
set "PASSO=verificar o executavel"
echo.
echo [5/5] Conferindo o executavel...
set "VER=%TEMP%\cobertura_verificacao.txt"
if exist "%VER%" del "%VER%"
"dist\CoberturaEstimada\CoberturaEstimada.exe" --verificar "%VER%"
set "RC=%ERRORLEVEL%"
if exist "%VER%" (
    type "%VER%"
    type "%VER%" >> "%LOG%"
) else (
    echo   ERRO: a verificacao nao gravou o resultado.
    set "RC=1"
)
if not "%RC%"=="0" (
    echo.
    echo   ERRO: o .exe foi gerado mas falta algo para ele abrir.
    echo   O motivo esta logo acima.
    goto :erro
)

echo.
echo ====================================================================
echo  PRONTO: dist\CoberturaEstimada\
echo.
echo  Para instalar NESTE computador: de duplo clique em
echo     dist\CoberturaEstimada\instalar.bat
echo  Ele copia o programa para a sua pasta de programas e cria o atalho
echo  "Cobertura Estimada" na Area de Trabalho e no Menu Iniciar.
echo.
echo  Para levar a OUTRO computador: copie a pasta inteira
echo     dist\CoberturaEstimada
echo  e rode o instalar.bat de dentro dela. Nao precisa de Python la.
echo ====================================================================
echo.
echo Build concluido em %DATE% %TIME% >> "%LOG%"
goto :fim

:erro
echo.
echo ====================================================================
echo  FALHOU ao %PASSO%.
echo.
echo  As ultimas linhas do log:
echo ====================================================================
powershell -NoProfile -Command "Get-Content -Tail 25 '%LOG%'" 2>nul || (
    echo   ^(log completo em %LOG%^)
)
echo ====================================================================
echo  Mande o arquivo %LOG% para analise.
echo ====================================================================

:fim
echo.
echo Pressione qualquer tecla para fechar...
pause >nul
endlocal
