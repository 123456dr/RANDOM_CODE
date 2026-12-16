.386
.model flat, c
includelib msvcrt.lib
includelib legacy_stdio_definitions.lib
includelib ucrt.lib
includelib kernel32.lib
includelib libcmt.lib
; 顯示繁體中文
SetConsoleOutputCP PROTO STDCALL :DWORD

printf PROTO c :VARARG
scanf PROTO c :VARARG
rand PROTO c
srand PROTO c :dword
time PROTO C :dword
ExitProcess PROTO STDCALL :DWORD
system PROTO C :VARARG

.data
cnt dword 1
mxR dword ?
tar dword ?
guess dword ?
askLimit BYTE "輸入範圍上限(或輸入 0/-1 結束) ", 0
limitFmt BYTE "%d", 0
askGuess BYTE "輸入猜測值: ", 0
guessFmt BYTE "%d", 0
showJE BYTE "猜對! ", 0
showCnt BYTE "共猜 %d 次", 10, 0
gameOver BYTE "遊戲結束", 10, 0
showBig BYTE "太大", 10, 0
showSmol BYTE "太小", 10, 0
msgPause BYTE "pause", 0

.code
main PROC
    ; 顯示繁體中文
    INVOKE SetConsoleOutputCP, 65001 
	INVOKE time, 0
	INVOKE srand, eax
	while_loop:
		INVOKE printf, ADDR askLimit
		INVOKE scanf, ADDR limitFmt, ADDR mxR
		cmp mxR, 0
		JE game_over
		cmp mxR, -1
		JE game_over
		call rand
		xor edx, edx
		div mxR
		inc edx
		mov tar, edx
		mov cnt, 1

		guess_loop:
			INVOKE printf, ADDR askGuess
			INVOKE scanf, ADDR guessFmt, ADDR guess
			mov eax, guess
			cmp eax, 0
			JE game_over
			cmp eax, -1
			JE game_over

			cmp eax, tar
			JE find_same
			JL find_less
			JG find_greater



	find_same:
		INVOKE printf, ADDR showJE
		INVOKE printf, ADDR showCnt, cnt
		jmp while_loop
	find_less: 
		INVOKE printf, ADDR showSmol
		inc cnt
		jmp guess_loop
	find_greater: 
		INVOKE printf, ADDR showBig
		inc cnt
		jmp guess_loop
	game_over: 
		INVOKE printf, ADDR gameOver
		INVOKE system, ADDR msgPause
		INVOKE ExitProcess, 0

main ENDP
END main