.386
.model flat, stdcall
option casemap:none

includelib kernel32.lib
ExitProcess PROTO :DWORD


.data
fib dword 11 DUP(?)

.code
main PROC
  mov fib[0], 1
  mov fib[4], 1

  mov ecx, 9
  mov esi, 8
fib_loop:
  mov eax, fib[esi - 4]
  add eax, fib[esi - 8]
  mov fib[esi], eax
  add esi, 4
  loop fib_loop

  INVOKE ExitProcess, 0
main ENDP
END main