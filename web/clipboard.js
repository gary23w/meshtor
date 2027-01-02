// Plain-text clipboard transfer with the running system.
//
// MeshTor OS ships an agent (vm_clipboard.py) that serves one transfer per
// request on the VirtIO port "meshtor.clipboard". This is the other end. The
// guest cannot ask for the browser's clipboard: every transfer starts here,
// from a button press.

export const MAX_TEXT = 16 * 1024;
const MAX_LINE = 4 * Math.floor((MAX_TEXT + 2) / 3) + 16;
const REPLY_TIMEOUT_MS = 30000;

function to_base64(bytes) {
    let binary = "";
    for(let i = 0; i < bytes.length; i += 0x8000) {
        binary += String.fromCharCode.apply(null, bytes.subarray(i, i + 0x8000));
    }
    return btoa(binary);
}

function from_base64(text) {
    const binary = atob(text);
    const bytes = new Uint8Array(binary.length);
    for(let i = 0; i < binary.length; i++) {
        bytes[i] = binary.charCodeAt(i);
    }
    return bytes;
}

/** The request line for a text, or an Error saying why it cannot be sent. */
export function encode_text(text) {
    const bytes = new TextEncoder().encode(text);
    if(!bytes.length) {
        throw new Error("There is no text to copy.");
    }
    if(bytes.length > MAX_TEXT) {
        throw new Error("That is more than 16 KiB of text.");
    }
    if(bytes.includes(0)) {
        throw new Error("Only plain text can be copied.");
    }
    return "TEXT " + to_base64(bytes) + "\n";
}

export function decode_text(line) {
    if(!line.startsWith("TEXT ") || line.length > MAX_LINE) {
        throw new Error("The system sent no text.");
    }
    const bytes = from_base64(line.slice(5));
    if(!bytes.length || bytes.length > MAX_TEXT || bytes.includes(0)) {
        throw new Error("The system sent no text.");
    }
    return new TextDecoder("utf-8", { fatal: true }).decode(bytes);
}

export class ClipboardBridge {
    /**
     * @param {function(!Uint8Array)} send bytes to the guest's port
     */
    constructor(send) {
        this.send = send;
        this.ready = false;
        this.onready = undefined;
        this.line = "";
        this.waiting = null; // {resolve, reject, timer}
    }

    /** Bytes from the guest's port. */
    receive(bytes) {
        for(const byte of bytes) {
            if(byte !== 10) {
                if(this.line.length <= MAX_LINE) {
                    this.line += String.fromCharCode(byte);
                }
                continue;
            }
            const line = this.line;
            this.line = "";
            this.handle(line);
        }
    }

    handle(line) {
        if(line === "READY") {
            // The agent has (re)started: anything in flight is gone.
            this.fail(new Error("The desktop restarted. Try again."));
            this.ready = true;
            this.onready && this.onready(true);
            return;
        }
        const waiting = this.waiting;
        if(!waiting) {
            return;
        }
        this.waiting = null;
        clearTimeout(waiting.timer);
        waiting.resolve(line);
    }

    fail(error) {
        const waiting = this.waiting;
        if(waiting) {
            this.waiting = null;
            clearTimeout(waiting.timer);
            waiting.reject(error);
        }
    }

    /** The guest went away (power off, restart). */
    reset() {
        this.fail(new Error("The system stopped."));
        this.ready = false;
        this.line = "";
        this.onready && this.onready(false);
    }

    request(line) {
        if(!this.ready) {
            return Promise.reject(new Error("The desktop is not ready yet."));
        }
        if(this.waiting) {
            return Promise.reject(new Error("A transfer is already in progress."));
        }
        return new Promise((resolve, reject) => {
            const timer = setTimeout(() => this.fail(new Error("The system did not answer.")), REPLY_TIMEOUT_MS);
            this.waiting = { resolve, reject, timer };
            this.send(new TextEncoder().encode(line));
        });
    }

    /** Put text on the guest's clipboard. */
    async copy_in(text) {
        const reply = await this.request(encode_text(text));
        if(reply !== "OK") {
            throw new Error("The system did not accept the text.");
        }
    }

    /** The text on the guest's clipboard. */
    async copy_out() {
        const reply = await this.request("GET\n");
        if(reply === "EMPTY") {
            throw new Error("Copy some text inside MeshTor first.");
        }
        return decode_text(reply);
    }
}
