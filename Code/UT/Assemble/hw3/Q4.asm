.386
.model flat, stdcall
option casemap:none

includelib kernel32.lib
ExitProcess PROTO :DWORD

includelib msvcrt.lib 
includelib legacy_stdio_definitions.lib
includelib ucrt.lib
printf PROTO C :VARARG 
scanf  PROTO C :VARARG
.data
strBuf byte 100 DUP(0)
formatIn byte "%s", 0
formatOut byte "%s", 0Ah, 0
.code
main PROC
  INVOKE scanf, OFFSET formatIn, OFFSET strBuf
  mov esi, OFFSET strBuf
convert_loop:
  mov al, [esi]
  cmp al, 0
  je print_result
  cmp al, 'A'
  jl next_char
  cmp al, 'Z'
  jle to_lower
  cmp al, 'a'
  jl next_char
  cmp al, 'z'
  jle to_upper
  jmp next_char
to_lower:
  add al, 20h
  jmp store_char
to_upper:
  sub al, 20h
store_char:
  mov [esi], al
next_char:
  inc esi
  jmp convert_loop
print_result:
  INVOKE printf, OFFSET formatOut, OFFSET strBuf
  INVOKE ExitProcess, 0
main ENDP
END main