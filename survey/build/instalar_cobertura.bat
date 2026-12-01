@echo off
REM ====================================================================
REM  Instala o Cobertura Estimada neste computador (so para este usuario,
REM  sem precisar de administrador).
REM
REM  Copia o programa para  %LOCALAPPDATA%\Programs\CoberturaEstimada
REM  e cria o atalho "Cobertura Estimada" na Area de Trabalho e no Menu
REM  Iniciar. Os seus dados (config, calculos guardados) ficam em
REM  %LOCALAPPDATA%\CoberturaEstimada e NAO sao apagados ao reinstalar.
REM
REM  Rode de dentro da pasta do programa (a que tem CoberturaEstimada.exe).
REM ====================================================================
setlocal
set "ORIGEM=%~dp0"
set "DESTINO=%LOCALAPPDATA%\Programs\CoberturaEstimada"

if not exist "%ORIGEM%CoberturaEstimada.exe" (
    echo  ERRO: CoberturaEstimada.exe nao esta nesta pasta.
    echo  Rode o instalar.bat de dentro da pasta do programa.
    goto :fim
)

REM  Rodando de dentro da pasta ja instalada: so refaz os atalhos.
if /I "%ORIGEM%"=="%DESTINO%\" goto :atalhos

echo.
echo  Instalando em %DESTINO% ...
taskkill /IM CoberturaEstimada.exe /F >nul 2>&1
if exist "%DESTINO%" rmdir /S /Q "%DESTINO%"
robocopy "%ORIGEM%." "%DESTINO%" /E /NFL /NDL /NJH /NJS /NP >nul
if errorlevel 8 (
    echo  ERRO ao copiar os arquivos.
    goto :fim
)

:atalhos
echo  Criando os atalhos...
powershell -NoProfile -ExecutionPolicy Bypass -Command ^
  "$w = New-Object -ComObject WScript.Shell;" ^
  "foreach ($p in @([Environment]::GetFolderPath('Desktop'), [Environment]::GetFolderPath('Programs'))) {" ^
  "  $s = $w.CreateShortcut((Join-Path $p 'Cobertura Estimada.lnk'));" ^
  "  $s.TargetPath = '%DESTINO%\CoberturaEstimada.exe';" ^
  "  $s.WorkingDirectory = '%DESTINO%';" ^
  "  $s.IconLocation = '%DESTINO%\CoberturaEstimada.exe,0';" ^
  "  $s.Description = 'Cobertura Estimada';" ^
  "  $s.Save() }"

if errorlevel 1 (
    echo  Aviso: os atalhos nao foram criados. O programa esta em
    echo  %DESTINO%\CoberturaEstimada.exe
) else (
    echo  ok
)
echo.
echo  PRONTO. Abra pelo atalho "Cobertura Estimada".
echo  A janela usa o Microsoft Edge que ja vem no Windows, sem internet.

:fim
echo.
echo Pressione qualquer tecla para fechar...
pause >nul
endlocal
