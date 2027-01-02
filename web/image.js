// Read-only system image, fetched in fixed-size parts as the guest reads it.
//
// The emulator asks a disk for byte ranges. This class answers from part files
// (image/parts/00000.bin, 00001.bin, ...) listed in the manifest. Each part is
// checked against its SHA-256 before use, kept in the browser's Cache Storage
// so a later visit needs no download, and held in memory up to a limit.

const RETRY_DELAYS = [500, 1000, 2000, 4000, 8000];
const SLOW_MS = 8000;      // a part still on its way after this long counts as stalled
const GIVE_UP_MS = 120000; // and after this long the request is dropped and retried

function hex(buffer) {
    return Array.from(new Uint8Array(buffer), b => b.toString(16).padStart(2, "0")).join("");
}

export async function sha256(bytes) {
    return hex(await crypto.subtle.digest("SHA-256", bytes));
}

export class ChunkedImage {
    /**
     * @param {{size: number, chunk_size: number, sha256: string[]}} manifest
     * @param {string} base_url folder that holds the part files, with a trailing slash
     * @param {{cache_name?: string, memory_limit?: number}} options
     */
    constructor(manifest, base_url, options = {}) {
        this.byteLength = manifest.size;
        this.chunk_size = manifest.chunk_size;
        this.hashes = manifest.sha256;
        this.base_url = base_url;
        this.cache_name = options.cache_name || null;
        this.memory_limit = options.memory_limit || 256 * 1024 * 1024;

        this.memory = new Map();   // part index -> Uint8Array, oldest first
        this.memory_bytes = 0;
        this.pending = new Map();  // part index -> Promise<Uint8Array>
        this.stalled = new Set();  // parts that are slow or failing right now
        this.cache = undefined;    // Cache, or null when unavailable

        this.stats = { network_bytes: 0, network_parts: 0, cached_parts: 0, retries: 0 };
        this.onload = undefined;
        this.onprogress = undefined;
        // ({waiting: true, error}) when the first part stalls, ({waiting: false}) when none is.
        this.onstatus = undefined;

        const expected = Math.ceil(this.byteLength / this.chunk_size);
        if(this.hashes.length !== expected) {
            throw new Error(`Image manifest lists ${this.hashes.length} parts, expected ${expected}`);
        }
    }

    load() {
        Promise.resolve().then(() => this.onload && this.onload(Object.create(null)));
    }

    part_url(index) {
        return this.base_url + String(index).padStart(5, "0") + ".bin";
    }

    part_length(index) {
        return Math.min(this.chunk_size, this.byteLength - index * this.chunk_size);
    }

    async open_cache() {
        if(this.cache === undefined) {
            this.cache = null;
            if(this.cache_name && typeof caches !== "undefined") {
                try {
                    this.cache = await caches.open(this.cache_name);
                }
                catch(e) {
                    // Private windows and some embedded contexts have no Cache Storage.
                }
            }
        }
        return this.cache;
    }

    /** One verified part, from memory, the browser cache or the network. */
    part(index) {
        const held = this.memory.get(index);
        if(held) {
            this.memory.delete(index);
            this.memory.set(index, held);
            return Promise.resolve(held);
        }
        let pending = this.pending.get(index);
        if(!pending) {
            pending = this.fetch_part(index).then(bytes => {
                this.pending.delete(index);
                this.remember(index, bytes);
                return bytes;
            });
            this.pending.set(index, pending);
        }
        return pending;
    }

    remember(index, bytes) {
        this.memory.set(index, bytes);
        this.memory_bytes += bytes.length;
        for(const [oldest, data] of this.memory) {
            if(this.memory_bytes <= this.memory_limit || oldest === index) {
                break;
            }
            this.memory.delete(oldest);
            this.memory_bytes -= data.length;
        }
    }

    stall(index, error) {
        if(!this.stalled.has(index)) {
            this.stalled.add(index);
            if(this.stalled.size === 1) {
                this.onstatus && this.onstatus({ waiting: true, error });
            }
        }
    }

    unstall(index) {
        if(this.stalled.delete(index) && !this.stalled.size) {
            this.onstatus && this.onstatus({ waiting: false });
        }
    }

    async download(url, want_length, want_hash, signal) {
        const response = await fetch(url, { signal });
        if(!response.ok) {
            throw new Error(`${url}: HTTP ${response.status}`);
        }
        const bytes = new Uint8Array(await response.arrayBuffer());
        if(bytes.length !== want_length) {
            throw new Error(`${url}: got ${bytes.length} bytes, expected ${want_length}`);
        }
        if(await sha256(bytes) !== want_hash) {
            throw new Error(`${url}: checksum mismatch`);
        }
        return bytes;
    }

    async fetch_part(index) {
        const url = this.part_url(index);
        const want_length = this.part_length(index);
        const want_hash = this.hashes[index];
        const cache = await this.open_cache();

        if(cache) {
            try {
                const hit = await cache.match(url);
                if(hit) {
                    const bytes = new Uint8Array(await hit.arrayBuffer());
                    if(bytes.length === want_length && await sha256(bytes) === want_hash) {
                        this.stats.cached_parts++;
                        return bytes;
                    }
                    await cache.delete(url);
                }
            }
            catch(e) {
                // Fall through to the network.
            }
        }

        // The guest is waiting on this read. Keep trying: to the guest a lost
        // connection is only a slow disk. A part that is slow or failing is
        // reported as stalled, so the page can pause the guest meanwhile.
        for(let attempt = 0; ; attempt++) {
            const slow = setTimeout(() => this.stall(index, "slow"), SLOW_MS);
            const abort = new AbortController();
            const give_up = setTimeout(() => abort.abort(), GIVE_UP_MS);
            let bytes;
            try {
                bytes = await this.download(url, want_length, want_hash, abort.signal);
            }
            catch(e) {
                this.stats.retries++;
                this.stall(index, String(e && e.message || e));
            }
            finally {
                clearTimeout(slow);
                clearTimeout(give_up);
            }
            if(bytes) {
                this.unstall(index);
                this.stats.network_bytes += bytes.length;
                this.stats.network_parts++;
                this.onprogress && this.onprogress(this.stats);
                if(cache) {
                    cache.put(url, new Response(bytes, {
                        headers: { "Content-Type": "application/octet-stream", "Content-Length": String(bytes.length) },
                    })).catch(() => { this.cache = null; });
                }
                return bytes;
            }
            await new Promise(resolve => setTimeout(resolve, RETRY_DELAYS[Math.min(attempt, RETRY_DELAYS.length - 1)]));
        }
    }

    /**
     * @param {number} offset
     * @param {number} len
     * @param {function(!Uint8Array)} fn
     */
    get(offset, len, fn) {
        if(offset < 0 || len <= 0 || offset + len > this.byteLength) {
            throw new RangeError(`Image read out of range: ${offset}+${len}`);
        }
        const first = Math.floor(offset / this.chunk_size);
        const last = Math.floor((offset + len - 1) / this.chunk_size);
        const parts = [];
        for(let i = first; i <= last; i++) {
            parts.push(this.part(i));
        }
        Promise.all(parts).then(chunks => {
            const out = new Uint8Array(len);
            let written = 0;
            for(let i = 0; i < chunks.length; i++) {
                const start = i === 0 ? offset - first * this.chunk_size : 0;
                const take = Math.min(chunks[i].length - start, len - written);
                out.set(chunks[i].subarray(start, start + take), written);
                written += take;
            }
            fn(out);
        });
    }

    get_and_cache(offset, len, fn) {
        this.get(offset, len, fn);
    }

    /** Synchronous read of data already in memory, or undefined. */
    get_from_cache(offset, len) {
        const first = Math.floor(offset / this.chunk_size);
        const last = Math.floor((offset + len - 1) / this.chunk_size);
        const out = new Uint8Array(len);
        let written = 0;
        for(let i = first; i <= last; i++) {
            const chunk = this.memory.get(i);
            if(!chunk) {
                return undefined;
            }
            const start = i === first ? offset - first * this.chunk_size : 0;
            const take = Math.min(chunk.length - start, len - written);
            out.set(chunk.subarray(start, start + take), written);
            written += take;
        }
        return out;
    }

    /** The image is read-only. A guest write is accepted and dropped. */
    set(start, data, fn) {
        fn();
    }

    get_buffer(fn) {
        fn();
    }

    get_state() {
        return [[]];
    }

    set_state() {
    }
}
