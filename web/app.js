// MeshTor OS in a browser tab: loads the emulator, attaches the system image
// and the Storage disk, and runs the page's controls.

import { V86 } from "./emulator/libv86.mjs";
import { ChunkedImage, sha256 } from "./image.js";
import { StorageDisk } from "./storage.js";
import { ClipboardBridge, encode_text } from "./clipboard.js";

const MiB = 1024 * 1024;
const GUEST_MEMORY = 2048 * MiB;
const VIDEO_MEMORY = 32 * MiB;
const IMAGE_MEMORY = 128 * MiB;
const IMAGE_CACHE_PREFIX = "meshtor-image-";
const TAB_LOCK = "meshtor-web";
const CLIPBOARD_PORT = 1;

const $ = id => document.getElementById(id);
const debug = new URLSearchParams(location.search).has("debug");

const state = {
    manifest: null,
    template: null,
    emulator: null,
    image: null,
    storage: null,
    clipboard: null,
    cache_name: null,
    running: false,
    paused_for_network: false,
    absolute_pointer: false,
    notice: "",
    notice_until: 0,
};

function mib(bytes) {
    return bytes >= 1024 * MiB ? (bytes / 1024 / MiB).toFixed(2) + " GiB" : Math.round(bytes / MiB) + " MiB";
}

function set_status(text, warn = false) {
    const el = $("status");
    el.textContent = text;
    el.title = text; // the bar cuts a long line short in a narrow window
    el.classList.toggle("warn", warn);
}

/** A message that stays for a few seconds over the running status line. */
function notify(text, warn = false) {
    state.notice = text;
    state.notice_warn = warn;
    state.notice_until = Date.now() + 6000;
    set_status(text, warn);
}

function show_problem(text) {
    const el = $("problem");
    el.textContent = text;
    el.hidden = false;
}

// ---- downloads --------------------------------------------------------------

async function fetch_json(url) {
    const response = await fetch(url, { cache: "no-cache" });
    if(!response.ok) {
        throw new Error(`${url}: HTTP ${response.status}`);
    }
    return response.json();
}

/** A whole file, checked against its SHA-256 and kept in the image cache. */
async function fetch_verified(url, expect, cache, on_bytes) {
    if(cache) {
        try {
            const hit = await cache.match(url);
            if(hit) {
                const bytes = await hit.arrayBuffer();
                if(bytes.byteLength === expect.size && await sha256(bytes) === expect.sha256) {
                    on_bytes(expect.size);
                    return bytes;
                }
                await cache.delete(url);
            }
        }
        catch(e) {
            // Read it from the network instead.
        }
    }
    const response = await fetch(url);
    if(!response.ok) {
        throw new Error(`${url}: HTTP ${response.status}`);
    }
    const out = new Uint8Array(expect.size);
    let at = 0;
    const reader = response.body.getReader();
    for(;;) {
        const { done, value } = await reader.read();
        if(done) {
            break;
        }
        if(at + value.length > expect.size) {
            throw new Error(`${url}: larger than expected`);
        }
        out.set(value, at);
        at += value.length;
        on_bytes(value.length);
    }
    if(at !== expect.size || await sha256(out) !== expect.sha256) {
        throw new Error(`${url}: checksum mismatch`);
    }
    if(cache) {
        cache.put(url, new Response(out, { headers: { "Content-Type": "application/octet-stream" } })).catch(() => {});
    }
    return out.buffer;
}

async function open_image_cache() {
    if(typeof caches === "undefined") {
        return null;
    }
    try {
        for(const name of await caches.keys()) {
            if(name.startsWith(IMAGE_CACHE_PREFIX) && name !== state.cache_name) {
                await caches.delete(name); // an older image
            }
        }
        return await caches.open(state.cache_name);
    }
    catch(e) {
        return null;
    }
}

/** Only one tab may use the Storage disk. Resolves to false if another has it. */
function hold_tab_lock() {
    if(!navigator.locks) {
        return Promise.resolve(true);
    }
    return new Promise(resolve => {
        navigator.locks.request(TAB_LOCK, { ifAvailable: true }, lock => {
            resolve(!!lock);
            return lock ? new Promise(() => {}) : undefined; // held until the tab closes
        }).catch(() => resolve(true));
    });
}

// ---- start ------------------------------------------------------------------

async function prepare() {
    const missing = [];
    if(typeof WebAssembly !== "object") missing.push("WebAssembly");
    if(!window.indexedDB) missing.push("IndexedDB");
    if(!(window.crypto && crypto.subtle)) missing.push("Web Crypto (open this page over HTTPS)");
    if(missing.length) {
        show_problem("This browser cannot run MeshTor OS here. Missing: " + missing.join(", ") + ".");
        return;
    }
    try {
        [state.manifest, state.template] = await Promise.all([
            fetch_json("image/manifest.json"),
            fetch_json("storage/template.json"),
        ]);
    }
    catch(e) {
        show_problem("The system image could not be found. Reload the page to try again.");
        return;
    }
    const m = state.manifest;
    state.cache_name = IMAGE_CACHE_PREFIX + m.image_sha256.slice(0, 16);
    $("version").textContent = m.version;
    for(const el of document.querySelectorAll(".version")) {
        el.textContent = m.version;
    }
    const base = "https://github.com/gary23w/meshtor/releases/";
    $("iso-link").href = `${base}download/v${m.version}/meshtor-os-${m.version}-amd64.iso`;
    $("release-link").href = `${base}tag/v${m.version}`;
    const total = m.size + m.kernel.size + m.initrd.size;
    $("fact-download").textContent = `Up to ${mib(total)}. The system image is fetched in pieces as the system ` +
        "reads it and kept in this browser for your next visit.";
    $("start").disabled = false;
}

async function start() {
    $("start").disabled = true;
    $("problem").hidden = true;
    const m = state.manifest;
    const progress = $("progress");
    const bar = $("progress-bar");
    const text = $("progress-text");
    progress.hidden = false;
    try {
        if(!await hold_tab_lock()) {
            throw new Error("MeshTor OS is already running in another tab of this browser. Close that tab first.");
        }
        if(navigator.storage && navigator.storage.persist) {
            navigator.storage.persist().catch(() => {});
        }
        text.textContent = "Opening storage…";
        state.storage = await StorageDisk.open(state.template, async () => {
            const bytes = new Uint8Array(await (await fetch("storage/template.bin")).arrayBuffer());
            if(await sha256(bytes) !== state.template.sha256) {
                throw new Error("storage/template.bin: checksum mismatch");
            }
            return bytes;
        });
        state.storage.onstatus = s => {
            if(s.error) {
                notify("Storage could not be saved: " + s.error, true);
            }
        };

        const cache = await open_image_cache();
        const total = m.kernel.size + m.initrd.size;
        let got = 0;
        const on_bytes = n => {
            got += n;
            bar.value = got / total;
            text.textContent = `Loading kernel: ${mib(got)} of ${mib(total)}`;
        };
        const [kernel, initrd] = await Promise.all([
            fetch_verified("image/" + m.kernel.file, m.kernel, cache, on_bytes),
            fetch_verified("image/" + m.initrd.file, m.initrd, cache, on_bytes),
        ]);

        state.image = new ChunkedImage(m, "image/parts/", { cache_name: state.cache_name, memory_limit: IMAGE_MEMORY });
        state.image.onstatus = on_image_status;
        text.textContent = "Starting the emulator…";
        boot(kernel, initrd);
    }
    catch(e) {
        progress.hidden = true;
        show_problem(String(e && e.message || e));
        $("start").disabled = false;
    }
}

function boot(kernel, initrd) {
    const screen = $("screen");
    // The offline entry of the release's own boot menu, with the changes the
    // emulator needs. The site build writes it: tools/web/boot_flags.py.
    const cmdline = state.manifest.cmdline;
    const emulator = state.emulator = new V86({
        wasm_path: "emulator/v86.wasm",
        bios: { url: "emulator/seabios.bin" },
        vga_bios: { url: "emulator/vgabios.bin" },
        memory_size: GUEST_MEMORY,
        vga_memory_size: VIDEO_MEMORY,
        screen: { container: screen, use_graphical_text: true },
        bzimage: { buffer: kernel },
        initrd: { buffer: initrd },
        cmdline: debug ? cmdline.replace("quiet ", "") + " console=ttyS0,115200n8" : cmdline,
        cdrom: state.image,
        hda: state.storage,
        acpi: true,
        fdc: { fda: { drive_type: 0 }, fdb: { drive_type: 0 } },
        virtio_console: { type: "none", port_names: [undefined, "meshtor.clipboard"] },
        autostart: true,
    });

    const clipboard = state.clipboard = new ClipboardBridge(bytes =>
        emulator.bus.send(`virtio-console${CLIPBOARD_PORT}-input-bytes`, bytes));
    clipboard.onready = ready => {
        $("copy-in").disabled = $("copy-out").disabled = !ready;
    };
    emulator.add_listener(`virtio-console${CLIPBOARD_PORT}-output-bytes`, bytes => clipboard.receive(bytes));

    emulator.add_listener("emulator-started", () => {
        if(state.running) {
            return;
        }
        state.running = true;
        $("intro").hidden = true;
        $("tools").hidden = false;
        screen.hidden = false;
        fit_screen();
        update_status();
    });
    emulator.add_listener("download-error", e => {
        show_problem("A file the emulator needs could not be loaded. Reload the page to try again.");
        if(debug) console.error("download-error", e);
    });
    emulator.add_listener("vmware-absolute-mouse", on => {
        state.absolute_pointer = !!on;
    });
    emulator.add_listener("screen-set-size", () => requestAnimationFrame(fit_screen));

    if(debug) {
        let line = "";
        emulator.add_listener("serial0-output-byte", byte => {
            if(byte === 10) {
                console.log(line);
                line = "";
            }
            else if(byte !== 13) {
                line += String.fromCharCode(byte);
            }
        });
    }
    window.meshtor = state;
}

// ---- running ----------------------------------------------------------------

/** Pause the system while a piece of its disk cannot be fetched, so that it sees a slow disk, not a broken one. */
function on_image_status(status) {
    const emulator = state.emulator;
    if(!emulator) {
        return;
    }
    if(status.waiting && !state.paused_for_network) {
        state.paused_for_network = true;
        emulator.stop();
        watch_for_new_build();
    }
    else if(!status.waiting && state.paused_for_network) {
        state.paused_for_network = false;
        emulator.run();
    }
    update_status();
}

/**
 * A new build of the site replaces the image this tab reads, and the pieces
 * it has not fetched yet are gone. While the system waits for a piece, check
 * for that and say so, because waiting will not bring them back.
 */
async function watch_for_new_build() {
    if(state.watching_build) {
        return;
    }
    state.watching_build = true;
    while(state.paused_for_network && !state.replaced) {
        try {
            const now = await fetch_json("image/manifest.json");
            if(now.image_sha256 !== state.manifest.image_sha256) {
                state.replaced = true;
                update_status();
            }
        }
        catch(e) {
            // No connection, or the site is between builds: keep waiting.
        }
        if(!state.replaced) {
            await new Promise(resolve => setTimeout(resolve, 15000));
        }
    }
    state.watching_build = false;
}

function update_status() {
    if(!state.running) {
        return;
    }
    if(state.replaced) {
        set_status("Site updated: reload the page. Saved Storage files are kept.", true);
        return;
    }
    if(state.paused_for_network) {
        set_status("Waiting for the connection to continue…", true);
        return;
    }
    if(Date.now() < state.notice_until) {
        set_status(state.notice, state.notice_warn);
        return;
    }
    const fetched = state.image.stats.network_bytes;
    set_status(fetched ? `Running · ${mib(fetched)} downloaded` : "Running");
}

/** Size the box around the emulator's canvas to fit the window. */
function fit_screen() {
    const screen = $("screen");
    const canvas = screen.querySelector("canvas");
    if(screen.hidden || !canvas.width || !canvas.height) {
        return;
    }
    const stage = $("stage");
    let scale = Math.min(stage.clientWidth / canvas.width, stage.clientHeight / canvas.height);
    if(!document.fullscreenElement) {
        scale = Math.min(scale, 1); // never blur by enlarging in a window
    }
    screen.style.width = Math.floor(canvas.width * scale) + "px";
    screen.style.height = Math.floor(canvas.height * scale) + "px";
}

function toggle_fullscreen() {
    if(document.fullscreenElement) {
        document.exitFullscreen();
        return;
    }
    $("stage").requestFullscreen().then(() => {
        // Lets Ctrl+W, Alt+Tab, Esc and the Super key reach MeshTor where the browser allows it.
        if(navigator.keyboard && navigator.keyboard.lock) {
            navigator.keyboard.lock().catch(() => {});
        }
    }).catch(() => notify("This browser did not allow full screen.", true));
}

// ---- dialogs ----------------------------------------------------------------

/** Open a dialog and resolve with the value of the button that closed it. */
function ask(dialog) {
    const emulator = state.emulator;
    emulator && emulator.keyboard_set_enabled(false);
    return new Promise(resolve => {
        dialog.returnValue = "";
        dialog.addEventListener("close", () => {
            emulator && emulator.keyboard_set_enabled(true);
            resolve(dialog.returnValue);
        }, { once: true });
        dialog.showModal();
    });
}

function confirm_action(title, text, button) {
    $("confirm-title").textContent = title;
    $("confirm-text").textContent = text;
    $("confirm-ok").textContent = button;
    return ask($("confirm-dialog")).then(value => value === "ok");
}

// ---- clipboard --------------------------------------------------------------

async function send_to_guest(text) {
    try {
        encode_text(text); // reports size and content limits before asking the system
        await state.clipboard.copy_in(text);
        notify("Copied to MeshTor. Paste there with Ctrl+V, or Ctrl+Shift+V in Terminal.");
    }
    catch(e) {
        notify(e.message, true);
    }
}

async function copy_in() {
    let text = null;
    try {
        text = await navigator.clipboard.readText();
    }
    catch(e) {
        // No permission, or no such API: ask for the text instead.
    }
    if(text === null || text === "") {
        const area = $("paste-text");
        area.value = "";
        $("paste-note").textContent = text === "" ? "Your clipboard has no text." : "";
        const done = ask($("paste-dialog"));
        area.focus();
        if(await done !== "send" || !area.value) {
            return;
        }
        text = area.value;
        area.value = "";
    }
    await send_to_guest(text);
}

async function copy_out() {
    const pending = state.clipboard.copy_out();
    try {
        if(window.ClipboardItem && navigator.clipboard && navigator.clipboard.write) {
            // Started inside the button press, finished when the system answers.
            await navigator.clipboard.write([new ClipboardItem({
                "text/plain": pending.then(text => new Blob([text], { type: "text/plain" })),
            })]);
        }
        else {
            await navigator.clipboard.writeText(await pending);
        }
        notify("Copied from MeshTor to your clipboard.");
    }
    catch(e) {
        let text;
        try {
            text = await pending;
        }
        catch(guest_error) {
            notify(guest_error.message, true);
            return;
        }
        // The browser refused the clipboard: show the text to copy by hand.
        const area = $("copy-text");
        area.value = text;
        $("copy-note").textContent = "";
        const done = ask($("copy-dialog"));
        area.focus();
        area.select();
        await done;
        area.value = "";
    }
}

// ---- storage ----------------------------------------------------------------

async function describe_storage() {
    const stat = state.storage
        ? { exists: true, used_bytes: state.storage.used_bytes(), size: state.storage.byteLength }
        : await StorageDisk.stat();
    $("storage-used").textContent = stat.exists
        ? `${mib(stat.used_bytes)} kept in this browser, of ${mib(stat.size)}`
        : "Not created yet. It is made the first time you start.";
    $("storage-erase").disabled = !stat.exists;

    let kept = 0;
    let have_cache = false;
    if(typeof caches !== "undefined" && state.cache_name) {
        try {
            if(await caches.has(state.cache_name)) {
                have_cache = true;
                const cache = await caches.open(state.cache_name);
                kept = (await cache.keys()).filter(r => r.url.includes("/image/parts/")).length;
            }
        }
        catch(e) {
            // Leave it at nothing kept.
        }
    }
    const m = state.manifest;
    $("storage-image").textContent = m
        ? `${mib(Math.min(kept * m.chunk_size, m.size))} of ${mib(m.size)} kept in this browser`
        : "Unknown";
    $("image-forget").disabled = !have_cache;

    let quota = "This browser does not report its storage.";
    if(navigator.storage && navigator.storage.estimate) {
        const { usage = 0, quota: limit = 0 } = await navigator.storage.estimate();
        const kept_safe = navigator.storage.persisted && await navigator.storage.persisted();
        quota = `This site uses ${mib(usage)} of ${mib(limit)} allowed. ` +
            (kept_safe ? "The browser will keep it." : "The browser may clear it if your disk runs low.");
    }
    $("storage-quota").textContent = quota;
}

async function open_storage() {
    $("storage-note").textContent = "";
    $("storage-note").classList.remove("warn");
    describe_storage().catch(() => {});
    await ask($("storage-dialog"));
}

/** Stop the system, then reload the page to a clean start. */
async function stop_and_reload(before_reload) {
    state.running = false; // no leave-page prompt
    try {
        if(state.emulator) {
            await state.emulator.destroy();
        }
        if(state.storage) {
            await state.storage.flush();
            state.storage.close();
        }
        if(before_reload) {
            await before_reload();
        }
    }
    finally {
        location.reload();
    }
}

async function erase_storage() {
    $("storage-dialog").close();
    const ok = await confirm_action("Erase the Storage folder?",
        "This deletes every file in the Storage folder. It cannot be undone." +
        (state.running ? " MeshTor OS restarts." : ""), "Erase");
    if(ok) {
        await stop_and_reload(() => StorageDisk.destroy());
    }
}

async function forget_image() {
    $("storage-dialog").close();
    const ok = await confirm_action("Remove the downloaded image?",
        "The next start downloads the system image again. Your Storage folder is kept." +
        (state.running ? " MeshTor OS restarts." : ""), "Remove");
    if(ok) {
        await stop_and_reload(async () => {
            for(const name of await caches.keys()) {
                if(name.startsWith(IMAGE_CACHE_PREFIX)) {
                    await caches.delete(name);
                }
            }
        });
    }
}

async function restart() {
    const ok = await confirm_action("Restart MeshTor OS?",
        "Everything outside the Storage folder is lost. Files in the Storage folder are kept.", "Restart");
    if(ok) {
        await stop_and_reload();
    }
}

// ---- wiring -----------------------------------------------------------------

/** Run a toolbar action without leaving keyboard focus on its button, so typing goes to MeshTor. */
function action(id, fn) {
    $(id).addEventListener("click", event => {
        event.currentTarget.blur();
        fn();
    });
}

$("start").addEventListener("click", start);
action("copy-in", copy_in);
action("copy-out", copy_out);
action("fullscreen", toggle_fullscreen);
action("storage-open", open_storage);
action("storage-open-intro", open_storage);
action("restart", restart);
$("storage-erase").addEventListener("click", erase_storage);
$("image-forget").addEventListener("click", forget_image);
$("copy-again").addEventListener("click", async () => {
    const note = $("copy-note");
    try {
        await navigator.clipboard.writeText($("copy-text").value);
        note.textContent = "Copied to your clipboard.";
    }
    catch(e) {
        $("copy-text").select();
        note.textContent = "Press Ctrl+C to copy the selected text.";
    }
});

// Without an absolute pointer from the system, clicks capture the mouse instead.
$("screen").addEventListener("click", () => {
    if(state.running && !state.absolute_pointer && !document.pointerLockElement) {
        state.emulator.lock_mouse();
    }
});

new MutationObserver(fit_screen).observe($("screen").querySelector("canvas"),
    { attributes: true, attributeFilter: ["width", "height"] });
window.addEventListener("resize", fit_screen);
document.addEventListener("fullscreenchange", () => {
    if(!document.fullscreenElement && navigator.keyboard && navigator.keyboard.unlock) {
        navigator.keyboard.unlock();
    }
    fit_screen();
});

window.addEventListener("beforeunload", event => {
    if(state.running) {
        event.preventDefault();
        event.returnValue = "";
    }
});
const save_now = () => {
    state.storage && state.storage.flush();
};
window.addEventListener("pagehide", save_now);
document.addEventListener("visibilitychange", () => {
    if(document.visibilityState === "hidden") {
        save_now();
    }
});

// The emulator reports a failed start, such as a browser refusing the memory
// for the system's RAM, only as an uncaught error.
const on_uncaught = event => {
    if(debug) console.error(event);
    if(!state.emulator || state.running) {
        return;
    }
    const reason = event.reason || event.error || event.message;
    $("progress").hidden = true;
    show_problem("The emulator could not start (" + String(reason && reason.message || reason) +
        "). It needs a desktop browser that can give this tab more than 2 GiB of memory. Reload the page to try again.");
};
window.addEventListener("error", on_uncaught);
window.addEventListener("unhandledrejection", on_uncaught);

setInterval(update_status, 1000);
prepare();
