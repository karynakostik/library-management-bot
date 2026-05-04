import asyncio
import os
import mysql.connector
import math
from aiogram import Bot, Dispatcher, types, F
from aiogram.filters import Command
from aiogram.types import ReplyKeyboardMarkup, KeyboardButton, InlineKeyboardMarkup, InlineKeyboardButton
from dotenv import load_dotenv

load_dotenv()

def get_db_connection():
    return mysql.connector.connect(
        host=os.getenv("DB_HOST"),
        user=os.getenv("DB_USER"),
        password=os.getenv("DB_PASSWORD"),
        database=os.getenv("DB_NAME")
    )

bot = Bot(token=os.getenv("BOT_TOKEN"))
dp = Dispatcher()

BOOKS_PER_PAGE = 5

def get_main_menu():
    buttons = [
        [KeyboardButton(text="📚 Мої книги")],
        [KeyboardButton(text="➕ Додати книгу"), KeyboardButton(text="🔍 Пошук")],
        [KeyboardButton(text="📊 Статистика"), KeyboardButton(text="🤖 Рандомний вибір книги")]
    ]
    return ReplyKeyboardMarkup(keyboard=buttons, resize_keyboard=True)

# --- ЛОГІКА ПАГІНАЦІЇ ---

def get_books_page(user_id, page=1):
    conn = get_db_connection()
    cursor = conn.cursor()

    cursor.execute("SELECT COUNT(*) FROM books WHERE user_id = %s", (user_id,))
    total_books = cursor.fetchone()[0]
    total_pages = math.ceil(total_books / BOOKS_PER_PAGE)

    offset = (page - 1) * BOOKS_PER_PAGE
    cursor.execute(
        "SELECT id, title, author, status FROM books WHERE user_id = %s LIMIT %s OFFSET %s",
        (user_id, BOOKS_PER_PAGE, offset)
    )
    books = cursor.fetchall()
    conn.close()

    return books, total_pages, page


def create_pagination_keyboard(page, total_pages, books):
    buttons = []

    for book_id, title, author, status in books:
        short_title = (title[:15] + '..') if len(title) > 15 else title
        # Рядок з кнопками для кожної книги: Прочитано та Видалити
        buttons.append([
            InlineKeyboardButton(text=f"✅ «{short_title}»", callback_data=f"read_{book_id}_{page}"),
            InlineKeyboardButton(text=f"🗑 Видалити", callback_data=f"delete_{book_id}_{page}")
        ])

    nav_row = []
    if page > 1:
        nav_row.append(InlineKeyboardButton(text="⬅️ Назад", callback_data=f"page_{page - 1}"))
    if page < total_pages:
        nav_row.append(InlineKeyboardButton(text="Вперед ➡️", callback_data=f"page_{page + 1}"))

    if nav_row:
        buttons.append(nav_row)

    return InlineKeyboardMarkup(inline_keyboard=buttons)

# --- ОБРОБНИКИ КОМАНД ---

@dp.message(Command("start"))
async def start_handler(message: types.Message):
    user_id = message.from_user.id
    username = message.from_user.username
    first_name = message.from_user.first_name

    try:
        conn = get_db_connection()
        cursor = conn.cursor()

        sql = "INSERT IGNORE INTO users (id, username, first_name) VALUES (%s, %s, %s)"
        cursor.execute(sql, (user_id, username, first_name))

        conn.commit()
        cursor.close()
        conn.close()
    except Exception as e:
        print(f"Помилка реєстрації користувача: {e}")

    welcome_text = (
        f"Вітаю, {first_name}! 👋\n\n"
        f"Я твій **персональний бібліотекар**. Ось як зі мною працювати:\n\n"
        f"➕ **Додати книгу:** просто напиши мені `Автор; Назва` (через крапку з комою).\n"
        f"🔍 **Пошук:** напиши назву книги або прізвище автора.\n"
        f"📚 **Мої книги:** переглядай свою бібліотеку та відмічай прочитане.\n"
        f"📊 **Статистика:** дивись свої успіхи у читанні.\n"
        f"🤖 **Рандом:** я сам оберу, що тобі почитати сьогодні!"
    )

    await message.answer(
        welcome_text,
        reply_markup=get_main_menu(),
        parse_mode="Markdown"
    )

@dp.message(F.text == "📚 Мої книги")
async def show_books(message: types.Message):
    user_id = message.from_user.id
    books, total_pages, current_page = get_books_page(user_id, page=1)

    if not books:
        await message.answer("Ваша бібліотека поки порожня.")
        return

    response = f"📖 **Ваша бібліотека (Сторінка {current_page}/{total_pages}):**\n\n"
    for _, title, author, status in books:
        icon = "✅" if status == "прочитано" else "🔹"
        response += f"{icon} «{title}» — {author}\n"

    await message.answer(
        response,
        reply_markup=create_pagination_keyboard(current_page, total_pages, books),
        parse_mode="Markdown"
    )

@dp.message(F.text == "➕ Додати книгу")
async def add_book_instruction(message: types.Message):
    await message.answer("Напишіть автора та назву через **крапку з комою**.\nПриклад: `Стівен Кінг; Сяйво`",
                         parse_mode="Markdown")

@dp.message(F.text == "🔍 Пошук")
async def search_instruction(message: types.Message):
    await message.answer("🔍 Щоб знайти книгу, напишіть її назву або автора з маленької літери.\n\n"
                         "Я знайду всі схожі варіанти!")

@dp.message(F.text == "🤖 Рандомний вибір книги")
async def random_book(message: types.Message):
    import random
    user_id = message.from_user.id
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute("SELECT title, author FROM books WHERE user_id = %s", (user_id,))
        books = cursor.fetchall()
        conn.close()

        if not books:
            await message.answer("Твоя бібліотека порожня, не можу нічого вибрати. 🤷‍♂️")
        else:
            book = random.choice(books)
            await message.answer(f"🤖 Сьогодні я раджу тобі почитати:\n\n📖 **{book[0]}**\n✍️ Автор: {book[1]}", parse_mode="Markdown")
    except Exception as e:
        await message.answer(f"❌ Помилка: {e}")


# --- Callback-обробники ---

# ОБРОБНИК "ПРОЧИТАНО" І РЕАЛІЗАЦІЯ ОЦІНКИ

@dp.callback_query(F.data.startswith("read_"))
async def mark_as_read_callback(callback: types.CallbackQuery):
    parts = callback.data.split("_")
    book_id, current_page = int(parts[1]), int(parts[2])
    user_id = callback.from_user.id

    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute("UPDATE books SET status = 'прочитано' WHERE id = %s AND user_id = %s", (book_id, user_id))
        conn.commit()
        conn.close()

        # Створюємо клавіатуру для оцінки
        rating_buttons = []
        row = []
        for i in range(1, 6):
            row.append(InlineKeyboardButton(text=f"{i} ⭐", callback_data=f"rate_{book_id}_{i}"))
        rating_buttons.append(row)

        rating_kb = InlineKeyboardMarkup(inline_keyboard=rating_buttons)

        await callback.message.edit_text("🎉 Вітаю з прочитанням! Як оціниш цю книгу?", reply_markup=rating_kb)
        await callback.answer()
    except Exception as e:
        await callback.answer(f"Помилка: {e}")

# ЗБЕРЕЖЕННЯ ОЦІНКИ

@dp.callback_query(F.data.startswith("rate_"))
async def set_rating_callback(callback: types.CallbackQuery):
    parts = callback.data.split("_")
    book_id, rating = int(parts[1]), int(parts[2])

    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute("UPDATE books SET rating = %s WHERE id = %s", (rating, book_id))
        conn.commit()
        conn.close()

        await callback.answer(f"Оцінку {rating} ⭐ збережено!")
        await callback.message.edit_text("✅ Статус та оцінка оновлені. Повернись до списку через меню.")
    except Exception as e:
        await callback.answer(f"Помилка: {e}")

# --- ОБРОБНИК ВИДАЛЕННЯ ---

@dp.callback_query(F.data.startswith("delete_"))
async def delete_book_callback(callback: types.CallbackQuery):
    parts = callback.data.split("_")
    book_id = int(parts[1])
    current_page = int(parts[2])
    user_id = callback.from_user.id
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute("DELETE FROM books WHERE id = %s AND user_id = %s", (book_id, user_id))
        conn.commit()
        conn.close()

        await callback.answer("Книгу видалено ✅")

        # Оновлення списку
        books, total_pages, page = get_books_page(user_id, page=current_page)

        if not books and page > 1:
            books, total_pages, page = get_books_page(user_id, page=page - 1)

        if not books:
            await callback.message.edit_text("Ваша бібліотека тепер порожня.")
        else:
            response = f"📖 **Ваша бібліотека (Сторінка {page}/{total_pages}):**\n\n"
            for _, title, author, status in books:
                icon = "✅" if status == "прочитано" else "🔹"
                response += f"{icon} **{title}** — _{author}_\n"

            await callback.message.edit_text(
                response,
                reply_markup=create_pagination_keyboard(page, total_pages, books),
                parse_mode="Markdown"
            )

    except Exception as e:
        await callback.answer(f"Помилка при видаленні: {e}", show_alert=True)

# ОБРОБКА ПЕРЕМИКАННЯ СТОРІНОК
@dp.callback_query(F.data.startswith("page_"))
async def process_page_callback(callback: types.CallbackQuery):
    page = int(callback.data.split("_")[1])
    user_id = callback.from_user.id

    books, total_pages, current_page = get_books_page(user_id, page=page)

    response = f"📖 **Ваша бібліотека (Сторінка {current_page}/{total_pages}):**\n\n"
    for _, title, author, status in books:
        icon = "✅" if status == "прочитано" else "🔹"
        response += f"{icon} «{title}» — {author}\n"

    await callback.message.edit_text(
        response,
        reply_markup=create_pagination_keyboard(current_page, total_pages, books),
        parse_mode="Markdown"
    )
    await callback.answer()


@dp.message(F.text == "📊 Статистика")
async def show_stats(message: types.Message):
    user_id = message.from_user.id
    try:
        conn = get_db_connection()
        cursor = conn.cursor()

        cursor.execute("SELECT COUNT(*) FROM books WHERE user_id = %s", (user_id,))
        total = cursor.fetchone()[0]

        cursor.execute("SELECT COUNT(*) FROM books WHERE user_id = %s AND status = 'прочитано'", (user_id,))
        read_count = cursor.fetchone()[0]

        cursor.execute("SELECT AVG(rating) FROM books WHERE user_id = %s AND rating IS NOT NULL", (user_id,))
        avg_rating = cursor.fetchone()[0]
        avg_rating = round(avg_rating, 1) if avg_rating else 0

        conn.close()

        unread = total - read_count
        response = (
            f"📊 **Твоя книжкова статистика:**\n\n"
            f"📚 Всього книг: {total}\n"
            f"✅ Прочитано: {read_count}\n"
            f"⏳ Ще чекають: {unread}\n"
            f"⭐ Середня оцінка: {avg_rating}"
        )
        await message.answer(response, parse_mode="Markdown")
    except Exception as e:
        await message.answer(f"❌ Помилка статистики: {e}")

# УНІВЕРСАЛЬНИЙ ОБРОБНИК ТЕКСТУ
@dp.message()
async def process_message(message: types.Message):
    main_buttons = ["📚 Мої книги", "➕ Додати книгу", "🤖 Рандомний вибір книги", "🔍 Пошук", "📊 Статистика"]
    if message.text in main_buttons:
        return

    # Логіка ДОДАВАННЯ (якщо є крапка з комою)
    if ";" in message.text:
        parts = message.text.split(";", 1)
        author = parts[0].strip()
        title = parts[1].strip()
        user_id = message.from_user.id

        try:
            conn = get_db_connection()
            cursor = conn.cursor()
            cursor.execute("INSERT INTO books (user_id, title, author) VALUES (%s, %s, %s)",
                           (user_id, title, author))
            conn.commit()
            conn.close()
            await message.answer(f"✅ Збережено: **{title}** (Автор: {author})", parse_mode="Markdown")
        except Exception as e:
            await message.answer(f"❌ Помилка БД: {e}")

    # Логіка ПОШУКУ (якщо крапки з комою немає і це не команда)
    else:
        search_query = message.text.strip()
        user_id = message.from_user.id

        try:
            conn = get_db_connection()
            cursor = conn.cursor()
            sql = "SELECT title, author FROM books WHERE user_id = %s AND (LOWER(title) LIKE LOWER(%s) OR LOWER(author) LIKE LOWER(%s))"
            pattern = f"%{search_query}%"
            cursor.execute(sql, (user_id, pattern, pattern))
            results = cursor.fetchall()
            conn.close()

            if not results:
                await message.answer(f"🔎 За запитом «{search_query}» нічого не знайдено.\n\n"
                                     "Щоб додати книгу, використовуйте: `Автор; Назва`", parse_mode="Markdown")
            else:
                response = f"🔎 **Ось що я знайшов:**\n\n"
                for title, author in results:
                    response += f"📖 **{title}** — {author}\n"
                await message.answer(response, parse_mode="Markdown")
        except Exception as e:
            await message.answer(f"❌ Помилка пошуку: {e}")

# ЗАПУСК БОТА
async def main():
    print("Бот запущений!")
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())