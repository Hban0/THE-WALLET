import asyncio
import logging
from datetime import datetime

from telegram import Update
from telegram.error import TelegramError
from telegram.ext import Application, ChatJoinRequestHandler, CommandHandler, ContextTypes

from app.config import settings
from app.database.db import connect
from app.subscriptions.service import SubscriptionService

log = logging.getLogger(__name__)


def subscriptions() -> SubscriptionService:
    return SubscriptionService(settings.database_path)


def is_admin(update: Update) -> bool:
    return bool(update.effective_user and update.effective_user.id in settings.telegram_admin_ids)


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await update.effective_message.reply_text(
        "THE WALLET 😈 — Sports Intelligence\n"
        "Moteur en construction. Aucune sélection n'est publiée sans données vérifiées.\n"
        "Commandes : /status /preview /vip /renew"
    )


async def status(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    con = connect()
    try:
        row = con.execute("SELECT status, started_at FROM cycles ORDER BY id DESC LIMIT 1").fetchone()
    finally:
        con.close()
    msg = f"Dernier cycle : {row['status']}\nDébut : {row['started_at']}" if row else "Aucun cycle exécuté pour le moment."
    await update.effective_message.reply_text(msg)


async def preview(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await update.effective_message.reply_text(
        "Aucun pronostic validé disponible. Le système ne génère pas de sélections sans calendrier, statistiques et cotes vérifiables."
    )


async def vip_status(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    member_status = subscriptions().ensure_member(user.id, user.username)
    row = subscriptions().get_subscription(user.id)
    expiry = row.get("expires_at") if row else None
    await update.effective_message.reply_text(f"Abonnement VIP : {member_status}" + (f"\nExpiration : {expiry}" if expiry else ""))


async def renew(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    state = subscriptions().request_renewal(user.id)
    await update.effective_message.reply_text(
        f"Demande de renouvellement enregistrée ({state}). Le renouvellement est manuel. Contacte l'administrateur pour les modalités; aucun paiement n'est traité ni vérifié par ce bot."
    )


async def record_payment(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not is_admin(update):
        await update.effective_message.reply_text("Commande réservée aux administrateurs.")
        return
    if len(context.args) < 3:
        await update.effective_message.reply_text("Usage : /record_payment <telegram_user_id> <card|crypto> <référence>")
        return
    try:
        user_id = int(context.args[0])
        reference = " ".join(context.args[2:])
        subscriptions().record_payment(user_id, context.args[1], reference, update.effective_user.id)
    except Exception as exc:
        # SQLite uniqueness errors are reported without exposing database internals.
        log.info("Payment record rejected: %s", exc)
        await update.effective_message.reply_text("Enregistrement refusé. Vérifie l'ID, la méthode (card/crypto), la référence unique et non sensible.")
        return
    await update.effective_message.reply_text("Paiement consigné comme pending_review. Le bot ne l'a pas vérifié. Après vérification manuelle hors bot, lance /approve_payment <telegram_user_id>.")


async def approve_payment(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not is_admin(update):
        await update.effective_message.reply_text("Commande réservée aux administrateurs.")
        return
    try:
        user_id = int(context.args[0])
        expiry = subscriptions().approve_payment(user_id, update.effective_user.id)
    except (IndexError, ValueError):
        await update.effective_message.reply_text("Usage : /approve_payment <telegram_user_id> — seulement après vérification manuelle du paiement.")
        return
    await update.effective_message.reply_text(f"Accès activé manuellement pour 30 jours, jusqu'au {expiry:%Y-%m-%d %H:%M UTC}.")


async def end_vip(update: Update, context: ContextTypes.DEFAULT_TYPE, state: str) -> None:
    if not is_admin(update):
        await update.effective_message.reply_text("Commande réservée aux administrateurs.")
        return
    try:
        user_id = int(context.args[0])
        subscriptions().end_subscription(user_id, update.effective_user.id, state)
        if await revoke_member(context.application, user_id):
            subscriptions().mark_access_revoked(user_id)
        await update.effective_message.reply_text(f"Abonnement marqué {state}; la révocation Telegram est tentée et sera réessayée si Telegram échoue.")
    except (IndexError, ValueError):
        await update.effective_message.reply_text(f"Usage : /{state}_vip <telegram_user_id>")


async def cancel_vip(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await end_vip(update, context, "cancelled")


async def refund_vip(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await end_vip(update, context, "refunded")


async def list_vip(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not is_admin(update):
        await update.effective_message.reply_text("Commande réservée aux administrateurs.")
        return
    with subscriptions().connect() as con:
        rows = con.execute("SELECT telegram_user_id,status,expires_at FROM vip_subscriptions ORDER BY status,expires_at").fetchall()
    message = "\n".join(f"{r['telegram_user_id']} — {r['status']} — {r['expires_at'] or 'sans échéance'}" for r in rows) or "Aucun abonnement enregistré."
    await update.effective_message.reply_text(message[:4000])


async def join_request(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    request = update.chat_join_request
    if not request or (settings.vip_channel_id and str(request.chat.id) != settings.vip_channel_id):
        return
    service = subscriptions()
    active = service.is_active(request.from_user.id)
    if active:
        await request.approve()
        service.audit_action(request.from_user.id, "join_request_approved")
    else:
        service.ensure_member(request.from_user.id, request.from_user.username)
        await request.decline()
        service.audit_action(request.from_user.id, "join_request_declined", "no active subscription")


async def revoke_member(application: Application, user_id: int) -> bool:
    if not settings.vip_channel_id:
        return False
    chat_id = int(settings.vip_channel_id)
    try:
        await application.bot.ban_chat_member(chat_id, user_id)
        await application.bot.unban_chat_member(chat_id, user_id)
        return True
    except TelegramError:
        log.exception("Could not revoke VIP channel membership for Telegram user %s", user_id)
        return False


async def maintenance_loop(application: Application) -> None:
    service = subscriptions()
    while True:
        service.expire_due()
        for user_id in service.pending_revocations():
            if await revoke_member(application, user_id):
                service.mark_access_revoked(user_id)
        for reminder in service.due_reminders():
            user_id = reminder["telegram_user_id"]
            try:
                expiry = datetime.fromisoformat(reminder["expires_at"])
                await application.bot.send_message(user_id, f"Rappel LE WALLET VIP : votre accès expire le {expiry:%Y-%m-%d %H:%M UTC}. Le renouvellement est manuel; contactez l'administrateur. Aucun paiement n'est automatisé.")
                service.mark_reminder_sent(user_id)
            except TelegramError:
                log.info("Renewal reminder could not be delivered to user %s", user_id)
        await asyncio.sleep(3600)


def build_application() -> Application | None:
    if not settings.telegram_token:
        log.info("Telegram désactivé : TELEGRAM_BOT_TOKEN absent.")
        return None
    if not settings.vip_channel_id:
        log.warning("VIP channel join requests and revocation are disabled: VIP_CHANNEL_ID absent.")
    app = Application.builder().token(settings.telegram_token).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("status", status))
    app.add_handler(CommandHandler("preview", preview))
    app.add_handler(CommandHandler("vip", vip_status))
    app.add_handler(CommandHandler("renew", renew))
    app.add_handler(CommandHandler("record_payment", record_payment))
    app.add_handler(CommandHandler("approve_payment", approve_payment))
    app.add_handler(CommandHandler("cancel_vip", cancel_vip))
    app.add_handler(CommandHandler("refund_vip", refund_vip))
    app.add_handler(CommandHandler("vip_list", list_vip))
    app.add_handler(ChatJoinRequestHandler(join_request))
    return app
