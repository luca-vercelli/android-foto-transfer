import sys
from argparse import Namespace
from pathlib import Path

from PySide6.QtCore import QCoreApplication, QFile, QIODevice, QObject, QStandardPaths, QThread, Signal
from PySide6.QtUiTools import QUiLoader
from PySide6.QtWidgets import QApplication, QComboBox, QLineEdit, QMessageBox

from .i18n import _
from .runner import run
from .settings import Settings


class SyncWorker(QThread):
    progress = Signal(int, int, str)
    message = Signal(str)
    finished_with_code = Signal(int)

    def __init__(self, args):
        super().__init__()
        self.args = args

    def run(self):
        try:
            result = run(self.args, self.progress.emit, self.message.emit)
        except Exception as error:
            self.message.emit(_("Error: {error}").format(error=error))
            result = 2
        self.finished_with_code.emit(result)


class MainWindow(QObject):
    def __init__(self):
        super().__init__()
        app = QCoreApplication.instance()
        app.setOrganizationName("AndroidPhotoTransfer")
        app.setApplicationName("Android Photo Transfer")
        config_dir = Path(QStandardPaths.writableLocation(
            QStandardPaths.StandardLocation.AppConfigLocation
        ))
        self.settings = Settings(config_dir / "settings.sqlite")

        ui_file = QFile(str(Path(__file__).parent / "ui" / "main_window.ui"))
        if not ui_file.open(QIODevice.OpenModeFlag.ReadOnly):
            raise RuntimeError(_("Could not open the interface: {error}").format(error=ui_file.errorString()))
        self.window = QUiLoader().load(ui_file)
        ui_file.close()
        if self.window is None:
            raise RuntimeError(_("Could not load main_window.ui"))

        self._translate_ui()

        self.host = self.window.findChild(QLineEdit, "hostEdit")
        self.port = self.window.findChild(QLineEdit, "portEdit")
        self.user = self.window.findChild(QLineEdit, "userEdit")
        self.password = self.window.findChild(QLineEdit, "passwordEdit")
        self.dest = self.window.findChild(QLineEdit, "destEdit")
        self.remote_dirs = self.window.findChild(QObject, "remoteDirsEdit")
        self.mode = self.window.findChild(QObject, "modeCombo")
        self.ls_path = self.window.findChild(QLineEdit, "lsPathEdit")
        self.delete = self.window.findChild(QObject, "deleteCheck")
        self.paranoid = self.window.findChild(QObject, "paranoidCheck")
        self.verbose = self.window.findChild(QObject, "verboseCheck")
        self.run_button = self.window.findChild(QObject, "runButton")
        self.progress = self.window.findChild(QObject, "progressBar")
        self.progress_label = self.window.findChild(QObject, "progressLabel")
        self.log = self.window.findChild(QObject, "logOutput")

        self._load_settings()
        self.mode.setItemData(0, "sync")
        self.mode.setItemData(1, "list")
        self._bind_settings()
        self.run_button.clicked.connect(self.start)
        self.worker = None

    def _translate_ui(self):
        self.window.setWindowTitle(_("Android Photo Transfer"))
        labels = {
            "hostLabel": _("Host"),
            "portLabel": _("Port"),
            "userLabel": _("Username"),
            "passwordLabel": _("Password"),
            "destLabel": _("Destination"),
            "modeLabel": _("Action"),
            "remoteDirsLabel": _("Remote folders"),
            "lsPathLabel": _("Remote path to list"),
            "deleteCheck": _("Delete after verification"),
            "paranoidCheck": _("Verify remote SHA-256"),
            "verboseCheck": _("Verbose"),
            "runButton": _("Run"),
            "progressLabel": _("Ready"),
        }
        for name, text in labels.items():
            widget = self.window.findChild(QObject, name)
            if widget is not None:
                widget.setProperty("text", text)

        remote_dirs = self.window.findChild(QObject, "remoteDirsEdit")
        remote_dirs.setProperty(
            "placeholderText",
            _("One folder per line, for example /DCIM or /Android/media/com.whatsapp/WhatsApp/Media"),
        )
        log_output = self.window.findChild(QObject, "logOutput")
        log_output.setProperty("placeholderText", _("Transfer log"))
        mode = self.window.findChild(QComboBox, "modeCombo")
        mode.setItemText(0, _("Synchronize"))
        mode.setItemText(1, _("List remote folder"))

    def _load_settings(self):
        values = self.settings.load()
        self.host.setText(values["host"])
        self.port.setText(str(values["port"]))
        self.user.setText(values["user"])
        self.dest.setText(values["dest"])
        self.remote_dirs.setPlainText(values["remote_dirs"])
        self.mode.setCurrentIndex(0 if values["mode"] == "sync" else 1)
        self.ls_path.setText(values["ls_path"])
        self.delete.setChecked(values["delete"])
        self.paranoid.setChecked(values["paranoid"])
        self.verbose.setChecked(values["verbose"])

    def _bind_settings(self):
        self.host.textChanged.connect(lambda value: self.settings.save("host", value))
        self.port.textChanged.connect(self._save_port)
        self.user.textChanged.connect(lambda value: self.settings.save("user", value))
        self.dest.textChanged.connect(lambda value: self.settings.save("dest", value))
        self.remote_dirs.textChanged.connect(
            lambda: self.settings.save("remote_dirs", self.remote_dirs.toPlainText())
        )
        self.mode.currentIndexChanged.connect(
            lambda index: self.settings.save("mode", "sync" if index == 0 else "list")
        )
        self.ls_path.textChanged.connect(lambda value: self.settings.save("ls_path", value))
        self.delete.toggled.connect(lambda value: self.settings.save("delete", value))
        self.paranoid.toggled.connect(lambda value: self.settings.save("paranoid", value))
        self.verbose.toggled.connect(lambda value: self.settings.save("verbose", value))

    def _save_port(self, value):
        self.settings.save("port", value)

    def start(self):
        host, user = self.host.text().strip(), self.user.text().strip()
        if not host or not user:
            QMessageBox.warning(self.window, _("Missing parameters"), _("Enter a host and username."))
            return
        mode = self.mode.currentData()
        remote_dirs = [line.strip() for line in self.remote_dirs.toPlainText().splitlines() if line.strip()]
        if mode == "sync" and not remote_dirs:
            QMessageBox.warning(self.window, _("No folders specified"), _("Enter at least one remote folder."))
            return
        if mode == "list" and not self.ls_path.text().strip():
            QMessageBox.warning(self.window, _("No path specified"), _("Enter the remote path to list."))
            return
        if not self.password.text():
            QMessageBox.warning(self.window, _("Missing password"), _("Enter the SFTP password."))
            return
        try:
            port = int(self.port.text())
            if not 1 <= port <= 65535:
                raise ValueError
        except ValueError:
            QMessageBox.warning(self.window, _("Invalid port"), _("Port must be between 1 and 65535."))
            return

        args = Namespace(
            host=host,
            port=port,
            user=user,
            password=self.password.text(),
            dest=Path(self.dest.text()).expanduser(),
            remote_dir=remote_dirs,
            ls=self.ls_path.text().strip() if mode == "list" else None,
            delete=self.delete.isChecked(),
            paranoid=self.paranoid.isChecked(),
            verbose=self.verbose.isChecked(),
        )
        self.log.clear()
        self.progress.setRange(0, 0)
        self.progress_label.setText(_("Starting..."))
        self.run_button.setEnabled(False)
        self.worker = SyncWorker(args)
        self.worker.progress.connect(self.update_progress)
        self.worker.message.connect(self.log.appendPlainText)
        self.worker.finished_with_code.connect(self.finished)
        self.worker.start()

    def update_progress(self, current, total, text):
        if total == 0:
            self.progress.setRange(0, 0)
        else:
            self.progress.setRange(0, total)
            self.progress.setValue(current)
        self.progress_label.setText(text)

    def finished(self, code):
        self.run_button.setEnabled(True)
        if self.progress.maximum() == 0:
            self.progress.setRange(0, 1)
            self.progress.setValue(1 if code == 0 else 0)
        self.progress_label.setText({
            0: _("Completed"),
            1: _("Completed with errors"),
            2: _("Connection interrupted"),
        }.get(code, _("Finished")))
        self.worker = None

    def close(self):
        self.settings.close()
        self.window.close()


def main():
    app = QApplication(sys.argv)
    controller = MainWindow()
    app.aboutToQuit.connect(controller.settings.close)
    controller.window.show()
    return app.exec()