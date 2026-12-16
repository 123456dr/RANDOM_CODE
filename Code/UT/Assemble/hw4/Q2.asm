.386
.model flat, c
includelib msvcrt.lib
includelib legacy_stdio_definitions.lib
includelib ucrt.lib
includelib kernel32.lib
SetConsoleOutputCP PROTO STDCALL :DWORD

printf PROTO c :VARARG
scanf PROTO c :VARARG
time PROTO c :dword
rand PROTO c
srand PROTO c :dword
system PROTO C :VARARG

.data
msgName BYTE "輸入姓名(20 個字元內): ", 0
userName BYTE 64 DUP(0)
msgRange BYTE "輸入數值範圍上限和下限(以空白分隔): ", 0
msgNum BYTE "輸入題數: ", 0
msgRight BYTE "正確", 10, 0
msgWrong BYTE "錯誤, 答案為 %d", 10, 0
msgResult BYTE 10, "===== %s 的測驗結果 =====", 10
          BYTE "分數: %d 分 (%s)", 10
          BYTE "答對 %d 題，答錯 %d 題", 10, 0
msgCat BYTE "加法錯 %d 題, 減法錯 %d 題, 乘法錯 %d 題, 除法錯 %d 題", 10
       BYTE "答錯的題目:", 10, 0
msgAskWrong BYTE "不合法上/下限",10, 0
msgPause BYTE "pause", 0

nameFmt BYTE "%s", 0
rangeFmt BYTE "%d %d", 0
numFmt BYTE "%d", 0
ansFmt BYTE "%d", 0
fmtAdd BYTE "第 %d 題: %d + %d = ", 0
fmtSub BYTE "第 %d 題: %d - %d = ", 0
fmtMul BYTE "第 %d 題: %d * %d = ", 0
fmtDiv BYTE "第 %d 題: %d / %d = ", 0
qFmt dword OFFSET fmtAdd, OFFSET fmtSub, OFFSET fmtMul, OFFSET fmtDiv

mxR dword ?
mnR dword ?
num dword ?
cnt dword 1
score dword 0
op dword ?
numA dword ?
numB dword ?
ans dword ?
ansInput dword ?
correct dword 0
wrong dword 0
wCnt dword 4 DUP(0)
wQ dword 50 DUP(0)
wA dword 50 DUP(0)
wB dword 50 DUP(0)
wOp dword 50 DUP(0)
wAns dword 50 DUP(0)
gradeA BYTE "優", 0
gradeB    BYTE "甲", 0
gradePass BYTE "及格", 0
gradeFail BYTE "不及格", 0


.code
main PROC
 INVOKE SetConsoleOutputCP, 65001
 INVOKE time, 0
 INVOKE srand, eax

 INVOKE printf, ADDR msgName
 INVOKE scanf, ADDR nameFmt, ADDR userName
 ask_range:
 INVOKE printf, ADDR msgRange
 INVOKE scanf, ADDR rangeFmt, ADDR mxR, ADDR mnR
 mov eax, mnR
 cmp mxR, eax
 jl ask_range_wrong
 cmp mnR, 1
 jl ask_range
 ask_num:
 INVOKE printf, ADDR msgNum
 INVOKE scanf, ADDR numFmt, ADDR num
 cmp num, 1
 jl ask_num
 cmp num, 50
 jg ask_num

 q_loop:
	mov eax, cnt
	cmp eax, num
	jg q_end

	call rand
	xor edx, edx
	mov ecx, 4
	div ecx
	mov op, edx

	call rand
	mov ecx, mxR
	sub ecx, mnR
	inc ecx
	xor edx, edx
	div ecx
	add edx, mnR
	mov numA, edx

	call rand
	mov ecx, mxR
	sub ecx, mnR
	inc ecx
	xor edx, edx
	div ecx
	add edx, mnR
	mov numB, edx

	cmp op, 0
	je do_add
	cmp op, 1
	je do_sub
	cmp op, 2
	je do_mul
	jmp do_div

 do_add:
	mov eax, numA
	add eax, numB
	mov ans, eax
	jmp ask

 do_sub:
	mov eax, numA
	cmp eax, numB
	jge sub_ok
	mov ebx, numB
	mov numA, ebx
	mov numB, eax
 sub_ok:
	mov eax, numA
	sub eax, numB
	mov ans, eax
	jmp ask

 do_mul:
	mov eax, numA
	mul numB
	mov ans, eax
	jmp ask

 do_div:
	mov eax, mxR
	xor edx, edx
	div numB
	mov ebx, eax
	call rand
	xor edx, edx
	div ebx
	inc edx
	mov ans, edx
	mov eax, numB
	mul edx
	mov numA, eax

 ask:
	mov ebx, op
	INVOKE printf, qFmt[ebx*4], cnt, numA, numB
	INVOKE scanf, ADDR ansFmt, ADDR ansInput
	mov eax, ansInput
	cmp eax, ans
	jne q_wrong
	inc correct
	INVOKE printf, ADDR msgRight
	jmp q_next

 q_wrong:
	INVOKE printf, ADDR msgWrong, ans
	mov ebx, wrong
	mov eax, cnt
	mov wQ[ebx*4], eax
	mov eax, numA
	mov wA[ebx*4], eax
	mov eax, numB
	mov wB[ebx*4], eax
	mov eax, op
	mov wOp[ebx*4], eax
	mov eax, ans
	mov wAns[ebx*4], eax
	inc wrong
	mov ebx, op
	inc wCnt[ebx*4]

 q_next:
	inc cnt
	jmp q_loop

 q_end:
	mov eax, correct
	mov ecx, 100
	mul ecx
	xor edx, edx
	div num
	mov score, eax

	mov ebx, OFFSET gradeFail
	cmp score, 60
	jl show
	mov ebx, OFFSET gradePass
	cmp score, 80
	jl show
	mov ebx, OFFSET gradeB
	cmp score, 90
	jl show
	mov ebx, OFFSET gradeA
 show:
	INVOKE printf, ADDR msgResult, ADDR userName, score, ebx, correct, wrong
	INVOKE printf, ADDR msgCat, wCnt[0], wCnt[4], wCnt[8], wCnt[12]

	mov cnt, 0
 list_loop:
	mov eax, cnt
	cmp eax, wrong
	jge list_end
	mov ebx, cnt
	mov eax, wOp[ebx*4]
	INVOKE printf, qFmt[eax*4], wQ[ebx*4], wA[ebx*4], wB[ebx*4]
	INVOKE printf, ADDR msgWrong, wAns[ebx*4]
	inc cnt
	jmp list_loop
 list_end:
 INVOKE system, ADDR msgPause
 ret
ask_range_wrong:
	INVOKE printf, ADDR msgAskWrong
	jmp ask_range
main ENDP
END main