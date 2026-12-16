"""Build the browser guide with Docutils from the documentation environment."""

from html import escape
from pathlib import Path
import re

from docutils.core import publish_parts


HEADER = """<!doctype html>
<html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<title>PAGE_TITLE</title>
<style>
body{font:17px/1.55 system-ui;color:#192f41;margin:2rem auto;max-width:64rem;padding:0 1rem}
a,h2{color:#096b66}nav{display:grid;gap:.5rem}article{margin:3rem 0;border-top:2px solid #096b66}
img{max-width:100%;height:auto}figure{margin:1rem 0}figcaption{font-style:italic}
pre{overflow:auto;padding:1rem;background:#f2f5f8}td,th{border:1px solid #cbd6de;padding:.5rem}
table{border-collapse:collapse;display:block;overflow:auto}code{overflow-wrap:anywhere}
</style><body>
"""

SCRIPT_TOPICS = ("PythonScripts", "ScriptResults", "ScriptGlobals", "ScriptControl",
                 "ScriptCalls", "ScriptInputs", "ScriptCommands", "ScriptReference")
GUIDE_TOPICS = ("DesktopGuide", "GettingStarted", "ApplicationSettings", "AuditTrail", "Plugins")


def build():
    """Write the offline contents and topic pages. Stop on a markup error or an unknown link."""
    folder = Path(__file__).resolve().parent
    sources = {topic: (folder / (topic + ".rst")).read_text(encoding="utf-8")
               for topic in GUIDE_TOPICS + SCRIPT_TOPICS}
    titles = {topic: source.splitlines()[0] for topic, source in sources.items()}

    def link(topic, prefix=""):
        """Return a local link with the page title and an optional direction."""
        return f'<a href="{topic}.html">{prefix}{escape(titles[topic])}</a>'

    def reference(match):
        """Replace a Sphinx topic reference with a link that Docutils can read."""
        topic = match.group(1)
        return f"`{titles[topic]} <{topic}.html>`__"

    def write(topic, title, body):
        """Save one UTF-8 page with a browser title and the common style."""
        output = HEADER.replace("PAGE_TITLE", escape(title)) + body + "</body></html>\n"
        (folder / (topic + ".html")).write_text(output, encoding="utf-8")

    home = '<a href="WizardHelp.html">Full help</a>'
    scripts = '<nav aria-label="Script topics">' + "".join(link(t) for t in SCRIPT_TOPICS) + "</nav>"
    title = "PythonAnywhere Wizard help"
    contents = f"<h1>{title}</h1><nav>" + "".join(link(t) for t in GUIDE_TOPICS) + "</nav>"
    write("WizardHelp", title, contents + "<h2>Script language</h2>" + scripts)
    for topic, source in sources.items():
        source = re.sub(r":doc:`(\w+)`", reference, source)
        parts = publish_parts(source=source, writer_name="html5",
                              settings_overrides={"syntax_highlight": "none", "halt_level": 3,
                                                  "raw_enabled": False, "file_insertion_enabled": False,
                                                  "id_prefix": topic + "-", "doctitle_xform": False})
        navigation = home
        footer = home

        # Keep the lessons in order and give direct access to each script topic.
        if topic in SCRIPT_TOPICS:
            index = SCRIPT_TOPICS.index(topic)
            navigation += ' · <a href="#topics">Script topics</a>'
            steps = []

            # The first lesson has no previous page.
            if index:
                steps.append(link(SCRIPT_TOPICS[index - 1], "Previous — "))

            # The reference is the last page in the series.
            if index + 1 < len(SCRIPT_TOPICS):
                steps.append(link(SCRIPT_TOPICS[index + 1], "Next — "))
            footer = "<nav>" + "".join(steps) + '</nav><h2 id="topics">Script topics</h2>' + scripts
        write(topic, titles[topic], navigation + f'<article>{parts["body"]}</article>' + footer)


# Importing this module must not overwrite the bundled guide.
if __name__ == "__main__":
    build()
