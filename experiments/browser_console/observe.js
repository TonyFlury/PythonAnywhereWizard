/** Record the distinct numbered lines that the local fixture puts in the page. */
function scanRows() {
    const rows = document.querySelector(".xterm-rows").textContent.matchAll(/ROW\d{5}/g);
    for (const row of rows) {
        seen.add(row[0]);
    }
}
const seen = new Set();
const observer = new MutationObserver(scanRows);
observer.observe(document.querySelector(".xterm-rows"), {childList:true, subtree:true, characterData:true});
true
