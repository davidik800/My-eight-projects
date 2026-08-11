# pip install aiogram openpyxl
import asyncio
import sqlite3
import logging
import os
import tempfile
from aiogram import Bot, Dispatcher, F
from aiogram.types import Message, CallbackQuery, FSInputFile
from aiogram.filters import Command, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.utils.keyboard import InlineKeyboardBuilder, ReplyKeyboardBuilder
import openpyxl

# ================== НАСТРОЙКИ ==================
TOKEN = "TOKEN"
ADMIN_ID = ADMIN ID
CONTACT_PHONE = "TELEPHONE"

bot = Bot(token=TOKEN)
dp = Dispatcher()
logging.basicConfig(level=logging.INFO)

# ================== ЗАЩИТА - ОБЫЧНАЯ ФУНКЦИЯ, НЕ ХЭНДЛЕР ==================
def is_admin(user_id: int) -> bool:
    return user_id == ADMIN_ID

async def check_admin(call_or_msg) -> bool:
    """Возвращает True если админ, иначе отвечает об ошибке и False"""
    if not is_admin(call_or_msg.from_user.id):
        if isinstance(call_or_msg, CallbackQuery):
            await call_or_msg.answer("⛔️ Доступ запрещен", show_alert=True)
        else:
            await call_or_msg.answer("⛔️ Доступ запрещен")
        return False
    return True

# ================== БАЗА ==================
def init_db():
    conn = sqlite3.connect('faq_bot.db')
    cur = conn.cursor()
    cur.execute('''CREATE TABLE IF NOT EXISTS faq (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            question TEXT NOT NULL UNIQUE,
            answer TEXT NOT NULL,
            photo_id TEXT, document_id TEXT)''')
    cur.execute('''CREATE TABLE IF NOT EXISTS questions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL, username TEXT,
            question_text TEXT, contact_phone TEXT, status TEXT DEFAULT 'open')''')
    cur.execute("SELECT COUNT(*) FROM faq")
    if cur.fetchone()[0] == 0:
        demo = [
            ("Стоимость", "Тарифы:\n• Базовый - 5000 сум\n• Стандарт - 10000\n• Премиум - 20000", None, None),
            ("Документы", "Нужно:\n1. Паспорт\n2. ИНН\n3. Фото 3x4", None, None),
            ("Расписание", "Пн-Пт: 9:00-18:00\nСб-Вс: 10:00-16:00", None, None),
            ("Контакты", f"📞 {CONTACT_PHONE}\n📍 Ташкент", None, None),
        ]
        cur.executemany("INSERT INTO faq (question, answer, photo_id, document_id) VALUES (?,?,?,?)", demo)
    conn.commit()
    conn.close()

def get_all_faq():
    conn = sqlite3.connect('faq_bot.db')
    cur = conn.cursor()
    cur.execute("SELECT id, question FROM faq ORDER BY id")
    rows = cur.fetchall()
    conn.close()
    return rows

def get_faq_by_id(faq_id):
    conn = sqlite3.connect('faq_bot.db')
    cur = conn.cursor()
    cur.execute("SELECT * FROM faq WHERE id =?", (faq_id,))
    row = cur.fetchone()
    conn.close()
    return row

class AdminStates(StatesGroup):
    add_question = State()
    add_answer = State()
    add_media = State()
    edit_choose = State()
    edit_wait_value = State()
    answer_to_user = State()
    wait_import_file = State()

class UserStates(StatesGroup):
    wait_question = State()

def get_main_menu():
    builder = ReplyKeyboardBuilder()
    for _, q_text in get_all_faq():
        builder.button(text=q_text)
    builder.button(text="💬 Задать вопрос менеджеру")
    builder.button(text="📞 Связаться / Отправить контакт")
    builder.adjust(2, 2, 1)
    return builder.as_markup(resize_keyboard=True)

def get_contact_keyboard():
    builder = ReplyKeyboardBuilder()
    builder.button(text="📱 Отправить мой номер", request_contact=True)
    builder.button(text="⬅️ Назад в меню")
    return builder.as_markup(resize_keyboard=True)

def get_admin_menu():
    builder = InlineKeyboardBuilder()
    builder.button(text="➕ Добавить вопрос", callback_data="admin_add")
    builder.button(text="✏️ Редактировать / Удалить", callback_data="admin_list_edit")
    builder.button(text="📩 Открытые вопросы", callback_data="admin_questions")
    builder.button(text="📊 Экспорт FAQ в Excel", callback_data="admin_export")
    builder.button(text="📥 Импорт FAQ из Excel", callback_data="admin_import")
    builder.adjust(1)
    return builder.as_markup()

# ================== КЛИЕНТ ==================
@dp.message(CommandStart())
async def cmd_start(message: Message, state: FSMContext):
    await state.clear()
    await message.answer("Привет! Я FAQ Бот. Выберите вопрос 👇", reply_markup=get_main_menu())

@dp.message(F.text == "⬅️ Назад в меню")
async def back_to_menu(message: Message, state: FSMContext):
    await state.clear()
    await message.answer("Главное меню", reply_markup=get_main_menu())

@dp.message(F.text == "📞 Связаться / Отправить контакт")
async def contact_info(message: Message):
    builder = InlineKeyboardBuilder()
    builder.button(text="📞 Позвонить", url=f"tel:{CONTACT_PHONE}")
    await message.answer(f"Связь: {CONTACT_PHONE}\nИли отправьте свой контакт:", reply_markup=get_contact_keyboard())
    await message.answer("Быстрый звонок:", reply_markup=builder.as_markup())

@dp.message(F.contact)
async def handle_contact(message: Message):
    phone = message.contact.phone_number
    conn = sqlite3.connect('faq_bot.db')
    cur = conn.cursor()
    cur.execute("INSERT INTO questions (user_id, username, question_text, contact_phone) VALUES (?,?,?,?)",
                (message.from_user.id, message.from_user.username, "Запрос звонка", phone))
    q_id = cur.lastrowid
    conn.commit()
    conn.close()
    await message.answer("Спасибо! Перезвоним.", reply_markup=get_main_menu())
    builder = InlineKeyboardBuilder()
    builder.button(text="✅ Закрыть", callback_data=f"close_{q_id}")
    try:
        await bot.send_message(ADMIN_ID, f"📞 ЗАПРОС ЗВОНКА #{q_id}\nОт: @{message.from_user.username} | {message.from_user.id}\nНомер: {phone}", reply_markup=builder.as_markup())
    except Exception as e:
        logging.error(e)

@dp.message(F.text == "💬 Задать вопрос менеджеру")
async def ask_manager(message: Message, state: FSMContext):
    await state.set_state(UserStates.wait_question)
    await message.answer("Напишите вопрос одним сообщением:", reply_markup=ReplyKeyboardBuilder().button(text="⬅️ Назад в меню").as_markup(resize_keyboard=True))

@dp.message(UserStates.wait_question)
async def user_question_received(message: Message, state: FSMContext):
    if message.text == "⬅️ Назад в меню":
        await state.clear()
        await message.answer("Главное меню", reply_markup=get_main_menu())
        return
    if not message.text: # Защита от фото/стикеров в этом стейте
        await message.answer("Пришлите вопрос ТЕКСТОМ или нажмите 'Назад в меню'")
        return
    conn = sqlite3.connect('faq_bot.db')
    cur = conn.cursor()
    cur.execute("INSERT INTO questions (user_id, username, question_text) VALUES (?,?,?)",
                (message.from_user.id, message.from_user.username, message.text))
    q_id = cur.lastrowid
    conn.commit()
    conn.close()
    await state.clear()
    await message.answer("Вопрос отправлен!", reply_markup=get_main_menu())
    builder = InlineKeyboardBuilder()
    builder.button(text="↩️ Ответить", callback_data=f"reply_{q_id}_{message.from_user.id}")
    builder.button(text="✅ Закрыть", callback_data=f"close_{q_id}")
    try:
        await bot.send_message(ADMIN_ID, f"❗️ ВОПРОС #{q_id}\nОт: @{message.from_user.username} | {message.from_user.id}\n\n{message.text}", reply_markup=builder.as_markup())
    except: pass

# ================== АДМИНКА ==================
@dp.message(Command("admin"))
async def cmd_admin(message: Message, state: FSMContext):
    if not await check_admin(message): return
    await state.clear()
    await message.answer("🛠 АДМИН ПАНЕЛЬ", reply_markup=get_admin_menu())

@dp.callback_query(F.data == "admin_export")
async def admin_export(call: CallbackQuery):
    if not await check_admin(call): return
    conn = sqlite3.connect('faq_bot.db')
    cur = conn.cursor()
    cur.execute("SELECT question, answer FROM faq")
    rows = cur.fetchall()
    conn.close()
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "FAQ"
    ws.append(["Вопрос (Кнопка)", "Ответ"])
    for r in rows: ws.append(r)
    ws.column_dimensions['A'].width = 30
    ws.column_dimensions['B'].width = 60
    file_path = "faq_export.xlsx"
    wb.save(file_path)
    await call.message.answer_document(FSInputFile(file_path), caption=f"Экспорт {len(rows)} шт.")
    await call.answer()

@dp.callback_query(F.data == "admin_import")
async def admin_import_start(call: CallbackQuery, state: FSMContext):
    if not await check_admin(call): return
    await state.set_state(AdminStates.wait_import_file)
    await call.message.answer("📥 Отправь Excel.xlsx как ДОКУМЕНТ.\nФормат: A - Вопрос, B - Ответ. 1 строка - заголовок.\nНапиши 'отмена' для отмены.")
    await call.answer()

@dp.message(AdminStates.wait_import_file, F.text.lower() == "отмена")
async def admin_import_cancel(message: Message, state: FSMContext):
    if not await check_admin(message): return
    await state.clear()
    await message.answer("Импорт отменен", reply_markup=get_admin_menu())

@dp.message(AdminStates.wait_import_file, F.document)
async def admin_import_file(message: Message, state: FSMContext):
    if not await check_admin(message): return
    if not message.document.file_name.endswith(('.xlsx', '.xls')):
        await message.answer("❌ Нужен именно.xlsx файл")
        return
    tmp_path = None
    try:
        file = await bot.get_file(message.document.file_id)
        with tempfile.NamedTemporaryFile(delete=False, suffix=".xlsx") as tmp:
            tmp_path = tmp.name
            await bot.download_file(file.file_path, tmp_path)
        wb = openpyxl.load_workbook(tmp_path)
        ws = wb.active
        rows = list(ws.iter_rows(min_row=2, values_only=True))
        conn = sqlite3.connect('faq_bot.db')
        cur = conn.cursor()
        added = updated = 0
        for row in rows:
            if not row or not row[0] or not row[1]: continue
            q_text = str(row[0]).strip()
            a_text = str(row[1]).strip()
            if not q_text or not a_text: continue
            cur.execute("SELECT id FROM faq WHERE question =?", (q_text,))
            exists = cur.fetchone()
            if exists:
                cur.execute("UPDATE faq SET answer =? WHERE question =?", (a_text, q_text))
                updated += 1
            else:
                cur.execute("INSERT INTO faq (question, answer) VALUES (?,?)", (q_text, a_text))
                added += 1
        conn.commit()
        conn.close()
        await state.clear()
        await message.answer(f"✅ Готово! Добавлено: {added} Обновлено: {updated}", reply_markup=get_admin_menu())
    except Exception as e:
        logging.exception(e)
        await message.answer(f"❌ Ошибка: {e}")
        await state.clear()
    finally:
        if tmp_path and os.path.exists(tmp_path): os.remove(tmp_path)

@dp.message(AdminStates.wait_import_file)
async def admin_import_wrong(message: Message):
    if not await check_admin(message): return
    await message.answer("Пришли.xlsx файл как документ или 'отмена'")

@dp.callback_query(F.data == "admin_add")
async def admin_add_start(call: CallbackQuery, state: FSMContext):
    if not await check_admin(call): return
    await call.message.answer("Шаг 1/3: Текст КНОПКИ:")
    await state.set_state(AdminStates.add_question)
    await call.answer()

@dp.message(AdminStates.add_question, F.text)
async def admin_add_q(message: Message, state: FSMContext):
    if not await check_admin(message): return
    await state.update_data(question=message.text)
    await state.set_state(AdminStates.add_answer)
    await message.answer("Шаг 2/3: Текст ОТВЕТА:")

@dp.message(AdminStates.add_answer, F.text)
async def admin_add_a(message: Message, state: FSMContext):
    if not await check_admin(message): return
    await state.update_data(answer=message.text)
    await state.set_state(AdminStates.add_media)
    await message.answer("Шаг 3/3: Фото/Файл или 'пропуск'")

@dp.message(AdminStates.add_media)
async def admin_add_media(message: Message, state: FSMContext):
    if not await check_admin(message): return
    data = await state.get_data()
    photo_id = message.photo[-1].file_id if message.photo else None
    doc_id = message.document.file_id if message.document else None
    if message.text and message.text.lower() == "пропуск": photo_id = doc_id = None
    try:
        conn = sqlite3.connect('faq_bot.db')
        cur = conn.cursor()
        cur.execute("INSERT INTO faq (question, answer, photo_id, document_id) VALUES (?,?,?,?)",
                    (data['question'], data['answer'], photo_id, doc_id))
        conn.commit()
        conn.close()
        await state.clear()
        await message.answer(f"✅ Добавлено: {data['question']}", reply_markup=get_admin_menu())
    except sqlite3.IntegrityError:
        await message.answer("❌ Такая кнопка уже есть!")

@dp.callback_query(F.data == "admin_list_edit")
async def admin_list_edit(call: CallbackQuery):
    if not await check_admin(call): return
    rows = get_all_faq()
    builder = InlineKeyboardBuilder()
    for fid, q in rows:
        builder.button(text=f"✏️ {q}", callback_data=f"edit_{fid}")
        builder.button(text=f"🗑 {q}", callback_data=f"del_{fid}")
    builder.button(text="⬅️ Назад", callback_data="admin_back")
    builder.adjust(2, 1)
    await call.message.edit_text("Редактирование:", reply_markup=builder.as_markup())
    await call.answer()

@dp.callback_query(F.data.startswith("del_"))
async def admin_del(call: CallbackQuery):
    if not await check_admin(call): return
    fid = int(call.data.split("_")[1])
    conn = sqlite3.connect('faq_bot.db')
    cur = conn.cursor()
    cur.execute("DELETE FROM faq WHERE id =?", (fid,))
    conn.commit()
    conn.close()
    await call.answer("Удалено!")
    await admin_list_edit(call)

@dp.callback_query(F.data.startswith("edit_"))
async def admin_edit_choose(call: CallbackQuery, state: FSMContext):
    if not await check_admin(call): return
    fid = int(call.data.split("_")[1])
    await state.update_data(edit_id=fid)
    builder = InlineKeyboardBuilder()
    builder.button(text="Кнопку", callback_data="edit_field_question")
    builder.button(text="Ответ", callback_data="edit_field_answer")
    builder.button(text="Фото/Файл", callback_data="edit_field_media")
    builder.button(text="⬅️ Назад", callback_data="admin_list_edit")
    builder.adjust(2)
    row = get_faq_by_id(fid)
    await call.message.edit_text(f"Редактируем: {row[1]}", reply_markup=builder.as_markup())
    await state.set_state(AdminStates.edit_choose)
    await call.answer()

@dp.callback_query(AdminStates.edit_choose, F.data.startswith("edit_field_"))
async def admin_edit_field(call: CallbackQuery, state: FSMContext):
    if not await check_admin(call): return
    field = call.data.replace("edit_field_", "")
    await state.update_data(edit_field=field)
    await state.set_state(AdminStates.edit_wait_value)
    await call.message.answer(f"Отправь новое значение для {field}:")
    await call.answer()

@dp.message(AdminStates.edit_wait_value)
async def admin_edit_save(message: Message, state: FSMContext):
    if not await check_admin(message): return
    data = await state.get_data()
    fid = data['edit_id']
    field = data['edit_field']
    conn = sqlite3.connect('faq_bot.db')
    cur = conn.cursor()
    if field == "question" and message.text:
        cur.execute("UPDATE faq SET question =? WHERE id =?", (message.text, fid))
    elif field == "answer" and message.text:
        cur.execute("UPDATE faq SET answer =? WHERE id =?", (message.text, fid))
    elif field == "media":
        photo_id = message.photo[-1].file_id if message.photo else None
        doc_id = message.document.file_id if message.document else None
        if message.text and message.text.lower() == "пропуск": photo_id = doc_id = None
        cur.execute("UPDATE faq SET photo_id =?, document_id =? WHERE id =?", (photo_id, doc_id, fid))
    conn.commit()
    conn.close()
    await state.clear()
    await message.answer("✅ Обновлено!", reply_markup=get_admin_menu())

@dp.callback_query(F.data.startswith("reply_"))
async def admin_reply_start(call: CallbackQuery, state: FSMContext):
    if not await check_admin(call): return
    _, q_id, user_id = call.data.split("_")
    await state.update_data(reply_q_id=q_id, reply_user_id=int(user_id))
    await state.set_state(AdminStates.answer_to_user)
    await call.message.answer(f"Ответ для #{q_id}:")
    await call.answer()

@dp.message(AdminStates.answer_to_user)
async def admin_reply_send(message: Message, state: FSMContext):
    if not await check_admin(message): return
    data = await state.get_data()
    user_id = data['reply_user_id']
    q_id = data['reply_q_id']
    try:
        if message.photo:
            await bot.send_photo(user_id, message.photo[-1].file_id, caption=f"Ответ менеджера:\n\n{message.caption or ''}")
        elif message.document:
            await bot.send_document(user_id, message.document.file_id, caption=f"Ответ менеджера:\n\n{message.caption or ''}")
        else:
            await bot.send_message(user_id, f"Ответ менеджера:\n\n{message.text}")
        conn = sqlite3.connect('faq_bot.db')
        cur = conn.cursor()
        cur.execute("UPDATE questions SET status = 'closed' WHERE id =?", (q_id,))
        conn.commit()
        conn.close()
        await message.answer("✅ Отправлено")
        await state.clear()
    except Exception as e:
        await message.answer(f"❌ Ошибка: {e}")

@dp.callback_query(F.data.startswith("close_"))
async def admin_close_q(call: CallbackQuery):
    if not await check_admin(call): return
    q_id = int(call.data.split("_")[1])
    conn = sqlite3.connect('faq_bot.db')
    cur = conn.cursor()
    cur.execute("UPDATE questions SET status = 'closed' WHERE id =?", (q_id,))
    conn.commit()
    conn.close()
    await call.message.edit_text(f"Вопрос #{q_id} закрыт.")
    await call.answer()

@dp.callback_query(F.data == "admin_back")
async def admin_back(call: CallbackQuery):
    if not await check_admin(call): return
    await call.message.edit_text("🛠 АДМИН ПАНЕЛЬ", reply_markup=get_admin_menu())
    await call.answer()

@dp.callback_query(F.data == "admin_questions")
async def admin_questions_list(call: CallbackQuery):
    if not await check_admin(call): return
    conn = sqlite3.connect('faq_bot.db')
    cur = conn.cursor()
    cur.execute("SELECT id, user_id, question_text, contact_phone FROM questions WHERE status = 'open' ORDER BY id DESC LIMIT 10")
    rows = cur.fetchall()
    conn.close()
    if not rows:
        await call.message.answer("Открытых нет.")
    else:
        for q_id, u_id, text, phone in rows:
            builder = InlineKeyboardBuilder()
            builder.button(text="↩️ Ответить", callback_data=f"reply_{q_id}_{u_id}")
            txt = f"#{q_id} от {u_id} {f'тел {phone}' if phone else ''}: {text}"
            await call.message.answer(txt, reply_markup=builder.as_markup())
    await call.answer()

@dp.message(F.text)
async def handle_faq(message: Message):
    if message.text.startswith("/") or message.text in ["💬 Задать вопрос менеджеру", "📞 Связаться / Отправить контакт", "⬅️ Назад в меню", "📱 Отправить мой номер"]:
        return
    conn = sqlite3.connect('faq_bot.db')
    cur = conn.cursor()
    cur.execute("SELECT answer, photo_id, document_id FROM faq WHERE question =?", (message.text,))
    row = cur.fetchone()
    conn.close()
    if row:
        answer, photo_id, doc_id = row
        if photo_id: await message.answer_photo(photo=photo_id, caption=answer)
        elif doc_id: await message.answer_document(document=doc_id, caption=answer)
        else: await message.answer(answer)

async def main():
    init_db()
    print("Бот запущен. Домино-эффектов нет. Строк: 425")
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())
