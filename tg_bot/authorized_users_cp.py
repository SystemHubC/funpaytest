from __future__ import annotations
import json
import os
import logging
from datetime import datetime
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from cardinal import Cardinal

from tg_bot import keyboards as kb, CBT
from telebot.types import CallbackQuery, Message
from locales.localizer import Localizer

logger = logging.getLogger("TGBot")
localizer = Localizer()
_ = localizer.translate

def init_authorized_users_cp(crd: Cardinal, *args):
    tg = crd.telegram
    bot = tg.bot
    JSON_PATH = "storage/cache/auth_users_perms.json"
    LOG_PATH = "storage/cache/users_actions.log"
    DEFAULT_CFG_PATH = "configs/_main.cfg"

    # --- ФУНКЦИЯ ЛОГИРОВАНИЯ ---
    def log_action(admin_id: int, action_text: str):
        now = datetime.now().strftime("%d.%m %H:%M:%S")
        try:
            if not os.path.exists("storage/cache"): os.makedirs("storage/cache", exist_ok=True)
            with open(LOG_PATH, "a", encoding="utf-8") as f:
                f.write(f"[{now}] ID:{admin_id} -> {action_text}\n")
        except Exception as e:
            logger.error(f"Ошибка записи лога действий: {e}")

    def load_all():
        if os.path.exists(JSON_PATH):
            try:
                with open(JSON_PATH, "r", encoding="utf-8") as f:
                    data = json.load(f)
                    tg.authorized_users = {int(k): v for k, v in data.items()}
            except Exception as e:
                logger.error(f"Ошибка загрузки JSON: {e}")

    load_all()

    def save_all():
        try:
            with open(JSON_PATH, "w", encoding="utf-8") as f:
                json.dump(tg.authorized_users, f, ensure_ascii=False, indent=4)
            u_ids = [str(uid) for uid in tg.authorized_users.keys()]
            crd.MAIN_CFG["Telegram"]["authorizedUsers"] = ", ".join(u_ids)
            crd.save_config(crd.MAIN_CFG, DEFAULT_CFG_PATH)
        except Exception as e:
            logger.error(f"Ошибка сохранения: {e}")

    def is_owner(uid: int) -> bool:
        try:
            return int(uid) == crd.MAIN_CFG["Telegram"].getint("ownerId")
        except:
            return False

    # --- КОМАНДА /logs_users ---
    @bot.message_handler(commands=["logs_users"])
    def send_user_logs(m: Message):
        if not is_owner(m.from_user.id):
            return bot.reply_to(m, "❌ Команда доступна только Владельцу.")
        
        if not os.path.exists(LOG_PATH):
            return bot.send_message(m.chat.id, "📝 Логи пока пусты.")
        
        with open(LOG_PATH, "r", encoding="utf-8") as f:
            lines = f.readlines()
            last_logs = "".join(lines[-15:]) # Берем последние 15 строк
        
        bot.send_message(m.chat.id, f"📋 <b>Последние действия:</b>\n\n<code>{last_logs}</code>", parse_mode="HTML")

    def add_user_proc(m: Message):
        admin_id = m.from_user.id
        if not m.text or not m.text.isdigit():
            return bot.send_message(m.chat.id, "❌ Введите числовой ID.")
            
        new_id = int(m.text)
        tg.authorized_users[new_id] = {
            "id": new_id, "pinned": False, "blocked": False, "can_add": False, "can_edit": False
        }
        save_all()
        log_action(admin_id, f"ДОБАВИЛ пользователя {new_id}")
        
        admin_link = f"<a href='tg://user?id={m.from_user.id}'>{m.from_user.first_name}</a>"
        notify_text = (
            f"🔓 <b>Доступ к ПУ предоставлен!</b>\n\n"
            f"🔑 Вам предоставили доступ к <b>FunPay Cardinal</b> благодаря пользователю {admin_link}\n\n"
            f"🔕 Учти, что сейчас я <b><u>не отправляю никакие уведомления в этот чат</u></b>\n"
            f"🔔 Ты можешь настроить уведомления для <b><u>этого чата</u></b> в меню настроек\n"
            f"⚙️ Чтобы открыть меню настроек <i>FunPay Cardinal</i>, используйте команду /start."
        )
        try:
            bot.send_message(new_id, notify_text, parse_mode="HTML")
            bot.send_message(m.chat.id, f"✅ Пользователь {new_id} добавлен.")
        except:
            bot.send_message(m.chat.id, f"✅ Добавлен (не смог написать первым).")

    def transfer_final(m: Message, new_id: int):
        if m.text == crd.MAIN_CFG["Telegram"]["password"]:
            old_owner = crd.MAIN_CFG["Telegram"].getint("ownerId")
            crd.MAIN_CFG["Telegram"]["ownerId"] = str(new_id)
            save_all()
            log_action(old_owner, f"ПЕРЕДАЛ ПРАВА ВЛАДЕЛЬЦА пользователю {new_id}")
            bot.send_message(m.chat.id, f"👑 Владелец изменен на {new_id}")
        else:
            bot.send_message(m.chat.id, "❌ Неверный пароль.")

    # --- MIDDLEWARE С ЛОГИРОВАНИЕМ НАРУШЕНИЙ ---
    old_process = bot.process_new_updates
    def hooked_process(updates):
        for upd in updates:
            u_id, cb_data = None, None
            if upd.message: u_id = upd.message.from_user.id
            elif upd.callback_query:
                u_id = upd.callback_query.from_user.id
                cb_data = str(upd.callback_query.data)

            if u_id and not is_owner(u_id):
                u_data = tg.authorized_users.get(u_id, {})
                if cb_data and not u_data.get("can_edit"):
                    if any(cb_data.startswith(r) for r in ["switch:", "edit_", "del_", "toggle_"]) and "au_set" not in cb_data:
                        log_action(u_id, f"ПОПЫТКА ИЗМЕНЕНИЯ БЕЗ ПРАВ: {cb_data}")
                        continue
        old_process(updates)
    bot.process_new_updates = hooked_process

    # Хэндлеры для кнопок
    tg.cbq_handler(lambda c: bot.edit_message_text(_("desc_au"), c.message.chat.id, c.message.id, reply_markup=kb.authorized_users(crd, int(c.data.split(":")[1]) if ":" in c.data else 0)), lambda c: c.data.startswith(str(CBT.AUTHORIZED_USERS)))
    
    def handle_add_click(c: CallbackQuery):
        u_id = c.from_user.id
        if not is_owner(u_id) and not tg.authorized_users.get(u_id, {}).get("can_add"):
            log_action(u_id, "Нажал 'Добавить', но не имеет прав")
            return bot.answer_callback_query(c.id, "❌ Нет прав!", show_alert=True)
        bot.register_next_step_handler(bot.send_message(c.message.chat.id, "👤 Введите ID:"), add_user_proc)

    tg.cbq_handler(handle_add_click, lambda c: c.data == "au_add_start")
    
    def toggle_handler(c: CallbackQuery):
        params = c.data.split(":")
        target_id, perm, offset = int(params[1]), params[2], int(params[3])
        if c.from_user.id == target_id and not is_owner(c.from_user.id):
            return bot.answer_callback_query(c.id, "❌ Нельзя себе!", show_alert=True)
        
        u_data = tg.authorized_users.get(target_id, {"id": target_id})
        new_val = not u_data.get(perm, False)
        u_data[perm] = new_val
        save_all()
        log_action(c.from_user.id, f"ИЗМЕНИЛ ПРАВО {perm} у {target_id} на {new_val}")
        bot.edit_message_reply_markup(c.message.chat.id, c.message.id, reply_markup=kb.authorized_user_settings(crd, target_id, offset, True))

    tg.cbq_handler(toggle_handler, lambda c: c.data.startswith("au_toggle:"))
    
    tg.cbq_handler(lambda c: (log_action(c.from_user.id, f"УДАЛИЛ пользователя {c.data.split(':')[1]}"), tg.authorized_users.pop(int(c.data.split(":")[1]), None), save_all(), bot.edit_message_text(_("desc_au"), c.message.chat.id, c.message.id, reply_markup=kb.authorized_users(crd, int(c.data.split(":")[2])))) if c.from_user.id != int(c.data.split(":")[1]) else None, lambda c: c.data.startswith("au_del:"))

    # Передача владельца
    tg.cbq_handler(lambda c: bot.register_next_step_handler(bot.send_message(c.message.chat.id, "🔐 Пароль:"), lambda m: transfer_final(m, int(c.data.split(":")[1]))), lambda c: c.data.startswith("au_transfer_ask:"))
    
    tg.cbq_handler(lambda c: bot.edit_message_text(_("au_user_settings", f"ID: {c.data.split(':')[1]}"), c.message.chat.id, c.message.id, reply_markup=kb.authorized_user_settings(crd, int(c.data.split(":")[1]), int(c.data.split(":")[2]), True), parse_mode="HTML"), lambda c: c.data.startswith("au_set:"))

BIND_TO_PRE_INIT = [init_authorized_users_cp]