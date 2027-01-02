// A disk for the guest that survives closing the tab.
//
// The guest sees an ordinary hard disk. Sectors it has never written come from
// a small template (an empty, formatted filesystem). Sectors it writes are kept
// in this browser's IndexedDB, in 64 KiB extents, and nowhere else.
//
// Each flush stores every extent changed so far in one transaction, so what is
// on record is always the disk as it was at one moment. After a closed tab the
// guest's journal recovers from there, as it would after a power cut.

const EXTENT = 64 * 1024;
const DB_NAME = "meshtor-web";
const DB_VERSION = 1;
const FLUSH_IDLE_MS = 750;
const FLUSH_MAX_MS = 3000;
const CLEAN_LIMIT = 1024; // clean extents held in memory (64 MiB)

function request(req) {
    return new Promise((resolve, reject) => {
        req.onsuccess = () => resolve(req.result);
        req.onerror = () => reject(req.error);
    });
}

function finished(tx) {
    return new Promise((resolve, reject) => {
        tx.oncomplete = () => resolve();
        tx.onerror = () => reject(tx.error);
        tx.onabort = () => reject(tx.error || new Error("Storage transaction aborted"));
    });
}

function open_database() {
    return new Promise((resolve, reject) => {
        const req = indexedDB.open(DB_NAME, DB_VERSION);
        req.onupgradeneeded = () => {
            const db = req.result;
            if(!db.objectStoreNames.contains("meta")) db.createObjectStore("meta");
            if(!db.objectStoreNames.contains("extents")) db.createObjectStore("extents");
        };
        req.onsuccess = () => resolve(req.result);
        req.onerror = () => reject(req.error);
        req.onblocked = () => reject(new Error("Storage is open in another tab"));
    });
}

/** Template file: repeated records of a little-endian u32 block index and one block. */
function parse_template(bytes, block_size) {
    const blocks = new Map();
    const record = 4 + block_size;
    if(bytes.length % record) {
        throw new Error("Storage template has a partial record");
    }
    const view = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength);
    for(let at = 0; at < bytes.length; at += record) {
        blocks.set(view.getUint32(at, true), bytes.subarray(at + 4, at + record));
    }
    return blocks;
}

export class StorageDisk {
    /**
     * Open this browser's disk, creating it from the template on first use.
     *
     * @param {{size: number, block_size: number, sha256: string}} template
     * @param {function(): Promise<Uint8Array>} fetch_template called only to create the disk
     */
    static async open(template, fetch_template) {
        const db = await open_database();
        let meta = await request(db.transaction("meta").objectStore("meta").get("disk"));
        if(!meta) {
            const bytes = await fetch_template();
            meta = {
                size: template.size,
                block_size: template.block_size,
                template_sha256: template.sha256,
                template: bytes,
                created: Date.now(),
            };
            const tx = db.transaction("meta", "readwrite");
            tx.objectStore("meta").put(meta, "disk");
            await finished(tx);
        }
        const stored = await request(db.transaction("extents").objectStore("extents").getAllKeys());
        return new StorageDisk(db, meta, stored);
    }

    /** Whether this browser has a disk, and how much of it is written, without creating one. */
    static async stat() {
        const db = await open_database();
        try {
            const meta = await request(db.transaction("meta").objectStore("meta").get("disk"));
            const count = await request(db.transaction("extents").objectStore("extents").count());
            return { exists: !!meta, used_bytes: count * EXTENT, size: meta ? meta.size : 0 };
        }
        finally {
            db.close();
        }
    }

    /** Delete this browser's disk. Every open handle must be closed first. */
    static destroy() {
        return new Promise((resolve, reject) => {
            const req = indexedDB.deleteDatabase(DB_NAME);
            req.onsuccess = () => resolve();
            req.onerror = () => reject(req.error);
            req.onblocked = () => reject(new Error("Storage is open in another tab"));
        });
    }

    constructor(db, meta, stored) {
        this.db = db;
        this.byteLength = meta.size;
        this.created = meta.created;
        this.block_size = meta.block_size;
        this.template = parse_template(new Uint8Array(meta.template), meta.block_size);

        this.stored = new Set(stored);   // extents present in IndexedDB
        this.memory = new Map();         // extent index -> Uint8Array(EXTENT)
        this.dirty = new Map();          // extent index -> write generation
        this.pinned = new Set();
        this.generation = 0;
        this.tail = Promise.resolve();   // every operation runs in order
        this.flush_timer = 0;
        this.first_dirty_at = 0;
        this.flushing = null;

        this.onload = undefined;
        this.onprogress = undefined;
        this.onstatus = undefined;       // ({error?: string, saved?: boolean})
    }

    load() {
        Promise.resolve().then(() => this.onload && this.onload(Object.create(null)));
    }

    /** Bytes of this disk held in IndexedDB. */
    used_bytes() {
        return this.stored.size * EXTENT;
    }

    enqueue(task) {
        const run = this.tail.then(task);
        this.tail = run.catch(e => {
            this.onstatus && this.onstatus({ error: String(e && e.message || e) });
        });
        return run;
    }

    base_extent(index) {
        const out = new Uint8Array(EXTENT);
        const per_extent = EXTENT / this.block_size;
        const first = index * per_extent;
        for(let i = 0; i < per_extent; i++) {
            const block = this.template.get(first + i);
            if(block) {
                out.set(block, i * this.block_size);
            }
        }
        return out;
    }

    /** Make sure the extents first..last are in memory. */
    async ensure(first, last) {
        const missing = [];
        for(let i = first; i <= last; i++) {
            if(this.memory.has(i)) {
                continue;
            }
            if(this.stored.has(i)) {
                missing.push(i);
            }
            else {
                this.memory.set(i, this.base_extent(i));
            }
        }
        if(missing.length) {
            const store = this.db.transaction("extents").objectStore("extents");
            const loaded = await Promise.all(missing.map(i => request(store.get(i))));
            for(let k = 0; k < missing.length; k++) {
                const data = loaded[k];
                this.memory.set(missing[k], data ? new Uint8Array(data) : this.base_extent(missing[k]));
            }
        }
        this.trim(first, last);
    }

    /** Drop clean extents beyond the limit, oldest first. */
    trim(keep_first, keep_last) {
        if(this.memory.size <= CLEAN_LIMIT) {
            return;
        }
        for(const index of this.memory.keys()) {
            if(this.memory.size <= CLEAN_LIMIT) {
                break;
            }
            if(this.dirty.has(index) || this.pinned.has(index) || index >= keep_first && index <= keep_last) {
                continue;
            }
            this.memory.delete(index);
        }
    }

    copy_out(offset, len) {
        const out = new Uint8Array(len);
        let done = 0;
        while(done < len) {
            const at = offset + done;
            const index = Math.floor(at / EXTENT);
            const start = at - index * EXTENT;
            const take = Math.min(EXTENT - start, len - done);
            out.set(this.memory.get(index).subarray(start, start + take), done);
            done += take;
        }
        return out;
    }

    check(offset, len) {
        if(offset < 0 || len <= 0 || offset + len > this.byteLength) {
            throw new RangeError(`Storage access out of range: ${offset}+${len}`);
        }
    }

    /**
     * @param {number} offset
     * @param {number} len
     * @param {function(!Uint8Array)} fn
     */
    get(offset, len, fn) {
        this.check(offset, len);
        const first = Math.floor(offset / EXTENT);
        const last = Math.floor((offset + len - 1) / EXTENT);
        this.enqueue(async () => {
            await this.ensure(first, last);
            fn(this.copy_out(offset, len));
        });
    }

    get_and_cache(offset, len, fn) {
        const first = Math.floor(offset / EXTENT);
        const last = Math.floor((offset + len - 1) / EXTENT);
        for(let i = first; i <= last; i++) {
            this.pinned.add(i);
        }
        this.get(offset, len, fn);
    }

    get_from_cache(offset, len) {
        const first = Math.floor(offset / EXTENT);
        const last = Math.floor((offset + len - 1) / EXTENT);
        for(let i = first; i <= last; i++) {
            if(!this.memory.has(i)) {
                return undefined;
            }
        }
        return this.copy_out(offset, len);
    }

    /**
     * @param {number} start
     * @param {!Uint8Array} data
     * @param {function()} fn
     */
    set(start, data, fn) {
        this.check(start, data.length);
        const copy = data.slice(); // the caller may reuse its buffer
        const first = Math.floor(start / EXTENT);
        const last = Math.floor((start + copy.length - 1) / EXTENT);
        this.enqueue(async () => {
            await this.ensure(first, last);
            let done = 0;
            while(done < copy.length) {
                const at = start + done;
                const index = Math.floor(at / EXTENT);
                const offset = at - index * EXTENT;
                const take = Math.min(EXTENT - offset, copy.length - done);
                this.memory.get(index).set(copy.subarray(done, done + take), offset);
                this.dirty.set(index, ++this.generation);
                done += take;
            }
            this.schedule_flush();
            fn();
        });
    }

    schedule_flush() {
        const now = Date.now();
        if(!this.first_dirty_at) {
            this.first_dirty_at = now;
        }
        clearTimeout(this.flush_timer);
        const wait = Math.max(0, Math.min(FLUSH_IDLE_MS, this.first_dirty_at + FLUSH_MAX_MS - now));
        this.flush_timer = setTimeout(() => this.flush(), wait);
    }

    /** Store every changed extent. Resolves when it is on record. */
    flush() {
        clearTimeout(this.flush_timer);
        if(this.flushing) {
            return this.flushing.then(() => this.dirty.size ? this.flush() : undefined);
        }
        if(!this.dirty.size) {
            return Promise.resolve();
        }
        const batch = Array.from(this.dirty);
        this.first_dirty_at = 0;
        const tx = this.db.transaction("extents", "readwrite");
        const store = tx.objectStore("extents");
        for(const [index] of batch) {
            store.put(this.memory.get(index), index); // copied by the put, now
        }
        this.flushing = finished(tx).then(() => {
            for(const [index, generation] of batch) {
                this.stored.add(index);
                if(this.dirty.get(index) === generation) {
                    this.dirty.delete(index);
                }
            }
            this.onstatus && this.onstatus({ saved: true });
        }, e => {
            // Keep the data in memory and say so. A full disk quota ends up here.
            this.onstatus && this.onstatus({ error: String(e && e.message || e) });
        }).then(() => {
            this.flushing = null;
            if(this.dirty.size) {
                this.schedule_flush();
            }
        });
        return this.flushing;
    }

    get_buffer(fn) {
        fn();
    }

    get_state() {
        return [[]];
    }

    set_state() {
    }

    close() {
        clearTimeout(this.flush_timer);
        this.db.close();
    }
}

export { EXTENT };
