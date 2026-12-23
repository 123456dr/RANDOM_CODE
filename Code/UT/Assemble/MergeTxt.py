from pathlib import Path

# 設定目前資料夾路徑與輸出檔案名稱
current_dir = Path(__file__).parent.resolve()
output_filename = "merged_output.txt"
output_path = current_dir / output_filename

# 搜尋同目錄下所有的 .txt 檔案（依檔名自然排序）
txt_files = sorted([
    f for f in current_dir.glob("*.txt") 
    if f.is_file() and f.name != output_filename
])

contents = []

for file_path in txt_files:
    try:
        # 讀取文字內容（預設 utf-8 編碼）
        text = file_path.read_text(encoding="utf-8").strip()
        if text:  # 忽略完全空白的檔案
            contents.append(text)
    except UnicodeDecodeError:
        # 若有遇到 ANSI / cp950 編碼的舊檔案，嘗試以 Big5/cp950 讀取
        text = file_path.read_text(encoding="cp950", errors="ignore").strip()
        if text:
            contents.append(text)

# 以「三行空行」（即 4 個換行符號 \n\n\n\n）連接所有檔案內容
merged_text = "\n\n\n\n".join(contents) + "\n"

# 寫入目標檔案
output_path.write_text(merged_text, encoding="utf-8")

print(f"合併完成！共處理 {len(contents)} 個檔案，已儲存至：{output_path.name}")