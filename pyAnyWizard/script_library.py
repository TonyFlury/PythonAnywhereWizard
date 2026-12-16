"""Organise local scripts by their paths relative to the script library."""

from pathlib import Path
import re

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QLineEdit, QMenu, QTreeWidget, QTreeWidgetItem

from dialogs import Form, explain
from icons import action_icon


def linked(path):
    """Return True for a symbolic link or a Windows directory junction."""
    return path.is_symlink() or (hasattr(path, "is_junction") and path.is_junction())


def library_path(root, name, folder=False):
    """Return a local path. Raise ValueError for unsafe names or links."""
    parts = name.split("/")

    # Accept the same relative names on all supported systems.
    if not name.isprintable() or re.search(r'[<>:"\\|?*]', name):
        raise ValueError("Enter a relative path. Use / between folders.")

    # Script files require a name before the extension.
    if not folder and Path(name).suffix != ".paw":
        raise ValueError("Enter a file name with the .paw extension.")
    path = root

    # A replacement library link could redirect an open workspace.
    if linked(root):
        raise ValueError("Select a local script library without links.")
    for part in parts:

        # Reject empty components, parent references and names that Windows can change.
        if (not part or part.endswith(".") or part != part.strip()
                or re.fullmatch(r"CON|AUX|NUL|PRN|COM[1-9]|LPT[1-9]", part.partition(".")[0], re.I)):
            raise ValueError("Enter a valid folder or file name. Do not use . or .. in the path.")
        path = path / part

        # Do not follow links when reading, writing or restoring a script.
        if linked(path):
            raise ValueError("The script library cannot use links.")

    # A directory can have a .paw suffix. Never treat it as a script.
    if not folder and path.exists() and not path.is_file():
        raise ValueError("Select a script file.")
    return path


DJANGO_DEPLOY = "Django/deploy.paw"


def install_default_script(root, settings):
    """Install the Django script once per library. Report file errors to the caller."""
    key = "scripts/djangoDeployLibraries"
    libraries = settings.value(key, [], type=list)
    location = str(root.absolute())

    # Respect a script that the user moved or removed after installation.
    if location in libraries:
        return
    target = library_path(root, DJANGO_DEPLOY)

    # Keep an existing script, including a local version with different commands.
    if not target.exists():
        data = (Path(__file__).parent / "default_scripts" / DJANGO_DEPLOY).read_bytes()
        target.parent.mkdir(mode=0o700, exist_ok=True)
        with target.open("xb") as stream:
            stream.write(data)
    settings.setValue(key, [*libraries, location])


def library_entries(root):
    """Yield each folder and script as a relative name and a folder flag."""
    pending = [root]

    # Visit only local folders. Read each folder before its children.
    while pending:
        directory = pending.pop()

        # Keep linked directories outside the library.
        if linked(directory):
            continue
        for path in sorted(directory.iterdir(), key=entry_order):
            name = path.relative_to(root).as_posix()
            folder = path.is_dir()
            try:
                library_path(root, name, folder)

            # Ignore unrelated files and links in a library that other tools also use.
            except ValueError:
                continue

            # Include empty folders so users can add scripts to them.
            if folder:
                pending.append(path)
                yield name, True

            # Skip special files that cannot supply script text.
            elif path.is_file():
                yield name, False


def entry_order(path):
    """Put folders before files and sort names without regard to case."""
    return not path.is_dir(), path.name.casefold()


def script_names(root):
    """Return sorted relative paths for the script and export selectors."""
    names = []
    for name, folder in library_entries(root):

        # Only files can be reviewed or exported.
        if not folder:
            names.append(name)
    return sorted(names, key=str.casefold)


class LibraryDialog(Form):
    """Create a folder or move an existing library item without replacing another item."""

    def __init__(self, tree, prefix="", source=""):
        """Show the selected source or the parent folder in the path field."""
        self.tree = tree
        self.source = source
        title = "New folder"
        action = "Create folder"
        description = "Enter a folder path from the script library. Use / between folders."

        # Moving a script can change the relative paths of its subscripts.
        if source:
            title = "Move or rename"
            action = "Move or rename"
            description = (f"Change the library path of {source}. A folder move includes all its contents. "
                           "Check subscript paths after the change. The Wizard does not update script text.")
        super().__init__(title, description, action, tree.host)
        self.path = self.field("Library path", QLineEdit(source or prefix),
                               "Enter a relative path. Keep the .paw extension for a script.")

    def apply(self):
        """Create or move the item. Report a conflict before changing any open path."""
        root = self.tree.host.library
        name = self.path.text().strip()
        folder = not self.source or self.source in self.tree.folders
        target = library_path(root, name, folder)

        # Never replace an existing file or folder.
        if target.exists():
            raise ValueError("That path already exists. Enter a different name.")

        # A move affects the file and the windows that refer to its old path.
        if self.source:
            old = library_path(root, self.source, folder)

            # A folder cannot become its own child.
            if old in target.parents:
                raise ValueError("Select a destination outside this folder.")
            old.rename(target)
            self.tree.host.move_script_views(self.source, name)

        # Create intermediate folders only for an explicit folder request.
        else:
            target.mkdir(mode=0o700, parents=True)
        self.tree.reload(name, self.source)


class ScriptTree(QTreeWidget):
    """Show the local script hierarchy and keep the state of each folder."""

    def __init__(self, host):
        """Connect keyboard and pointer actions to the workspace and restore folder choices."""
        super().__init__()
        self.host = host
        self.folders = {}
        self.expanded_names = set(host.settings.value("navigation/scriptFolders", [], type=list))
        self.setHeaderHidden(True)
        self.setTextElideMode(Qt.ElideMiddle)
        self.setContextMenuPolicy(Qt.CustomContextMenu)
        self.customContextMenuRequested.connect(self.menu)
        self.itemActivated.connect(self.open_item)
        explain(self, "Right-click to add or move items. Double-click a script or press Enter to edit it.")

    def expanded_paths(self):
        """Return expanded paths, including expanded folders below collapsed parents."""
        names = self.expanded_names.copy()
        for name, item in self.folders.items():

            # Save the latest state even if an ancestor hides this item.
            if item.isExpanded():
                names.add(name)
            else:
                names.discard(name)
        return names

    def reload(self, reveal="", moved=""):
        """Rebuild the tree. Restore the selection or show a new or moved item."""
        expanded = self.expanded_paths()

        # Move the saved state of all descendants with their parent.
        if moved:
            expanded = {relocate(name, moved, reveal) for name in expanded}
        selected = self.currentItem()
        name = reveal

        # Keep the selection when the user switches between the two views.
        if not name and selected:
            name = selected.data(0, Qt.UserRole)
        self.clear()
        self.folders.clear()
        items = {}
        try:
            for key, folder in library_entries(self.host.library):
                parent, _, label = key.rpartition("/")
                node = QTreeWidgetItem(self.folders.get(parent, self), [label])
                items[key] = node
                node.setData(0, Qt.UserRole, key)
                node.setToolTip(0, key)

                # Keep folder actions separate from script actions.
                if folder:
                    self.folders[key] = node
                    node.setIcon(0, action_icon("Browse…"))
                else:
                    node.setIcon(0, action_icon("Scripts"))

        # Keep other workspace views available after a local read error.
        except OSError as error:
            self.host.statusBar().showMessage(str(error), 8000)

        # Explain how to start a new library.
        if not items:
            empty = QTreeWidgetItem(self, ["Use Scripts to add a script."])
            empty.setFlags(Qt.NoItemFlags)
        self.expanded_names = expanded.intersection(self.folders)

        # Set the selection before restoring collapsed parents.
        if name in items:
            self.setCurrentItem(items[name])
        for key, node in self.folders.items():
            node.setExpanded(key in expanded or reveal.startswith(key + "/"))

    def prefix(self):
        """Return the selected folder prefix, or the root when there is no selection."""
        node = self.currentItem()

        # Use the parent folder for a selected file.
        if node:
            name = node.data(0, Qt.UserRole) or ""

            # New files in a selected folder belong below that folder.
            if name in self.folders:
                return name + "/"
            parent, slash, _ = name.rpartition("/")
            return parent + slash
        return ""

    def open_item(self, item):
        """Open one script in an editor. Qt handles folder expansion."""
        name = item.data(0, Qt.UserRole)

        # Folders and the empty library message have no script text.
        if name and name not in self.folders:
            self.host.open_view("Editor", item=name)

    def menu(self, position):
        """Offer actions for the selected item or the library root."""
        item = self.itemAt(position)
        self.setCurrentItem(item)
        menu = QMenu(self)
        menu.setToolTipsVisible(True)
        add = self.host.action
        add(menu, "New folder…", "Create a folder below this location.", self.host.new_script_folder)
        add(menu, "Create script", "Open a blank editor in this folder.", self.host.create_script)
        add(menu, "Import…", "Import a script into this folder for review.", self.host.import_script)

        # Empty space identifies the root, which must stay in the configuration folder.
        if item and item.data(0, Qt.UserRole):
            menu.addSeparator()
            add(menu, "Move or rename…", "Change the library path. Check subscript references.", self.move_item)
        menu.exec(self.viewport().mapToGlobal(position))

    def move_item(self):
        """Ask for a new relative path for the selected file or folder."""
        LibraryDialog(self, source=self.currentItem().data(0, Qt.UserRole)).exec()


def relocate(name, old, new):
    """Return the new relative path for a moved item or one of its descendants."""

    # A similar file name outside this subtree must stay unchanged.
    if name == old or name.startswith(old + "/"):
        return new + name[len(old):]
    return name
