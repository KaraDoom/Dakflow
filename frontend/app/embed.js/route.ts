/** For other websites: a link with data-clivoy opens the booking page in a window on top of the page. Without this script it is a plain link. */
const SCRIPT = `(function () {
  if (window.__clivoy) return; window.__clivoy = true;
  var home = new URL(document.currentScript.src).origin;
  document.addEventListener("click", function (e) {
    var link = e.target.closest && e.target.closest("a[data-clivoy]");
    if (!link || e.defaultPrevented || e.button || e.metaKey || e.ctrlKey || e.shiftKey || link.origin !== home || link.pathname.indexOf("/book/") !== 0) return;
    e.preventDefault();
    var box = document.createElement("dialog"), frame = document.createElement("iframe"), close = document.createElement("button");
    box.setAttribute("aria-label", link.textContent.trim() || "Book a time");
    box.style.cssText = "width:min(1080px,96vw);height:min(820px,94vh);max-width:none;max-height:none;padding:0;border:0;border-radius:10px;overflow:hidden;background:#f8f5f3";
    frame.style.cssText = "display:block;width:100%;height:100%;border:0";
    frame.title = "Book a time"; frame.src = home + link.pathname.replace("/book/", "/embed/") + link.search;
    close.type = "button"; close.textContent = "Close";
    close.style.cssText = "position:absolute;top:10px;right:14px;min-height:40px;padding:0 14px;border:1px solid #c8c2be;border-radius:8px;background:#fff;color:#22201f;font:500 15px system-ui,sans-serif;cursor:pointer";
    close.onclick = function () { box.close(); };
    box.addEventListener("close", function () { box.remove(); });
    box.append(frame, close); document.body.append(box); box.showModal();
  });
})();`;

export const dynamic = "force-static";
export const GET = () => new Response(SCRIPT, { headers: { "Content-Type": "text/javascript; charset=utf-8", "Cache-Control": "public, max-age=3600" } });
