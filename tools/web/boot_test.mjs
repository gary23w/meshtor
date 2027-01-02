// Boot the browser build without a browser and check that the system comes up.
//
//   node tools/web/boot_test.mjs EMULATOR_DIR IMAGE_DIR STORAGE_DIR "KERNEL COMMAND LINE"
//
// EMULATOR_DIR comes from build_emulator.sh, IMAGE_DIR from build_image.sh and
// STORAGE_DIR from make_storage.sh. The command line is the menu's diagnostics
// entry: boot_flags.py GRUB_CFG test. That entry prints a report on the serial
// port, between MESH TEST START and MESH TEST END.
//
// Passes when the Storage disk was mounted, the report says the desktop
// session is up, and the report ended. BOOT_TEST_TIMEOUT is in seconds.
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { pathToFileURL } from "node:url";

const [emulator_dir, image_dir, storage_dir, cmdline] = process.argv.slice(2);
if(!cmdline) {
    console.error('Usage: boot_test.mjs EMULATOR_DIR IMAGE_DIR STORAGE_DIR "KERNEL COMMAND LINE"');
    process.exit(2);
}
const TIMEOUT = (+process.env.BOOT_TEST_TIMEOUT || 900) * 1000;
const FAILURES = /Kernel panic|emergency mode|Unable to find a medium/;

// The Storage disk: a sparse file holding the template's blocks.
const template = JSON.parse(fs.readFileSync(path.join(storage_dir, "template.json"), "utf8"));
const records = fs.readFileSync(path.join(storage_dir, "template.bin"));
const work = fs.mkdtempSync(path.join(os.tmpdir(), "meshtor-boot-test-"));
const disk_fd = fs.openSync(path.join(work, "storage.img"), "w+");
fs.ftruncateSync(disk_fd, template.size);
const record = 4 + template.block_size;
for(let at = 0; at < records.length; at += record) {
    fs.writeSync(disk_fd, records, at + 4, template.block_size, records.readUInt32LE(at) * template.block_size);
}

/** A disk the emulator reads and writes in a file. */
const storage = {
    byteLength: template.size,
    onload: undefined,
    load() { setTimeout(() => this.onload && this.onload({}), 0); },
    read(offset, len) {
        const out = new Uint8Array(len);
        fs.readSync(disk_fd, out, 0, len, offset);
        return out;
    },
    get(offset, len, fn) { const data = this.read(offset, len); setTimeout(() => fn(data), 0); },
    get_and_cache(offset, len, fn) { this.get(offset, len, fn); },
    get_from_cache(offset, len) { return this.read(offset, len); },
    set(start, data, fn) { fs.writeSync(disk_fd, data, 0, data.length, start); setTimeout(fn, 0); },
    get_buffer(fn) { fn(); },
    get_state() { return [[]]; },
    set_state() {},
};

const { V86 } = await import(pathToFileURL(path.resolve(emulator_dir, "libv86.mjs")).href);
const iso = path.join(image_dir, "meshtor-web.iso");
const emulator = new V86({
    wasm_path: path.join(emulator_dir, "v86.wasm"),
    bios: { url: path.join(emulator_dir, "seabios.bin") },
    vga_bios: { url: path.join(emulator_dir, "vgabios.bin") },
    memory_size: 2048 * 1024 * 1024,
    vga_memory_size: 32 * 1024 * 1024,
    bzimage: { url: path.join(image_dir, "vmlinuz") },
    initrd: { url: path.join(image_dir, "initrd.img") },
    cmdline,
    cdrom: { url: iso, async: true, size: fs.statSync(iso).size },
    hda: storage,
    acpi: true,
    fdc: { fda: { drive_type: 0 }, fdb: { drive_type: 0 } },
    virtio_console: { type: "none", port_names: [undefined, "meshtor.clipboard"] },
    autostart: true,
    log_level: 0,
});

const start = Date.now();
const seconds = () => Math.round((Date.now() - start) / 1000);
let line = "";
let tail = [];
let report = null;
let storage_mounted = false;
let desktop_up = false;

function finish(ok, why) {
    console.log(`${ok ? "PASS" : "FAIL"} after ${seconds()} s: ${why}`);
    if(!ok) {
        console.log("--- last serial output ---\n" + tail.join("\n"));
    }
    fs.rmSync(work, { recursive: true, force: true });
    process.exit(ok ? 0 : 1);
}

emulator.add_listener("serial0-output-byte", byte => {
    if(byte === 13) {
        return;
    }
    if(byte !== 10) {
        line += String.fromCharCode(byte);
        return;
    }
    const text = line;
    line = "";
    tail.push(text);
    tail = tail.slice(-40);
    if(/EXT4-fs \(sda\): mounted filesystem/.test(text)) {
        storage_mounted = true;
        console.log(`[${seconds()} s] Storage disk mounted`);
    }
    if(FAILURES.test(text)) {
        finish(false, text.trim());
    }
    if(text.includes("MESH TEST START")) {
        report = [];
    }
    if(report) {
        report.push(text);
        if(text.trim() === "DISPLAY yes") {
            desktop_up = true;
        }
    }
    if(text.includes("MESH TEST END")) {
        console.log(report.join("\n"));
        if(!storage_mounted) {
            finish(false, "the Storage disk was not mounted");
        }
        if(!desktop_up) {
            finish(false, "the report does not say the desktop session is up");
        }
        finish(true, "Storage mounted, desktop session up, report complete");
    }
});

setTimeout(() => finish(false, "no complete report within " + TIMEOUT / 1000 + " s"), TIMEOUT);
