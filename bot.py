import os
import sqlite3
import logging
from datetime import datetime, timedelta

import dateparser
from dotenv import load_dotenv

from telegram import Update, ReplyKeyboardMarkup
from telegram.ext import (
    Application,
    CommandHandler,
    MessageHandler,
    ConversationHandler,
    ContextTypes,
    filters,
)

# ============================================================
# CONFIGURATION
# ============================================================

load_dotenv()

BOT_TOKEN = os.getenv("BOT_TOKEN")

if not BOT_TOKEN:
    raise ValueError("BOT_TOKEN is missing from .env file")

DATABASE = "appointments.db"

# Conversation states
APPOINTMENT_TEXT, REMINDER_TIME = range(2)

# Morning schedule time
MORNING_HOUR = 7
MORNING_MINUTE = 0

logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO,
)

logger = logging.getLogger(__name__)
MAIN_KEYBOARD = [
    ["➕ Add Appointment", "📅 Today's Schedule"],
    ["📋 All Appointments", "🗑️ Delete Appointment"],
    ["❓ Help", "❌ Cancel"],
]

MAIN_KEYBOARD_MARKUP = ReplyKeyboardMarkup(
    MAIN_KEYBOARD,
    resize_keyboard=True,
    is_persistent=True
)

# ============================================================
# DATABASE
# ============================================================

def init_database():
    conn = sqlite3.connect(DATABASE)

    cursor = conn.cursor()

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS appointments (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            chat_id INTEGER NOT NULL,
            appointment TEXT NOT NULL,
            appointment_time TEXT NOT NULL,
            reminder_time TEXT NOT NULL,
            reminder_sent INTEGER DEFAULT 0
        )
    """)

    conn.commit()
    conn.close()


def add_appointment(
    user_id,
    chat_id,
    appointment,
    appointment_time,
    reminder_time
):
    conn = sqlite3.connect(DATABASE)

    cursor = conn.cursor()

    cursor.execute("""
        INSERT INTO appointments
        (
            user_id,
            chat_id,
            appointment,
            appointment_time,
            reminder_time,
            reminder_sent
        )
        VALUES (?, ?, ?, ?, ?, 0)
    """, (
        user_id,
        chat_id,
        appointment,
        appointment_time,
        reminder_time
    ))

    appointment_id = cursor.lastrowid

    conn.commit()
    conn.close()

    return appointment_id


def get_today_appointments(user_id):
    today = datetime.now().strftime("%Y-%m-%d")

    conn = sqlite3.connect(DATABASE)

    cursor = conn.cursor()

    cursor.execute("""
        SELECT id, appointment, appointment_time, reminder_time
        FROM appointments
        WHERE user_id = ?
        AND appointment_time LIKE ?
        ORDER BY appointment_time
    """, (
        user_id,
        today + "%"
    ))

    appointments = cursor.fetchall()

    conn.close()

    return appointments


def get_all_appointments(user_id):
    conn = sqlite3.connect(DATABASE)

    cursor = conn.cursor()

    cursor.execute("""
        SELECT id, appointment, appointment_time, reminder_time
        FROM appointments
        WHERE user_id = ?
        ORDER BY appointment_time
    """, (user_id,))

    appointments = cursor.fetchall()

    conn.close()

    return appointments


def get_appointment(appointment_id, user_id):
    conn = sqlite3.connect(DATABASE)

    cursor = conn.cursor()

    cursor.execute("""
        SELECT id, appointment, appointment_time, reminder_time
        FROM appointments
        WHERE id = ?
        AND user_id = ?
    """, (
        appointment_id,
        user_id
    ))

    appointment = cursor.fetchone()

    conn.close()

    return appointment


def delete_appointment(appointment_id, user_id):
    conn = sqlite3.connect(DATABASE)

    cursor = conn.cursor()

    cursor.execute("""
        DELETE FROM appointments
        WHERE id = ?
        AND user_id = ?
    """, (
        appointment_id,
        user_id
    ))

    deleted = cursor.rowcount

    conn.commit()
    conn.close()

    return deleted > 0


# ============================================================
# DATE PARSING
# ============================================================

def parse_date_time(text):
    """
    Convert natural language such as:

    tomorrow at 3 PM
    today at 10 AM
    August 20 at 5 PM

    into a datetime.
    """

    settings = {
        "PREFER_DATES_FROM": "future",
        "RETURN_AS_TIMEZONE_AWARE": False,
    }

    parsed = dateparser.parse(text, settings=settings)

    return parsed


# ============================================================
# /START
# ============================================================

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):

    message = (
        "👋 Welcome to your Appointment Reminder Bot!\n\n"

        "I can help you manage your appointments and reminders.\n\n"

        "📌 To add an appointment:\n"
        "Just send me something like:\n\n"

        "👉 Doctor appointment tomorrow at 3 PM\n\n"

        "I will then ask when you want to be reminded.\n\n"

        "Commands:\n"
        "📅 /schedule - Today's schedule\n"
        "📋 /all - All appointments\n"
        "🗑️ /delete ID - Delete appointment\n"
        "❌ /cancel - Cancel current operation\n"
        "ℹ️ /help - Show help"
    )

    await update.message.reply_text(
    message,
    reply_markup=MAIN_KEYBOARD_MARKUP
)



# ============================================================
# /HELP
# ============================================================

async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE):

    message = (
        "🤖 Appointment Reminder Bot\n\n"

        "To create an appointment, simply send me a message.\n\n"

        "Example:\n"
        "📌 Meeting with John tomorrow at 3 PM\n\n"

        "I'll ask you when you want the reminder.\n\n"

        "Commands:\n\n"
        "/schedule - Show today's appointments\n"
        "/all - Show all appointments\n"
        "/delete ID - Delete an appointment\n"
        "/cancel - Cancel current appointment\n"
        "/help - Show this help"
    )

    await update.message.reply_text(message)


# ============================================================
# START ADDING APPOINTMENT
# ============================================================

async def appointment_text(update: Update, context: ContextTypes.DEFAULT_TYPE):

    text = update.message.text.strip()

    if not text:
        await update.message.reply_text(
            "❌ Please enter an appointment."
        )
        return APPOINTMENT_TEXT

    # Try to detect date/time
    parsed = parse_date_time(text)

    if parsed is None:
        await update.message.reply_text(
            "⚠️ I couldn't understand the appointment date/time.\n\n"
            "Try something like:\n"
            "Meeting tomorrow at 3 PM"
        )

        return APPOINTMENT_TEXT

    # Save temporary appointment data
    context.user_data["appointment_text"] = text
    context.user_data["appointment_datetime"] = parsed

    formatted = parsed.strftime("%A, %B %d at %I:%M %p")

    await update.message.reply_text(
        f"📅 Appointment detected:\n\n"
        f"📝 {text}\n"
        f"🕐 {formatted}\n\n"
        f"⏰ What time should I remind you?\n\n"
        f"Example:\n"
        f"2 PM\n"
        f"30 minutes before\n"
        f"1 hour before"
    )

    return REMINDER_TIME


# ============================================================
# REMINDER TIME
# ============================================================

async def reminder_time(update: Update, context: ContextTypes.DEFAULT_TYPE):

    text = update.message.text.strip()

    appointment_text_value = context.user_data.get(
        "appointment_text"
    )

    appointment_datetime = context.user_data.get(
        "appointment_datetime"
    )

    if not appointment_text_value or not appointment_datetime:

        await update.message.reply_text(
            "❌ Something went wrong. Please start again."
        )

        return ConversationHandler.END

    # Parse reminder time
    reminder_datetime = None

    # Example: "30 minutes before"
    lower_text = text.lower()

    if "minute" in lower_text and "before" in lower_text:

        try:
            number = int(
                lower_text.split("minute")[0].strip()
            )

            reminder_datetime = (
                appointment_datetime -
                timedelta(minutes=number)
            )

        except ValueError:
            pass

    elif "hour" in lower_text and "before" in lower_text:

        try:
            number = int(
                lower_text.split("hour")[0].strip()
            )

            reminder_datetime = (
                appointment_datetime -
                timedelta(hours=number)
            )

        except ValueError:
            pass

    else:

        # Try normal date/time
        reminder_datetime = parse_date_time(text)

        if reminder_datetime:

            # If only a time was provided, use appointment date
            if (
                reminder_datetime.date()
                != appointment_datetime.date()
            ):
                reminder_datetime = reminder_datetime.replace(
                    year=appointment_datetime.year,
                    month=appointment_datetime.month,
                    day=appointment_datetime.day
                )

    if reminder_datetime is None:

        await update.message.reply_text(
            "❌ I couldn't understand that reminder time.\n\n"
            "Try:\n"
            "2 PM\n"
            "30 minutes before\n"
            "1 hour before"
        )

        return REMINDER_TIME

    # Don't allow reminder after appointment
    if reminder_datetime >= appointment_datetime:

        await update.message.reply_text(
            "❌ The reminder must be before the appointment."
        )

        return REMINDER_TIME

    # Don't allow reminder in the past
    if reminder_datetime <= datetime.now():

        await update.message.reply_text(
            "❌ That reminder time has already passed.\n\n"
            "Please choose a future reminder time."
        )

        return REMINDER_TIME

    # Save appointment
    appointment_id = add_appointment(
        user_id=update.effective_user.id,
        chat_id=update.effective_chat.id,
        appointment=appointment_text_value,
        appointment_time=appointment_datetime.strftime(
            "%Y-%m-%d %H:%M:%S"
        ),
        reminder_time=reminder_datetime.strftime(
            "%Y-%m-%d %H:%M:%S"
        )
    )

    # Schedule reminder
    context.job_queue.run_once(
        send_reminder,
        when=reminder_datetime,
        data={
            "chat_id": update.effective_chat.id,
            "appointment_id": appointment_id,
            "appointment": appointment_text_value,
            "appointment_time": appointment_datetime
        },
        name=f"reminder_{appointment_id}"
    )

    formatted_appointment = appointment_datetime.strftime(
        "%A, %B %d at %I:%M %p"
    )

    formatted_reminder = reminder_datetime.strftime(
        "%A, %B %d at %I:%M %p"
    )

    await update.message.reply_text(
        f"✅ Appointment saved!\n\n"
        f"📝 {appointment_text_value}\n\n"
        f"📅 Appointment:\n"
        f"{formatted_appointment}\n\n"
        f"🔔 Reminder:\n"
        f"{formatted_reminder}\n\n"
        f"🆔 Appointment ID: {appointment_id}\n\n"
        f"Use /schedule to see today's schedule."
    )

    # Clear temporary data
    context.user_data.clear()

    return ConversationHandler.END


# ============================================================
# SEND REMINDER
# ============================================================

async def send_reminder(context: ContextTypes.DEFAULT_TYPE):

    job_data = context.job.data

    chat_id = job_data["chat_id"]
    appointment = job_data["appointment"]
    appointment_time = job_data["appointment_time"]

    formatted_time = appointment_time.strftime(
        "%A, %B %d at %I:%M %p"
    )

    await context.bot.send_message(
        chat_id=chat_id,
        text=(
            "🔔 REMINDER\n\n"
            f"📝 {appointment}\n\n"
            f"📅 Scheduled for:\n"
            f"{formatted_time}\n\n"
            "Don't forget! ⏰"
        )
    )


# ============================================================
# /SCHEDULE
# ============================================================

async def schedule_command(update: Update, context: ContextTypes.DEFAULT_TYPE):

    user_id = update.effective_user.id

    appointments = get_today_appointments(user_id)

    if not appointments:

        await update.message.reply_text(
            "📅 You have no appointments scheduled for today."
        )

        return

    today = datetime.now().strftime("%A, %B %d")

    message = f"📅 Your schedule for {today}\n\n"

    for appointment in appointments:

        appointment_id = appointment[0]
        appointment_text_value = appointment[1]
        appointment_time = appointment[2]
        reminder_time_value = appointment[3]

        dt = datetime.strptime(
            appointment_time,
            "%Y-%m-%d %H:%M:%S"
        )

        reminder_dt = datetime.strptime(
            reminder_time_value,
            "%Y-%m-%d %H:%M:%S"
        )

        message += (
            f"🆔 {appointment_id}\n"
            f"🕐 {dt.strftime('%I:%M %p')}\n"
            f"📝 {appointment_text_value}\n"
            f"🔔 Reminder: {reminder_dt.strftime('%I:%M %p')}\n\n"
        )

    await update.message.reply_text(message)


# ============================================================
# /ALL
# ============================================================

async def all_command(update: Update, context: ContextTypes.DEFAULT_TYPE):

    user_id = update.effective_user.id

    appointments = get_all_appointments(user_id)

    if not appointments:

        await update.message.reply_text(
            "📋 You don't have any appointments."
        )

        return

    message = "📋 ALL YOUR APPOINTMENTS\n\n"

    for appointment in appointments:

        appointment_id = appointment[0]
        appointment_text_value = appointment[1]
        appointment_time = appointment[2]

        dt = datetime.strptime(
            appointment_time,
            "%Y-%m-%d %H:%M:%S"
        )

        message += (
            f"🆔 {appointment_id}\n"
            f"📅 {dt.strftime('%A, %B %d %Y')}\n"
            f"🕐 {dt.strftime('%I:%M %p')}\n"
            f"📝 {appointment_text_value}\n\n"
        )

    await update.message.reply_text(message)


# ============================================================
# /DELETE
# ============================================================

async def delete_command(update: Update, context: ContextTypes.DEFAULT_TYPE):

    if not context.args:

        await update.message.reply_text(
            "❌ Please provide the appointment ID.\n\n"
            "Example:\n"
            "/delete 3"
        )

        return

    try:
        appointment_id = int(context.args[0])

    except ValueError:

        await update.message.reply_text(
            "❌ Appointment ID must be a number."
        )

        return

    user_id = update.effective_user.id

    appointment = get_appointment(
        appointment_id,
        user_id
    )

    if not appointment:

        await update.message.reply_text(
            "❌ Appointment not found."
        )

        return

    deleted = delete_appointment(
        appointment_id,
        user_id
    )

    if deleted:

        # Remove scheduled reminder job
        jobs = context.job_queue.get_jobs_by_name(
            f"reminder_{appointment_id}"
        )

        for job in jobs:
            job.schedule_removal()

        await update.message.reply_text(
            f"🗑️ Appointment {appointment_id} deleted successfully."
        )

    else:

        await update.message.reply_text(
            "❌ Could not delete appointment."
        )


# ============================================================
# /CANCEL
# ============================================================

async def cancel(update: Update, context: ContextTypes.DEFAULT_TYPE):

    context.user_data.clear()

    await update.message.reply_text(
        "❌ Appointment creation cancelled."
    )

    return ConversationHandler.END
async def add_appointment_button(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE
):
    await update.message.reply_text(
        "📝 Send me your appointment.\n\n"
        "For example:\n"
        "Doctor appointment tomorrow at 3 PM"
    )

    return APPOINTMENT_TEXT


async def today_button(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE
):
    await schedule_command(update, context)


async def all_button(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE
):
    await all_command(update, context)


async def delete_button(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE
):
    await update.message.reply_text(
        "🗑️ To delete an appointment, send its ID.\n\n"
        "Example:\n"
        "/delete 3"
    )


async def help_button(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE
):
    await help_command(update, context)


async def cancel_button(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE
):
    await cancel(update, context)


# ============================================================
# MORNING SCHEDULE
# ============================================================

async def send_morning_schedule(context: ContextTypes.DEFAULT_TYPE):

    # Get all users who have appointments today
    today = datetime.now().strftime("%Y-%m-%d")

    conn = sqlite3.connect(DATABASE)

    cursor = conn.cursor()

    cursor.execute("""
        SELECT DISTINCT user_id, chat_id
        FROM appointments
        WHERE appointment_time LIKE ?
    """, (
        today + "%",
    ))

    users = cursor.fetchall()

    conn.close()

    for user_id, chat_id in users:

        appointments = get_today_appointments(user_id)

        if not appointments:
            continue

        message = (
            "🌅 GOOD MORNING!\n\n"
            "📅 Here is your schedule for today:\n\n"
        )

        for appointment in appointments:

            appointment_id = appointment[0]
            appointment_text_value = appointment[1]
            appointment_time = appointment[2]

            dt = datetime.strptime(
                appointment_time,
                "%Y-%m-%d %H:%M:%S"
            )

            message += (
                f"🕐 {dt.strftime('%I:%M %p')}\n"
                f"📝 {appointment_text_value}\n"
                f"🆔 {appointment_id}\n\n"
            )

        try:

            await context.bot.send_message(
                chat_id=chat_id,
                text=message
            )

        except Exception as e:

            logger.error(
                f"Could not send morning schedule: {e}"
            )


# ============================================================
# MAIN
# ============================================================

def main():

    # Create database
    init_database()

    # Create Telegram application
    application = (
        Application.builder()
        .token("8785849067:AAG7hIp9gffKBvNpJ21UGcpa_otbtfIj2Io")
        .build()
    )

    # Appointment conversation
    conversation_handler = ConversationHandler(
        entry_points=[
            MessageHandler(
                filters.TEXT & ~filters.COMMAND,
                appointment_text
            )
        ],

        states={

            APPOINTMENT_TEXT: [
                MessageHandler(
                    filters.TEXT & ~filters.COMMAND,
                    appointment_text
                )
            ],

            REMINDER_TIME: [
                MessageHandler(
                    filters.TEXT & ~filters.COMMAND,
                    reminder_time
                )
            ],

        },

        fallbacks=[
            CommandHandler(
                "cancel",
                cancel
            )
        ],
    )

    # Commands
    application.add_handler(
        CommandHandler("start", start)
    )

    application.add_handler(
        CommandHandler("help", help_command)
    )

    application.add_handler(
        CommandHandler("schedule", schedule_command)
    )

    application.add_handler(
        CommandHandler("all", all_command)
    )

    application.add_handler(
        CommandHandler("delete", delete_command)
    )
    application.add_handler(
    MessageHandler(
        filters.Regex("^➕ Add Appointment$"),
        add_appointment_button
    )
)

application.add_handler(
    MessageHandler(
        filters.Regex("^📅 Today's Schedule$"),
        today_button
    )
)

application.add_handler(
    MessageHandler(
        filters.Regex("^📋 All Appointments$"),
        all_button
    )
)

application.add_handler(
    MessageHandler(
        filters.Regex("^🗑️ Delete Appointment$"),
        delete_button
    )
)

application.add_handler(
    MessageHandler(
        filters.Regex("^❓ Help$"),
        help_button
    )
)

application.add_handler(
    MessageHandler(
        filters.Regex("^❌ Cancel$"),
        cancel_button
    )
)

    # Conversation
application.add_handler(
        conversation_handler
    )

    # Morning schedule
application.job_queue.run_daily(
        send_morning_schedule,
        time=datetime.strptime(
            f"{MORNING_HOUR}:{MORNING_MINUTE}",
            "%H:%M"
        ).time()
    )

     print("🤖 Bot is running...")

    # Start bot
    application.run_polling(
        allowed_updates=Update.ALL_TYPES
    )


# ============================================================
# RUN
# ============================================================

if __name__ == "__main__":
    main()