import os
import json
import re
import shutil
import tempfile
import time
import requests
from datetime import datetime, timedelta
from threading import Thread, Lock

TELEGRAM_BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "")
ADMIN_ID = int(os.environ.get("ADMIN_ID", "6608071180"))
STORAGE_CHANNEL_ID = int(os.environ.get("STORAGE_CHANNEL_ID", "-1005736911165"))

DB_FILE = os.environ.get("DB_FILE", "users_db.json")
DB_BACKUP = os.environ.get("DB_BACKUP", "users_db.backup.json")
_LAST_BACKUP_MSG_FILE = ".last_backup_id"

_DB_LOCK = Lock()
_RATE_LIMIT = {}
_BACKUP_PENDING = False
_BACKUP_LAST_CHANGE = 0.0
_BACKUP_THREAD_STARTED = False
_CORE_INITIALIZED = False


def sanitize_md(text, max_len=400):
    if not text:
        return ""
    s = str(text)
    for ch in ['*', '_', '`', '[', ']']:
        s = s.replace(ch, '')
    if len(s) > max_len:
        s = s[:max_len] + "..."
    return s


def check_rate_limit(user_id, limit=30, window=60):
    try:
        now = datetime.now().timestamp()
        arr = _RATE_LIMIT.get(user_id, [])
        arr = [t for t in arr if now - t < window]
        if len(arr) >= limit:
            return False
        arr.append(now)
        _RATE_LIMIT[user_id] = arr
        return True
    except Exception:
        return True


def _get_saved_backup_msg_id():
    try:
        if os.path.exists(_LAST_BACKUP_MSG_FILE):
            with open(_LAST_BACKUP_MSG_FILE, "r") as f:
                return int(f.read().strip())
    except Exception:
        pass
    return None


def _set_saved_backup_msg_id(msg_id):
    try:
        with open(_LAST_BACKUP_MSG_FILE, "w") as f:
            f.write(str(msg_id))
    except Exception:
        pass


def _get_pinned_backup_info():
    if not STORAGE_CHANNEL_ID or not TELEGRAM_BOT_TOKEN:
        return None, None
    try:
        r = requests.get(
            f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/getChat",
            params={"chat_id": str(STORAGE_CHANNEL_ID)},
            timeout=10
        )
        if r.status_code == 200 and r.json().get("ok"):
            pinned = (r.json().get("result", {}).get("pinned_message") or {})
            doc = pinned.get("document")
            if doc and doc.get("file_id"):
                return pinned.get("message_id"), doc.get("file_id")
    except Exception as e:
        print("getChat error:", e)
    return None, None


def _upload_backup_to_channel(file_path):
    if not STORAGE_CHANNEL_ID or not TELEGRAM_BOT_TOKEN:
        return False
    tmp_backup = None
    try:
        with _DB_LOCK:
            if not os.path.exists(file_path):
                return False
            fd, tmp_backup = tempfile.mkstemp(suffix=".json", prefix="bak_")
            os.close(fd)
            shutil.copy2(file_path, tmp_backup)

        old_msg_id, _ = _get_pinned_backup_info()
        if not old_msg_id:
            old_msg_id = _get_saved_backup_msg_id()

        url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendDocument"
        with open(tmp_backup, "rb") as f:
            files = {"document": ("users_db.json", f, "application/json")}
            data = {
                "chat_id": str(STORAGE_CHANNEL_ID),
                "caption": "🗄 بکاپ خودکار دیتابیس ربات",
                "disable_notification": True
            }
            r = requests.post(url, data=data, files=files, timeout=20)

        if r.status_code != 200 or not r.json().get("ok"):
            print("Backup upload failed:", r.text)
            return False

        msg_id = r.json().get("result", {}).get("message_id")
        if msg_id:
            requests.post(
                f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/pinChatMessage",
                data={
                    "chat_id": str(STORAGE_CHANNEL_ID),
                    "message_id": msg_id,
                    "disable_notification": True
                },
                timeout=10
            )
            if old_msg_id and old_msg_id != msg_id:
                try:
                    requests.post(
                        f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/deleteMessage",
                        data={
                            "chat_id": str(STORAGE_CHANNEL_ID),
                            "message_id": old_msg_id
                        },
                        timeout=10
                    )
                except Exception:
                    pass
            _set_saved_backup_msg_id(msg_id)
        return True
    except Exception as e:
        print("Backup error:", e)
        return False
    finally:
        if tmp_backup and os.path.exists(tmp_backup):
            try:
                os.unlink(tmp_backup)
            except Exception:
                pass


def _backup_watcher():
    global _BACKUP_PENDING, _BACKUP_LAST_CHANGE
    while True:
        try:
            if _BACKUP_PENDING and (time.time() - _BACKUP_LAST_CHANGE >= 2.0):
                ok = _upload_backup_to_channel(DB_FILE)
                if ok:
                    _BACKUP_PENDING = False
                else:
                    _BACKUP_LAST_CHANGE = time.time()
        except Exception as e:
            print("Backup watcher error:", e)
        time.sleep(1.5)


def restore_db_from_channel():
    if not STORAGE_CHANNEL_ID or not TELEGRAM_BOT_TOKEN:
        return False
    try:
        msg_id, file_id = _get_pinned_backup_info()
        if not file_id:
            print("No pinned backup document found.")
            return False

        r2 = requests.get(
            f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/getFile",
            params={"file_id": file_id},
            timeout=10
        )
        if r2.status_code != 200 or not r2.json().get("ok"):
            return False

        file_path = r2.json().get("result", {}).get("file_path")
        if not file_path:
            return False

        r3 = requests.get(
            f"https://api.telegram.org/file/bot{TELEGRAM_BOT_TOKEN}/{file_path}",
            timeout=20
        )
        if r3.status_code == 200 and r3.content:
            parsed = json.loads(r3.content.decode("utf-8"))
            if isinstance(parsed, dict):
                with _DB_LOCK:
                    with open(DB_FILE, "w", encoding="utf-8") as f:
                        json.dump(parsed, f, ensure_ascii=False, indent=4)
                    try:
                        shutil.copy2(DB_FILE, DB_BACKUP)
                    except Exception:
                        pass
                if msg_id:
                    _set_saved_backup_msg_id(msg_id)
                print("✅ DB restored from channel:", len(parsed), "users")
                return True
    except Exception as e:
        print("Restore error:", e)
    return False


def init_core():
    global _BACKUP_THREAD_STARTED, _CORE_INITIALIZED
    if _CORE_INITIALIZED:
        return
    _CORE_INITIALIZED = True

    need_restore = True
    if os.path.exists(DB_FILE):
        try:
            if os.path.getsize(DB_FILE) > 10:
                with open(DB_FILE, "r", encoding="utf-8") as f:
                    d = json.load(f)
                    if isinstance(d, dict) and len(d) > 0:
                        need_restore = False
        except Exception:
            need_restore = True

    if need_restore:
        restore_db_from_channel()

    if not _BACKUP_THREAD_STARTED:
        _BACKUP_THREAD_STARTED = True
        Thread(target=_backup_watcher, daemon=True).start()


def force_backup_now():
    if not os.path.exists(DB_FILE):
        save_db(load_db())
    return _upload_backup_to_channel(DB_FILE)


def get_core_status():
    db = load_db()
    msg_id, file_id = _get_pinned_backup_info()
    status = {
        "users": len(db),
        "channel_id": STORAGE_CHANNEL_ID,
        "channel_ok": bool(msg_id or file_id),
        "pinned_ok": bool(file_id),
        "error": None
    }
    try:
        r = requests.get(
            f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/getChat",
            params={"chat_id": str(STORAGE_CHANNEL_ID)},
            timeout=10
        )
        if r.status_code == 200 and r.json().get("ok"):
            status["channel_ok"] = True
        else:
            status["error"] = r.text[:200]
    except Exception as e:
        status["error"] = str(e)
    return status


def load_db():
    try:
        if not os.path.exists(DB_FILE):
            if os.path.exists(DB_BACKUP):
                try:
                    shutil.copy2(DB_BACKUP, DB_FILE)
                except Exception:
                    pass
            else:
                return {}
        with open(DB_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception as e:
        print("DB load error:", e)
        if os.path.exists(DB_BACKUP):
            try:
                with open(DB_BACKUP, "r", encoding="utf-8") as f:
                    return json.load(f)
            except Exception:
                pass
        return {}


def save_db(data):
    global _BACKUP_PENDING, _BACKUP_LAST_CHANGE
    with _DB_LOCK:
        try:
            if os.path.exists(DB_FILE):
                try:
                    shutil.copy2(DB_FILE, DB_BACKUP)
                except Exception:
                    pass
            fd, tmp_path = tempfile.mkstemp(suffix=".json", dir=".", prefix="db_")
            try:
                with os.fdopen(fd, "w", encoding="utf-8") as f:
                    json.dump(data, f, ensure_ascii=False, indent=4)
                    f.flush()
                    os.fsync(f.fileno())
                os.replace(tmp_path, DB_FILE)
            except Exception:
                if os.path.exists(tmp_path):
                    try:
                        os.unlink(tmp_path)
                    except Exception:
                        pass
                raise
        except Exception as e:
            print("DB save error:", e)
            return
    _BACKUP_PENDING = True
    _BACKUP_LAST_CHANGE = time.time()


def is_user_vip(user_id):
    if user_id == ADMIN_ID:
        return True
    try:
        db = load_db()
        data = db.get(str(user_id), {})
        exp = data.get("expiry_date")
        if exp:
            try:
                if datetime.now() < datetime.strptime(exp, "%Y-%m-%d %H:%M:%S"):
                    return True
            except Exception:
                pass
    except Exception:
        pass
    return False


def check_user_access(user_id, is_admin=False):
    if is_admin:
        return True, "unlimited"
    if is_user_vip(user_id):
        return True, "unlimited"
    return False, 0


def activate_user_subscription(user_id, days):
    db = load_db()
    uid = str(user_id)
    if uid not in db:
        db[uid] = {"usage": 0, "referrals": 0, "phone": None, "lang": "fa"}
    base = datetime.now()
    old = db[uid].get("expiry_date")
    if old:
        try:
            old_dt = datetime.strptime(old, "%Y-%m-%d %H:%M:%S")
            if old_dt > base:
                base = old_dt
        except Exception:
            pass
    db[uid]["expiry_date"] = (base + timedelta(days=days)).strftime("%Y-%m-%d %H:%M:%S")
    save_db(db)


def add_referral(new_user_id, inviter_id):
    db = load_db()
    n = str(new_user_id)
    i = str(inviter_id)
    if n not in db:
        db[n] = {"usage": 1, "expiry_date": None, "referrals": 0, "phone": None, "lang": "fa"}
        if i in db:
            db[i]["referrals"] = db[i].get("referrals", 0) + 1
            if db[i]["referrals"] % 3 == 0:
                activate_user_subscription(i, 7)
            save_db(db)
            return True
    return False


def get_all_users():
    return list(load_db().keys())


def save_user_phone(user_id, phone):
    db = load_db()
    uid = str(user_id)
    if uid not in db:
        db[uid] = {"usage": 1, "expiry_date": None, "referrals": 0, "lang": "fa"}
    db[uid]["phone"] = phone
    save_db(db)


def find_user_by_phone(phone):
    db = load_db()
    clean = re.sub(r'[^0-9]', '', phone)
    for uid, data in db.items():
        p = data.get("phone", "")
        if p and re.sub(r'[^0-9]', '', p) == clean:
            return uid
    return None


def get_lang(user_id):
    return load_db().get(str(user_id), {}).get("lang", "fa")


def set_lang(user_id, lang):
    if lang not in ["fa", "en", "ar"]:
        return
    db = load_db()
    uid = str(user_id)
    if uid not in db:
        db[uid] = {"usage": 1, "expiry_date": None, "referrals": 0, "phone": None}
    db[uid]["lang"] = lang
    save_db(db)
