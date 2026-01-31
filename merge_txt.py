import sys
from pathlib import Path


def merge_txt_skip_last_line(
    input_dir: Path,
    output_file: Path,
    input_encoding: str = "cp1251",
    output_encoding: str = "utf-8",
) -> None:
    if not input_dir.exists() or not input_dir.is_dir():
        raise FileNotFoundError(f"Папка не найдена или это не папка: {input_dir}")

    txt_files = sorted(input_dir.glob("*.txt"))
    if not txt_files:
        raise FileNotFoundError(f"В папке нет .txt файлов: {input_dir}")

    output_file.parent.mkdir(parents=True, exist_ok=True)

    all_lines: list[str] = []

    for file_path in txt_files:
        with file_path.open("r", encoding=input_encoding) as f:
            lines = f.readlines()

        # убираем последнюю строку каждого файла
        if len(lines) > 1:
            all_lines.extend(lines[:-1])

    # если итоговая последняя строка пустая — убираем её
    while all_lines and all_lines[-1].strip() == "":
        all_lines.pop()

    with output_file.open("w", encoding=output_encoding, newline="\n") as out:
        out.writelines(all_lines)


def main():
    if len(sys.argv) != 3:
        print("Использование:")
        print("  python merge_txt.py <input_folder> <output_file>")
        sys.exit(1)

    input_folder = Path(sys.argv[1])
    output_file = Path(sys.argv[2])

    merge_txt_skip_last_line(input_folder, output_file)
    print("Готово.")


if __name__ == "__main__":
    main()
