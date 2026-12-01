@echo off
REM  Remove o Cobertura Estimada deste computador. Pergunta antes de
REM  apagar os seus dados (config e calculos guardados).
setlocal
set "DESTINO=%LOCALAPPDATA%\Programs\CoberturaEstimada"
set "DADOS=%LOCALAPPDATA%\CoberturaEstimada"
taskkill /IM CoberturaEstimada.exe /F >nul 2>&1
del "%USERPROFILE%\Desktop\Cobertura Estimada.lnk" >nul 2>&1
powershell -NoProfile -Command "Remove-Item -ErrorAction SilentlyContinue (Join-Path ([Environment]::GetFolderPath('Desktop')) 'Cobertura Estimada.lnk'), (Join-Path ([Environment]::GetFolderPath('Programs')) 'Cobertura Estimada.lnk')"
REM  O desinstalar pode estar rodando de dentro da pasta: sai dela antes.
cd /d "%TEMP%"
if exist "%DESTINO%" rmdir /S /Q "%DESTINO%"
echo  Programa removido.
echo.
set /p "R=Apagar tambem os dados (config e calculos guardados)? [s/N] "
if /I "%R%"=="s" (
    rmdir /S /Q "%DADOS%"
    echo  Dados apagados.
)
echo.
echo Pressione qualquer tecla para fechar...
pause >nul
endlocal
