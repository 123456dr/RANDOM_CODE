.386
.model flat, stdcall
option casemap:none

includelib kernel32.lib
ExitProcess PROTO :DWORD


includelib msvcrt.lib  
includelib legacy_stdio_definitions.lib 
includelib ucrt.lib
printf proto c :vararg
scanf proto c :vararg
.data
n dword ?
sumResult dword ?
formatIn byte "%d", 0
formatOut byte "%d", 0Ah, 0
.code
main PROC
  INVOKE scanf, OFFSET formatIn, OFFSET n
  mov eax, 0
  mov ecx, n
odd_sum_loop:
  add eax, ecx
  sub ecx, 2
  cmp ecx, 0
  jg odd_sum_loop

  mov sumResult, eax
  INVOKE printf, OFFSET formatOut, sumResult 
  INVOKE ExitProcess, 0
main ENDP
END main
