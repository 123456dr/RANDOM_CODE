.386
.model flat, stdcall
option casemap:none

includelib kernel32.lib
ExitProcess PROTO :DWORD


.data
OF_1 dword ?
OF_2 dword ?

.code
main PROC
  mov ax, 7FFFh
  add ax, 1
  pushfd
  pop eax
  and eax, 0800h
  mov OF_1, eax

  mov bx, 8000h
  sub bx, 1

  pushfd
  pop eax
  and eax, 0800h
  mov OF_2, eax

  INVOKE ExitProcess, 0
main ENDP
END main
