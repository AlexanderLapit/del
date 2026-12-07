# Слой бизнес-логики: правила, гистерезис, отчёты.
# Не знает про Qt и про то, как именно хранятся данные.
from datetime import datetime

from data_access.repository import Repository

SENSOR_TYPES = ["температура", "влажность", "движение"]
EVENT_TYPES = ["ниже порога", "выше порога", "вернулось в норму"]
OUT_TYPES = ("ниже порога", "выше порога")


class AppLogic:
    def __init__(self):
        self.repo = Repository()
        self.data = self.repo.load()

    # ---------- Датчики ----------
    def sensors(self):
        return self.data["sensors"]

    def sensor_by_id(self, sid):
        return next((s for s in self.sensors() if s["id"] == sid), None)

    def add_sensor(self, name, stype, room, mn, mx):
        name = (name or "").strip()
        room = (room or "").strip()
        if not name:
            raise ValueError("Название не может быть пустым")
        if not room:
            raise ValueError("Комната не может быть пустой")
        if stype not in SENSOR_TYPES:
            raise ValueError("Неизвестный тип датчика")
        mn, mx = float(mn), float(mx)
        if mn >= mx:
            raise ValueError("Минимум должен быть меньше максимума")
        sid = max((s["id"] for s in self.sensors()), default=0) + 1
        self.data["sensors"].append({
            "id": sid, "name": name, "type": stype,
            "room": room, "min": mn, "max": mx,
        })
        self.repo.save(self.data)
        return sid

    def sensor_dependencies(self, sid):
        """Сколько показаний/событий ссылается на датчик (для предупреждения)."""
        r = sum(1 for x in self.data["readings"] if x["sensor_id"] == sid)
        e = sum(1 for x in self.data["events"] if x["sensor_id"] == sid)
        return r, e

    def delete_sensor(self, sid):
        """Удаляет датчик каскадно: показания удаляются, события помечаются orphan."""
        if not self.sensor_by_id(sid):
            raise ValueError("Датчик не найден")
        self.data["sensors"] = [s for s in self.sensors() if s["id"] != sid]
        removed_readings = {r["id"] for r in self.data["readings"] if r["sensor_id"] == sid}
        self.data["readings"] = [r for r in self.data["readings"] if r["sensor_id"] != sid]
        # События не удаляем — журнал должен остаться полным.
        for e in self.data["events"]:
            if e["sensor_id"] == sid:
                e["sensor_id"] = None
                e["orphan"] = True
                e["orphan_reason"] = "датчик удалён"
            if e.get("reading_id") in removed_readings:
                e["reading_id"] = None
                e["orphan"] = True
                e["orphan_reason"] = "показание удалено"
        self.repo.save(self.data)

    # ---------- Показания ----------
    def readings(self, sensor_id=None):
        rs = self.data["readings"]
        if sensor_id is not None:
            rs = [r for r in rs if r["sensor_id"] == sensor_id]
        return sorted(rs, key=lambda r: r["moment"])

    def add_reading(self, sensor_id, moment, value):
        if not self.sensor_by_id(sensor_id):
            raise ValueError("Датчик не существует")
        if not moment:
            raise ValueError("Момент времени обязателен")
        try:
            datetime.strptime(moment, "%Y-%m-%d %H:%M:%S")
        except ValueError:
            raise ValueError("Неверный формат даты/времени")
        value = float(value)
        for r in self.data["readings"]:
            if r["sensor_id"] == sensor_id and r["moment"] == moment:
                raise ValueError("Показание с этим моментом уже есть")
        rid = max((r["id"] for r in self.data["readings"]), default=0) + 1
        self.data["readings"].append({
            "id": rid, "sensor_id": sensor_id,
            "moment": moment, "value": value,
        })
        self._process_threshold(sensor_id, rid, moment, value)
        self.repo.save(self.data)
        return rid

    def delete_reading(self, rid):
        reading = next((r for r in self.data["readings"] if r["id"] == rid), None)
        if not reading:
            raise ValueError("Показание не найдено")
        self.data["readings"] = [r for r in self.data["readings"] if r["id"] != rid]
        # Событие не исчезает — помечаем «без исходных данных».
        for e in self.data["events"]:
            if e.get("reading_id") == rid:
                e["reading_id"] = None
                e["orphan"] = True
                e["orphan_reason"] = "показание удалено"
        self.repo.save(self.data)

    # ---------- Гистерезис ----------
    def _last_event(self, sensor_id):
        """Последнее по времени событие датчика."""
        last = None
        for e in sorted(self.data["events"], key=lambda x: x["moment"]):
            if e["sensor_id"] == sensor_id:
                last = e
        return last

    def _process_threshold(self, sensor_id, reading_id, moment, value):
        sensor = self.sensor_by_id(sensor_id)
        if not sensor:
            return
        mn, mx = sensor["min"], sensor["max"]
        out = value < mn or value > mx
        last = self._last_event(sensor_id)

        if out:
            # Пока не вернулось в норму — повторные выходы не дублируются.
            if last and last["type"] in OUT_TYPES:
                return
            etype = "ниже порога" if value < mn else "выше порога"
            self._add_event(sensor_id, reading_id, etype, moment, value)
        else:
            # Возврат фиксируем только если был зафиксированный выход.
            if last and last["type"] in OUT_TYPES:
                self._add_event(sensor_id, reading_id, "вернулось в норму", moment, value)

    def _add_event(self, sensor_id, reading_id, etype, moment, value):
        eid = max((e["id"] for e in self.data["events"]), default=0) + 1
        self.data["events"].append({
            "id": eid, "sensor_id": sensor_id, "reading_id": reading_id,
            "type": etype, "moment": moment, "value": float(value),
            "orphan": False, "orphan_reason": None,
        })

    # ---------- События / отчёты ----------
    def events(self, sensor_id=None, etype=None, d1=None, d2=None, only_orphan=None):
        es = self.data["events"]
        if sensor_id is not None:
            es = [e for e in es if e["sensor_id"] == sensor_id]
        if etype:
            es = [e for e in es if e["type"] == etype]
        if d1:
            es = [e for e in es if e["moment"][:10] >= d1]
        if d2:
            es = [e for e in es if e["moment"][:10] <= d2]
        if only_orphan is True:
            es = [e for e in es if e.get("orphan")]
        elif only_orphan is False:
            es = [e for e in es if not e.get("orphan")]
        return sorted(es, key=lambda e: e["moment"], reverse=True)

    def report_dynamics(self, sensor_id):
        """Динамика показаний по датам: {дата: [значения]}."""
        res = {}
        for r in self.readings(sensor_id):
            d = r["moment"][:10]
            res.setdefault(d, []).append(r["value"])
        return res

    def report_events_by_type(self):
        res = {}
        for e in self.data["events"]:
            res[e["type"]] = res.get(e["type"], 0) + 1
        return res

    # ---------- Восстановление (делегирование) ----------
    def has_backup(self):
        return self.repo.has_backup()

    def restore(self):
        """Восстанавливает данные из бэкапа и перечитывает их."""
        if not self.repo.restore():
            return False
        self.data = self.repo.load()
        return True