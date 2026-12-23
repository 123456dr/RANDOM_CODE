.386
.model flat, c
includelib kernel32.lib
includelib msvcrt.lib
includelib legacy_stdio_definitions.lib
includelib ucrt.lib
ExitProcess PROTO STDCALL :DWORD
SetConsoleOutputCP PROTO STDCALL :DWORD
printf PROTO C :VARARG
scanf PROTO C :VARARG
fopen PROTO C :VARARG
fclose PROTO C :VARARG
fgets PROTO C :VARARG
fprintf PROTO C :VARARG
strtok PROTO C :VARARG
strcpy PROTO C :VARARG
strcmp PROTO C :VARARG
atoi PROTO C :VARARG
system PROTO C :VARARG
.data
pauseC  byte "pause", 0
s       dword 0
outfmt  byte "等於 %d", 10, 0
infmt   byte "%d", 0
.code
main PROC
    INVOKE scanf, ADDR infmt, ADDR s
    INVOKE SetConsoleOutputCP, 65001
    mov eax, s
    inc eax
    mov s, eax
    INVOKE printf, ADDR outfmt, s
    INVOKE system, ADDR pauseC
    INVOKE ExitProcess, 0
main ENDP
END main
