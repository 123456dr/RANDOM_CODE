.386
.model flat, stdcall
option casemap:none

includelib kernel32.lib
ExitProcess PROTO :DWORD


.data
.code
main PROC
  mov eax, 100
  sub eax, eax

  mov ebx, 10
  mov ecx, 20
  sub ebx, ecx

  INVOKE ExitProcess, 0
main ENDP
END main
