@ECHO OFF
PROMPT $P$G
PATH C:\DOS;C:\NET
SET TEMP=C:\DOS
SET MTCPCFG=C:\NET\MTCP.CFG
SET MACIP=172.20.10.11
SET BLASTER=A220 I5 D1 H5 P330 E620 T6
ECHO  Configuring Sound Blaster AWE32 (UNISOUND)...
C:\UNISOUND.COM
ECHO.
ECHO  ==================================================
ECHO   PicoMEM remote agent autostart (supervisor loop)
ECHO   Press any key within 3 seconds to stay at the DOS prompt
ECHO  ==================================================
ECHO    3 . . .
WAITKEY 1
IF ERRORLEVEL 1 GOTO NOAGENT
ECHO    2 . .
WAITKEY 1
IF ERRORLEVEL 1 GOTO NOAGENT
ECHO    1 .
WAITKEY 1
IF ERRORLEVEL 1 GOTO NOAGENT
ECHO  Bringing up network...
CALL NET
CD \
:SUPER
CALL AGENT
IF EXIST C:\TRIG.BAT CALL C:\TRIG.BAT
IF EXIST C:\TRIG.BAT DEL C:\TRIG.BAT
GOTO SUPER
:NOAGENT
ECHO  Autostart cancelled -- run NET then AGENT by hand.
