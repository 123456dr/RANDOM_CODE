from pathlib import Path


def rename_asm_to_txt():
    # 取得 a.py 所在的當前資料夾
    target_dir = Path(__file__).resolve().parent

    # 搜尋當前目錄下的所有 .asm 檔案
    asm_files = list(target_dir.glob("*.asm"))

    if not asm_files:
        print("沒有找到任何 .asm 檔案。")
        return

    count = 0
    for file_path in asm_files:
        # 將副檔名改為 .txt
        new_path = file_path.with_suffix(".txt")
        file_path.rename(new_path)
        print(f"已更名: {file_path.name} -> {new_path.name}")
        count += 1

    print(f"\n完成！共更改了 {count} 個檔案。")


if __name__ == "__main__":
    rename_asm_to_txt()