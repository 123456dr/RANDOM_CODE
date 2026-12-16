.386
.model flat, stdcall
option casemap:none

includelib kernel32.lib
ExitProcess PROTO :DWORD


.data
a1 dword 10, 20, 30, 40, 50, 60, 70, 80, 90, 100
sumResult dword ?

.code
main PROC
  mov ecx, LENGTHOF a1
  mov esi, 0
L1:
  mov eax, a1[esi * 4]
  add eax, esi
  mov a1[esi * 4], eax
  inc esi
  loop L1

  mov ecx, LENGTHOF a1
  mov esi, 0
  mov eax, 0
L2:
  add eax, a1[esi * 4]
  inc esi
  loop L2

  mov sumResult, eax

  INVOKE ExitProcess, 0
main ENDP
END main
