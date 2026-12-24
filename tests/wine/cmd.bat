@echo off
rem Checks patch 0015. Run: wine cmd /c cmd.bat   Every line must say ok.
setlocal EnableDelayedExpansion
set f="%TEMP%\nx cmd test.txt"
del !f! 2>nul
echo.one> !f!
if exist !f! (echo ok   redirect to a quoted name from a variable) else echo FAIL redirect to a quoted name from a variable
if 1==1 (
  echo.two>> !f!
)
set n=0
for /f %%i in ('type !f!') do set /a n+=1 >nul
if !n!==2 (echo ok   append inside a block) else echo FAIL append inside a block: !n! lines
set r=
set /p r=< !f!
if "!r!"=="one" (echo ok   input from a quoted name) else echo FAIL input from a quoted name: "!r!"
del !f!
if not exist !f! (echo ok   if not exist) else echo FAIL if not exist
set b="%TEMP%\nx cmd block.bat"
(
  echo set n=0
  echo if 1==1 ^(
) > %b%
for /l %%i in (1,1,300) do echo set /a n+=1 ^>nul>> %b%
echo ^)>> %b%
call %b%
del %b%
if "!n!"=="300" (echo ok   block of 300 commands) else echo FAIL block of 300 commands: !n!
