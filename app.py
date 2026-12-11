import csv
from datetime import datetime, timedelta, timezone
from pathlib import Path

from flask import Flask, flash, redirect, render_template, request, session, url_for

# --- Настройки приложения ---
app = Flask(__name__)  # Создаю приложение Flask.
app.secret_key = "my-pills-local-project-key"  # Нужно для сохранения темы в сессии.

# Получаю пути к папкам и файлам, чтобы не писать их вручную.
BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
DATA_FILE = DATA_DIR / "medications.txt"
REFERENCE_FILE = DATA_DIR / "medication_reference.txt"
LAST_DAY_FILE = DATA_DIR / "last_day.txt"  # Здесь запоминается дата последнего сброса.
APP_TIMEZONE = timezone(timedelta(hours=5), "Asia/Yekaterinburg")  # Часовой пояс Тюмени (UTC+5).


# --- Загрузка справочной информации из отдельного текстового файла ---
def load_reference_data():
    """Загружает справочные сведения о препаратах из обычного TXT-файла."""
    reference_data = {}

    if not REFERENCE_FILE.exists():
        return reference_data

    # Файл хранит строки с разделителем табуляции, а не в JSON-формате.
    with REFERENCE_FILE.open("r", encoding="utf-8", newline="") as file:
        reader = csv.DictReader(file, delimiter="\t")
        for item in reader:
            if not item.get("key") or not item.get("name"):
                continue

            try:
                daily_count = int(item.get("daily_count", "1"))
            except ValueError:
                daily_count = 1

            reference_data[item["key"]] = {
                "key": item["key"],
                "name": item["name"],
                "daily_count": daily_count,
                "time": item.get("time", ""),
                "advice": item.get("advice", ""),
                "description": item.get("description", ""),
            }

    return reference_data


# Загружаю справочные сведения один раз при запуске приложения.
PILL_INFO = load_reference_data()

# Готовлю кнопки быстрого добавления из того же текстового файла.
QUICK_ADD = [
    {"key": item["key"], "name": item["name"], "daily_count": item["daily_count"]}
    for item in PILL_INFO.values()
]


def get_today():
    """Возвращает текущую дату по времени Тюмени, а не по времени сервера."""
    return datetime.now(APP_TIMEZONE).date()


# --- Сохранение и загрузка препаратов ---
def save_medications(medications):
    """Сохраняет список препаратов в обычный TXT-файл с разделителями."""
    DATA_DIR.mkdir(parents=True, exist_ok=True)  # Создаю папку, если её ещё нет.

    fields = ["id", "name", "daily_count", "current_count", "info_key"]
    with DATA_FILE.open("w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=fields, delimiter="\t")
        writer.writeheader()
        for medicine in medications:
            writer.writerow({
                "id": medicine.get("id", 0),
                "name": medicine.get("name", ""),
                "daily_count": medicine.get("daily_count", 1),
                "current_count": medicine.get("current_count", 0),
                "info_key": medicine.get("info_key") or "",
            })


def load_medications():
    """Загружает препараты и проверяет, не наступил ли новый день."""
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    medications = []

    # Читаю список препаратов из обычного текстового файла.
    if DATA_FILE.exists():
        with DATA_FILE.open("r", encoding="utf-8", newline="") as file:
            reader = csv.DictReader(file, delimiter="\t")
            for row in reader:
                try:
                    medicine = {
                        "id": int(row.get("id", "0")),
                        "name": row.get("name", "").strip(),
                        "daily_count": int(row.get("daily_count", "1")),
                        "current_count": int(row.get("current_count", "0")),
                        "info_key": row.get("info_key") or None,
                    }
                except (TypeError, ValueError):
                    continue  # Пропускаю только повреждённую строку.

                if medicine["name"] and medicine["daily_count"] > 0:
                    medications.append(medicine)

    today = get_today().isoformat()  # Текущая дата в часовом поясе Тюмени.

    # Читаю дату прошлой проверки.
    if LAST_DAY_FILE.exists():
        last_day = LAST_DAY_FILE.read_text(encoding="utf-8").strip()
    else:
        last_day = today

    # Если дата изменилась, обнуляю отметки, но оставляю сами препараты.
    if last_day != today:
        for medicine in medications:
            medicine["current_count"] = 0

        save_medications(medications)
        LAST_DAY_FILE.write_text(today, encoding="utf-8")
    elif not LAST_DAY_FILE.exists():
        LAST_DAY_FILE.write_text(today, encoding="utf-8")

    return medications  # Возвращаю список той функции, которая его запросила.


def add_medicine(name, daily_count, info_key=None):
    """Добавляет препарат, если такого названия ещё нет."""
    name = name.strip()  # Убираю пробелы в начале и конце названия.
    medications = load_medications()

    # Проверяю, не добавляли ли такое название раньше.
    # lower() позволяет не учитывать заглавные и строчные буквы.
    for medicine in medications:
        if medicine["name"].strip().lower() == name.lower():
            return False  # False означает, что препарат уже есть.

    # Нахожу следующий свободный ID, чтобы не перепутать карточки.
    new_id = 1
    for medicine in medications:
        if medicine.get("id", 0) >= new_id:
            new_id = medicine.get("id", 0) + 1

    # Если ключ справки не передали, ищу его по названию.
    if info_key is None:
        for key, item in PILL_INFO.items():
            if item["name"].lower() == name.lower():
                info_key = key
                break

    # Создаю новую карточку. Счётчик начинается с нуля.
    medications.append({
        "id": new_id,
        "name": name,
        "daily_count": daily_count,
        "current_count": 0,
        "info_key": info_key,
    })

    save_medications(medications)
    return True  # True означает, что препарат добавлен.


def home():
    # Эта функция нужна, чтобы после действия возвращаться на главную страницу.
    return redirect(url_for("index"))


# --- Главная страница ---
@app.get("/")
def index():
    medications = load_medications()
    info_key = request.args.get("info", "")  # Читаю ключ справки из адреса страницы.

    # Передаю HTML-шаблону данные, которые нужно показать.
    return render_template(
        "index.html",
        medications=medications,
        quick_add=QUICK_ADD,
        info=PILL_INFO.get(info_key),
        info_key=info_key,
        theme=session.get("theme", "light"),  # По умолчанию тема светлая.
        current_date=get_today().isoformat(),
    )


# --- Проверка даты без перезагрузки страницы каждую минуту ---
@app.get("/current-date")
def current_date():
    # Возвращаю дату обычным текстом, чтобы JavaScript мог её сравнить.
    return get_today().isoformat(), 200, {"Content-Type": "text/plain; charset=utf-8"}


# --- Добавление через форму ---
@app.post("/add")
def add_medication():
    name = request.form.get("name", "").strip()  # Получаю название из формы.

    try:
        daily_count = int(request.form.get("daily_count", "0"))  # Превращаю значение в число.
    except ValueError:
        daily_count = 0  # Если введено не число, считаю его неправильным.

    if not name or daily_count < 1:
        flash("Введите название препарата и число приёмов от 1 и выше.", "error")
        return home()

    # Если такой препарат уже есть, показываю сообщение и ничего не добавляю.
    if not add_medicine(name, daily_count):
        flash(f"Препарат «{name}» уже есть в списке.", "error")
        return home()

    flash(f"Препарат «{name}» добавлен.", "success")
    return home()


# --- Быстрое добавление ---
@app.post("/quick-add/<key>")
def quick_add_medication(key):
    # Ищу выбранный вариант в списке готовых препаратов.
    # Эта проверка нужна на случай, если придёт неправильный запрос.
    medicine = None
    for item in QUICK_ADD:
        if item["key"] == key:
            medicine = item
            break

    if medicine is None:
        flash("Такого варианта быстрого добавления нет.", "error")
        return home()

    # Запрещаю добавить препарат, если такое название уже есть.
    if not add_medicine(medicine["name"], medicine["daily_count"], medicine["key"]):
        flash(f"Препарат «{medicine['name']}» уже есть в списке.", "error")
        return home()

    flash(f"Препарат «{medicine['name']}» добавлен.", "success")
    return home()


# --- Приём, сброс или удаление ---
@app.post("/medication/<int:medicine_id>/<action>")
def medication_action(medicine_id, action):
    medications = load_medications()

    # Ищу препарат по ID. Если не найду, medicine останется None.
    medicine = None
    for item in medications:
        if item.get("id") == medicine_id:
            medicine = item
            break

    if medicine is None:
        flash("Препарат не найден.", "error")
        return home()

    if action == "take":
        # Не даю счётчику превысить заданное число приёмов.
        # В HTML кнопка отключается после достижения лимита.
        if medicine["current_count"] < medicine["daily_count"]:
            medicine["current_count"] += 1
            flash(f"Отмечен приём: «{medicine['name']}».", "success")

    elif action == "reset":
        medicine["current_count"] = 0
        flash(f"Счётчик препарата «{medicine['name']}» сброшен.", "success")

    elif action == "delete":
        # Создаю новый список без удаляемого препарата.
        new_medications = []
        for item in medications:
            if item.get("id") != medicine_id:
                new_medications.append(item)

        medications = new_medications
        flash(f"Препарат «{medicine['name']}» удалён.", "success")

    else:
        # Защита от неизвестного действия в запросе.
        flash("Неизвестное действие.", "error")
        return home()

    save_medications(medications)
    return home()


# --- Переключение темы ---
@app.post("/theme")
def toggle_theme():
    # Если тема светлая, переключаю на тёмную, иначе — обратно.
    if session.get("theme", "light") == "light":
        session["theme"] = "dark"
    else:
        session["theme"] = "light"

    return home()


if __name__ == "__main__":
    app.run(debug=True)
