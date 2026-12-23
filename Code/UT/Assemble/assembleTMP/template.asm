.386
.model flat, c
includelib kernel32.lib
includelib msvcrt.lib
includelib legacy_stdio_definitions.lib
includelib ucrt.lib
ExitProcess PROTO STDCALL :DWORD
SetConsoleOutputCP PROTO STDCALL :DWORD
printf PROTO C :VARARG
scanf PROTO C :VARARG
fopen PROTO C :VARARG
fclose PROTO C :VARARG
fgets PROTO C :VARARG
fprintf PROTO C :VARARG
strtok PROTO C :VARARG
strcpy PROTO C :VARARG
strcmp PROTO C :VARARG
atoi PROTO C :VARARG
system PROTO C :VARARG
.data
inF byte "data.txt", 0
outF byte "result.txt", 0
modeR byte "r", 0
modeW byte "w", 0
delim byte ",", 13, 10, 0
fp dword 0
buf byte 128 dup(0)
names byte 50*32 dup(0)
scores dword 50 dup(0)
cnt dword 0
sum dword 0
hiV dword 0
loV dword 0
okN dword 0
choice sdword 0
key byte 32 dup(0)
endStr byte "end", 0
fmtD byte "%d", 0
fmtS byte "%31s", 0
fmtRow byte "%-10s %3d", 10, 0
fmtA byte "共%d人 總分%d 平均%d", 10, 0
fmtB byte "最高%d 最低%d 及格%d", 10, 0
fmtFind byte "%s：%d 分", 10, 0
fNo byte "找不到 %s", 10, 0
fmtF byte "%s,%d", 10, 0
menu byte 10, "1全部2分析3搜尋4存0結束:", 0
askKey byte "姓名(end結束)：", 0
errMsg byte "開檔失敗", 10, 0
pauseC byte "pause", 0
.code
LoadData PROC
 INVOKE fopen, ADDR inF, ADDR modeR
 cmp eax, 0
 je ld_fail
 mov fp, eax
ld_line: cmp cnt, 50
 jge ld_close
 INVOKE fgets, ADDR buf, 128, fp
 cmp eax, 0
 je ld_close
 INVOKE strtok, ADDR buf, ADDR delim
 cmp eax, 0
 je ld_line
 mov ecx, cnt
 imul ecx, ecx, 32
 lea edx, names[ecx]
 INVOKE strcpy, edx, eax
 INVOKE strtok, 0, ADDR delim
 cmp eax, 0
 je ld_line
 INVOKE atoi, eax
 mov ecx, cnt
 mov scores[ecx*4], eax
 inc cnt
 jmp ld_line
ld_close: INVOKE fclose, fp
 mov eax, 1
 ret
ld_fail: mov eax, 0
 ret
LoadData ENDP
PrintAll PROC
 mov ebx, 0
pa_loop: cmp ebx, cnt
 jge pa_done
 mov eax, ebx
 imul eax, eax, 32
 lea esi, names[eax]
 mov eax, scores[ebx*4]
 INVOKE printf, ADDR fmtRow, esi, eax
 inc ebx
 jmp pa_loop
pa_done: ret
PrintAll ENDP
Analyze PROC
 mov sum, 0
 mov okN, 0
 mov eax, scores[0]
 mov hiV, eax
 mov loV, eax
 mov ebx, 0
an_loop: cmp ebx, cnt
 jge an_done
 mov eax, scores[ebx*4]
 add sum, eax
 cmp eax, hiV
 jle an_min
 mov hiV, eax
an_min: cmp eax, loV
 jge an_pass
 mov loV, eax
an_pass: cmp eax, 60
 jl an_next
 inc okN
an_next: inc ebx
 jmp an_loop
an_done: mov eax, sum
 cdq
 idiv cnt
 INVOKE printf, ADDR fmtA, cnt, sum, eax
 INVOKE printf, ADDR fmtB, hiV, loV, okN
 ret
Analyze ENDP
Search PROC
se_ask: INVOKE printf, ADDR askKey
 INVOKE scanf, ADDR fmtS, ADDR key
 cmp eax, 1
 jne se_done
 INVOKE strcmp, ADDR key, ADDR endStr
 cmp eax, 0
 je se_done
 mov ebx, 0
se_loop: cmp ebx, cnt
 jge se_no
 mov eax, ebx
 imul eax, eax, 32
 lea esi, names[eax]
 INVOKE strcmp, esi, ADDR key
 cmp eax, 0
 je se_found
 inc ebx
 jmp se_loop
se_found: mov eax, scores[ebx*4]
 INVOKE printf, ADDR fmtFind, esi, eax
 jmp se_ask
se_no: INVOKE printf, ADDR fNo, ADDR key
 jmp se_ask
se_done: ret
Search ENDP
SaveData PROC
 INVOKE fopen, ADDR outF, ADDR modeW
 cmp eax, 0
 je sv_done
 mov fp, eax
 mov ebx, 0
sv_loop: cmp ebx, cnt
 jge sv_close
 mov eax, ebx
 imul eax, eax, 32
 lea esi, names[eax]
 mov eax, scores[ebx*4]
 INVOKE fprintf, fp, ADDR fmtF, esi, eax
 inc ebx
 jmp sv_loop
sv_close: INVOKE fclose, fp
sv_done: ret
SaveData ENDP
main PROC
 INVOKE SetConsoleOutputCP, 65001
 INVOKE LoadData
 cmp eax, 0
 jne m_menu
 INVOKE printf, ADDR errMsg
 jmp quit
m_menu: INVOKE printf, ADDR menu
 INVOKE scanf, ADDR fmtD, ADDR choice
 cmp eax, 1
 jne quit
 cmp choice, 1
 je m1
 cmp choice, 2
 je m2
 cmp choice, 3
 je m3
 cmp choice, 4
 je m4
 cmp choice, 0
 je quit
 jmp m_menu
m1: INVOKE PrintAll
 jmp m_menu
m2: cmp cnt, 0
 je m_menu
 INVOKE Analyze
 jmp m_menu
m3: INVOKE Search
 jmp m_menu
m4: INVOKE SaveData
 jmp m_menu
quit: INVOKE system, ADDR pauseC
 INVOKE ExitProcess, 0
main ENDP
END main
