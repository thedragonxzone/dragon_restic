import gi
import subprocess
import threading
import os
import shlex
import json
import tempfile
import shutil
import sys

gi.require_version('Gtk', '4.0')
from gi.repository import Gtk, GLib, Gio, Pango, Gdk

# --- CSS DLA LEPSZEGO WYGLĄDU ---
CSS_STYLE = """
.title-label { font-weight: bold; font-size: 16px; margin-bottom: 5px; }
.section-frame { margin: 5px; padding: 10px; border-radius: 8px; }
.big-button { padding: 10px 20px; font-weight: bold; font-size: 14px; }

/* Przycisk Uruchom - zielony */
.run-button { background-color: #2ecc71; color: white; font-weight: bold; font-size: 16px; padding: 15px; }

/* Przycisk Przerwij - czerwony */
.cancel-button { background-color: #e74c3c; color: white; font-weight: bold; }

/* Wygląd terminala (pole komend) */
.terminal-input { 
    background-color: #1e1e1e; 
    color: #50fa7b; 
    font-family: monospace;
    caret-color: white;
    padding: 10px;
}
.terminal-input text {
    background-color: #1e1e1e;
    color: #50fa7b;
}

.destructive-action { color: #e74c3c; }
.dim-label { opacity: 0.7; }
"""

class ResticWindow(Gtk.ApplicationWindow):
    def __init__(self, app):
        super().__init__(application=app)
        self.set_title("Dragon_Restic - System Commander")
        self.set_default_size(800, 950) # Nieco wyższe domyślne okno

        self._current_proc = None
        self._pwd_file = None
        self._restic_ok = False
        self._current_dialog = None

        # --- ŁADOWANIE CSS ---
        self.load_css()

        # --- GŁÓWNY KONTENER ---
        main_vbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        self.set_child(main_vbox)

        # =================================================
        # 1. GÓRA: KONFIGURACJA REPO
        # =================================================
        header_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        header_box.set_margin_top(15)
        header_box.set_margin_bottom(10)
        header_box.set_margin_start(15)
        header_box.set_margin_end(15)
        
        lbl_cfg = Gtk.Label(label="1. Konfiguracja Repozytorium", xalign=0)
        lbl_cfg.add_css_class("title-label")
        header_box.append(lbl_cfg)

        # Repo path + Button
        hbox_repo = Gtk.Box(spacing=5)
        self.entry_repo = Gtk.Entry(hexpand=True, placeholder_text="Ścieżka do repozytorium (np. /media/usb/backup)")
        btn_repo_browse = Gtk.Button(icon_name="folder-open-symbolic")
        btn_repo_browse.set_tooltip_text("Wybierz folder repozytorium")
        btn_repo_browse.connect("clicked", lambda w: self.on_folder_choose(self.entry_repo))
        
        hbox_repo.append(self.entry_repo)
        hbox_repo.append(btn_repo_browse)
        header_box.append(hbox_repo)

        # Hasło + Sprawdź Repo
        hbox_pass = Gtk.Box(spacing=5)
        self.entry_pass = Gtk.Entry(visibility=False, invisible_char="*", placeholder_text="Hasło do repozytorium", hexpand=True)
        
        self.btn_check_repo = Gtk.Button(label="Testuj Połączenie")
        self.btn_check_repo.connect("clicked", self.action_validate_repo)
        
        hbox_pass.append(self.entry_pass)
        hbox_pass.append(self.btn_check_repo)
        header_box.append(hbox_pass)

        main_vbox.append(header_box)
        main_vbox.append(Gtk.Separator())

        # =================================================
        # 2. ŚRODEK: ZAKŁADKI
        # =================================================
        self.notebook = Gtk.Notebook()
        self.notebook.set_margin_start(10)
        self.notebook.set_margin_end(10)
        self.notebook.set_vexpand(False) 
        main_vbox.append(self.notebook)

        # --- ZAKŁADKA 1: BACKUP ---
        page_backup = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=15)
        page_backup.set_margin_top(20)
        page_backup.set_margin_bottom(20)
        page_backup.set_margin_start(20)
        page_backup.set_margin_end(20)

        lbl_bkp_info = Gtk.Label(label="Co chcesz zabezpieczyć?", xalign=0, css_classes=["title-label"])
        page_backup.append(lbl_bkp_info)

        # Źródło
        hbox_src = Gtk.Box(spacing=5)
        self.entry_source = Gtk.Entry(hexpand=True, placeholder_text="Folder źródłowy (np. /home/user)")
        btn_src_browse = Gtk.Button(icon_name="folder-open-symbolic")
        btn_src_browse.connect("clicked", lambda w: self.on_folder_choose(self.entry_source))
        hbox_src.append(self.entry_source)
        hbox_src.append(btn_src_browse)
        page_backup.append(hbox_src)

        # Opcje
        self.check_exclude = Gtk.CheckButton(label="Pomiń śmieci systemowe (/proc, /sys, /tmp, cache)")
        self.check_exclude.set_active(True)
        page_backup.append(self.check_exclude)

        # Przycisk akcji
        self.btn_backup = Gtk.Button(label="PRZYGOTUJ BACKUP")
        self.btn_backup.add_css_class("big-button")
        self.btn_backup.add_css_class("suggested-action")
        self.btn_backup.connect("clicked", self.action_backup)
        page_backup.append(self.btn_backup)

        self.notebook.append_page(page_backup, Gtk.Label(label=" Wykonaj Backup "))

        # --- ZAKŁADKA 2: PRZYWRACANIE (RESTORE / MOUNT) ---
        page_restore = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=15)
        page_restore.set_margin_top(20)
        page_restore.set_margin_bottom(20)
        page_restore.set_margin_start(20)
        page_restore.set_margin_end(20)

        grid_res = Gtk.Grid(column_spacing=10, row_spacing=10)
        page_restore.append(grid_res)

        grid_res.attach(Gtk.Label(label="ID Snapshota:", xalign=0), 0, 0, 1, 1)
        self.entry_snap_id = Gtk.Entry(placeholder_text="np. latest lub ID", text="latest")
        grid_res.attach(self.entry_snap_id, 1, 0, 1, 1)

        self.btn_snap = Gtk.Button(label="Pokaż listę snapshotów")
        self.btn_snap.connect("clicked", self.action_snapshots)
        grid_res.attach(self.btn_snap, 2, 0, 1, 1)

        grid_res.attach(Gtk.Label(label="Cel:", xalign=0), 0, 1, 1, 1)
        
        hbox_tgt = Gtk.Box(spacing=5)
        self.entry_target = Gtk.Entry(hexpand=True, placeholder_text="Ścieżka docelowa / Punkt montowania")
        btn_tgt_browse = Gtk.Button(icon_name="folder-open-symbolic")
        btn_tgt_browse.connect("clicked", lambda w: self.on_folder_choose(self.entry_target))
        hbox_tgt.append(self.entry_target)
        hbox_tgt.append(btn_tgt_browse)
        grid_res.attach(hbox_tgt, 1, 1, 2, 1)

        page_restore.append(Gtk.Separator())

        hbox_actions = Gtk.Box(spacing=20, homogeneous=True)
        page_restore.append(hbox_actions)

        # Restore
        vbox_res_act = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=5)
        lbl_r = Gtk.Label(label="Tryb Restore (Wypakuj)", css_classes=["title-label"])
        vbox_res_act.append(lbl_r)
        self.btn_restore = Gtk.Button(label="Przygotuj RESTORE")
        self.btn_restore.add_css_class("big-button")
        self.btn_restore.connect("clicked", self.action_restore)
        vbox_res_act.append(self.btn_restore)
        hbox_actions.append(vbox_res_act)

        # Mount
        vbox_mnt_act = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=5)
        lbl_m = Gtk.Label(label="Tryb Mount (Przeglądaj)", css_classes=["title-label"])
        vbox_mnt_act.append(lbl_m)
        
        hbox_mount_btns = Gtk.Box(spacing=5)
        self.btn_mount = Gtk.Button(label="Mount", hexpand=True)
        self.btn_mount.connect("clicked", self.action_mount)
        self.btn_unmount = Gtk.Button(label="Unmount", hexpand=True)
        self.btn_unmount.connect("clicked", self.action_unmount)
        
        hbox_mount_btns.append(self.btn_mount)
        hbox_mount_btns.append(self.btn_unmount)
        vbox_mnt_act.append(hbox_mount_btns)
        hbox_actions.append(vbox_mnt_act)

        self.notebook.append_page(page_restore, Gtk.Label(label=" Przywracanie / Mount "))

        # --- ZAKŁADKA 3: NARZĘDZIA ---
        page_tools = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=15)
        page_tools.set_margin_top(20)
        page_tools.set_margin_bottom(20)
        page_tools.set_margin_start(20)
        page_tools.set_margin_end(20)

        lbl_tools = Gtk.Label(label="Zarządzanie Repozytorium", xalign=0, css_classes=["title-label"])
        page_tools.append(lbl_tools)

        flowbox = Gtk.FlowBox()
        flowbox.set_valign(Gtk.Align.START)
        flowbox.set_max_children_per_line(3)
        flowbox.set_selection_mode(Gtk.SelectionMode.NONE)
        page_tools.append(flowbox)

        def add_tool_btn(label, callback, danger=False):
            b = Gtk.Button(label=label)
            b.set_size_request(140, 50)
            b.connect("clicked", callback)
            if danger: b.add_css_class("destructive-action")
            flowbox.append(b)

        add_tool_btn("Check (Spójność)", self.action_check)
        add_tool_btn("Unlock (Odblokuj)", self.action_unlock)
        add_tool_btn("Key List", self.action_key_list)
        add_tool_btn("Init (Nowe Repo)", self.action_init)
        add_tool_btn("Forget (Czyść)", self.action_forget, danger=True)

        self.notebook.append_page(page_tools, Gtk.Label(label=" Narzędzia "))

        # =================================================
        # 3. DÓŁ: STATUS, KOMENDA I LOGI
        # =================================================
        bottom_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=5)
        bottom_box.set_margin_top(10)
        bottom_box.set_margin_bottom(10)
        bottom_box.set_margin_start(10)
        bottom_box.set_margin_end(10)
        main_vbox.append(bottom_box)

        # Status
        self.lbl_status = Gtk.Label(label="Gotowy.", xalign=0)
        bottom_box.append(self.lbl_status)
        self.progressbar = Gtk.ProgressBar(show_text=True)
        bottom_box.append(self.progressbar)

        # Edytor komendy (CZARNY)
        expander = Gtk.Expander(label="Podgląd / Edycja Komendy")
        expander.set_expanded(True)
        
        frame_cmd = Gtk.Frame()
        self.tv_cmd = Gtk.TextView(editable=True, monospace=True)
        # --- TU JEST ZMIANA (120px) ---
        self.tv_cmd.set_size_request(-1, 120) 
        self.tv_cmd.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)
        self.tv_cmd.add_css_class("terminal-input")
        self.tv_cmd.set_bottom_margin(5)
        self.tv_cmd.set_top_margin(5)
        self.tv_cmd.set_left_margin(5)
        self.tv_cmd.set_right_margin(5)
        
        frame_cmd.set_child(self.tv_cmd)
        expander.set_child(frame_cmd)
        bottom_box.append(expander)

        # Logi
        scrolled_logs = Gtk.ScrolledWindow(hexpand=True, vexpand=True, has_frame=True)
        # --- TU JEST DRUGA ZMIANA (250px) ---
        scrolled_logs.set_min_content_height(250)
        self.tv_logs = Gtk.TextView(editable=False, monospace=True)
        self.tv_logs.set_left_margin(5)
        scrolled_logs.set_child(self.tv_logs)
        bottom_box.append(scrolled_logs)
        self.buf_logs = self.tv_logs.get_buffer()

        # Przyciski Sterujące
        hbox_ctrl = Gtk.Box(spacing=10)
        hbox_ctrl.set_margin_top(5)
        
        self.btn_run = Gtk.Button(label="URUCHOM KOMENDĘ")
        self.btn_run.add_css_class("run-button")
        self.btn_run.set_sensitive(False)
        self.btn_run.set_hexpand(True)
        self.btn_run.connect("clicked", self.on_run_clicked)
        
        self.btn_cancel = Gtk.Button(label="PRZERWIJ")
        self.btn_cancel.add_css_class("cancel-button")
        self.btn_cancel.set_tooltip_text("Zatrzymuje bieżący proces (np. odmontowuje 'mount')")
        self.btn_cancel.set_sensitive(False)
        self.btn_cancel.connect("clicked", self.cancel_run)

        hbox_ctrl.append(self.btn_run)
        hbox_ctrl.append(self.btn_cancel)
        bottom_box.append(hbox_ctrl)

        self.check_restic_binary()

    def load_css(self):
        provider = Gtk.CssProvider()
        try:
            provider.load_from_data(CSS_STYLE.encode('utf-8'))
            Gtk.StyleContext.add_provider_for_display(
                Gdk.Display.get_default(), provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION
            )
        except Exception as e:
            print(f"CSS Error: {e}")

    # --- LOGOWANIE I AUTOSCROLL ---

    def log(self, text):
        self.buf_logs.insert(self.buf_logs.get_end_iter(), text)
        def scroll_to_bottom():
            mark = self.buf_logs.create_mark(None, self.buf_logs.get_end_iter(), False)
            self.tv_logs.scroll_to_mark(mark, 0.0, True, 0.0, 1.0)
            return False 
        GLib.idle_add(scroll_to_bottom)

    def on_folder_choose(self, entry):
        self._current_dialog = Gtk.FileChooserNative(
            title="Wybierz folder", transient_for=self,
            action=Gtk.FileChooserAction.SELECT_FOLDER,
            accept_label="Wybierz", cancel_label="Anuluj"
        )
        def on_response(dialog, response_id):
            if response_id == Gtk.ResponseType.ACCEPT:
                f = dialog.get_file()
                if f and f.get_path(): entry.set_text(f.get_path())
            dialog.destroy()
            self._current_dialog = None
        self._current_dialog.connect("response", on_response)
        self._current_dialog.show()

    def set_preview_cmd(self, cmd_list):
        cmd_str = shlex.join(cmd_list)
        self.tv_cmd.get_buffer().set_text(cmd_str)
        self.btn_run.set_sensitive(True)
        self.lbl_status.set_text("Komenda gotowa.")
        self.progressbar.set_fraction(0.0)
        self.progressbar.set_text("0%")

    def get_creds(self):
        repo = self.entry_repo.get_text()
        pwd = self.entry_pass.get_text()
        if not repo or not pwd:
            self.log("BŁĄD: Wprowadź repozytorium i hasło (Sekcja 1).\n")
            return None, None
        return repo, pwd

    # --- AKCJE ---

    def action_init(self, _):
        r, _ = self.get_creds()
        if r: self.set_preview_cmd(["restic", "init"])

    def action_snapshots(self, _):
        r, _ = self.get_creds()
        if r: self.set_preview_cmd(["restic", "snapshots"])

    def action_backup(self, _):
        r, _ = self.get_creds()
        src = self.entry_source.get_text()
        if not r: return
        if not src:
            self.log("BŁĄD: Wskaż źródło backupu.\n")
            return
        cmd = ["restic", "backup", src, "--json"]
        if self.check_exclude.get_active():
            excludes = ["--exclude", "/proc", "--exclude", "/sys", "--exclude", "/dev", 
                        "--exclude", "/run", "--exclude", "/tmp", "--exclude", "/mnt", 
                        "--exclude", "/media", "--exclude", "lost+found", "--exclude", "/swapfile",
                        "--exclude", r]
            cmd.extend(excludes)
        self.set_preview_cmd(cmd)

    def action_restore(self, _):
        r, _ = self.get_creds()
        tgt = self.entry_target.get_text()
        snap = self.entry_snap_id.get_text()
        if not r: return
        if not tgt:
            self.log("BŁĄD: Wskaż cel restore.\n")
            return
        self.set_preview_cmd(["restic", "restore", snap, "--target", tgt])

    def action_mount(self, _):
        r, _ = self.get_creds()
        tgt = self.entry_target.get_text()
        if r and tgt: self.set_preview_cmd(["restic", "mount", tgt])
        elif not tgt: self.log("BŁĄD: Wskaż pusty folder montowania.\n")

    def action_unmount(self, _):
        tgt = self.entry_target.get_text()
        if tgt: self.set_preview_cmd(["fusermount", "-u", tgt])
        else: self.log("BŁĄD: Wskaż folder do odmontowania.\n")

    def action_check(self, _):
        r, _ = self.get_creds()
        if r: self.set_preview_cmd(["restic", "check"])

    def action_unlock(self, _):
        r, _ = self.get_creds()
        if r: self.set_preview_cmd(["restic", "unlock"])

    def action_key_list(self, _):
        r, _ = self.get_creds()
        if r: self.set_preview_cmd(["restic", "key", "list"])

    def action_forget(self, _):
        r, _ = self.get_creds()
        if r: self.set_preview_cmd(["restic", "forget", "--prune", "--keep-last", "5"])

    # --- URUCHAMIANIE I WĄTKI ---

    def on_run_clicked(self, _):
        buf = self.tv_cmd.get_buffer()
        text = buf.get_text(buf.get_start_iter(), buf.get_end_iter(), True).strip()
        if not text: return
        try:
            final_cmd = shlex.split(text)
        except ValueError:
            self.log("BŁĄD SKŁADNI.\n")
            return
        
        repo, pwd = self.get_creds()
        if not repo or not pwd: return

        self.btn_run.set_sensitive(False)
        self.btn_cancel.set_sensitive(True)
        self.notebook.set_sensitive(False) 
        self.lbl_status.set_text("Proces w toku...")
        
        if "mount" in final_cmd:
            self.log("\n!!! UWAGA: Uruchomiono MOUNT. Proces będzie działał, dopóki nie klikniesz 'PRZERWIJ'.\n")

        t = threading.Thread(target=self.worker, args=(final_cmd, repo, pwd))
        t.daemon = True
        t.start()

    def worker(self, cmd, repo, pwd):
        try:
            fd, path = tempfile.mkstemp(prefix="restic_pwd_")
            os.write(fd, pwd.encode())
            os.close(fd)
            os.chmod(path, 0o600)
            self._pwd_file = path
        except Exception: self._pwd_file = None

        env = os.environ.copy()
        if self._pwd_file: env["RESTIC_PASSWORD_FILE"] = self._pwd_file
        else: env["RESTIC_PASSWORD"] = pwd
        env["RESTIC_REPOSITORY"] = repo

        is_json = "--json" in cmd
        GLib.idle_add(self.log, f"\n>>> START: {cmd[0]}...\n")

        try:
            process = subprocess.Popen(
                cmd, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                text=True, bufsize=1
            )
            self._current_proc = process
            
            for line in process.stdout:
                if is_json and line.strip().startswith("{"):
                    try:
                        data = json.loads(line)
                        GLib.idle_add(self.update_ui_json, data)
                    except: GLib.idle_add(self.log, line)
                else:
                    GLib.idle_add(self.log, line)
            
            process.wait()
            ret = process.returncode
        except Exception as e:
            GLib.idle_add(self.log, f"BŁĄD KRYTYCZNY: {e}\n")
            ret = -1
        finally:
            if self._pwd_file and os.path.exists(self._pwd_file): os.remove(self._pwd_file)
            self._pwd_file = None
            self._current_proc = None
            GLib.idle_add(self.finalize, ret)

    def cancel_run(self, _):
        if self._current_proc:
            self.log("\n>>> UŻYTKOWNIK KLIKNĄŁ PRZERWIJ. Zamykanie procesu...\n")
            self._current_proc.terminate()
        else:
            self.log("Brak aktywnego procesu.\n")

    def finalize(self, code):
        self.btn_run.set_sensitive(True)
        self.btn_cancel.set_sensitive(False)
        self.notebook.set_sensitive(True)
        status = "ZAKOŃCZONO"
        if code != 0: status += f" (Kod {code})"
        
        self.lbl_status.set_text(status)
        self.log(f"\n>>> KONIEC PROCESU ({status})\n")
        self.progressbar.set_fraction(0.0)

    def update_ui_json(self, data):
        msg = data.get("message_type")
        if msg == "status":
            pct = data.get("percent_done", 0)
            self.progressbar.set_fraction(pct)
            self.progressbar.set_text(f"{pct*100:.1f}%")
            current = data.get("current_files", [""])[0]
            if len(current) > 60: current = "..." + current[-60:]
            self.lbl_status.set_text(f"Plik: {current}")
        elif msg == "summary":
            self.progressbar.set_fraction(1.0)
            self.log(f"\n[PODSUMOWANIE] Czas: {data.get('total_duration',0):.1f}s, Przetworzono: {data.get('total_bytes_processed',0)/1e6:.1f} MB\n")
        elif msg == "error":
            self.log(f"BŁĄD: {data.get('error')}\n")

    # --- WALIDACJA ---
    def check_restic_binary(self):
        if shutil.which("restic") is None:
            self.log("CRITICAL: Brak 'restic' w PATH!\n")
            self.notebook.set_sensitive(False)
            self.btn_run.set_sensitive(False)
        else:
            self._restic_ok = True

    def action_validate_repo(self, _):
        repo, pwd = self.get_creds()
        if not repo or not pwd: return
        t = threading.Thread(target=self.validate_repo_worker, args=(repo, pwd))
        t.daemon = True
        t.start()

    def validate_repo_worker(self, repo, pwd):
        env = os.environ.copy()
        env["RESTIC_PASSWORD"] = pwd
        env["RESTIC_REPOSITORY"] = repo
        GLib.idle_add(self.log, "Testowanie połączenia...\n")
        try:
            res = subprocess.run(["restic", "snapshots", "--json", "--no-lock"], env=env, capture_output=True, text=True, timeout=15)
            if res.returncode == 0: GLib.idle_add(self.log, "POŁĄCZENIE OK: Repozytorium dostępne.\n")
            else: GLib.idle_add(self.log, f"BŁĄD POŁĄCZENIA (Kod {res.returncode}):\n{res.stderr}\n")
        except Exception as e:
            GLib.idle_add(self.log, f"BŁĄD WALIDACJI: {e}\n")

class ResticApp(Gtk.Application):
    def __init__(self):
        super().__init__(application_id="com.dragon.restic", flags=Gio.ApplicationFlags.FLAGS_NONE)
                
        katalog_skryptu = os.path.dirname(os.path.abspath(__file__))
        sciezka_do_ikony = os.path.join(katalog_skryptu, "DR_ikona.svg")
        print(f"Szukam ikony tutaj: {sciezka_do_ikony}")
        try:
            self.set_icon_from_file(sciezka_do_ikony)
        except Exception as e:
            print(f"BŁĄD: Nie udało się wczytać ikony! {e}")

    def do_activate(self):
        win = ResticWindow(self)
        win.present()

if __name__ == "__main__":
    app = ResticApp()
    app.run(None)