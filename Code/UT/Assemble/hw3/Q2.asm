.386
.model flat, stdcall
option casemap:none

includelib kernel32.lib
ExitProcess PROTO :DWORD


includelib msvcrt.lib
includelib legacy_stdio_definitions.lib
includelib ucrt.lib

printf PROTO C :VARARG
scanf PROTO C :VARARG
.data
n dword ?
sumResult dword 0
formatIn byte "%d", 0
formatOut byte "%d", 0Ah, 0
.code
main PROC
  INVOKE scanf, OFFSET formatIn,  OFFSET n
  mov ecx, n
  mov ebx, 1
outer_loop:
  push ecx
  mov ecx, ebx
  mov edx, 0
inner_loop:
  add edx, ebx
  loop inner_loop
  
  add sumResult, edx
  inc ebx
  pop ecx
  loop outer_loop

  INVOKE printf, OFFSET formatOut, sumResult
  INVOKE ExitProcess, 0
main ENDP
END main
