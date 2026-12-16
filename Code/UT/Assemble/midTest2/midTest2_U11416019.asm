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

.data
nam      byte 400 dup(0)	; 名字最長 20 bytes * 20 人
scarr    dword 20 dup(0)	; 分數陣列
score    dword ?
cnt      dword 0
sum      dword 0			; 總和
mx       dword 0			; 存最高分
mn       dword 101			; 最低分
passCnt  dword 0			; 及格人數
failCnt  dword 0			; 不及格人數
avgScore dword ?			; 平均
key      byte 20 dup(0)		; 存搜尋輸入的名字
endStr   byte "end", 0

fmsg    byte "---開始輸入學生資料 (要求 5 ~ 20 人，成績 < 0 結束) ---", 10, 0
namemsg byte "請輸入第 %d 位學生姓名: ", 0
namefmt byte "%s", 0
scmsg   byte "請輸入該學生成績 (0-100): ", 0
scfmt   byte "%d", 0
rngmsg  byte "成績需介於 0~100，請重新輸入。", 10, 0
fewmsg  byte "人數不足 5 人，請繼續輸入。", 10, 0
fullmsg byte "已達 20 人上限，輸入結束。", 10, 0
outmsg  byte 10, "===統計結果===", 10, 0
totmsg  byte "總人數: %d", 10, 0
hmsg    byte "最高分: %d", 10, 0
lmsg    byte "最低分: %d", 10, 0
avgmsg  byte "平均分: %d", 10, 0
passmsg byte "及格人數: %d", 10, 0
failmsg byte "不及格人數: %d", 10, 0
listmsg byte 10, "===全部學生名單與成績===", 10, 0
rowfmt  byte "[%d] 姓名: %s, 成績: %d", 10, 0
srchmsg byte 10, "---搜尋功能 (輸入 'end' 結束) ---", 10, 0
keymsg  byte "請輸入要搜尋的學生姓名: ", 0
fndfmt  byte "學生: %s, 成績: %d, 結果: %s", 10, 0
passstr byte "及格", 0
failstr byte "不及格", 0
nofind  byte "查無此學生，請重新輸入。", 10, 0

.code
InputData PROC
	INVOKE printf, ADDR fmsg
	mov esi, 0
input_loop:
	cmp esi, 20
	jge input_full
	mov eax, esi
	mov ecx, 20
	mul ecx									; 把 eax 設定成第 esi 位學生在 nam 姓名陣列裡的索引位置
	mov edi, OFFSET nam
	add edi, eax							; 等於 nam 開頭位址往將上後 eax 到索引位置
	mov ebx, esi
	inc ebx									; 第 esi + 1位學生
	INVOKE printf, ADDR namemsg, ebx
	INVOKE scanf, ADDR namefmt, edi
input_score:
	INVOKE printf, ADDR scmsg
	INVOKE scanf, ADDR scfmt, ADDR score
	mov eax, score
	cmp eax, 0
	jl input_neg
	cmp eax, 100
	jg input_bad
	mov scarr[esi*4], eax					; 宣告 dword 所以是索引位置乘以 4
	inc esi
	jmp input_loop
input_bad:
	INVOKE printf, ADDR rngmsg
	jmp input_score
input_neg:
	cmp esi, 5
	jge input_done
	INVOKE printf, ADDR fewmsg				; 輸入成績數量小於 5 位成績
	jmp input_loop
input_full:
	INVOKE printf, ADDR fullmsg
input_done:
	mov cnt, esi
	ret
InputData ENDP

Analyze PROC
	mov esi, 0
analyze_loop:
	cmp esi, cnt
	jge analyze_done
	mov eax, scarr[esi*4]
	add sum, eax				; 加總
	cmp eax, mx
	jle not_max
	mov mx, eax					; 更新最高分變數 mx
not_max:
	cmp eax, mn
	jge not_min
	mov mn, eax					; 更新最小分數 mn
not_min:
	cmp eax, 60
	jl is_fail
	inc passCnt					; 及格人數 +1
	jmp analyze_next
is_fail:
	inc failCnt					; 不及格人數 +1
analyze_next:
	inc esi						; 索引 +1 處理下一位成績
	jmp analyze_loop
analyze_done:
	mov eax, sum
	mov edx, 0
	div cnt						; 得到 eax 為分數平均
	mov avgScore, eax
	INVOKE printf, ADDR outmsg
	INVOKE printf, ADDR totmsg, cnt
	INVOKE printf, ADDR hmsg, mx
	INVOKE printf, ADDR lmsg, mn
	INVOKE printf, ADDR avgmsg, avgScore
	INVOKE printf, ADDR passmsg, passCnt
	INVOKE printf, ADDR failmsg, failCnt
	ret
Analyze ENDP

ListAll PROC
	INVOKE printf, ADDR listmsg
	mov esi, 0
	mov edi, OFFSET nam
list_loop:
	cmp esi, cnt
	jge list_done
	mov ebx, esi
	inc ebx						; 第 esi+1 = ebx 位學生
	INVOKE printf, ADDR rowfmt, ebx, edi, scarr[esi*4]
	add edi, 20					; 姓名一次佔 20 bytes
	inc esi
	jmp list_loop
list_done:
	ret
ListAll ENDP

Search PROC
	INVOKE printf, ADDR srchmsg
search_loop:
	INVOKE printf, ADDR keymsg
	INVOKE scanf, ADDR namefmt, ADDR key		; 輸入要搜尋的姓名
	mov esi, OFFSET key
	mov edi, OFFSET endStr
check_end:
	mov al, [esi]				; eax = 4B, ax = 2B, al = 1B = 8b = 一字元
	cmp al, [edi]				; 比對輸入是否為 "end" 結束
	jne not_end
	cmp al, 0					; 判斷是否為字串結尾 '0'
	je search_end
	inc esi
	inc edi
	jmp check_end
not_end:
	mov ebx, 0
	mov edi, OFFSET nam
find_loop:
	cmp ebx, cnt
	jge not_found
	mov esi, OFFSET key
	mov edx, edi
cmp_loop:
	mov al, [esi]
	cmp al, [edx]
	jne next_student			; 字母比對不相等
	cmp al, 0					; 成功批配到最後剩下結尾 '0' => 找到
	je found
	inc esi
	inc edx
	jmp cmp_loop
next_student:
	add edi, 20					; 名字陣列索引 +20B
	inc ebx
	jmp find_loop
found:
	mov eax, scarr[ebx*4]
	cmp eax, 60
	jl found_fail
	INVOKE printf, ADDR fndfmt, edi, eax, ADDR passstr
	jmp search_loop
found_fail:
	INVOKE printf, ADDR fndfmt, edi, eax, ADDR failstr
	jmp search_loop
not_found:
	INVOKE printf, ADDR nofind
	jmp search_loop
search_end:
	ret
Search ENDP

main PROC
    INVOKE SetConsoleOutputCP, 65001

	INVOKE InputData
	INVOKE Analyze
	INVOKE ListAll
	INVOKE Search
	INVOKE ExitProcess, 0
main ENDP
END main