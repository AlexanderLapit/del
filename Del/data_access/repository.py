# Слой данных: JSON, бэкап, восстановление.
import json, os, shutil, datetime

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(BASE, "data", "library.json")
BACKUP = os.path.join(BASE, "data", "backup.json")


class Repository:
    def __init__(self):
        os.makedirs(os.path.dirname(DATA), exist_ok=True)
        if not os.path.exists(DATA):
            self.save({"sensors": [], "readings": [], "events": []})

    def load(self):
        try:
            with open(DATA, encoding="utf-8") as f:
                d = json.load(f)
                assert "sensors" in d and "readings" in d and "events" in d
                return d
        except Exception:
            return {"sensors": [], "readings": [], "events": []}

    def save(self, data):
        # Одна резервная копия (предыдущая заменяется).
        if os.path.exists(DATA):
            shutil.copy2(DATA, BACKUP)
        tmp = DATA + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        os.replace(tmp, DATA)

    def restore(self):
        """Восстановление из бэкапа. Возвращает True/False."""
        if not os.path.exists(BACKUP):
            return False
        shutil.copy2(BACKUP, DATA)
        return True