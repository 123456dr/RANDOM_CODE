.386
.model flat, stdcall
option casemap:none

includelib kernel32.lib
ExitProcess PROTO :DWORD


.data
arr1 dword 1, 2, 3, 4
arr2 dword 10, 20, 30, 40
arr3 dword 4 DUP(?)
ARRAY_SIZE = LENGTHOF arr1

.code
main PROC
  mov ecx, ARRAY_SIZE
  mov esi, 0
add_loop:
  mov eax, arr1[esi]
  add eax, arr2[esi]
  mov arr3[esi], eax
  add esi, 4
  loop add_loop
  
  mov edx, arr3[0]
  mov ecx, ARRAY_SIZE - 1
  mov esi, 0
rotate_loop:
  mov eax, arr3[esi + 4]
  mov arr3[esi], eax
  add esi, 4
  loop rotate_loop

  mov arr3[esi], edx
  
  INVOKE ExitProcess, 0
main ENDP
END main