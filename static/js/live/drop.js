// Drop anything on the stage while it's live: a file, a link, a photo, or text. It goes to
// the hosts through the same endpoint as "Add context" (sheets.js openContextSheet builds
// the same FormData), with when=now; the tile appears through the `context` event. Paste
// (Ctrl+V) of a link or an image while nothing has focus does the same. Returns a
// function that unbinds. (docs/plans/demo-upgrades.md, upgrade 5)
import { toast } from "../util.js";

const IMAGE_EXT = /\.(png|jpe?g|webp|gif|heic)$/i;
const PROMPT = "Drop it. The hosts will use it.";
const SUB = "A link, a photo, a file or a few lines.";
const SIGN_IN = "Sign in to hand things to the hosts";

export function bindDrop(player, ctl) {
  if (!player || !ctl?.live) return () => {};
  let zone = null;
  let sending = false;

  const show = (busy = false) => {
    if (!zone) {
      zone = document.createElement("div");
      zone.className = "pl-drop";
      zone.setAttribute("aria-hidden", "true");
      zone.innerHTML = `<span class="pl-drop-text"></span><span class="pl-drop-sub"></span>`;
      player.append(zone);
    }
    zone.querySelector(".pl-drop-text").textContent = busy ? "Reading it…" : PROMPT;
    zone.querySelector(".pl-drop-sub").textContent = busy ? "The hosts will have it in a moment." : SUB;
    zone.classList.toggle("busy", busy);
    zone.classList.add("on");
  };
  const hide = () => {
    if (!sending) zone?.classList.remove("on", "busy");
  };

  const send = async (fd) => {
    if (sending) return;
    if (ctl.store.ended) return toast("This pod isn't live any more.");
    if (!ctl.canTalk) return toast(SIGN_IN);
    sending = true;
    show(true);
    try {
      const res = await ctl.addContext(fd);
      toast(`Sent to the hosts: ${res?.context?.name || "it's with them now"}.`);
    } catch (ex) {
      toast(ex?.message || "Couldn't hand that over. Try again.");
    } finally {
      sending = false;
      hide();
    }
  };

  const onEnter = (e) => {
    if (!hasPayload(e.dataTransfer)) return;
    e.preventDefault();
    show();
  };
  const onOver = (e) => {
    if (!hasPayload(e.dataTransfer)) return;
    e.preventDefault();
    e.dataTransfer.dropEffect = "copy";
    if (!sending) show();
  };
  const onLeave = (e) => {
    if (!e.relatedTarget || !player.contains(e.relatedTarget)) hide();
  };
  const onDrop = (e) => {
    if (!hasPayload(e.dataTransfer)) return;
    e.preventDefault();
    const fd = formFrom(e.dataTransfer, { text: true });
    if (!fd) return hide();
    send(fd);
  };
  // Dragging out of the player without a dragleave (a fast swipe, a drop on the chrome).
  const onWindowOver = (e) => {
    if (!player.contains(e.target)) hide();
  };
  const onWindowDrop = () => hide();
  const onPaste = (e) => {
    if (!player.isConnected || typing() || document.querySelector(".sheet-overlay")) return;
    const fd = formFrom(e.clipboardData, { text: false });
    if (!fd) return;
    e.preventDefault();
    send(fd);
  };

  player.addEventListener("dragenter", onEnter);
  player.addEventListener("dragover", onOver);
  player.addEventListener("dragleave", onLeave);
  player.addEventListener("drop", onDrop);
  window.addEventListener("dragover", onWindowOver);
  window.addEventListener("drop", onWindowDrop);
  window.addEventListener("dragend", onWindowDrop);
  document.addEventListener("paste", onPaste);

  return () => {
    player.removeEventListener("dragenter", onEnter);
    player.removeEventListener("dragover", onOver);
    player.removeEventListener("dragleave", onLeave);
    player.removeEventListener("drop", onDrop);
    window.removeEventListener("dragover", onWindowOver);
    window.removeEventListener("drop", onWindowDrop);
    window.removeEventListener("dragend", onWindowDrop);
    document.removeEventListener("paste", onPaste);
    zone?.remove();
    zone = null;
  };
}

/** Something a drop or a paste could hand over: a file, a link or text. */
function hasPayload(dt) {
  if (!dt) return false;
  const types = Array.from(dt.types || []);
  return types.includes("Files") || types.includes("text/uri-list") || types.includes("text/plain");
}

/** Whether a field has the keyboard, so a paste belongs to it and not to the stage. */
function typing() {
  const a = document.activeElement;
  return Boolean(a && (a.isContentEditable || a.matches("input, textarea, select")));
}

/** The kind of a dropped or pasted payload, as the context sheet would send it:
 *  a file → photo (image type or extension) or file; a URL → link; text → text.
 *  opts.text: whether loose text counts (a paste only takes links and images). */
export function formFrom(dt, { text = true } = {}) {
  if (!dt) return null;
  const file = dt.files?.[0];
  if (file) return build(isImage(file) ? "photo" : "file", { file });
  const uri = firstLine(dt.getData("text/uri-list"));
  if (uri && asUrl(uri)) return build("link", { url: uri });
  const plain = (dt.getData("text/plain") || "").trim();
  if (!plain) return null;
  if (asUrl(plain)) return build("link", { url: plain });
  return text ? build("text", { text: plain }) : null;
}

function isImage(file) {
  return /^image\//.test(file.type || "") || IMAGE_EXT.test(file.name || "");
}

function firstLine(s) {
  return (s || "").split(/\r?\n/).map((l) => l.trim()).find((l) => l && !l.startsWith("#")) || "";
}

/** A single http(s) URL, and nothing else on the line. */
function asUrl(s) {
  if (/\s/.test(s)) return null;
  try {
    const u = new URL(s);
    return u.protocol === "http:" || u.protocol === "https:" ? u : null;
  } catch {
    return null;
  }
}

// The same fields openContextSheet sends: kind, when, cite, then text | url | file.
function build(kind, { file, url, text }) {
  const fd = new FormData();
  fd.append("kind", kind);
  fd.append("when", "now");
  fd.append("cite", "true");
  if (kind === "text") fd.append("text", text);
  else if (kind === "link") fd.append("url", url);
  else fd.append("file", file, file.name || (kind === "photo" ? "photo.png" : "file"));
  return fd;
}
