"""Browse PythonAnywhere folders and copy files to the local computer."""

from contextlib import closing
from pathlib import PurePosixPath
from urllib.parse import quote

import requests
from PySide6.QtCore import Qt, QThreadPool, QRunnable, Slot, QSaveFile, QIODevice
from PySide6.QtWidgets import (QWidget, QHBoxLayout, QVBoxLayout, QLineEdit, QLabel,
                               QTreeWidget, QTreeWidgetItem, QSplitter, QFileDialog, QStyle)

from dialogs import explain
from installations import Response
from panels import button, text_area
from recovery import session_spec


def children(folder, paths):
    """Return immediate child names and folder flags from absolute or relative tree entries."""
    entries = {}
    for name in paths:
        path = PurePosixPath(name)

        # Keep absolute results inside the requested directory.
        if path.is_absolute():

            # Ignore unrelated server entries.
            if not path.is_relative_to(folder):
                continue
            path = path.relative_to(folder)

        # A server can include the directory itself. Never follow parent references.
        if not path.parts or ".." in path.parts:
            continue
        child = path.parts[0]
        entries[child] = entries.get(child, False) or len(path.parts) > 1 or name.endswith("/")
    return entries


class FileTask(QRunnable):
    """Perform one directory read, preview or download outside the GUI thread."""

    def __init__(self, account, app, root, path, action, destination):
        """Copy the target, operation and optional local destination for the worker."""
        super().__init__()
        self.account, self.app, self.root = account, app, root
        self.path, self.action, self.destination = path, action, destination
        self.response = Response()

    def run(self):
        """Send the result or a diagnostic without exposing credentials or file contents in errors."""
        try:
            result = self.read()

        # A failed request must not replace the previous listing or local file.
        except requests.RequestException as error:
            code = getattr(error.response, "status_code", None)
            result = {"error": "Cannot read the server path. Check the connection and permissions."}

            # Display only the HTTP code from the server.
            if code:
                result["error"] += f" HTTP {code}."

        # A missing app directory requires an explicit setting.
        except (ValueError, TypeError, AttributeError):
            result = {"error": "Cannot read the folder. Check the remote directory in App settings."}

        # A local write failure leaves the original file intact.
        except OSError:
            result = {"error": "Cannot save the download. Check the destination and free space."}
        self.response.ready.emit(self.action, result)

    def read(self):
        """Resolve the app root and return folder contents, preview text or download status."""
        root = self.root

        # A restored view can start before the installation inventory arrives.
        if not root and self.app:
            record = self.account.read_resource("webapps/" + quote(self.app, safe=""))
            root = record.get("working_directory") or record.get("source_directory")

        # Never substitute the account home for a missing application directory.
        if not root or not root.startswith("/") or ".." in PurePosixPath(root).parts:
            raise ValueError("Invalid app directory.")
        root = PurePosixPath(root)
        path = PurePosixPath(self.path or root)

        # A typed path or an old workspace entry must stay inside the selected root.
        if not path.is_relative_to(root) or ".." in path.parts:
            return {"error": f"Select a folder inside {root}."}

        # The tree endpoint also includes descendants. Show one level per request.
        if self.action == "list":
            paths = self.account.directory_tree(str(path))
            return dict(root=str(root), path=str(path), entries=children(path, paths), limited=len(paths) >= 1000)
        with closing(self.account.file_chunks(str(path))) as chunks:

            # Read one extra byte to distinguish a complete file from a partial preview.
            if self.action == "preview":
                data = bytearray()
                for block in chunks:
                    data.extend(block[:65537 - len(data)])

                    # Stop the download when the preview has enough data.
                    if len(data) > 65536:
                        break

                # Binary data must not be interpreted as document text.
                if b"\x00" in data:
                    return {"error": "Binary file. Select Download to save a copy."}
                return dict(text=data[:65536].decode("utf-8", errors="replace"), limited=len(data) > 65536)
            output = QSaveFile(self.destination)

            # Write to a temporary file until the entire response arrives.
            if not output.open(QIODevice.WriteOnly):
                raise OSError("Cannot create local file.")
            for block in chunks:

                # A partial write must never replace the destination.
                if output.write(block) != len(block):
                    output.cancelWriting()
                    raise OSError("Incomplete local write.")

            # Report success only after the local file replaces the temporary file.
            if not output.commit():
                raise OSError("Cannot finish download.")
        return {"destination": self.destination}


class FileExplorer(QWidget):
    """Browse a fixed installation or app root in an independent dock."""

    def __init__(self, host, spec):
        """Restore the folder and filter. Never open a file or download it on startup."""
        super().__init__()
        self.spec = spec
        self.site = host.sites[spec["site"]]
        self.online = host.online
        self.busy = False
        app = spec["app"]
        self.root = f"/home/{self.site.account.username}"

        # Use the same remote directory as the selected app's console.
        if app:
            profile = session_spec(host.folder, spec, {"working_directory": self.site.directories.get(app, "")})
            self.root = profile["working_directory"]
        self.folder = spec.get("folder") or self.root
        layout = QVBoxLayout(self)
        row = QHBoxLayout()
        layout.addLayout(row)
        self.home = button(row, "Root", "Return to the app folder or account home.", self.go_root)
        self.up = button(row, "Up", "Go up one folder. This action stops at the root.", self.go_up)
        self.path = explain(QLineEdit(self.folder), "Enter an absolute remote folder and press Enter.")
        self.path.returnPressed.connect(self.reload)
        row.addWidget(self.path, 1)
        self.refresh = button(row, "Refresh", "Read the folder in the address field.", self.reload)
        self.search = explain(QLineEdit(), "Filter the current folder by part of a name.")
        self.search.setPlaceholderText("Filter files and folders")
        self.search.setClearButtonEnabled(True)
        self.search.setText(spec.get("filter", ""))
        layout.addWidget(self.search)
        splitter = QSplitter(Qt.Vertical)
        layout.addWidget(splitter)
        self.files = explain(QTreeWidget(), "Double-click a folder to open it or a file to preview it.")
        self.files.setHeaderLabels(["Name", "Type"])
        self.files.setRootIsDecorated(False)
        self.files.setColumnWidth(0, 340)
        self.files.itemActivated.connect(self.activate)
        self.search.textChanged.connect(self.filter_names)
        splitter.addWidget(self.files)
        self.preview = text_area("Read the first 64 KiB as plain text. No file runs in this window.")
        self.preview.setPlaceholderText("Select a file and choose Preview.")
        splitter.addWidget(self.preview)
        self.files.itemSelectionChanged.connect(self.selection_changed)
        row = QHBoxLayout()
        layout.addLayout(row)
        self.status = explain(QLabel(), "Check the request result and any limits on the list or preview.")
        self.status.setTextFormat(Qt.PlainText)
        self.status.setWordWrap(True)
        row.addWidget(self.status, 1)
        self.open_file = button(row, "Preview", "Select a file to read up to 64 KiB.", self.preview_file)
        self.download = button(row, "Download…", "Select a file and save a copy on this computer.", self.save_file)
        self.controls()

        # Offline restoration must not send any API requests.
        if self.online:
            self.reload()

        # Explain how to enable all remote file operations.
        else:
            self.status.setText("Offline. Restart online to browse remote files.")

    def selection_changed(self):
        """Remove the old preview before a different file can be downloaded."""
        self.preview.clear()
        self.controls()

    def controls(self):
        """Enable actions only for a valid selection and an idle connection."""
        ready = self.online and not self.busy
        self.home.setEnabled(ready)
        self.up.setEnabled(ready and bool(self.root) and self.folder != self.root)
        self.refresh.setEnabled(ready)
        self.path.setEnabled(ready)
        self.files.setEnabled(ready)
        self.search.setEnabled(ready)
        item = self.files.currentItem()
        selected = bool(ready and item and item.isSelected() and not item.data(0, Qt.UserRole))
        self.open_file.setEnabled(selected)
        self.download.setEnabled(selected)

    def go_root(self):
        """List the original installation or app directory."""
        self.start("list", self.root)

    def go_up(self):
        """List the parent of the current directory."""
        self.start("list", str(PurePosixPath(self.folder).parent))

    def reload(self):
        """Read the remote directory in the address field."""
        self.start("list", self.path.text() or self.root)

    def filter_names(self):
        """Save the filter and hide unmatched names without a network request."""
        query = self.search.text()
        self.spec["filter"] = query
        self.files.clearSelection()
        self.preview.clear()
        for index in range(self.files.topLevelItemCount()):
            item = self.files.topLevelItem(index)
            item.setHidden(query.casefold() not in item.text(0).casefold())

    def activate(self, item, column):
        """Open the activated folder or preview the activated file in either column."""
        path = str(PurePosixPath(self.folder, item.text(0)))

        # A directory requires another listing. A file requires an explicit preview.
        if item.data(0, Qt.UserRole):
            self.start("list", path)

        # Files open as plain text without execution.
        else:
            self.start("preview", path)

    def preview_file(self):
        """Read the selected file as plain text."""
        self.activate(self.files.currentItem(), 0)

    def save_file(self):
        """Ask for a local destination. Cancellation leaves the server and local disk unchanged."""
        name = self.files.currentItem().text(0)
        path = str(PurePosixPath(self.folder, name))
        destination, _ = QFileDialog.getSaveFileName(self, "Download file", name)

        # Only a confirmed destination can start the file transfer.
        if destination:
            self.start("download", path, destination)

    def start(self, action, path, destination=""):
        """Submit one read for this pane. Disable conflicting operations until completion."""

        # Reject repeated activation and offline requests.
        if self.busy or not self.online:
            return
        self.busy = True
        self.controls()

        # Clear the previous text before retrying a preview that can fail.
        if action == "preview":
            self.preview.clear()
        self.status.setText("Reading…")
        job = FileTask(self.site.account, self.spec["app"], self.root, path, action, destination)
        job.response.ready.connect(self.completed)
        QThreadPool.globalInstance().start(job)

    @Slot(str, dict)
    def completed(self, action, result):
        """Display the result in this pane and retain the previous folder on failure."""
        self.busy = False

        # An error must not associate the old list with a different folder.
        if "error" in result:
            self.path.setText(self.folder)
            self.status.setText(result["error"])

        # Replace the rows only after a successful directory request.
        elif action == "list":
            self.root = result["root"]
            self.folder = self.spec["folder"] = result["path"]
            self.path.setText(self.folder)
            self.files.clear()
            entries = result["entries"]
            for folder in (True, False):
                for name in sorted(entries, key=str.casefold):

                    # List directories first and show each name only once.
                    if entries[name] != folder:
                        continue
                    icon, label = {True: (QStyle.SP_DirIcon, "Folder"), False: (QStyle.SP_FileIcon, "File")}[folder]
                    item = QTreeWidgetItem(self.files, [name, label])
                    item.setData(0, Qt.UserRole, folder)
                    item.setIcon(0, self.style().standardIcon(icon))
            self.filter_names()
            self.status.setText(f"{len(entries)} items")

            # The API can omit paths after the first 1000 results.
            if result["limited"]:
                self.status.setText("List may be incomplete. Open a subfolder to see more.")

        # The plain text view cannot execute downloaded content.
        elif action == "preview":
            self.preview.setPlainText(result["text"])
            self.status.setText("Preview")

            # Avoid presenting the first block as the complete file.
            if result["limited"]:
                self.status.setText("Preview limited to 64 KiB.")

        # Only a committed local file produces a download confirmation.
        else:
            self.status.setText("Saved " + result["destination"])
        self.controls()
