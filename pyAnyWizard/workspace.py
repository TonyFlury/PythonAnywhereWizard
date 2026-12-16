"""Manage the installation tree and independent Qt dock windows."""

import configparser
import json
import uuid
import webbrowser
import time
from math import isqrt
from pathlib import Path
import sqlite3
from functools import partial

from PySide6.QtCore import Qt, QTimer, QThreadPool, Signal, Slot
from PySide6.QtGui import QAction, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QHBoxLayout, QStackedWidget, QToolBar, QToolButton, QWidget, QInputDialog, QDialog, QMessageBox, QDockWidget, QMainWindow, QMenu, QStyle,
    QTreeWidget, QTreeWidgetItem, QWhatsThis, QLabel, QTabWidget,
)
from recovery import RecoveryTask, session_spec, now
from terminal import ConsoleCache
from icons import action_icon
from dialogs import AboutDialog, SettingsDialog, BrowserConsent, explain, help_at_focus
from browser_console import BrowserConsoles
from installations import TerminateConsole, AccountReader, ConsoleInput, InstallationDialog, Snapshot, load_site
from panels import RunOutput, ExportDialog, AddAppDialog, read_profiles, ConsoleActionDialog, session_label, NewConsoleDialog, LogView, ProfileView, AccountView, AuditView, Editor, TargetDialog, console_label
from explorer import FileExplorer
from script_ui import RunController
from script_library import LibraryDialog, ScriptTree, install_default_script, relocate


class Dock(QDockWidget):
    """Remove a closed pane from the saved layout."""

    removed = Signal(str)

    def closeEvent(self, event):
        """Check for unsaved changes before removing a local window."""

        # Cancelling the discard prompt must leave the editor open.
        if isinstance(self.widget(), Editor) and not self.widget().discard():
            event.ignore()
            return
        super().closeEvent(event)
        self.removed.emit(self.objectName())


class Workspace(QMainWindow):
    """Keep the installation tree independent of each dock's selected target."""

    def __init__(self, settings, folder, audit, config=None, online=True):
        """Load personal files, restore windows and request account inventories."""
        super().__init__()
        explain(self, "Select an installation or app. Use the toolbar to open independent views.")
        self.settings, self.folder, self.audit = settings, folder, audit
        self.library = folder / "scripts"
        self.library.mkdir(mode=0o700, exist_ok=True)
        self.online = online
        self.sites = {}
        self.windows = {}
        self.browsers = BrowserConsoles(self)
        self.runner = RunController(self)
        self.busy = set()
        self.pending_commands = {}
        self.sessions = {}
        self.checked = {}
        self.recovering = set()
        self.terminating = set()
        self.startup_timers = {}
        self.startup_deadlines = {}
        self.creating = set()
        self.idle_timer = QTimer(self)
        self.idle_timer.timeout.connect(self.check_idle)
        self.idle_timer.start(60000)
        self.views = {"Log analyser": LogView, "App settings": ProfileView, "Editor": Editor, "Audit trail": AuditView}
        self.views["Run output"] = RunOutput
        self.views["File explorer"] = FileExplorer
        for kind in ("Scripts", "Statistics", "Scheduled tasks", "Installation", "Console"):
            self.views[kind] = AccountView
        self.setWindowTitle("PythonAnywhere Wizard")
        self.resize(1120, 720)
        self.setDockNestingEnabled(True)
        self.setTabPosition(Qt.AllDockWidgetAreas, QTabWidget.North)
        self.build_menus()
        self.toolbar = self.addToolBar("Workspace")
        self.toolbar.setObjectName("toolbar")
        self.toolbar.setMovable(False)
        self.toolbar.setToolButtonStyle(Qt.ToolButtonIconOnly)
        self.action(self.toolbar, "Scripts", "Choose a script and an app for review.",
                    partial(self.choose, "Scripts"))
        self.action(self.toolbar, "Audit trail", "Review history for an installation or app.",
                    partial(self.choose, "Audit trail"))
        self.action(self.toolbar, "Console", "Open an existing console or create a console for an app.",
                    partial(self.choose, "Console"))
        self.action(self.toolbar, "Editor", "Write or import a local script.",
                    self.create_script)
        self.toolbar.addSeparator()
        self.setup_layout_menu()
        self.action(self.toolbar, "New installation", "Save a private account configuration.",
                    self.add_site)
        self.action(self.toolbar, "Refresh", "Read the account inventories again.",
                    self.refresh)
        self.action(self.toolbar, "What's this?", "Select a control to read its help.",
                    QWhatsThis.enterWhatsThisMode)
        QShortcut(QKeySequence.HelpContents, self, activated=help_at_focus)

        self.tree = explain(QTreeWidget(), "Expand a site. Open its context menu for actions.")
        self.tree.setMaximumWidth(255)
        self.tree.setHeaderHidden(True)
        self.tree.setContextMenuPolicy(Qt.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(self.context)
        self.blank = QLabel()
        self.setCentralWidget(self.blank)
        self.tree.setWhatsThis("Right-click an installation or web app for its actions.")
        self.sidebar = QDockWidget("Installations", self)
        self.sidebar.setObjectName("installations")
        self.sidebar.setMaximumWidth(255)
        self.sidebar.setFeatures(QDockWidget.NoDockWidgetFeatures)
        self.sidebar.setAllowedAreas(Qt.LeftDockWidgetArea)
        self.navigation_width = 230
        header = QWidget()
        row = QHBoxLayout(header)
        row.setContentsMargins(2, 2, 2, 2)
        self.nav_title = explain(QLabel("  Installations"), "Right-click an installation or app for actions.")
        self.nav_toggle = QToolButton()
        self.nav_toggle.setFixedSize(28, 28)
        self.nav_toggle.setStyleSheet("padding: 2px")
        self.nav_toggle.clicked.connect(self.toggle_navigation)
        row.addWidget(self.nav_title, 1)
        row.addWidget(self.nav_toggle)
        self.sidebar.setTitleBarWidget(header)
        strip = QWidget()
        strip.setObjectName("navigationStrip")
        content = QHBoxLayout(strip)
        content.setContentsMargins(0, 0, 0, 0)
        content.setSpacing(0)
        self.navigation_bar = explain(QToolBar("Navigation"), "Choose the view in the left panel.")
        self.navigation_bar.setOrientation(Qt.Vertical)
        self.navigation_bar.setMovable(False)
        self.navigation_bar.setFloatable(False)
        self.navigation_bar.setFixedWidth(32)
        self.navigation_bar.setToolButtonStyle(Qt.ToolButtonIconOnly)
        self.navigation_bar.setObjectName("navigationBar")
        self.navigation_stack = QStackedWidget()
        self.navigation_actions = {}
        self.add_navigation("Installations", self.tree, "Show installations and apps. Select again to collapse.")
        self.script_list = ScriptTree(self)
        self.add_navigation("Scripts", self.script_list, "Show saved scripts for editing. Select again to collapse.")
        content.addWidget(self.navigation_bar)
        content.addWidget(self.navigation_stack, 1)
        self.sidebar.setWidget(strip)
        self.addDockWidget(Qt.LeftDockWidgetArea, self.sidebar)
        self.statusBar().addPermanentWidget(QLabel("Local audit  ·  " + audit.path.name))
        self.errors = []
        try:
            install_default_script(self.library, self.settings)

        # Keep the workspace available if the default script cannot be installed.
        except (OSError, ValueError):
            self.errors.append("scripts/Django/deploy.paw")
        files = sorted(folder.glob("*.cfg"))

        # Honour a supplied configuration without copying its credentials.
        if config:
            files.insert(0, config)
        for path in dict.fromkeys(p.resolve() for p in files):
            try:
                site = load_site(path)

                # Duplicate labels would make the saved targets ambiguous.
                if site.name in self.sites:
                    raise ValueError("Duplicate installation")
                self.sites[site.name] = site

            # Do not expose any credential lines from a parser error.
            except (OSError, ValueError, AttributeError, KeyError, configparser.Error):
                self.errors.append(path.name)
        try:
            profiles = read_profiles(folder)
            for name, site in self.sites.items():
                site.apps = list(dict.fromkeys([*site.apps, *profiles.get(name, {})]))

        # Keep configured installations available if local app profiles need repair.
        except (ValueError, OSError):
            self.errors.append("profiles.json")
        self.populate()
        self.restore_workspace()
        self.anchor_navigation()
        self.navigation_width = self.settings.value("navigation/width", 230, type=int)
        page = self.settings.value("navigation/page", "Installations")

        # Older workspaces can refer to a view that is no longer available.
        if page not in self.navigation_actions:
            page = "Installations"
        self.select_navigation(page, self.settings.value("navigation/expanded", True, type=bool))
        self.refresh()

    def action(self, menu, label, help_text, callback):
        """Register a menu or toolbar action with accessible help."""
        action = explain(QAction(label, menu), help_text)

        action.triggered.connect(callback)
        menu.addAction(action)

        # Only the toolbar hides the title. Keep the title available to screen readers.
        if isinstance(menu, QToolBar):
            action.setIcon(action_icon(label))
            action.setToolTip(label)
            menu.widgetForAction(action).setAccessibleName(label)
        return action

    def setup_layout_menu(self):
        """Add a toolbar menu for arranging open panes and showing the installation tree."""
        self.layout_button = explain(QToolButton(), "Arrange open windows or show the installation tree.")
        self.layout_button.setText("Layout")
        self.layout_button.setToolTip("Layout")
        self.layout_button.setAccessibleName("Layout")
        self.layout_button.setIcon(action_icon("Layout"))
        self.layout_button.setToolButtonStyle(Qt.ToolButtonIconOnly)
        self.layout_button.setPopupMode(QToolButton.InstantPopup)
        menu = QMenu(self.layout_button)
        menu.setToolTipsVisible(True)
        self.layout_button.setMenu(menu)
        self.toolbar.addWidget(self.layout_button)
        self.layout_actions = {}
        for name, help_text in (
                ("Tiled", "Dock all open windows in a grid. Open a window first."),
                ("Cascade", "Float each window to the left and below the previous one. Open a window first."),
                ("Audit on right", "Open an audit trail and a different view. Put audit trails on the right."),
                ("Consoles below", "Open a console and a different view. Put consoles below the other windows.")):
            self.layout_actions[name] = self.action(menu, name, help_text, partial(self.arrange, name))
        menu.addSeparator()
        self.show_navigation = self.action(menu, "Show left panel", "Show or collapse the left panel.",
                                           self.set_navigation)
        self.show_navigation.setCheckable(True)
        self.show_navigation.setChecked(True)
        menu.aboutToShow.connect(self.update_layout_menu)

    def update_layout_menu(self):
        """Enable only layouts that have the required open window types."""
        kinds = {spec["kind"] for dock, spec in self.windows.values()}
        self.layout_actions["Tiled"].setEnabled(bool(kinds))
        self.layout_actions["Cascade"].setEnabled(bool(kinds))
        self.layout_actions["Audit on right"].setEnabled("Audit trail" in kinds and len(kinds) > 1)
        self.layout_actions["Consoles below"].setEnabled("Console" in kinds and len(kinds) > 1)

    def anchor_navigation(self):
        """Reserve the full left edge after Qt restores the saved dock positions."""
        self.setCorner(Qt.TopLeftCorner, Qt.LeftDockWidgetArea)
        self.setCorner(Qt.BottomLeftCorner, Qt.LeftDockWidgetArea)
        for dock, spec in self.windows.values():

            # An older layout can place another pane above or below the tree in the left area.
            if not dock.isFloating() and self.dockWidgetArea(dock) == Qt.LeftDockWidgetArea:
                self.addDockWidget(Qt.RightDockWidgetArea, dock)

        # Restore the fixed position if a previous version saved a detached navigation panel.
        if self.sidebar.isFloating() or self.dockWidgetArea(self.sidebar) != Qt.LeftDockWidgetArea:
            self.sidebar.setFloating(False)
            self.addDockWidget(Qt.LeftDockWidgetArea, self.sidebar)
        self.sidebar.show()

    def add_navigation(self, title, widget, description):
        """Register a view and its icon in the fixed navigation toolbar."""
        self.navigation_stack.addWidget(widget)
        action = self.action(self.navigation_bar, title, description, partial(self.switch_navigation, title))
        action.setCheckable(True)
        action.setData(self.navigation_stack.indexOf(widget))
        self.navigation_actions[title] = action

    def switch_navigation(self, title):
        """Show the selected view or collapse it when the user selects the active icon."""
        expanded = self.navigation_page != title
        self.select_navigation(title, expanded or not self.show_navigation.isChecked())

    def select_navigation(self, title, expanded=True):
        """Restore a panel view and its visibility without changing the workspace docks."""
        # Keep the current width when switching directly between open views.
        if self.isVisible() and self.show_navigation.isChecked() and self.sidebar.width() > 32:
            self.navigation_width = self.sidebar.width()
        self.navigation_page = title
        self.navigation_stack.setCurrentIndex(self.navigation_actions[title].data())
        self.nav_title.setText("  " + title)
        explain(self.nav_title, self.navigation_actions[title].whatsThis())
        self.set_navigation(expanded)

    def refresh_navigation(self, reveal=""):
        """Update the library when visible or after a script save."""

        # A hidden library can wait until the user selects it.
        if reveal or self.script_list.isVisibleTo(self.navigation_stack.parentWidget()):
            self.script_list.reload(reveal)

    def script_prefix(self):
        """Return the selected folder only when the library is visible."""

        # Do not apply a hidden folder selection to another view.
        if self.script_list.isVisible():
            return self.script_list.prefix()
        return ""

    def create_script(self):
        """Start a blank editor with the selected library folder."""
        editor = self.open_view("Editor").widget()
        editor.name.setText(self.script_prefix())
        editor.name.setFocus()

    def new_script_folder(self):
        """Ask for a path and show the new folder after creation."""
        prefix = self.script_prefix()
        self.select_navigation("Scripts")
        LibraryDialog(self.script_list, prefix).exec()

    def move_script_views(self, old, new):
        """Update saved targets and draft names without changing editor contents."""
        for dock, spec in self.windows.values():

            # Only script windows use library paths as their item identifiers.
            if spec["kind"] not in ("Editor", "Scripts"):
                continue
            editor = dock.widget()

            # Update unsaved file names separately from the last saved path.
            if isinstance(editor, Editor):
                editor.name.setText(relocate(editor.name.text(), old, new))
            target = relocate(spec["item"], old, new)

            # Leave unrelated titles and identifiers unchanged.
            if target != spec["item"]:
                spec["item"] = target
                dock.setWindowTitle("  /  ".join(filter(None, [spec["kind"], spec["site"], spec["app"], target])))

    def toggle_navigation(self):
        """Show or hide the selected view beside the toolbar."""
        self.set_navigation(not self.show_navigation.isChecked())

    def set_navigation(self, expanded):
        """Keep the sidebar full height and restore its previous width on expansion."""

        # Save the user's width before replacing the tree with a narrow strip.
        if not expanded and self.sidebar.width() > 32 and self.isVisible():
            self.navigation_width = self.sidebar.width()
        self.show_navigation.setChecked(expanded)
        self.navigation_stack.setVisible(expanded)
        for title, action in self.navigation_actions.items():
            action.setChecked(expanded and title == self.navigation_page)
        self.nav_title.setVisible(expanded)

        # Restore the width independently of the last dock layout.
        if expanded:
            self.sidebar.setMinimumWidth(0)
            self.sidebar.setMaximumWidth(255)
            self.refresh_navigation()
            self.nav_toggle.setArrowType(Qt.LeftArrow)
            explain(self.nav_toggle, "Collapse the left panel. Keep the navigation icons visible.")
            self.nav_toggle.setAccessibleName("Collapse left panel")
            self.restore_navigation_width()

        # Leave a visible button so the user can restore the tree without the menu.
        else:
            self.sidebar.setFixedWidth(32)
            self.nav_toggle.setArrowType(Qt.RightArrow)
            explain(self.nav_toggle, "Show the last selected view in the left panel.")
            self.nav_toggle.setAccessibleName("Show left panel")
        self.nav_toggle.setToolTip(self.nav_toggle.accessibleName())

    def restore_navigation_width(self):
        """Reserve the previous width while Qt recalculates the adjacent dock sizes."""
        width = min(255, max(self.sidebar.minimumSizeHint().width(), self.navigation_width))
        self.sidebar.setFixedWidth(width)
        self.layout().activate()
        self.sidebar.setMinimumWidth(0)
        self.sidebar.setMaximumWidth(255)
        self.resizeDocks([self.sidebar], [width], Qt.Horizontal)

    def arrange(self, name):
        """Reposition existing dock widgets without reopening their contents."""
        self.update_layout_menu()

        # A window can close between opening the menu and choosing an action.
        if not self.layout_actions[name].isEnabled():
            return
        panes = [dock for dock, spec in self.windows.values()]

        # Capture the current width before removing docks changes the available space.
        if self.show_navigation.isChecked():
            self.navigation_width = self.sidebar.width()

        # Only floating windows can overlap.
        if name == "Cascade":
            self.cascade(panes)
            return
        self.setUpdatesEnabled(False)
        try:
            for pane in panes:
                pane.setFloating(False)
                self.removeDockWidget(pane)
            self.blank.hide()

            # Divide the panes into balanced rows without empty cells in the final row.
            if name == "Tiled":
                rows = isqrt(len(panes))
                columns = (len(panes) + rows - 1) // rows

                # A nearly square grid uses fewer columns for three, seven or eight panes.
                if columns > rows + 1:
                    rows += 1
                groups = []
                count, extra = divmod(len(panes), rows)
                start = 0
                for index in range(rows):
                    end = start + count + int(index < extra)
                    groups.append(panes[start:end])
                    start = end
                self.dock_groups(groups, Qt.Vertical)

            # Keep review windows in a separate column beside the other work.
            elif name == "Audit on right":
                self.dock_by_type("Audit trail", Qt.Horizontal)

            # Keep live output below the scripts and other views.
            else:
                self.dock_by_type("Console", Qt.Vertical)

            # Preserve a user-adjusted sidebar width across automatic layouts.
            if self.show_navigation.isChecked():
                self.restore_navigation_width()
        finally:
            self.setUpdatesEnabled(True)

    def dock_by_type(self, kind, orientation):
        """Put the selected kind in the second group. Preserve opening order within each group."""
        groups = [[], []]
        for dock, spec in self.windows.values():
            groups[int(spec["kind"] == kind)].append(dock)
        self.dock_groups(groups, orientation)

    def dock_groups(self, groups, orientation):
        """Split the workspace into equal rows or columns and divide each group evenly."""
        across = {Qt.Vertical: Qt.Horizontal, Qt.Horizontal: Qt.Vertical}[orientation]
        anchors = [group[0] for group in groups]
        self.addDockWidget(Qt.RightDockWidgetArea, anchors[0])
        for first, second in zip(anchors, anchors[1:]):
            self.splitDockWidget(first, second, orientation)
        for group in groups:
            for first, second in zip(group, group[1:]):
                self.splitDockWidget(first, second, across)
            for pane in group:
                pane.show()
            self.resizeDocks(group, [500] * len(group), across)
        self.resizeDocks(anchors, [500] * len(anchors), orientation)

    def cascade(self, panes):
        """Stack floating panes from the upper right towards the lower left of the workspace."""
        self.blank.show()
        for pane in panes:
            pane.setFloating(True)
            pane.show()
        self.layout().activate()
        area = self.blank.rect()
        origin = self.blank.mapToGlobal(area.topLeft())
        steps = len(panes) - 1
        minimum_width = max(pane.minimumSizeHint().width() for pane in panes)
        minimum_height = max(pane.minimumSizeHint().height() for pane in panes)
        space = min(area.width() - minimum_width, area.height() - minimum_height)
        shift = max(1, min(32, (space - 32) // max(1, steps)))
        width = max(minimum_width, area.width() - steps * shift - 24)
        height = max(minimum_height, area.height() - steps * shift - 40)
        for index, pane in enumerate(panes):
            pane.resize(width, height)
            pane.move(origin.x() + 8 + (steps - index) * shift, origin.y() + 4 + index * shift)
            pane.raise_()

    def expanded(self):
        """Return the names of expanded installation nodes."""
        expanded = []
        for index in range(self.tree.topLevelItemCount()):
            node = self.tree.topLevelItem(index)

            # A collapsed branch must stay closed after a refresh.
            if node.isExpanded():
                expanded.append(node.text(0))
        return expanded

    def populate(self):
        """Rebuild the tree without changing the target of any open window."""
        opened = self.expanded()
        self.tree.clear()
        for site in self.sites.values():
            root = QTreeWidgetItem(self.tree, [site.name])
            root.setIcon(0, self.style().standardIcon(QStyle.SP_DriveNetIcon))
            root.setToolTip(0, site.status)
            root.setWhatsThis(0, "Open this installation's menu for account operations.")
            for app in site.apps:
                child = QTreeWidgetItem(root, [app])
                child.setIcon(0, self.style().standardIcon(QStyle.SP_DirIcon))
                child.setWhatsThis(0, "Open the app menu to select a script, audit trail or console.")
            root.setExpanded(site.name in opened)
        message = f"{len(self.sites)} installations · Right-click an installation or app for actions."

        # A new workspace needs an obvious way to add its first site.
        if not self.sites:
            message = "Select New installation to add your first account."

        # Report failed imports without disclosing their contents.
        if self.errors:
            message = "Check the configuration files: " + ", ".join(self.errors)
        self.statusBar().showMessage(message)

    def build_menus(self):
        """Connect the File, Scripts and Help menus to the desktop actions."""
        bar = self.menuBar()
        bar.setNativeMenuBar(False)
        files = explain(bar.addMenu("File"), "Add installations and apps or change personal settings.")
        scripts = explain(bar.addMenu("Scripts"), "Create, import or export a local script.")
        help_menu = explain(bar.addMenu("Help"), "Read the guide or inspect a control.")
        for menu in (files, scripts, help_menu):
            menu.setToolTipsVisible(True)
        self.action(files, "Add installation…", "Save a new installation and its apps.", self.add_site)
        self.action(files, "Add app…", "Register a local app under an existing installation.", self.add_app)
        files.addSeparator()
        self.action(files, "Settings…", "Set colours, browser permission and storage folders.", self.preferences)
        self.action(scripts, "Create script", "Open a blank script in a new editor.",
                    self.create_script)
        self.action(scripts, "Import…", "Open a .paw file in a new editor without running it.", self.import_script)
        self.action(scripts, "Export…", "Save a copy of an open or saved script.", self.export_script)
        self.action(scripts, "New folder…", "Create a folder in the script library.", self.new_script_folder)
        self.action(help_menu, "Full Help", "Open the local guide in your browser.", self.full_help)
        self.action(help_menu, "What's this?", "Select a control to read its help.", QWhatsThis.enterWhatsThisMode)
        help_menu.addSeparator()
        self.action(help_menu, "About", "Show the Wizard version and connection mode.", self.about)
        self.reset_permission = QAction("Reset browser permission", self)
        self.reset_permission.triggered.connect(self.reset_browser_permission)

    def preferences(self):
        """Open personal settings and keep the active workspace connected."""
        SettingsDialog(self).exec()

    def about(self):
        """Show the release and current connection mode."""
        AboutDialog(self).exec()

    def full_help(self, checked=False, *, topic=""):
        """Open the guide at the requested topic. Ignore the Qt button state."""
        page = topic or "WizardHelp"
        path = Path(__file__).resolve().parents[1] / "source" / (page + ".html")

        # Give the user a path to check if the browser cannot open the guide.
        if not path.is_file() or not webbrowser.open_new_tab(path.as_uri()):
            QMessageBox.warning(self, "Full Help", f"Cannot open the guide. Check the browser and {path}.")

    def import_script(self):
        """Open the selected local script in its own editor. Leave other edits intact."""
        path = Editor.choose_file(self)

        # Cancel must leave the workspace unchanged.
        if path:
            self.open_view("Editor").widget().import_file(path, self.script_prefix())

    def export_script(self):
        """Select an editor or a library script and save a local copy."""
        ExportDialog(self).exec()

    def add_app(self):
        """Select an existing installation or explain how to add the first one."""

        # An app requires a configured account.
        if not self.sites:
            QMessageBox.information(self, "Add app", "Select File > Add installation first.")
            return
        AddAppDialog(self).exec()

    def add_site(self):
        """Open the installation form and register a saved site."""
        dialog = InstallationDialog(self)

        # Only saved profiles can appear in the tree.
        if dialog.exec() == QDialog.Accepted:
            self.sites[dialog.site.name] = dialog.site
            self.populate()
            self.tree.topLevelItem(len(self.sites)-1).setExpanded(True)
            self.refresh()

    def refresh(self):
        """Request fresh data once per site when network access is enabled."""

        # Offline mode supports local history and script editing.
        if not self.online:
            return
        for site in self.sites.values():

            # Prevent a double click from queuing duplicate requests.
            if site.name in self.busy:
                continue
            self.busy.add(site.name)
            reader = AccountReader(site)
            reader.response.ready.connect(self.received)
            QThreadPool.globalInstance().start(reader)

    @Slot(str, dict)
    def received(self, name, data):
        """Update the account cache and refresh the views of that installation."""
        self.busy.discard(name)
        site = self.sites[name]
        site.status = f"Received {len(data)} of 4 account resources"
        site.cpu = data.get("cpu", {})
        site.consoles = data.get("consoles", [])
        site.tasks = data.get("schedule", [])
        for app in data.get("webapps", []):
            domain = app.get("domain_name")

            # Use the remote app directory when the local profile has no override.
            if domain:
                site.directories[domain] = app.get("working_directory") or app.get("source_directory") or ""
                site.environments[domain] = app.get("virtualenv_path") or ""

            # Keep configured names as well as newly discovered domains.
            if domain and domain not in site.apps:
                site.apps.append(domain)
        self.populate()
        for dock, spec in self.windows.values():

            # Avoid changing windows connected to another installation.
            if spec["site"] == name and isinstance(dock.widget(), AccountView):

                # Capture the original launch settings before an idle console disappears.
                if spec["kind"] == "Console":
                    pane = dock.widget()
                    self.bind_session(pane)

                    # A successful inventory can reveal a closure before the next idle check.
                    if pane.live and "consoles" in data and not any(
                            str(record.get("id")) == spec["item"] for record in site.consoles):
                        self.snapshot(pane)
                dock.widget().update_data()

    def console_views(self, key):
        """Yield open terminal panes for one installation and remote ID."""
        for dock, spec in self.windows.values():
            pane = dock.widget()

            # Ignore missing installations and other console IDs.
            if spec["kind"] == "Console" and isinstance(pane, AccountView) and str(pane.cache.path) == key:
                yield pane

    def update_console_title(self, pane):
        """Keep the dock title and available actions consistent with the saved session."""
        spec = pane.spec
        session = spec["session"]
        dock = self.windows[spec["id"]][0]
        dock.setWindowTitle(" / ".join(filter(None, [spec["site"], spec["app"], session_label(spec)])))
        key = str(pane.cache.path)
        unavailable = session.get("terminated") or key in self.terminating
        pane.rename.setEnabled(not unavailable)
        pane.terminate.setEnabled(bool(self.online and not unavailable and not pane.missing))

        # A closed process cannot be stopped again or used for input.
        if session.get("terminated"):
            pane.live = False
            pane.missing = True
            pane.read.setEnabled(False)
            pane.browser.hide()
            pane.replace.hide()
            pane.notice = "Console terminated. Saved output only."
            explain(pane.read, "This console has stopped. Open a new console for live output.")
            explain(pane.rename, "This session has ended. Its saved name identifies the history.")
            explain(pane.terminate, "This console has already stopped.")

        # Server changes require an online connection and an existing session.
        elif not self.online or pane.missing:
            explain(pane.terminate, "Open an existing console online to stop its process.")

        # A second request must wait for the result of the first one.
        elif key in self.terminating:
            explain(pane.terminate, "Wait for the server to confirm termination.")

        # An active console can be stopped only after explicit confirmation.
        else:
            explain(pane.terminate, "Stop this console on the server. Running commands can lose unsaved work.")

    def rename_console(self, pane):
        """Save a friendly name locally without sending commands or changing audit records."""
        key = str(pane.cache.path)
        session = pane.spec["session"]
        dialog = ConsoleActionDialog(self, pane.spec)

        # Do not apply a delayed answer to a replacement session.
        if dialog.exec() != QDialog.Accepted or pane.spec["session"] is not session or session.get("terminated"):
            return
        session["name"] = dialog.name.text().strip()
        self.settings.setValue("sessions/" + pane.cache.path.stem, json.dumps(session))
        self.settings.sync()
        for view in self.console_views(key):
            self.update_console_title(view)
            view.update_data()

    def terminate_console(self, pane):
        """Confirm the target, audit the request and lock all views before sending it."""
        key = str(pane.cache.path)
        session = pane.spec["session"]

        # Do not race a change of remote ID or a pending termination.
        if not self.online or pane.missing or session.get("terminated") or key in self.terminating:
            return

        # A script or setup check can still send input to this session.
        if key in self.recovering or key in self.runner.reserved:
            self.statusBar().showMessage("Wait for the console check to finish before termination.", 6000)
            return
        dialog = ConsoleActionDialog(self, pane.spec, terminate=True)

        # Dismissal, cancellation and a change of session invalidate the confirmation.
        if (dialog.exec() != QDialog.Accepted or pane.spec["session"] is not session or pane.missing
                or key in self.recovering or key in self.terminating):
            return
        try:
            self.audit.session_event(pane.spec, "termination requested")

        # A request without a durable audit entry must not reach the server.
        except (sqlite3.Error, OSError):
            QMessageBox.warning(self, "Terminate console", "Cannot save the audit entry. No request was sent.")
            return
        self.terminating.add(key)
        self.cancel_startup_timer(key)
        self.startup_deadlines.pop(key, None)
        session["stop_requested"] = True
        self.settings.setValue("sessions/" + pane.cache.path.stem, json.dumps(session))
        self.settings.sync()
        for view in self.console_views(key):
            view.live = False
            view.read.setEnabled(False)
            view.browser.hide()
            view.replace.hide()
            view.notice = "Waiting for the server to confirm termination…"
            self.update_console_title(view)
            view.update_data()
        task = TerminateConsole(pane.site, pane.spec, key)
        task.response.ready.connect(self.termination_finished)
        QThreadPool.globalInstance().start(task)

    @Slot(str, dict)
    def termination_finished(self, key, result):
        """Keep saved output and report the confirmed or uncertain state to all views."""
        self.terminating.discard(key)
        spec = result["spec"]
        session = self.sessions[key]
        site = self.sites[spec["site"]]
        site.consoles = result.get("inventory", site.consoles)
        message = result.get("error", "")
        event = "termination uncertain"

        # A confirmed deletion or two matching absence checks close the original ID.
        if result["closed"]:
            session.update(terminated=True, ended=now(), waiting=False)
            session.pop("setup_check", None)
            session.pop("opening_app", None)
            event = "terminated"
            message += " Console closed."

            # Ignore a stale record while the server updates its list.
            site.consoles = [row for row in site.consoles if str(row["id"]) != spec["item"]]

        # The server still lists this exact ID. Require a fresh output read before input.
        elif result["active"]:
            session.pop("stop_requested", None)
            event = "termination failed"
            message += " Console still exists. Select Read latest output."

        # An ambiguous result must not trigger automatic replacement.
        else:
            message += " Status unknown. Check the console on PythonAnywhere."
        self.settings.setValue("sessions/" + Path(key).stem, json.dumps(session))
        self.settings.sync()
        try:
            self.audit.session_event(spec, event)
            self.refresh_console_audit(spec["site"])

        # Report the remote result even when the final local write fails.
        except (sqlite3.Error, OSError):
            message += " Cannot save the termination result in the audit trail."
        for view in self.console_views(key):
            # A closed process cannot supply more browser output.
            if result["closed"]:
                self.browsers.release(view, terminate=True)
            view.output.pending = ""
            view.live = False
            view.read.setEnabled(self.online)
            self.update_console_title(view)
            view.notice = message.strip()
            view.update_data()
        self.statusBar().showMessage(f"{site.name} / #{spec['item']} · {message.strip()}", 10000)

    def bind_session(self, pane):
        """Bind duplicate panes to the same saved console and start options."""
        key = str(pane.cache.path)
        identifier = pane.spec["item"]
        session = self.sessions.get(key)

        # Use the account-specific cache key to prevent reuse after a change of account.
        if not session:
            saved = self.settings.value("sessions/" + pane.cache.path.stem, "")
            try:
                session = json.loads(saved or "null")

            # Damaged metadata must not create a replacement with guessed settings.
            except ValueError:
                session = None

            # Preserve the profile that was active when this console first opened.
            if not session:
                try:
                    session = session_spec(self.folder, pane.spec, {})

                # A damaged profile must not stop the rest of the workspace from opening.
                except (ValueError, OSError, AttributeError):
                    pane.notice = "Cannot read the app profile. Check profiles.json and reopen the pane."
                    pane.read.setEnabled(False)
                    pane.update_data()
                    return
            session.pop("idle_policy", None)
            self.sessions[key] = session
        pane.spec["session"] = session

        # Older workspaces can lack the saved session metadata for the active account.
        if session.get("history") and pane.archive.isHidden():
            pane.restore_history()
        for record in pane.site.consoles:

            # Keep the server name separate so clearing the local name restores it.
            if str(record.get("id")) == identifier:
                session["server_name"] = record.get("name") or "Console"

                # A restored pane can open before the inventory arrives.
                if not session["executable"]:
                    for field in ("executable", "arguments", "working_directory"):
                        session[field] = session[field] or record.get(field) or ""
                    session["started"] = record.get("created") or session["started"]
        self.settings.setValue("sessions/" + pane.cache.path.stem, json.dumps(session))
        self.update_console_title(pane)

    def check_idle(self):
        """Check each inactive live session once per interval without submitting input."""
        for key in list(self.sessions):

            # Restoring a window or reading history cannot start recovery.
            if key in self.recovering or time.monotonic() - self.checked.get(key, time.monotonic()) < 900:
                continue
            for pane in self.console_views(key):

                # Never interrupt an active request or a command.
                if pane.live and pane.read.isEnabled() and pane.cache.path not in self.pending_commands.values():
                    self.snapshot(pane)
                    break

    def reset_browser_permission(self):
        """Remove the saved choice for all installations without opening a browser."""
        self.settings.remove("permissions/consoleBrowser")
        self.settings.sync()
        self.statusBar().showMessage("Browser permission reset. The Wizard will ask again.", 6000)

    def browser_allowed(self, pane):
        """Return consent for this launch. Save only an explicit answer with the box selected."""
        preference = "permissions/consoleBrowser"
        answer = self.settings.value(preference)

        # Ignore an absent or invalid preference so it can never grant permission.
        if answer not in ("yes", "no"):
            dialog = BrowserConsent(self, pane)
            dialog.exec()
            answer = dialog.answer

            # Dismissing the dialog must not save an answer.
            if answer and dialog.remember.isChecked():
                self.settings.setValue(preference, answer)
                self.settings.sync()
            dialog.deleteLater()
        return answer == "yes"

    def open_browser(self, pane):
        """Check permission for console startup and verify the process after the page opens."""

        # An offline workspace must not contact the server.
        if not self.online:
            return
        key = str(pane.cache.path)

        # Only a new or replacement process needs consent for browser startup.
        if pane.spec["session"].get("waiting") and not self.browser_allowed(pane):
            for view in self.console_views(key):
                view.notice = "Waiting for browser connection · Select Open PythonAnywhere to try again."

                # A saved refusal applies to future attempts until the user resets it.
                if self.settings.value("permissions/consoleBrowser") == "no":
                    view.notice = "Waiting for browser connection · Select Settings → Reset browser permission, then Open PythonAnywhere."
                view.update_data()
            return

        # Keep the manual link available when the desktop cannot launch a browser.
        if not pane.open_consoles():
            return

        # Opening the account list for a missing console must not initiate setup.
        if pane.spec["session"].get("waiting"):
            key = str(pane.cache.path)
            for view in self.console_views(key):
                view.browser.setEnabled(False)
                view.notice = "Waiting for browser connection · Sign in if necessary. The Wizard checks in five seconds."
                view.update_data()
            self.startup_deadlines[key] = time.monotonic() + 60
            self.schedule_startup(key, 5000)

    def schedule_startup(self, key, delay):
        """Schedule one check per console after the specified delay in milliseconds."""
        timer = self.startup_timers.get(key)

        # All panes share the same timer to prevent duplicate setup requests.
        if timer is None:
            timer = QTimer(self, singleShot=True)
            timer.timeout.connect(partial(self.browser_ready, key))
            self.startup_timers[key] = timer
        timer.start(delay)

    def cancel_startup_timer(self, key):
        """Discard the pending timer when a manual or automatic check begins."""
        timer = self.startup_timers.pop(key, None)

        # A manual read can start before the first scheduled check.
        if timer is not None:
            timer.stop()
            timer.deleteLater()

    def browser_ready(self, key):
        """Check the original ID if a waiting pane is still open."""
        self.cancel_startup_timer(key)
        views = list(self.console_views(key))
        for view in views:
            view.browser.setEnabled(True)

        # Closing a pane or completing a manual check must cancel the automatic check.
        if views and views[0].read.isEnabled() and (
                self.sessions[key].get("waiting") or self.sessions[key].get("opening_app")):
            self.snapshot(views[0])

    def request_replacement(self, pane):
        """Ask before replacing a session when the cause of closure is unknown."""
        session = pane.spec["session"]
        executable = session["executable"]

        # A window from an earlier build can have no saved executable.
        if not executable:
            executable, accepted = QInputDialog.getItem(
                self, "Console type", "No saved executable. Select the new console type.",
                ["bash", "python3", "psql"], 0, False)

            # Do not guess the original process when the user cancels.
            if not accepted:
                return
        message = (f"{pane.site.name} / {pane.spec['app']} · #{pane.spec['item']} · "
                   f"{executable} · {session['profile']}\n"
                   "Create a new console? The previous process can still be running. "
                   "The new process starts with the saved settings. It cannot restore runtime state.")

        # Cancellation must leave the account unchanged.
        if QMessageBox.question(self, "Replace console", message, QMessageBox.Yes | QMessageBox.Cancel,
                                QMessageBox.Cancel) == QMessageBox.Yes:
            session["executable"] = executable
            self.start_recovery(pane, "create")

    def start_recovery(self, pane, action):
        """Lock all views and queue one operation for the remote ID."""
        key = str(pane.cache.path)
        session = pane.spec["session"]

        # Prevent duplicate creation and respect deliberate termination.
        if not self.online or key in self.recovering or key in self.terminating or session.get("terminated"):
            return

        # Never carry an unfinished submission to another session.
        if pane.cache.path in self.pending_commands.values():
            pane.notice = "Wait for the command check to finish."
            pane.update_data()
            return

        # Save the attempt before the request. A timeout must never cause a second POST.
        if action == "create":
            session["attempted"] = True
            self.settings.setValue("sessions/" + pane.cache.path.stem, json.dumps(session))
            self.settings.sync()
        self.recovering.add(key)
        for view in self.console_views(key):
            view.live = False
            view.read.setEnabled(False)
            view.replace.hide()
            view.notice = "Checking the console environment…"

            # Indicate the allocation separately from environment verification.
            if action == "create":
                view.notice = "Creating a replacement…"
            view.update_data()
        task = RecoveryTask(pane.spec, pane.site.account, self.audit, action, key)
        task.response.ready.connect(self.recovered)
        QThreadPool.globalInstance().start(task)

    @Slot(str, dict)
    def recovered(self, key, result):
        """Apply one worker response to every pane that still refers to its original ID."""
        self.recovering.discard(key)
        spec = result["spec"]
        session = self.sessions[key]
        views = list(self.console_views(key))
        site = self.sites[spec["site"]]

        # Store a new ID even when the user closed all views during creation.
        if "new" in result:
            identifier = result["new"]
            started = now()
            history = session["history"] + [dict(id=spec["item"], started=session["started"],
                                                ended=session.get("ended", started))]
            updated = dict(session, history=history, started=started, waiting=True)
            updated.pop("ended", None)
            updated.pop("stop_requested", None)
            updated["server_name"] = result.get("record", {}).get("name") or "Console"
            updated.pop("attempted", None)
            updated.pop("opening_app", None)
            updated.pop("setup_check", None)
            cache = ConsoleCache(self.audit.path.parent, site, identifier)
            self.sessions[str(cache.path)] = updated
            self.checked.pop(key, None)
            self.settings.setValue("sessions/" + cache.path.stem, json.dumps(updated))
            self.settings.sync()
            site.consoles.append(dict(id=int(identifier), name=updated["server_name"], executable=session["executable"]))
            for pane in views:
                self.browsers.release(pane, terminate=True)
                pane.spec.update(item=identifier, session=updated)
                pane.cache = cache
                pane.output.reset_stream()
                pane.output.history.clear()
                pane.output.history_index = 0
                pane.output.pending = ""
                pane.command.clear()
                pane.missing = False
                pane.restore_history()
                self.update_console_title(pane)
                self.wait_browser(pane)

                # Show the new target even if the final audit write failed.
                if result.get("failed"):
                    pane.notice += " · Cannot save the replacement audit record."
                    pane.update_data()

            # All views share one remote process. Open its browser page only once.
            if views and not result.get("failed"):
                self.open_browser(views[0])
            return

        # Share the original challenge with every pane. A refresh must never repeat setup.
        if result.get("setup_check"):
            session["setup_check"] = result["setup_check"]
            self.settings.setValue("sessions/" + Path(key).stem, json.dumps(session))

        # A confirmed setup failure ends the pending check. Stop automatic reads.
        if result.get("failed") and "preview" in result:
            session.pop("setup_check", None)
            self.startup_deadlines.pop(key, None)
            self.settings.setValue("sessions/" + Path(key).stem, json.dumps(session))

        # Only a verified process can accept user commands.
        if "text" in result:
            session.pop("setup_check", None)
            self.startup_deadlines.pop(key, None)
            session["waiting"] = False
            session.pop("opening_app", None)
            self.settings.setValue("sessions/" + Path(key).stem, json.dumps(session))
            for pane in views:
                display = result.copy()

                # Replace the previous prompt when the user reopens a saved session.
                if pane.output.replay and result.get("stream"):
                    display["stream"] = "\r\x1b[2K" + result["stream"]
                self.deliver(pane.spec["id"], display)
            return
        # Wait for browser sign-in and delayed output. Stop on a definitive setup failure.
        retry = (result.get("waiting") or result.get("retry") or
                 ("preview" in result and result.get("setup_check")))
        polling = retry and views and time.monotonic() < self.startup_deadlines.get(key, 0)

        # Limit automatic checks to the startup period for this remote ID.
        if polling:
            self.schedule_startup(key, 3000)
        else:
            self.startup_deadlines.pop(key, None)
        for pane in views:
            pane.read.setEnabled(self.online)
            pane.browser.setEnabled(True)
            pane.browser.show()

            # A failed creation request can have reached the server. Never retry it automatically.
            if result["action"] == "create":
                pane.notice = "Cannot confirm creation. Check the console list and profile before retrying."
                pane.replace.show()

            # An empty console has no process to verify yet.
            elif result.get("waiting"):
                self.wait_browser(pane)

            # Show shell diagnostics while input stays locked. Keep the raw snapshot for overlap.
            elif "preview" in result:
                pane.notice = result["notice"]
                try:

                    # Keep setup echoes out of both the visible terminal and its saved replay.
                    if "stream" in result:
                        pane.output.append_stream(result["stream"], result["preview"])

                    # An idle prompt check can fail before the Wizard sends any setup command.
                    else:
                        pane.output.display_snapshot(result["preview"])
                    pane.cache.save(pane.output)

                # A display or cache error must not enable unverified input.
                except (ValueError, OSError):
                    pane.notice = "Cannot display or save setup output. Check the browser."

            # Keep the new process locked if the setup command failed.
            else:
                pane.notice = result.get("notice", "Cannot verify setup. Check the browser connection and profile.")

            # Ask for a manual read only after the automatic checks stop.
            if polling:
                pane.notice = "Waiting for browser connection · Sign in if necessary. Checking automatically."

                # Once setup starts, only the response is still outstanding.
                if result.get("setup_check"):
                    pane.notice = "Waiting for setup output · Checking automatically."

            # The HTTP status helps distinguish request limits from setup errors.
            if result.get("status"):
                pane.notice += f" HTTP {result['status']}."
            pane.update_data()

    def wait_browser(self, pane):
        """Offer the link to the new process and a check after the browser connects."""
        pane.live = False
        pane.browser.show()
        pane.read.setEnabled(self.online)
        pane.notice = "Waiting for browser connection · Open PythonAnywhere, then select Read latest output."
        pane.update_data()

    def read_console(self, pane):
        """Connect a restored dock or retry a disconnected page on an explicit refresh."""
        session = pane.spec["session"]

        # A new process requires permission. A saved or disconnected console can reconnect.
        if (self.online and not session.get("waiting") and not session.get("terminated")
                and not pane.missing and str(pane.cache.path) not in self.runner.reserved):
            page = pane.web

            # Do not reload an active stream or interrupt an existing command.
            if not page:
                self.browsers.open(pane.site, pane.spec["item"], pane)

            # Reload only a disconnected browser with no active submission.
            elif not page.stream.ready.is_set() and pane.cache.path not in self.pending_commands.values():
                page.view.load(page.url)
        self.snapshot(pane)

    def snapshot(self, pane, restoring=False):
        """Read a console by ID and route its response to the requesting dock."""

        # A script owns the console stream until the last response is recorded.
        if str(pane.cache.path) in self.runner.reserved:
            pane.notice = "Console reserved by a script. Read the output in the script window."
            pane.update_data()
            return

        # Avoid network calls offline and overlapping reads from the same pane.
        if not self.online or not pane.read.isEnabled() or str(pane.cache.path) in self.recovering:
            return
        session = pane.spec["session"]

        # An explicit app open must complete its directory check before enabling input.
        if session.get("waiting") or (session.get("opening_app") and not restoring):

            # A manual read after the browser connects can verify the new process.
            if restoring:
                self.wait_browser(pane)
            else:
                key = str(pane.cache.path)
                self.cancel_startup_timer(key)
                self.startup_deadlines.setdefault(key, time.monotonic() + 60)
                self.start_recovery(pane, "verify")
            return
        pane.read.setEnabled(False)
        pane.notice = "Refreshing…"
        pane.update_data()
        task = Snapshot(pane.site, pane.spec["item"], pane.spec["id"])
        task.reconnect = restoring or str(pane.cache.path) in self.checked or pane.missing
        task.allow_recovery = not restoring
        task.response.ready.connect(self.deliver)
        QThreadPool.globalInstance().start(task)

    def submit_command(self, pane):
        """Submit one user-entered line to the verified console in this pane."""
        command = pane.command.text()

        # Never send from a saved screen, a busy pane or an offline workspace.
        if not self.online or not pane.live or pane.command.isReadOnly():
            return

        # Keep the typed line local until the user sees the result of the idle check.
        if time.monotonic() - self.checked.get(str(pane.cache.path), time.monotonic()) >= 900:
            self.snapshot(pane)
            return

        # Reject pasted control characters that can submit additional commands.
        if any(ord(char) < 32 for char in command):
            pane.notice = "Enter one command at a time."
            pane.update_data()
            return
        key = pane.spec["id"]
        session = pane.cache.path

        # A second view of this console must not interleave two submissions.
        if session in self.pending_commands.values() or str(session) in self.runner.reserved:
            pane.notice = "Another window is sending a command to this console."
            pane.update_data()
            return

        # A restored pane needs an authenticated browser before its first submission.
        if not pane.web:
            self.browsers.open(pane.site, pane.spec["item"], pane)

        # Leave the typed line intact while the user signs in.
        if not pane.web or not pane.web.stream.ready.is_set():
            pane.notice = "Waiting for browser output. Sign in and press Enter again."
            pane.update_data()
            return
        self.pending_commands[key] = session
        worker = ConsoleInput(pane, self.audit, command)
        pane.output.begin_input(command)
        pane.read.setEnabled(False)
        pane.notice = "Sending…"
        pane.update_data()
        worker.response.ready.connect(self.deliver)
        QThreadPool.globalInstance().start(worker)

    @Slot(str, dict)
    def deliver(self, key, payload):
        """Show only the requested session's output and preserve it on errors."""

        # Only a command result can release its delivery lock.
        if payload.get("command_result"):
            self.pending_commands.pop(key, None)

        # The user can close a dock while a request is in progress.
        if key in self.windows:
            pane = self.windows[key][0].widget()
            path = str(pane.cache.path)

            # A late snapshot cannot unlock a replacement or change its output.
            if path in self.recovering or str(payload.get("remote", pane.spec["item"])) != pane.spec["item"]:
                return
            session = pane.spec["session"]

            # Ignore late replies while termination is pending or the remote ID is closed.
            if path in self.terminating or session.get("terminated"):
                return

            # A pending request cannot revive an ID that a separate check found closed.
            if session.get("ended") and payload.get("command_result"):
                pane.read.setEnabled(self.online)
                pane.notice = "Session closed. Command result unknown."
                pane.update_data()
                return
            pane.read.setEnabled(self.online)
            pane.live = False
            pane.output.pending = ""
            pane.missing = payload.get("missing", False)
            pane.browser.setVisible(self.online and payload.get("browser", False))

            pane.replace.setVisible(self.online and "text" not in payload and not session.get("terminated"))
            details = payload.get("details", {})

            # Retain arguments that were absent from the initial console list.
            if details and not session["history"]:
                for field in ("arguments", "executable", "working_directory"):

                    # A profile takes priority over a server default.
                    if not session[field] and details.get(field):
                        session[field] = details[field]
                self.settings.setValue("sessions/" + pane.cache.path.stem, json.dumps(session))

            # Remove a missing ID from both console selectors. Keep its saved pane.
            if pane.missing:
                self.browsers.release(pane, terminate=True)

                # Keep all other consoles available for the installation.
                pane.site.consoles = [row for row in pane.site.consoles
                                      if str(row.get("id")) != pane.spec["item"]]

                # A deliberate remote termination excludes automatic replacement.
                if payload.get("terminated"):
                    session["terminated"] = True
                    pane.replace.hide()
                    self.settings.setValue("sessions/" + pane.cache.path.stem, json.dumps(session))

                # Keep the original ID and close unfinished audit entries once.
                if not session.get("ended"):
                    try:
                        self.audit.session_event(pane.spec, "closed")
                        session["ended"] = now()
                        self.settings.setValue("sessions/" + pane.cache.path.stem, json.dumps(session))

                    # Block automatic allocation when the closure cannot be recorded.
                    except (sqlite3.Error, OSError):
                        pane.notice = "Cannot record the closure. Check audit storage."
                        pane.update_data()
                        return
                for view in self.console_views(path):
                    view.live = False
                    view.missing = True
                    view.replace.setVisible(self.online and not session.get("terminated"))
                    view.browser.setVisible(self.online)
                    view.notice = payload.get("notice", "Console not found.")
                    self.update_console_title(view)
                    view.update_data()

                # An absent ID alone cannot distinguish expiry from deliberate deletion.
                if (payload.get("expired") is True and payload.get("allow_recovery") and session["executable"]
                        and not session.get("terminated") and not session.get("stop_requested")
                        and not session.get("attempted")):
                    self.start_recovery(pane, "create")
                    return

            # A failed command can indicate closure. Check the ID without repeating input.
            if payload.get("check_closure"):
                self.snapshot(pane)
                return

            # Leave the old snapshot visible if the request failed.
            if isinstance(payload.get("text"), str):
                try:

                    # Setup and browser capture supply display text separately from the raw snapshot.
                    if "stream" in payload:
                        pane.output.append_stream(payload["stream"], payload["text"])
                        continuous = True
                    else:
                        continuous = pane.output.display_snapshot(payload["text"])
                    pane.live = self.online
                    self.checked[path] = time.monotonic()
                    pane.notice = payload.get("notice", "Latest output")

                    # A gap in the stream can invalidate earlier terminal state.
                    if not continuous:
                        pane.notice += " · Output gap. Screen reset."
                    pane.cache.save(pane.output)

                # Keep the previous screen visible when a sequence is invalid.
                except ValueError as error:
                    pane.notice = str(error)

                # A storage failure does not invalidate the on-screen output.
                except OSError:
                    pane.notice = "Cannot save this output."

            # Keep the saved screen separate from an unverified connection.
            else:
                pane.notice = payload.get("notice", "Refresh failed. Output may be out of date.")
            self.update_console_title(pane)
            pane.update_data()

    def console_rows(self, site, app):
        """Yield server records with saved names. Keep unassigned consoles available to all apps."""
        target = self.sites[site]
        for row in target.consoles:
            cache = ConsoleCache(self.audit.path.parent, target, row["id"])
            session = self.sessions.get(str(cache.path), {})

            # Read saved names before the user opens a pane after a restart.
            if not session:
                try:
                    session = json.loads(self.settings.value("sessions/" + cache.path.stem, "{}"))

                # Invalid metadata must not hide a server console.
                except (ValueError, TypeError):
                    session = {}

            # A stale inventory must not offer a deliberately terminated ID.
            if session.get("terminated"):
                continue

            # A Wizard console belongs to the app selected at creation.
            if app and session.get("app") and session["app"] != app:
                continue
            yield dict(row, name=session.get("name") or row.get("name"),
                       executable=session.get("console_type") or row.get("executable", ""))

    def new_console(self, site, app):
        """Ask for a target and start one allocation after the user confirms it."""

        # Prevent a second allocation while the first request is in progress.
        if not self.online or site in self.creating:
            self.statusBar().showMessage("Console creation is unavailable or already in progress.", 5000)
            return
        dialog = NewConsoleDialog(self, site, app)

        # Closing the dialog must leave the server and audit trail unchanged.
        if dialog.exec() != QDialog.Accepted:
            return
        self.creating.add(site)
        self.statusBar().showMessage(f"Creating a console for {site} / {dialog.spec['app']}…")
        task = RecoveryTask(dialog.spec, self.sites[site].account, self.audit, "new", site)
        task.response.ready.connect(self.console_created)
        QThreadPool.globalInstance().start(task)

    def refresh_console_audit(self, site):
        """Update open audit windows after a creation or termination attempt."""
        for dock, view in self.windows.values():

            # Refresh open audit windows that include this account, even after a timeout.
            if isinstance(dock.widget(), AuditView) and view["site"] in ("", site):
                dock.widget().refresh()

    @Slot(str, dict)
    def console_created(self, site, result):
        """Save the new ID and profile, update the list and open the waiting pane."""
        self.creating.discard(site)
        self.statusBar().clearMessage()

        self.refresh_console_audit(site)

        # A timeout can follow a successful allocation. Do not repeat the request.
        if "new" not in result:
            message = "Cannot confirm creation. Check the account and audit storage before you try again."

            # Include the status code without exposing the server response.
            if result.get("status"):
                message = f"HTTP {result['status']}. " + message
            QMessageBox.warning(self, "New console", message)
            return
        identifier = result["new"]
        target = self.sites[site]
        spec = result["spec"]
        session = spec["session"]
        record = result["record"]
        session["started"] = record.get("created") or now()
        session["server_name"] = record.get("name") or "Console"
        cache = ConsoleCache(self.audit.path.parent, target, identifier)
        self.sessions[str(cache.path)] = session
        self.settings.setValue("sessions/" + cache.path.stem, json.dumps(session))
        self.settings.sync()
        target.consoles = result.get("inventory", target.consoles)

        # A new record can reach the list after the creation response.
        if not any(str(row["id"]) == identifier for row in target.consoles):
            target.consoles.append(dict(record, executable=session["executable"]))
        dock = self.open_view("Console", site, spec["app"], identifier)
        dock.raise_()

        # Launch only after creation. A workspace restore must not start a process.
        if isinstance(dock.widget(), AccountView) and not result.get("failed"):
            self.open_browser(dock.widget())

        # Keep the confirmed ID visible when the final audit write fails.
        if result.get("failed"):
            QMessageBox.warning(self, "New console", f"Console #{identifier} exists. Cannot save the audit result.")

    def choose(self, kind, site="", app=""):
        """Ask for the target of a toolbar or context menu operation."""

        # Offer setup instead of an empty selector.
        if not self.sites:
            self.add_site()
            return
        dialog = TargetDialog(self, kind, site, app)

        # Cancelling must leave all existing panes unchanged.
        if dialog.exec() == QDialog.Accepted:

            # The toolbar selection opens the same confirmation form as the app menu.
            if kind == "Console" and dialog.target[3] == "new":
                self.new_console(*dialog.target[1:3])
                return
            self.open_view(*dialog.target)

    def context(self, point):
        """Open the action menu for the item under the pointer."""
        node = self.tree.itemAt(point)

        # Ignore unused space in the tree.
        if not node:
            return
        site, app = node.text(0), ""

        # App nodes supply the target without changing another open session.
        if node.parent():
            site, app = node.parent().text(0), site
        menu = QMenu(self)
        menu.setToolTipsVisible(True)
        self.action(menu, "Execute script…", "Select a script for review.",
                    partial(self.choose, "Scripts", site, app))
        self.action(menu, "Audit trail", "Inspect saved executions.",
                    partial(self.open_view, "Audit trail", site, app))
        consoles = menu.addMenu("Open console")
        consoles.setToolTipsVisible(True)
        for row in self.console_rows(site, app):
            self.action(consoles, console_label(row).replace("&", "&&"), "Read this account console.",
                        partial(self.open_view, "Console", site, app, str(row["id"])))
        self.action(consoles, "New console…", "Choose an app, console type and optional name.",
                    partial(self.new_console, site, app)).setEnabled(self.online and site not in self.creating)
        menu.addSeparator()

        self.action(menu, "File explorer", "Browse remote files and download a local copy.",
                    partial(self.open_view, "File explorer", site, app))

        # Profiles belong to one app, not to the server account.
        if app:
            self.action(menu, "Log analyser", "Inspect local copies of app logs.",
                        partial(self.open_view, "Log analyser", site, app))
            self.action(menu, "App settings", "Edit the local app profiles.",
                        partial(self.open_view, "App settings", site, app))
        for kind in ("Installation", "Statistics", "Scheduled tasks"):
            self.action(menu, kind, "View account information.", partial(self.open_view, kind, site))
        menu.exec(self.tree.viewport().mapToGlobal(point))
        menu.deleteLater()

    def open_app_console(self, pane):
        """Apply the app profile on an explicit open. Leave other active views unchanged."""
        spec = pane.spec
        session = spec["session"]
        key = str(pane.cache.path)
        try:
            profile = session_spec(self.folder, spec, {
                "working_directory": pane.site.directories.get(spec["app"], ""),
                "virtualenv_path": pane.site.environments.get(spec["app"], "")})

        # An unreadable profile must not send a command with guessed settings.
        except (ValueError, OSError, AttributeError):
            pane.notice = "Cannot read the app profile. Check App settings and reopen this pane."
            pane.read.setEnabled(False)
            pane.update_data()
            return
        directory = profile["working_directory"]

        # An environment can apply to Bash even when the profile has no remote directory.
        if not directory and not (profile["environment"] and
                                  Path(session["executable"]).name in ("", ".", "bash")):
            self.snapshot(pane)
            return
        others = []

        # Check all open panes before changing a shared process.
        for view in self.console_views(key):

            # Changing a shared process can redirect commands from another app.
            if view is not pane and (view.spec["app"] != spec["app"] or
                                     session["working_directory"] != directory or
                                     session["environment"] != profile["environment"]):
                pane.notice = "This console is in use with different settings. Open a new console for this app."
                pane.read.setEnabled(False)
                pane.update_data()
                return

            # Count only panes that were open before this request.
            if view is not pane:
                others.append(view)

        # A second view of the same process must not repeat the directory change.
        if others:
            self.snapshot(pane)
            return

        # Do not overwrite an outstanding challenge or change a busy process.
        if key in self.recovering or key in self.runner.reserved or pane.cache.path in self.pending_commands.values():
            pane.notice = "Console busy. Reopen this pane after the command finishes."
            pane.read.setEnabled(False)
            pane.update_data()
            return

        # Use the latest app settings when the user opens an existing console.
        if not session.get("setup_check"):
            for field in ("profile", "working_directory", "environment", "django"):
                session[field] = profile[field]
        session["opening_app"] = True
        self.snapshot(pane)

    def open_view(self, kind, site="", app="", item="", saved=None):
        """Create an independent dock with a durable identity and selected target."""
        spec = saved or dict(kind=kind, site=site, app=app, item=item, id=uuid.uuid4().hex)
        title = "  /  ".join(filter(None, [kind, site, app, item]))
        # Identify a combined audit view even when the installation filter is empty.
        if kind == "Audit trail" and not site:
            title = "Audit trail  /  All installations"
        dock = Dock(title, self)
        dock.setAllowedAreas(Qt.RightDockWidgetArea | Qt.TopDockWidgetArea | Qt.BottomDockWidgetArea)
        dock.setObjectName(spec["id"])
        dock.setAttribute(Qt.WA_DeleteOnClose)
        dock.removed.connect(self.remove_view)

        # Preserve the target when its configuration is missing.
        if site and site not in self.sites:
            panel = QLabel("Installation unavailable. Check the configuration folder.")
        else:
            try:
                panel = self.views[kind](self, spec)

            # Leave other panels available if this file cannot be read.
            except (OSError, ValueError, sqlite3.Error) as error:
                panel = QLabel(str(error))
        dock.setWidget(panel)
        self.blank.hide()
        self.addDockWidget(Qt.RightDockWidgetArea, dock, Qt.Horizontal)
        self.windows[spec["id"]] = (dock, spec)

        # Register the dock before requesting output so fast replies reach it.
        if kind == "Console" and isinstance(panel, AccountView):
            self.bind_session(panel)
            session = spec.get("session", {})

            panel.update_data()

            # Opening saved history cannot contact a terminated process.
            if session.get("terminated") or str(panel.cache.path) in self.terminating:
                panel.read.setEnabled(False)

            # Show the current run without changing its directory or sending setup commands.
            elif str(panel.cache.path) in self.runner.reserved:

                # Restore saved windows without starting a browser.
                if saved is None and self.online:
                    self.browsers.open(panel.site, item, panel)
                panel.update_data()

            # A second view must not run setup while the first waits for a browser.
            elif panel.spec.get("session", {}).get("waiting") and self.online:
                self.wait_browser(panel)

            # Only a user action can change the directory of an existing process.
            elif app and self.online and saved is None and session and panel.read.isEnabled():
                self.browsers.open(panel.site, item, panel)
                self.open_app_console(panel)

            # A restored pane reads its output without sending a setup command.
            else:

                # An explicit console open can start a browser. A restored window must not.
                if saved is None and self.online:
                    self.browsers.open(panel.site, item, panel)
                self.snapshot(panel, restoring=saved is not None)

        # Reserve most of the workspace for the first view.
        if len(self.windows) == 1:
            self.resizeDocks([self.sidebar, dock], [230, 850], Qt.Horizontal)

        # Allow adjacent windows to share the available width.
        else:
            panes = [pair[0] for pair in self.windows.values()]
            self.resizeDocks(panes, [400] * len(panes), Qt.Horizontal)
        return dock

    def remove_view(self, key):
        """Forget a closed window without changing its remote session."""
        removed = self.windows.pop(key, None)

        # Closing the final view must stop checks for this remote process.
        if removed and removed[1]["kind"] == "Console" and isinstance(removed[0].widget(), AccountView):
            self.browsers.release(removed[0].widget())
            path = str(removed[0].widget().cache.path)

            # A second view can still need the outstanding check.
            if not any(self.console_views(path)):
                self.cancel_startup_timer(path)
                self.startup_deadlines.pop(path, None)
        self.blank.setVisible(all(dock.isFloating() for dock, spec in self.windows.values()))

    def restore_workspace(self):
        """Recreate all dock IDs before Qt restores the saved layout."""
        try:
            saved = json.loads(self.settings.value("workspace", "{}"))

        # A damaged layout must not block access to the audit database.
        except (TypeError, ValueError):
            self.statusBar().showMessage("Cannot read the saved layout. Open the required windows again.")
            return
        for index in range(self.tree.topLevelItemCount()):
            node = self.tree.topLevelItem(index)
            node.setExpanded(node.text(0) in saved.get("tree", list(self.sites)))
        for spec in saved.get("docks", []):

            # Ignore views removed in a different application version.
            if spec["kind"] in self.views:
                self.open_view(spec["kind"], spec["site"], spec["app"], spec["item"], spec)

        # A new workspace uses the default geometry.
        if self.settings.contains("geometry"):
            self.restoreGeometry(self.settings.value("geometry"))
            self.restoreState(self.settings.value("layout"))

            # Floating windows need a central area underneath the stack.
            if all(dock.isFloating() for dock, spec in self.windows.values()):
                self.blank.show()

    def closeEvent(self, event):
        """Save layout and tree states after checking for unsaved scripts."""
        # The audit database and prompt handlers must stay available during a run.
        if self.runner.task:
            self.statusBar().showMessage("Wait for the script to finish before closing the Wizard.", 8000)
            event.ignore()
            return
        specs = []
        for dock, spec in self.windows.values():
            panel = dock.widget()

            # Stop shutdown if the user wants to keep editing.
            if isinstance(panel, Editor) and not panel.discard():
                event.ignore()
                return

            # Keep the expansion state separate for each audit pane.
            if isinstance(panel, AuditView):
                panel.remember()
            specs.append(spec)
        for key in list(self.startup_timers):
            self.cancel_startup_timer(key)
        self.startup_deadlines.clear()
        self.settings.setValue("workspace", json.dumps(dict(tree=self.expanded(), docks=specs)))
        # Save the last usable tree width even when the tree is currently collapsed.
        if self.show_navigation.isChecked() and self.isVisible():
            self.navigation_width = self.sidebar.width()
        self.settings.setValue("navigation/scriptFolders", sorted(self.script_list.expanded_paths()))
        self.settings.setValue("navigation/page", self.navigation_page)
        self.settings.setValue("navigation/width", self.navigation_width)
        self.settings.setValue("navigation/expanded", self.show_navigation.isChecked())
        self.settings.setValue("geometry", self.saveGeometry())
        self.settings.setValue("layout", self.saveState())
        self.settings.sync()
        self.browsers.shutdown()
        event.accept()
