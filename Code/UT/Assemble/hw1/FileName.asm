.386
.model flat, stdcall
option casemap:none

includelib kernel32.lib
ExitProcess PROTO :DWORD

comment !; Q5
.data
vals dword 2, 4, 6, 8
resx dword ?
.code
main PROC
 mov eax, vals[0]
 add eax, vals[4]
 add eax, vals[8]
 add eax, vals[12]
 mov resx, eax
main ENDP
!


comment !; Q4
.data
x dword ?
y dword 1
res2 dword ?
.code
main PROC
 mov eax, y
 mov x, eax
 mov eax, x
 sub eax, y
 mov res2, eax
main ENDP
!


comment !; Q3
.data
r2 dword ?
y dword 1
x dword 2
.code
main PROC
 mov eax, y
 shl eax, 2
 add eax, x
 inc eax
 shl eax, 1
 mov r2, eax
main ENDP
!

comment !; Q2
.data
res dword ?
a dword 1
b dword 1
.code
main PROC
 inc a
 mov eax, a
 sub eax, b
 mov res, eax
 dec b
main ENDP
!


;comment !; Q1
.data
i dword 123
j dword ?
.code
main PROC
 mov eax, i
 mov j, eax

 inc i
 ; add i, 1
 dec j
 ; sub j, 1

INVOKE ExitProcess, 0
main ENDP
;!


END main