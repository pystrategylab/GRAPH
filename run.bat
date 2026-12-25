@echo off
rem 纵横系统启动器（Windows）
rem 两套核心系统：地缘宏观版（Graph.py，默认 8501）与 B2B 企业供应链版（Graph_Micro.py，默认 8503）
rem 用法：
rem   run.bat geo   [端口]     地缘宏观版（默认 8501，国家尺度）
rem   run.bat micro [端口]     B2B 企业版（默认 8503，企业供应链尺度）
rem   run.bat backtest [参数]  跑回测，参数透传给 run_backtest.py
chcp 65001 >nul
setlocal
cd /d "%~dp0"

set "PYTHONIOENCODING=utf-8"
set "PYTHONUTF8=1"

set "ENTRY=%~1"
if "%ENTRY%"=="" set "ENTRY=geo"

if /i "%ENTRY%"=="geo"   ( set "APP=Graph.py"       & set "PORT=%~2" & goto :serve )
if /i "%ENTRY%"=="macro" ( echo [提示] 宏观版已合并至地缘宏观版 Graph.py & set "ENTRY=geo" & set "APP=Graph.py" & set "PORT=%~2" & goto :serve )
if /i "%ENTRY%"=="micro" ( set "APP=Graph_Micro.py" & set "PORT=%~2" & goto :serve )
if /i "%ENTRY%"=="backtest" goto :backtest
goto :usage

:serve
if not defined APP goto :usage
if "%PORT%"=="" (
  if /i "%ENTRY%"=="geo"   set "PORT=8501"
  if /i "%ENTRY%"=="micro" set "PORT=8503"
)
echo [纵横] 入口 %APP%   端口 %PORT%
echo        浏览器打开 http://localhost:%PORT%
echo        停止：Ctrl+C
python -m streamlit run "%APP%" --server.port %PORT% --server.address localhost
goto :eof

:backtest
echo [纵横] 运行历史回测...
python run_backtest.py %2 %3 %4 %5 %6
echo 报告已写入 reports\ 目录（全量：backtest.md，单案例：backtest_<案例>.md）
goto :eof

:usage
echo 用法:
echo   run.bat geo      [端口]     地缘宏观版 (默认 8501，Graph.py)
echo   run.bat micro    [端口]     B2B 企业版 (默认 8503，Graph_Micro.py)
echo   run.bat backtest [参数]     历史回测   (参数透传 run_backtest.py)
goto :eof
