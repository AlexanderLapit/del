# Слой представления: окно, диалоги, связка с логикой.
# Не работает с файлами напрямую — только через AppLogic.
import csv
import os
import sys
import traceback

from PyQt6 import QtWidgets, uic
from PyQt6.QtCore import QDate, QDateTime

from logic.app_logic import AppLogic, EVENT_TYPES, SENSOR_TYPES

BASE = os.path.dirname(os.path.abspath(__file__))


class MainWindow(QtWidgets.QMainWindow):
    def __init__(self):
        super().__init__()
        uic.loadUi(os.path.join(BASE, "ui", "MainWindow.ui"), self)
        qss = os.path.join(BASE, "styles.qss")
        if os.path.exists(qss):
            with open(qss, encoding="utf-8") as f:
                self.setStyleSheet(f.read())

        self.logic = AppLogic()

        # ---- Таблицы: явно задаём колонки и заголовки ----
        self.tableSensors.setColumnCount(6)
        self.tableSensors.setHorizontalHeaderLabels(
            ["ID", "Название", "Тип", "Комната", "Мин", "Макс"])
        self.tableReadings.setColumnCount(4)
        self.tableReadings.setHorizontalHeaderLabels(
            ["ID", "Датчик", "Момент", "Значение"])
        self.tableEvents.setColumnCount(6)
        self.tableEvents.setHorizontalHeaderLabels(
            ["ID", "Датчик", "Тип", "Момент", "Значение", "Данные"])

        for t in (self.tableSensors, self.tableReadings, self.tableEvents):
            t.horizontalHeader().setSectionResizeMode(
                QtWidgets.QHeaderView.ResizeMode.Stretch)
            t.setEditTriggers(QtWidgets.QAbstractItemView.EditTrigger.NoEditTriggers)
            t.setSelectionBehavior(
                QtWidgets.QAbstractItemView.SelectionBehavior.SelectRows)
            t.setSelectionMode(
                QtWidgets.QAbstractItemView.SelectionMode.SingleSelection)

        # Фиксированный размер окна (ТЗ п. 3.3).
        self.setFixedSize(1000, 720)

        # Типы событий: пустой = «все».
        self.comboEventFilter.addItems([""] + EVENT_TYPES)

        # Даты по умолчанию для фильтра событий — весь диапазон.
        for de in (self.dateEventFrom, self.dateEventTo):
            de.setDisplayFormat("yyyy-MM-dd")
            de.setCalendarPopup(True)
        self.dateEventFrom.setDate(QDate(2000, 1, 1))
        self.dateEventTo.setDate(QDate.currentDate())

        # Сигналы.
        self.btnSensorAdd.clicked.connect(self.add_sensor)
        self.btnSensorDelete.clicked.connect(self.delete_sensor)
        self.btnReadingAdd.clicked.connect(self.add_reading)
        self.btnReadingDelete.clicked.connect(self.delete_reading)
        self.btnReportDynamics.clicked.connect(self.report_dynamics)
        self.btnReportEvents.clicked.connect(self.report_events)
        self.btnEventReset.clicked.connect(self.reset_event_filters)
        self.lineEditSensorSearch.textChanged.connect(self.refresh_sensors)
        self.comboReadingSensor.currentIndexChanged.connect(self.refresh_readings)
        self.comboEventSensor.currentIndexChanged.connect(self.refresh_events)
        self.comboEventFilter.currentIndexChanged.connect(self.refresh_events)
        self.dateEventFrom.dateChanged.connect(self.refresh_events)
        self.dateEventTo.dateChanged.connect(self.refresh_events)
        self.actionExportReadings.triggered.connect(self.export_readings)
        self.actionExportEvents.triggered.connect(self.export_events)
        self.actionRestore.triggered.connect(self.restore)

        self.refresh_all()

    # ---------- вспомогательное ----------
    def _fill_sensor_combo(self, combo, with_all=False):
        """Заполняет комбо датчиками, сохраняя текущий выбор по id."""
        prev = combo.currentData()
        combo.blockSignals(True)
        combo.clear()
        if with_all:
            combo.addItem("— все —", None)
        for s in self.logic.sensors():
            combo.addItem(f"{s['id']}: {s['name']}", s["id"])
        if prev is not None:
            idx = combo.findData(prev)
            if idx >= 0:
                combo.setCurrentIndex(idx)
        combo.blockSignals(False)

    def _msg(self, text, icon=QtWidgets.QMessageBox.Icon.Information):
        box = QtWidgets.QMessageBox(self)
        box.setIcon(icon)
        box.setWindowTitle("Умный дом")
        box.setText(text)
        box.exec()

    @staticmethod
    def _num(v):
        """Безопасное форматирование числа."""
        try:
            return f"{float(v):.2f}"
        except (TypeError, ValueError):
            return str(v)

    # ---------- Датчики ----------
    def refresh_sensors(self):
        q = self.lineEditSensorSearch.text().lower()
        sensors = self.logic.sensors()
        self.tableSensors.setRowCount(0)
        for s in sensors:
            if q and q not in s["name"].lower() and q not in s["room"].lower():
                continue
            row = self.tableSensors.rowCount()
            self.tableSensors.insertRow(row)
            vals = [
                s["id"], s["name"], s["type"], s["room"],
                self._num(s["min"]), self._num(s["max"]),
            ]
            for c, v in enumerate(vals):
                self.tableSensors.setItem(
                    row, c, QtWidgets.QTableWidgetItem(str(v)))
        print(f"[refresh_sensors] датчиков={len(sensors)}, "
              f"строк={self.tableSensors.rowCount()}, фильтр={q!r}")

    def add_sensor(self):
        try:
            dlg = QtWidgets.QDialog()
            uic.loadUi(os.path.join(BASE, "ui", "SensorDialog.ui"), dlg)

            required = {
                "lineEditName": dlg.lineEditName,
                "comboType": dlg.comboType,
                "lineEditRoom": dlg.lineEditRoom,
                "spinMin": dlg.spinMin,
                "spinMax": dlg.spinMax,
                "btnSave": dlg.btnSave,
                "btnCancel": dlg.btnCancel,
            }
            missing = [name for name, w in required.items() if w is None]
            if missing:
                self._msg("Ошибка UI: не найдены виджеты: " + ", ".join(missing),
                          QtWidgets.QMessageBox.Icon.Critical)
                return

            dlg.comboType.addItems(SENSOR_TYPES)
            dlg.spinMin.setRange(-1000, 1000)
            dlg.spinMax.setRange(-1000, 1000)
            dlg.spinMin.setDecimals(2)
            dlg.spinMax.setDecimals(2)

            dlg.btnSave.clicked.connect(lambda: dlg.accept())
            dlg.btnCancel.clicked.connect(lambda: dlg.reject())

            if dlg.exec() != QtWidgets.QDialog.DialogCode.Accepted:
                return

            try:
                self.logic.add_sensor(
                    dlg.lineEditName.text(),
                    dlg.comboType.currentText(),
                    dlg.lineEditRoom.text(),
                    dlg.spinMin.value(),
                    dlg.spinMax.value(),
                )
            except ValueError as e:
                self._msg(str(e), QtWidgets.QMessageBox.Icon.Warning)
                return

            self.refresh_all()
        except Exception:
            traceback.print_exc()
            self._msg("Ошибка при добавлении датчика. Подробности в консоли.",
                      QtWidgets.QMessageBox.Icon.Critical)

    def delete_sensor(self):
        r = self.tableSensors.currentRow()
        if r < 0:
            self._msg("Выберите датчик", QtWidgets.QMessageBox.Icon.Warning)
            return
        sid = int(self.tableSensors.item(r, 0).text())
        sensor = self.logic.sensor_by_id(sid)
        if sensor is None:
            self._msg("Датчик не найден", QtWidgets.QMessageBox.Icon.Warning)
            return
        n_read, n_ev = self.logic.sensor_dependencies(sid)
        msg = (f"Удалить датчик «{sensor['name']}»?\n"
               f"Показаний: {n_read}, событий: {n_ev}.\n"
               f"Показания будут удалены, события останутся "
               f"с пометкой «без исходных данных».")
        if QtWidgets.QMessageBox.question(
                self, "Подтверждение", msg,
                QtWidgets.QMessageBox.StandardButton.Yes
                | QtWidgets.QMessageBox.StandardButton.No
        ) != QtWidgets.QMessageBox.StandardButton.Yes:
            return
        try:
            self.logic.delete_sensor(sid)
        except ValueError as e:
            self._msg(str(e), QtWidgets.QMessageBox.Icon.Warning)
            return
        self.refresh_all()

    # ---------- Показания ----------
    def refresh_readings(self):
        self._fill_sensor_combo(self.comboReadingSensor)
        sid = self.comboReadingSensor.currentData()
        readings = self.logic.readings(sid)
        self.tableReadings.setRowCount(0)
        for rd in readings:
            row = self.tableReadings.rowCount()
            self.tableReadings.insertRow(row)
            s = self.logic.sensor_by_id(rd["sensor_id"])
            vals = [
                rd["id"],
                s["name"] if s else "?",
                rd["moment"],
                self._num(rd["value"]),
            ]
            for c, v in enumerate(vals):
                self.tableReadings.setItem(
                    row, c, QtWidgets.QTableWidgetItem(str(v)))
        print(f"[refresh_readings] sensor_id={sid}, строк={self.tableReadings.rowCount()}")

    def add_reading(self):
        try:
            if not self.logic.sensors():
                self._msg("Сначала добавьте датчик",
                          QtWidgets.QMessageBox.Icon.Warning)
                return

            dlg = QtWidgets.QDialog()
            uic.loadUi(os.path.join(BASE, "ui", "ReadingDialog.ui"), dlg)

            required = {
                "comboSensor": dlg.comboSensor,
                "dateTimeMoment": dlg.dateTimeMoment,
                "spinValue": dlg.spinValue,
                "btnSave": dlg.btnSave,
                "btnCancel": dlg.btnCancel,
            }
            missing = [name for name, w in required.items() if w is None]
            if missing:
                self._msg("Ошибка UI: не найдены виджеты: " + ", ".join(missing),
                          QtWidgets.QMessageBox.Icon.Critical)
                return

            self._fill_sensor_combo(dlg.comboSensor)
            dlg.dateTimeMoment.setDateTime(QDateTime.currentDateTime())
            dlg.dateTimeMoment.setDisplayFormat("yyyy-MM-dd HH:mm:ss")
            dlg.spinValue.setRange(-1000, 1000)
            dlg.spinValue.setDecimals(2)

            dlg.btnSave.clicked.connect(lambda: dlg.accept())
            dlg.btnCancel.clicked.connect(lambda: dlg.reject())

            if dlg.exec() != QtWidgets.QDialog.DialogCode.Accepted:
                return

            sid = dlg.comboSensor.currentData()
            if sid is None:
                self._msg("Датчик не выбран", QtWidgets.QMessageBox.Icon.Warning)
                return

            moment = dlg.dateTimeMoment.dateTime().toString("yyyy-MM-dd HH:mm:ss")
            try:
                self.logic.add_reading(sid, moment, dlg.spinValue.value())
            except ValueError as e:
                self._msg(str(e), QtWidgets.QMessageBox.Icon.Warning)
                return

            self.refresh_all()
        except Exception:
            traceback.print_exc()
            self._msg("Ошибка при добавлении показания. Подробности в консоли.",
                      QtWidgets.QMessageBox.Icon.Critical)

    def delete_reading(self):
        r = self.tableReadings.currentRow()
        if r < 0:
            self._msg("Выберите показание", QtWidgets.QMessageBox.Icon.Warning)
            return
        rid = int(self.tableReadings.item(r, 0).text())
        if QtWidgets.QMessageBox.question(
                self, "Подтверждение",
                "Удалить показание? Связанное событие останется "
                "с пометкой «без исходных данных».",
                QtWidgets.QMessageBox.StandardButton.Yes
                | QtWidgets.QMessageBox.StandardButton.No
        ) != QtWidgets.QMessageBox.StandardButton.Yes:
            return
        try:
            self.logic.delete_reading(rid)
        except ValueError as e:
            self._msg(str(e), QtWidgets.QMessageBox.Icon.Warning)
            return
        self.refresh_all()

    # ---------- События ----------
    def reset_event_filters(self):
        self.comboEventSensor.setCurrentIndex(0)
        self.comboEventFilter.setCurrentIndex(0)
        self.dateEventFrom.setDate(QDate(2000, 1, 1))
        self.dateEventTo.setDate(QDate.currentDate())
        self.refresh_events()

    def refresh_events(self):
        self._fill_sensor_combo(self.comboEventSensor, with_all=True)
        sid = self.comboEventSensor.currentData()
        etype = self.comboEventFilter.currentText() or None
        d1 = self.dateEventFrom.date().toString("yyyy-MM-dd")
        d2 = self.dateEventTo.date().toString("yyyy-MM-dd")
        events = self.logic.events(sensor_id=sid, etype=etype, d1=d1, d2=d2)
        self.tableEvents.setRowCount(0)
        for e in events:
            row = self.tableEvents.rowCount()
            self.tableEvents.insertRow(row)
            s = self.logic.sensor_by_id(e["sensor_id"]) if e["sensor_id"] else None
            data = "без исходных данных" if e.get("orphan") else "ок"
            vals = [
                e["id"],
                s["name"] if s else "?",
                e["type"],
                e["moment"],
                self._num(e["value"]),
                data,
            ]
            for c, v in enumerate(vals):
                self.tableEvents.setItem(
                    row, c, QtWidgets.QTableWidgetItem(str(v)))
        print(f"[refresh_events] sensor_id={sid}, type={etype}, "
              f"d1={d1}, d2={d2}, строк={self.tableEvents.rowCount()}")

    # ---------- Отчёты ----------
    def report_dynamics(self):
        self._fill_sensor_combo(self.comboReportSensor)
        sid = self.comboReportSensor.currentData()
        if sid is None:
            self.textReport.setPlainText("Нет датчиков")
            return
        rep = self.logic.report_dynamics(sid)
        if not rep:
            self.textReport.setPlainText("Нет данных")
            return
        lines = [f"{d}: {len(v)} показ., ср={sum(v)/len(v):.2f}"
                 for d, v in sorted(rep.items())]
        self.textReport.setPlainText("Динамика показаний:\n" + "\n".join(lines))

    def report_events(self):
        rep = self.logic.report_events_by_type()
        if not rep:
            self.textReport.setPlainText("Нет событий")
            return
        lines = [f"{k}: {v}" for k, v in rep.items()]
        self.textReport.setPlainText("События по типам:\n" + "\n".join(lines))

    # ---------- Экспорт ----------
    def _export(self, header, rows, default):
        path, _ = QtWidgets.QFileDialog.getSaveFileName(
            self, "Экспорт CSV", default, "CSV (*.csv)")
        if not path:
            return
        try:
            with open(path, "w", encoding="utf-8-sig", newline="") as f:
                w = csv.writer(f, delimiter=";")
                w.writerow(header)
                w.writerows(rows)
        except OSError as e:
            self._msg(f"Не удалось сохранить файл:\n{e}",
                      QtWidgets.QMessageBox.Icon.Warning)
            return
        self._msg("Экспортировано")

    def export_readings(self):
        rows = []
        for rd in self.logic.readings():
            s = self.logic.sensor_by_id(rd["sensor_id"])
            rows.append([rd["id"], s["name"] if s else "",
                         rd["moment"], rd["value"]])
        self._export(["ID", "Датчик", "Момент", "Значение"], rows, "readings.csv")

    def export_events(self):
        rows = []
        for e in self.logic.events():
            s = self.logic.sensor_by_id(e["sensor_id"]) if e["sensor_id"] else None
            rows.append([e["id"], s["name"] if s else "", e["type"], e["moment"],
                         e["value"],
                         "без исходных данных" if e.get("orphan") else "ок"])
        self._export(["ID", "Датчик", "Тип", "Момент", "Значение", "Данные"],
                     rows, "events.csv")

    # ---------- Восстановление ----------
    def restore(self):
        if QtWidgets.QMessageBox.question(
                self, "Восстановление",
                "Заменить текущие данные резервной копией?",
                QtWidgets.QMessageBox.StandardButton.Yes
                | QtWidgets.QMessageBox.StandardButton.No
        ) != QtWidgets.QMessageBox.StandardButton.Yes:
            return
        if not self.logic.has_backup():
            self._msg("Бэкап не найден", QtWidgets.QMessageBox.Icon.Warning)
            return
        if not self.logic.restore():
            self._msg("Не удалось восстановить: бэкап повреждён",
                      QtWidgets.QMessageBox.Icon.Warning)
            return
        self.refresh_all()
        self._msg("Восстановлено из бэкапа")

    def refresh_all(self):
        self.refresh_sensors()
        self.refresh_readings()
        self.refresh_events()


if __name__ == "__main__":
    app = QtWidgets.QApplication(sys.argv)
    try:
        w = MainWindow()
        w.show()
        sys.exit(app.exec())
    except Exception:
        traceback.print_exc()
        input("Enter...")