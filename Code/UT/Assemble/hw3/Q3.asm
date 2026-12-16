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
formatIn byte "%d", 0
msgPrime byte "Prime", 0Ah, 0
msgNotPrime byte "Not Prime", 0Ah, 0
.code
main PROC
  INVOKE scanf, OFFSET formatIn, OFFSET n
  cmp n, 1
  jle not_prime_label
  cmp n, 2
  je is_prime_label
  mov ebx, 2
check_loop:
  mov eax, n
  mov edx, 0
  div ebx
  cmp edx, 0
  je not_prime_label
  inc ebx
  cmp ebx, n
  jl check_loop
is_prime_label:
  INVOKE printf, OFFSET msgPrime
  jmp end_program
not_prime_label:
  INVOKE printf, OFFSET msgNotPrime
end_program:
  INVOKE ExitProcess, 0
main ENDP
END main