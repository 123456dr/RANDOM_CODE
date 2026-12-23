; =====================================================================
; 作業 6：英文單字或片語挑戰系統
; NO: U11416019    Name: 朱芊叡
; 題庫檔 words.txt：每行「難度|中文題目|英文答案」，難度 1 易、2 中、3 難
; 補救學習檔 review.txt：答錯的題目用同樣格式 append 進去
; =====================================================================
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
system PROTO C :VARARG				; ← 新增：用於執行 pause 暫停視窗
fopen PROTO C :VARARG				; 開檔
fclose PROTO C :VARARG				; 關檔
fgets PROTO C :VARARG				; 從檔案讀一行
fprintf PROTO C :VARARG				; 寫到檔案（格式跟 printf 一樣）
time PROTO C :VARARG
srand PROTO C :VARARG
rand PROTO C

.data
; ---------- 檔案 ----------
bankFile   byte "words.txt", 0		; 題庫檔
reviewFile byte "review.txt", 0		; 補救學習檔
modeR      byte "r", 0				; 讀檔
modeA      byte "a", 0				; 接在檔案最後面寫（append）
modeW      byte "w", 0				; 清空後重寫
fileP      dword 0					; fopen 回傳的檔案指標
saveFmt    byte "%d|%s|%s", 10, 0	; 寫入補救檔的格式（跟題庫同格式）

; ---------- 題庫（最多 100 題，題庫在前、補救題接在後面）----------
lineBuf  byte 200 dup(0)			; fgets 讀進來的一行
qText    byte 8000 dup(0)			; 題目：100 題 × 每題 80 bytes
aText    byte 4000 dup(0)			; 答案：100 題 × 每題 40 bytes
qLvl     dword 100 dup(0)			; 每題難度 1~3
bankCnt  dword 0					; 題庫題數
slot     dword 0					; ParseLine 要寫進第幾格
lvlCnt   dword 3 dup(0)				; 易、中、難各有幾題

; ---------- 出題 ----------
pool     dword 100 dup(0)			; 符合難度的題號
poolCnt  dword 0
qOrder   dword 10 dup(0)			; 這次要出的題號（照出題順序）
used     byte 100 dup(0)			; 隨機不重複：pool 第 i 題抽過沒
mode     dword 0					; 1 練習 2 測驗
qNum     dword 0					; 出題數 5~10
level    dword 0					; 1 易 2 中 3 難 4 混合
seqMode  dword 0					; 1 循序 2 隨機不重複
choice   dword 0					; 選單選項
numVal   dword 0					; ReadNum 讀到的數字（-1 = 輸入錯誤）

; ---------- 作答 ----------
curIdx   dword 0					; 目前題目在題庫的編號
curQ     dword 0					; 這次的第幾題（從 0 開始）
qPtr     dword 0					; 目前題目的位址
aPtr     dword 0					; 目前答案的位址
worth    dword 0					; 這題還能拿幾分
tries    dword 0					; 這題答錯幾次
score    dword 0
total    dword 0					; 滿分
correct  dword 0					; 一次就答對的題數
pct      dword 0					; 百分比
wrongList dword 10 dup(0)			; 這次答錯的題號
wrongCnt dword 0
rvCnt    dword 0					; 補救檔題數
rvFp     dword 0					; 補救重寫用的檔案指標
newPtr   dword 0					; IsDup：剛讀進來那題的答案位址
startT   dword 0					; 開始時間（秒）
qStart   dword 0					; 這題開始時間
spent    dword 0					; 總共花幾秒
ansBuf   byte 100 dup(0)			; 使用者輸入
ansFmt   byte " %99[^", 10, "]", 0	; 讀一整行（片語中間有空白也能讀）

; ---------- 難度名稱表（用難度當索引挑字串）----------
lvlE     byte "易", 0
lvlM     byte "中", 0
lvlH     byte "難", 0
lvlName  dword OFFSET lvlE, OFFSET lvlM, OFFSET lvlH

; ---------- 等第 ----------
gradeA   byte "A 太強了！", 0
gradeB   byte "B 很不錯", 0
gradeC   byte "C 及格，再加油", 0
gradeD   byte "D 去補救學習練一下吧", 0

; ---------- 訊息 ----------
titleMsg  byte "==========================================", 10
          byte "        英文單字／片語挑戰系統", 10
          byte "==========================================", 10, 0
noBankMsg byte "找不到題庫檔 words.txt，請把它放在程式同一個資料夾。", 10, 0
loadMsg   byte "題庫載入完成：共 %d 題（易 %d、中 %d、難 %d）", 10, 0
menuMsg   byte 10, "------------- 主選單 -------------", 10
          byte "1. 練習模式（答錯不出下一題、分數遞減、有提示）", 10
          byte "2. 測驗模式（答對答錯都出下一題）", 10
          byte "3. 補救學習（重測之前答錯的題目）", 10
          byte "0. 結束", 10
          byte "請選擇: ", 0
badMsg    byte "輸入錯誤，請重新選擇。", 10, 0
numAsk    byte "出題數 (5-10): ", 0
lvlAsk    byte "難度 (1 易 / 2 中 / 3 難 / 4 混合): ", 0
seqAsk    byte "出題方式 (1 循序 / 2 隨機不重複): ", 0
noPoolMsg byte "這個難度沒有題目。", 10, 0
fewMsg    byte "這個難度只有 %d 題，改出 %d 題。", 10, 0
startMsg  byte 10, ">>> 開始！共 %d 題，請輸入英文（不分大小寫）", 10, 0
qFmt      byte 10, "第 %d 題 [%s] %s", 10, 0
askMsg    byte "答: ", 0
rightMsg  byte "答對！ +%d 分", 10, 0
wrongPMsg byte "答錯！這題分數降為 %d 分，再試一次。", 10, 0
hintFmt   byte "提示：開頭是 %c，共 %d 個字元", 10, 0
revealMsg byte "正確答案是「%s」，請照著輸入一次。", 10, 0
wrongTMsg byte "答錯！", 10, 0
qTimeMsg  byte "（這題花了 %d 秒）", 10, 0
resTitle  byte 10, "============== 成績 ==============", 10, 0
resScore  byte "得分: %d / %d", 10, 0
resPct    byte "百分比: %d%% 等第: %s", 10, 0
resRight  byte "一次答對: %d / %d 題", 10, 0
resTime   byte "總花費時間: %d 秒", 10, 0
wrongHead byte "----- 答錯的題目 -----", 10, 0
wrongRow  byte "%d. %s → %s", 10, 0
savedMsg  byte "以上題目已加入補救學習檔 review.txt", 10, 0
allOkMsg  byte "全部一次答對，沒有要補救的題目！", 10, 0
noRvMsg   byte "補救學習檔沒有題目，太棒了！", 10, 0
rvStart   byte 10, ">>> 補救學習：共 %d 題答錯過的題目", 10, 0
rvRight   byte "答對！已從補救檔移除。", 10, 0
rvWrong   byte "還是答錯，正確答案是「%s」，留在補救檔。", 10, 0
rvResult  byte 10, "補救結果：答對 %d / %d 題，花費 %d 秒", 10, 0
rvLeft    byte "補救檔還剩 %d 題。", 10, 0
byeMsg    byte 10, "謝謝使用，再見！", 10, 0
pauseCmd  byte "pause", 0			; ← 新增：暫停指令字串

.code
;---------------------------------------------------------------------
; ReadNum：讀一行，轉成數字放 numVal；不是數字就放 -1
; （用讀字串再自己轉，打錯字母也不會讓 scanf 卡住）
;---------------------------------------------------------------------
ReadNum PROC
	INVOKE scanf, ADDR ansFmt, ADDR ansBuf
	cmp eax, -1
	jne rn_start
	INVOKE ExitProcess, 0				; 輸入結束（Ctrl+Z）就直接結束程式
rn_start:
	mov esi, OFFSET ansBuf
	mov eax, 0							; eax = 累積的數值
	mov ebx, 0							; ebx = 讀到幾個數字
rn_loop:
	movzx ecx, byte ptr [esi]			; 一次拿一個字元
	cmp ecx, 0
	je rn_end
	cmp ecx, ' '
	je rn_end							; 後面的空白不管
	cmp ecx, 13
	je rn_end
	cmp ecx, '0'
	jb rn_bad
	cmp ecx, '9'
	ja rn_bad
	imul eax, eax, 10					; 前面的數字 × 10
	sub ecx, '0'						; 字元 '7' → 數字 7
	add eax, ecx
	inc ebx
	inc esi
	jmp rn_loop
rn_end:
	cmp ebx, 0
	je rn_bad							; 一個數字都沒有也算錯
	mov numVal, eax
	ret
rn_bad:
	mov numVal, -1
	ret
ReadNum ENDP

;---------------------------------------------------------------------
; ParseLine：把 lineBuf「難度|題目|答案」拆開，存到第 slot 格
; 成功 eax = 1，格式不對 eax = 0
;---------------------------------------------------------------------
ParseLine PROC
	mov esi, OFFSET lineBuf
	cmp byte ptr [esi], 0EFh			; UTF-8 檔頭（EF BB BF）就跳過 3 bytes
	jne pl_level
	add esi, 3
pl_level:
	movzx eax, byte ptr [esi]			; 第一個字元是難度
	cmp eax, '1'
	jb pl_bad
	cmp eax, '3'
	ja pl_bad
	sub eax, '0'
	mov ebx, slot
	mov qLvl[ebx*4], eax				; 存難度
	inc esi
	cmp byte ptr [esi], '|'
	jne pl_bad
	inc esi
	mov eax, slot						; edi = qText + slot × 80
	mov ecx, 80
	mul ecx
	mov edi, OFFSET qText
	add edi, eax
	mov ecx, 0							; ecx = 已複製幾個 byte
pl_q:
	mov al, [esi]
	cmp al, '|'
	je pl_qend							; 碰到 | 題目結束
	cmp al, 0
	je pl_bad
	cmp al, 10
	je pl_bad
	cmp ecx, 79
	jge pl_qskip						; 太長就不存（留 1 byte 給結尾 0）
	mov [edi], al
	inc edi
	inc ecx
pl_qskip:
	inc esi
	jmp pl_q
pl_qend:
	mov byte ptr [edi], 0				; 題目結尾補 0
	inc esi								; 跳過 |
	mov eax, slot						; edi = aText + slot × 40
	mov ecx, 40
	mul ecx
	mov edi, OFFSET aText
	add edi, eax
	mov ecx, 0
pl_a:
	mov al, [esi]
	cmp al, 0
	je pl_aend
	cmp al, 10							; 換行 = 答案結束
	je pl_aend
	cmp al, 13							; Windows 換行前面的 \r
	je pl_aend
	cmp ecx, 39
	jge pl_askip
	cmp al, 'A'							; 答案統一存小寫
	jb pl_store
	cmp al, 'Z'
	ja pl_store
	or al, 20h							; 大寫 → 小寫（只差 bit5）
pl_store:
	mov [edi], al
	inc edi
	inc ecx
pl_askip:
	inc esi
	jmp pl_a
pl_aend:
	mov byte ptr [edi], 0
	cmp ecx, 0
	je pl_bad							; 沒有答案的行不要
	mov eax, 1
	ret
pl_bad:
	mov eax, 0
	ret
ParseLine ENDP

;---------------------------------------------------------------------
; LoadBank：讀題庫檔 words.txt，統計各難度題數
;---------------------------------------------------------------------
LoadBank PROC
	INVOKE fopen, ADDR bankFile, ADDR modeR
	mov fileP, eax
	cmp eax, 0
	jne lb_open							; 回傳 0 = 開檔失敗
	INVOKE printf, ADDR noBankMsg
	mov bankCnt, 0
	ret
lb_open:
	mov slot, 0
lb_loop:
	cmp slot, 100
	jge lb_close						; 最多 100 題
	INVOKE fgets, ADDR lineBuf, 200, fileP
	cmp eax, 0
	je lb_close							; 讀到檔尾
	INVOKE ParseLine
	cmp eax, 1
	jne lb_loop							; 格式錯的行直接跳過
	inc slot
	jmp lb_loop
lb_close:
	INVOKE fclose, fileP
	mov eax, slot
	mov bankCnt, eax
	mov esi, 0							; 統計易中難各幾題
lb_count:
	cmp esi, bankCnt
	jge lb_show
	mov ebx, qLvl[esi*4]
	dec ebx								; 難度 1~3 → 索引 0~2
	inc lvlCnt[ebx*4]
	inc esi
	jmp lb_count
lb_show:
	INVOKE printf, ADDR loadMsg, bankCnt, lvlCnt[0], lvlCnt[4], lvlCnt[8]
	ret
LoadBank ENDP

;---------------------------------------------------------------------
; ShowMenu：印主選單，選項存進 choice
;---------------------------------------------------------------------
ShowMenu PROC
	INVOKE printf, ADDR menuMsg
	INVOKE ReadNum
	mov eax, numVal
	mov choice, eax
	ret
ShowMenu ENDP

;---------------------------------------------------------------------
; AskSettings：問出題數、難度、出題方式，輸入錯就重問
;---------------------------------------------------------------------
AskSettings PROC
as_num:
	INVOKE printf, ADDR numAsk
	INVOKE ReadNum
	cmp numVal, 5
	jl as_numbad
	cmp numVal, 10
	jg as_numbad
	mov eax, numVal
	mov qNum, eax
	jmp as_lvl
as_numbad:
	INVOKE printf, ADDR badMsg
	jmp as_num
as_lvl:
	INVOKE printf, ADDR lvlAsk
	INVOKE ReadNum
	cmp numVal, 1
	jl as_lvlbad
	cmp numVal, 4
	jg as_lvlbad
	mov eax, numVal
	mov level, eax
	jmp as_seq
as_lvlbad:
	INVOKE printf, ADDR badMsg
	jmp as_lvl
as_seq:
	INVOKE printf, ADDR seqAsk
	INVOKE ReadNum
	cmp numVal, 1
	jl as_seqbad
	cmp numVal, 2
	jg as_seqbad
	mov eax, numVal
	mov seqMode, eax
	ret
as_seqbad:
	INVOKE printf, ADDR badMsg
	jmp as_seq
AskSettings ENDP

;---------------------------------------------------------------------
; BuildPool：把符合難度的題號放進 pool（混合 = 全部）
;---------------------------------------------------------------------
BuildPool PROC
	mov poolCnt, 0
	mov esi, 0
bp_loop:
	cmp esi, bankCnt
	jge bp_end
	cmp level, 4
	je bp_add							; 混合：每題都要
	mov eax, qLvl[esi*4]
	cmp eax, level
	jne bp_next
bp_add:
	mov ebx, poolCnt
	mov pool[ebx*4], esi				; 記下題號
	inc poolCnt
bp_next:
	inc esi
	jmp bp_loop
bp_end:
	ret
BuildPool ENDP

;---------------------------------------------------------------------
; MakeOrder：決定出題順序放進 qOrder（循序 / 隨機不重複）
;---------------------------------------------------------------------
MakeOrder PROC
	mov eax, poolCnt
	cmp qNum, eax
	jle mo_clear
	INVOKE printf, ADDR fewMsg, poolCnt, poolCnt	; 題目不夠就出全部
	mov eax, poolCnt
	mov qNum, eax
mo_clear:
	mov esi, 0							; 清空「抽過」記號
mo_clr:
	cmp esi, 100
	jge mo_go
	mov used[esi], 0
	inc esi
	jmp mo_clr
mo_go:
	mov ebx, 0							; ebx = 第幾題
	cmp seqMode, 1
	jne mo_rand
mo_seq:									; 循序：pool 前 qNum 題照順序
	cmp ebx, qNum
	jge mo_end
	mov eax, pool[ebx*4]
	mov qOrder[ebx*4], eax
	inc ebx
	jmp mo_seq
mo_rand:								; 隨機：抽到用過的就重抽
	cmp ebx, qNum
	jge mo_end
mo_pick:
	INVOKE rand
	mov edx, 0
	div poolCnt							; edx = 0 ~ poolCnt-1
	cmp used[edx], 1
	je mo_pick							; 抽過了 → 重抽，保證不重複
	mov used[edx], 1
	mov eax, pool[edx*4]
	mov qOrder[ebx*4], eax
	inc ebx
	jmp mo_rand
mo_end:
	ret
MakeOrder ENDP

;---------------------------------------------------------------------
; SetPtr：用 curIdx 算出題目位址 qPtr、答案位址 aPtr
;---------------------------------------------------------------------
SetPtr PROC
	mov eax, curIdx
	mov ecx, 80
	mul ecx
	add eax, OFFSET qText
	mov qPtr, eax						; qPtr = qText + curIdx × 80
	mov eax, curIdx
	mov ecx, 40
	mul ecx
	add eax, OFFSET aText
	mov aPtr, eax						; aPtr = aText + curIdx × 40
	ret
SetPtr ENDP

;---------------------------------------------------------------------
; ShowQuestion：印「第 N 題 [難度] 題目」
;---------------------------------------------------------------------
ShowQuestion PROC
	mov ebx, curIdx
	mov eax, qLvl[ebx*4]
	dec eax
	mov ecx, lvlName[eax*4]				; 用難度挑「易／中／難」字串
	mov edx, curQ
	inc edx								; 顯示從 1 開始
	INVOKE printf, ADDR qFmt, edx, ecx, qPtr
	ret
ShowQuestion ENDP

;---------------------------------------------------------------------
; ReadAnswer：讀答案（可含空白），轉小寫、多個空白只留一個、去頭尾空白
;---------------------------------------------------------------------
ReadAnswer PROC
	INVOKE printf, ADDR askMsg
	mov ansBuf, 0
	INVOKE scanf, ADDR ansFmt, ADDR ansBuf
	cmp eax, -1
	jne ra_start
	INVOKE ExitProcess, 0				; 輸入結束（Ctrl+Z）就直接結束程式
ra_start:
	mov esi, OFFSET ansBuf				; esi = 讀的位置
	mov edi, OFFSET ansBuf				; edi = 寫回的位置（在原地整理）
ra_loop:
	mov al, [esi]
	cmp al, 0
	je ra_end
	cmp al, 13
	je ra_skip							; \r 不要
	cmp al, ' '
	jne ra_char
	cmp edi, OFFSET ansBuf
	je ra_skip							; 開頭的空白不要
	cmp byte ptr [edi-1], ' '
	je ra_skip							; 連續空白只留一個
	jmp ra_store
ra_char:
	cmp al, 'A'
	jb ra_store
	cmp al, 'Z'
	ja ra_store
	or al, 20h							; 大寫 → 小寫，所以答案不分大小寫
ra_store:
	mov [edi], al
	inc edi
ra_skip:
	inc esi
	jmp ra_loop
ra_end:
	cmp edi, OFFSET ansBuf
	je ra_done
	cmp byte ptr [edi-1], ' '
	jne ra_done
	dec edi								; 去掉最後一個空白
ra_done:
	mov byte ptr [edi], 0				; 字串結尾補 0
	ret
ReadAnswer ENDP

;---------------------------------------------------------------------
; CheckAnswer：逐字元比對 ansBuf 和答案，相同 eax = 1，不同 eax = 0
;---------------------------------------------------------------------
CheckAnswer PROC
	mov esi, OFFSET ansBuf
	mov edi, aPtr
ca_loop:
	mov al, [esi]
	cmp al, [edi]
	jne ca_no							; 有一個字不同
	cmp al, 0
	je ca_yes							; 兩邊同時到結尾 0 = 完全相同
	inc esi
	inc edi
	jmp ca_loop
ca_yes:
	mov eax, 1
	ret
ca_no:
	mov eax, 0
	ret
CheckAnswer ENDP

;---------------------------------------------------------------------
; IsDup：剛讀進第 slot 格的補救題，是否跟前面讀過的補救題重複
;        重複 eax = 1（同一題錯很多次，補救時只考一次）
;---------------------------------------------------------------------
IsDup PROC
	mov eax, slot
	mov ecx, 40
	mul ecx
	add eax, OFFSET aText
	mov newPtr, eax						; 新那題答案的位址
	mov ebx, bankCnt					; 從補救區第一題開始比
id_loop:
	cmp ebx, slot
	jge id_no							; 前面都比完了 → 沒重複
	mov eax, ebx
	mov ecx, 40
	mul ecx
	add eax, OFFSET aText
	mov edi, eax						; edi = 第 ebx 題答案
	mov esi, newPtr
id_cmp:
	mov al, [esi]
	cmp al, [edi]
	jne id_next							; 不一樣 → 比下一題
	cmp al, 0
	je id_yes							; 一路相同到結尾 → 重複
	inc esi
	inc edi
	jmp id_cmp
id_next:
	inc ebx
	jmp id_loop
id_yes:
	mov eax, 1
	ret
id_no:
	mov eax, 0
	ret
IsDup ENDP

;---------------------------------------------------------------------
; ShowHint：練習模式提示「開頭字母 + 字元數」
;---------------------------------------------------------------------
ShowHint PROC
	mov esi, aPtr
	mov ecx, 0							; 數答案長度
sh_loop:
	cmp byte ptr [esi], 0
	je sh_show
	inc ecx
	inc esi
	jmp sh_loop
sh_show:
	mov esi, aPtr
	movzx eax, byte ptr [esi]			; 第一個字母
	INVOKE printf, ADDR hintFmt, eax, ecx
	ret
ShowHint ENDP

;---------------------------------------------------------------------
; SaveWrong：答錯的題目 append 到 review.txt，並記到 wrongList
;---------------------------------------------------------------------
SaveWrong PROC
	mov ebx, wrongCnt
	mov eax, curIdx
	mov wrongList[ebx*4], eax			; 記下來，測後顯示
	inc wrongCnt
	INVOKE fopen, ADDR reviewFile, ADDR modeA
	mov fileP, eax
	cmp eax, 0
	je sw_end
	mov ebx, curIdx
	INVOKE fprintf, fileP, ADDR saveFmt, qLvl[ebx*4], qPtr, aPtr
	INVOKE fclose, fileP
sw_end:
	ret
SaveWrong ENDP

;---------------------------------------------------------------------
; ShowResult：分數、百分比、等第、時間、答錯清單
;---------------------------------------------------------------------
ShowResult PROC
	INVOKE printf, ADDR resTitle
	INVOKE printf, ADDR resScore, score, total
	mov eax, score						; 百分比 = 得分 × 100 ÷ 滿分
	mov ecx, 100
	mul ecx
	div total
	mov pct, eax
	mov ebx, OFFSET gradeD				; 等第由差往好升級
	cmp pct, 60
	jl sr_grade
	mov ebx, OFFSET gradeC
	cmp pct, 75
	jl sr_grade
	mov ebx, OFFSET gradeB
	cmp pct, 90
	jl sr_grade
	mov ebx, OFFSET gradeA
sr_grade:
	INVOKE printf, ADDR resPct, pct, ebx
	INVOKE printf, ADDR resRight, correct, qNum
	INVOKE printf, ADDR resTime, spent
	cmp wrongCnt, 0
	jne sr_list
	INVOKE printf, ADDR allOkMsg
	ret
sr_list:
	INVOKE printf, ADDR wrongHead
	mov esi, 0
sr_loop:
	cmp esi, wrongCnt
	jge sr_end
	mov eax, wrongList[esi*4]
	mov curIdx, eax
	INVOKE SetPtr
	mov ebx, esi
	inc ebx
	INVOKE printf, ADDR wrongRow, ebx, qPtr, aPtr	; 題目 → 正確答案
	inc esi
	jmp sr_loop
sr_end:
	INVOKE printf, ADDR savedMsg
	ret
ShowResult ENDP

;---------------------------------------------------------------------
; RunQuiz：練習 / 測驗主流程
;---------------------------------------------------------------------
RunQuiz PROC
	INVOKE BuildPool
	cmp poolCnt, 0
	jne rq_start
	INVOKE printf, ADDR noPoolMsg
	ret
rq_start:
	INVOKE MakeOrder
	mov score, 0
	mov correct, 0
	mov wrongCnt, 0
	mov eax, qNum
	imul eax, eax, 10					; 每題 10 分
	mov total, eax
	INVOKE printf, ADDR startMsg, qNum
	INVOKE time, 0
	mov startT, eax						; 記下開始時間
	mov curQ, 0
rq_loop:
	mov ebx, curQ
	cmp ebx, qNum
	jge rq_done
	mov eax, qOrder[ebx*4]
	mov curIdx, eax
	INVOKE SetPtr
	INVOKE ShowQuestion
	INVOKE time, 0
	mov qStart, eax
	mov worth, 10
	mov tries, 0
rq_ask:
	INVOKE ReadAnswer
	INVOKE CheckAnswer
	cmp eax, 1
	je rq_right
	inc tries							; ---- 答錯 ----
	cmp tries, 1
	jne rq_mode
	INVOKE SaveWrong					; 第一次答錯就記到補救檔
rq_mode:
	cmp mode, 1
	jne rq_testwrong
	sub worth, 3						; 練習模式：分數遞減
	cmp worth, 0
	jge rq_pmsg
	mov worth, 0
rq_pmsg:
	INVOKE printf, ADDR wrongPMsg, worth
	cmp tries, 3
	jge rq_reveal
	INVOKE ShowHint						; 前兩次給提示
	jmp rq_ask							; 答錯不出下一題
rq_reveal:
	INVOKE printf, ADDR revealMsg, aPtr	; 錯 3 次直接給答案，照打一次
	jmp rq_ask
rq_testwrong:
	INVOKE printf, ADDR wrongTMsg		; 測驗模式：答錯也出下一題
	jmp rq_next
rq_right:
	mov eax, worth
	add score, eax
	cmp tries, 0
	jne rq_rmsg
	inc correct							; 一次就答對才算
rq_rmsg:
	INVOKE printf, ADDR rightMsg, worth
rq_next:
	INVOKE time, 0
	sub eax, qStart
	INVOKE printf, ADDR qTimeMsg, eax	; 這題花幾秒
	inc curQ
	jmp rq_loop
rq_done:
	INVOKE time, 0
	sub eax, startT
	mov spent, eax
	INVOKE ShowResult
	ret
RunQuiz ENDP

;---------------------------------------------------------------------
; Remedial：補救學習，先檢查 review.txt，重測答錯題
;           答對就移除，還是錯的寫回補救檔
;---------------------------------------------------------------------
Remedial PROC
	INVOKE fopen, ADDR reviewFile, ADDR modeR
	mov fileP, eax
	cmp eax, 0
	jne rm_open
	INVOKE printf, ADDR noRvMsg			; 沒有補救檔
	ret
rm_open:
	mov eax, bankCnt
	mov slot, eax						; 補救題放在題庫後面的格子
rm_read:
	cmp slot, 100
	jge rm_close
	INVOKE fgets, ADDR lineBuf, 200, fileP
	cmp eax, 0
	je rm_close
	INVOKE ParseLine					; 補救檔格式跟題庫一樣，直接共用
	cmp eax, 1
	jne rm_read
	INVOKE IsDup						; 重複的題目不再收
	cmp eax, 1
	je rm_read
	inc slot
	jmp rm_read
rm_close:
	INVOKE fclose, fileP
	mov eax, slot
	sub eax, bankCnt
	mov rvCnt, eax
	cmp eax, 0
	jne rm_go
	INVOKE printf, ADDR noRvMsg			; 檔案是空的
	ret
rm_go:
	INVOKE printf, ADDR rvStart, rvCnt
	mov correct, 0
	INVOKE fopen, ADDR reviewFile, ADDR modeW	; 清空補救檔，等一下寫回還錯的
	mov rvFp, eax
	INVOKE time, 0
	mov startT, eax
	mov curQ, 0
rm_loop:
	mov eax, curQ
	cmp eax, rvCnt
	jge rm_done
	add eax, bankCnt
	mov curIdx, eax
	INVOKE SetPtr
	INVOKE ShowQuestion
	INVOKE ReadAnswer
	INVOKE CheckAnswer
	cmp eax, 1
	je rm_right
	INVOKE printf, ADDR rvWrong, aPtr
	cmp rvFp, 0
	je rm_next
	mov ebx, curIdx
	INVOKE fprintf, rvFp, ADDR saveFmt, qLvl[ebx*4], qPtr, aPtr	; 留在補救檔
	jmp rm_next
rm_right:
	inc correct
	INVOKE printf, ADDR rvRight
rm_next:
	inc curQ
	jmp rm_loop
rm_done:
	cmp rvFp, 0
	je rm_show
	INVOKE fclose, rvFp
rm_show:
	INVOKE time, 0
	sub eax, startT
	INVOKE printf, ADDR rvResult, correct, rvCnt, eax
	mov eax, rvCnt
	sub eax, correct
	INVOKE printf, ADDR rvLeft, eax
	ret
Remedial ENDP

;---------------------------------------------------------------------
; main：載入題庫 → 選單迴圈
;---------------------------------------------------------------------
main PROC
	INVOKE SetConsoleOutputCP, 65001	; 中文輸出
	INVOKE time, 0
	INVOKE srand, eax					; 用時間洗牌，每次隨機都不一樣
	INVOKE printf, ADDR titleMsg
	INVOKE LoadBank
	cmp bankCnt, 0
	je main_end							; 沒有題庫就結束
menu_loop:
	INVOKE ShowMenu
	cmp choice, 0
	je main_end
	cmp choice, 3
	je do_remedial
	cmp choice, 1
	jl bad_choice
	cmp choice, 2
	jg bad_choice
	mov eax, choice
	mov mode, eax						; 1 練習 2 測驗
	INVOKE AskSettings
	INVOKE RunQuiz
	jmp menu_loop
do_remedial:
	INVOKE Remedial
	jmp menu_loop
bad_choice:
	INVOKE printf, ADDR badMsg
	jmp menu_loop
main_end:
	INVOKE printf, ADDR byeMsg
	INVOKE system, ADDR pauseCmd		; ← 新增：按任意鍵後才結束程式
	INVOKE ExitProcess, 0
main ENDP
END main