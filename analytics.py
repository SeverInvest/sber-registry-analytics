import sys
import csv
import re
from pathlib import Path
from decimal import Decimal, InvalidOperation
from collections import defaultdict


# Индексы полей (0-based)
IDX_PERIOD = 8
IDX_SUM_OP = 9
IDX_SUM_TRANSFER = 10
IDX_SUM_FEE = 11
IDX_CHANNEL = 12

# Оригинальные коды каналов из файла:
CHANNEL_NAMES = {
    "1": "Отделения банка наличные",
    "2": "Отделения банка безналичные",
    "3": "Устройства самообслуживания наличные",
    "4": "Устройства самообслуживания безналичные",
    "5": "Сбербанк онлайн/мобильное приложение/агент",
    "6": "Автоплатеж",
}

# Порядок вывода каналов как в “посте” (сначала онлайн, потом отделения, потом устройства, потом автоплатеж)
CHANNEL_OUTPUT_ORDER = ["5", "1", "2", "4", "3", "6"]

RU_MONTHS = {
    1: "январь", 2: "февраль", 3: "март", 4: "апрель", 5: "май", 6: "июнь",
    7: "июль", 8: "август", 9: "сентябрь", 10: "октябрь", 11: "ноябрь", 12: "декабрь"
}


def parse_money(value: str) -> Decimal:
    v = (value or "").strip()
    if not v:
        return Decimal("0")
    v = v.replace(" ", "").replace(",", ".")
    try:
        return Decimal(v)
    except (InvalidOperation, ValueError):
        return Decimal("0")


def fmt_money_ru(x: Decimal) -> str:
    """9 527 784,83"""
    q = x.quantize(Decimal("0.01"))
    s = f"{q:f}"  # without exponent
    if "." in s:
        a, b = s.split(".", 1)
    else:
        a, b = s, "00"
    b = (b + "00")[:2]
    neg = a.startswith("-")
    if neg:
        a = a[1:]

    # группировка по 3
    parts = []
    while a:
        parts.append(a[-3:])
        a = a[:-3]
    parts.reverse()
    grouped = " ".join(parts) if parts else "0"
    res = f"{grouped},{b}"
    return f"-{res}" if neg else res


def fmt_percent_ru(x: Decimal, decimals: int = 2) -> str:
    q = x.quantize(Decimal("0." + "0" * decimals))
    return f"{q:f}".replace(".", ",") + "%"


def percent_of(part: int, total: int) -> Decimal:
    if total == 0:
        return Decimal("0")
    return (Decimal(part) / Decimal(total)) * Decimal("100")


def percent_of_money(part: Decimal, total: Decimal) -> Decimal:
    if total == 0:
        return Decimal("0")
    return (part / total) * Decimal("100")


def commission_percent(fee: Decimal, ops: Decimal) -> Decimal:
    if ops == 0:
        return Decimal("0")
    return (fee / ops) * Decimal("100")


def normalize_period_key(raw_period: str) -> str:
    """
    Ключ для группировки:
    - пусто => 'Период не указан'
    - MMYY => 'MM.YYYY' (например 1025 -> 10.2025)
    - иначе => как есть
    """
    p = (raw_period or "").strip()
    if not p:
        return "Период не указан"
    digits = "".join(ch for ch in p if ch.isdigit())
    if len(digits) == 4:
        mm = digits[:2]
        yy = digits[2:]
        return f"{mm}.20{yy}"
    return p


def period_title(period_key: str) -> str:
    """
    '11.2025' => 'Ноябрь 2025 года'
    'Период не указан' => так и оставим
    """
    if period_key == "Период не указан":
        return period_key
    m = re.fullmatch(r"(\d{2})\.(\d{4})", period_key)
    if not m:
        return period_key
    mm = int(m.group(1))
    yyyy = int(m.group(2))
    month_name = RU_MONTHS.get(mm, m.group(1))
    # В твоём тексте: "Ноябрь 2025 года"
    return month_name.capitalize() + f" {yyyy} года"


def extract_report_month_from_filename(input_file: Path) -> str | None:
    """
    Ожидаем, что имя входного файла заканчивается YYYYMM, например:
    sber_202512.txt  -> декабрь 2025 года
    """
    stem = input_file.stem  # без расширения
    m = re.search(r"(\d{6})$", stem)
    if not m:
        return None
    yyyymm = m.group(1)
    yyyy = int(yyyymm[:4])
    mm = int(yyyymm[4:6])
    month = RU_MONTHS.get(mm)
    if not month:
        return None
    return f"{month} {yyyy} года"


def main():
    if len(sys.argv) != 3:
        print("Использование:")
        print("  python analytics_payments.py <input_file> <output_report_txt>")
        sys.exit(1)

    input_file = Path(sys.argv[1])
    output_report = Path(sys.argv[2])

    if not input_file.exists():
        raise FileNotFoundError(f"Файл не найден: {input_file}")

    report_month = extract_report_month_from_filename(input_file)

    # Общие итоги
    total_ops = Decimal("0")
    total_tr = Decimal("0")
    total_fee = Decimal("0")
    total_count = 0

    # Группировки
    by_period = defaultdict(lambda: {"ops": Decimal("0"), "tr": Decimal("0"), "fee": Decimal("0"), "count": 0})
    by_channel = defaultdict(lambda: {"ops": Decimal("0"), "tr": Decimal("0"), "fee": Decimal("0"), "count": 0})

    # Битые строки
    bad_lines = []  # (line_number, raw_line)

    with input_file.open("r", encoding="utf-8", newline="") as f:
        reader = csv.reader(f, delimiter=";")
        for line_num, row in enumerate(reader, start=1):
            if not row or all(not cell.strip() for cell in row):
                continue

            if len(row) < 13:
                bad_lines.append((line_num, ";".join(row)))
                continue

            period_key = normalize_period_key(row[IDX_PERIOD])
            channel = row[IDX_CHANNEL].strip()

            s_ops = parse_money(row[IDX_SUM_OP])
            s_tr = parse_money(row[IDX_SUM_TRANSFER])
            s_fee = parse_money(row[IDX_SUM_FEE])

            total_ops += s_ops
            total_tr += s_tr
            total_fee += s_fee
            total_count += 1

            p = by_period[period_key]
            p["ops"] += s_ops
            p["tr"] += s_tr
            p["fee"] += s_fee
            p["count"] += 1

            c = by_channel[channel]
            c["ops"] += s_ops
            c["tr"] += s_tr
            c["fee"] += s_fee
            c["count"] += 1

    output_report.parent.mkdir(parents=True, exist_ok=True)
    with output_report.open("w", encoding="utf-8", newline="\n") as out:
        # Заголовки
        out.write("Аналитика по поступлению платежей\n\n")
        if report_month:
            out.write(f"Сводная аналитика по платежам Сбербанка за {report_month}\n\n")
        else:
            out.write("Сводная аналитика по платежам Сбербанка\n")
            out.write("(Подсказка: чтобы автоматически подставлялся месяц, сделай имя входного файла с окончанием YYYYMM)\n\n")

        # Сводный блок “как в посте”
        out.write("В отчетном периоде по реестрам Сбербанка зафиксировано\n")
        out.write(f"{total_count} платежей\n")
        out.write(f"на общую сумму {fmt_money_ru(total_ops)} руб.\n")
        out.write(f"Фактически зачислено {fmt_money_ru(total_tr)} руб.,\n")
        out.write(f"сумма комиссии банка составила {fmt_money_ru(total_fee)} руб.,\n")
        out.write(
            f"что в среднем соответствует {fmt_percent_ru(commission_percent(total_fee, total_ops), 2)} от оборота.\n\n"
        )

        # Периоды
        out.write("Распределение платежей по периодам оплаты\n\n")

        # Сортировка: сначала по количеству (desc), затем по сумме операций (desc)
        period_items = list(by_period.items())
        period_items.sort(key=lambda kv: (kv[1]["count"], kv[1]["ops"]), reverse=True)

        for period_key, d in period_items:
            title = period_title(period_key)
            cnt = d["count"]
            cnt_share = percent_of(cnt, total_count)
            ops_share = percent_of_money(d["ops"], total_ops)

            out.write(f"{title}:\n")
            out.write(f"{cnt} платежей ({fmt_percent_ru(cnt_share, 1)}),\n")
            out.write(f"сумма операций — {fmt_money_ru(d['ops'])} руб. ({fmt_percent_ru(ops_share, 1)}),\n")
            out.write(f"комиссия — {fmt_money_ru(d['fee'])} руб.,\n")
            out.write(f"средний процент комиссии — {fmt_percent_ru(commission_percent(d['fee'], d['ops']), 2)}.\n\n")

        # Каналы
        out.write("Распределение платежей по каналам приема\n\n")

        for ch in CHANNEL_OUTPUT_ORDER:
            name = CHANNEL_NAMES.get(ch, f"Канал {ch}")
            d = by_channel.get(ch, {"ops": Decimal("0"), "tr": Decimal("0"), "fee": Decimal("0"), "count": 0})

            cnt = d["count"]
            cnt_share = percent_of(cnt, total_count)
            ops_share = percent_of_money(d["ops"], total_ops)

            out.write(f"{ch}. {name}:\n")
            out.write(f"• {cnt} платежей ({fmt_percent_ru(cnt_share, 1)})\n")
            out.write(f"• сумма операций — {fmt_money_ru(d['ops'])} руб. ({fmt_percent_ru(ops_share, 1)})\n")
            out.write(f"• комиссия — {fmt_money_ru(d['fee'])} руб.\n")
            out.write(f"• процент комиссии — {fmt_percent_ru(commission_percent(d['fee'], d['ops']), 2)}\n\n")

        # Битые строки
        out.write("-------------------\n")
        out.write("Битые строки\n")
        out.write(f"Всего битых строк: {len(bad_lines)}\n\n")
        for num, content in bad_lines:
            out.write(f"Строка {num}: {content}\n")

    print("Готово.")


if __name__ == "__main__":
    main()
