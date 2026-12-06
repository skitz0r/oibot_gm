// Reading the TSM file again with one press (holdings spec, "Reading it again with one press"): where the browser lets a
// page keep a handle to a file the member picked (the File System Access API: Chrome, Edge), the handle is kept in this
// browser's IndexedDB, per guild and member, and nothing about it reaches the server. Every call is wrapped: a private
// window, blocked storage or a browser without the API gives null / does nothing, and the page works as without it.
// TypeScript's DOM library lacks these types, so the few the page uses are declared here.

export type ReadHandle = {
  kind: "file";
  getFile(): Promise<File>;
  requestPermission?(d: { mode: "read" }): Promise<"granted" | "denied" | "prompt">;
};
type OpenPicker = (o: { types?: { accept: Record<string, string[]> }[]; multiple?: boolean }) => Promise<ReadHandle[]>;
export type DropItem = DataTransferItem & { getAsFileSystemHandle?: () => Promise<ReadHandle | null> };

/** The browser's file picker that hands back a handle, or null where there is none (Firefox, Safari): a plain feature check. */
export function filePicker(): (() => Promise<ReadHandle | null>) | null {
  const w = window as unknown as { showOpenFilePicker?: OpenPicker };
  if (typeof w.showOpenFilePicker !== "function") return null;
  const open = w.showOpenFilePicker.bind(window);
  return async () => {
    try {
      const [h] = await open({ types: [{ accept: { "text/plain": [".lua"] } }], multiple: false });
      return h ?? null;
    } catch {
      return null;  // closed without a pick, or the press no longer counts as one
    }
  };
}

/** The kept handle's file, after the browser's own allow prompt; null when it no longer works (moved, permission withdrawn). */
export async function fileOf(h: ReadHandle): Promise<File | null> {
  try {
    if (h.requestPermission && (await h.requestPermission({ mode: "read" })) !== "granted") return null;
    return await h.getFile();
  } catch {
    return null;
  }
}

const DB = "oibot-holdings";
const STORE = "handles";

function db(): Promise<IDBDatabase | null> {
  return new Promise((resolve) => {
    try {
      const req = indexedDB.open(DB, 1);
      req.onupgradeneeded = () => { req.result.createObjectStore(STORE); };
      req.onsuccess = () => resolve(req.result);
      req.onerror = () => resolve(null);
      req.onblocked = () => resolve(null);
    } catch {
      resolve(null);
    }
  });
}

async function run<T>(mode: IDBTransactionMode, act: (s: IDBObjectStore) => IDBRequest): Promise<T | null> {
  const d = await db();
  if (!d) return null;
  return new Promise((resolve) => {
    try {
      const req = act(d.transaction(STORE, mode).objectStore(STORE));
      req.onsuccess = () => { resolve((req.result as T) ?? null); d.close(); };
      req.onerror = () => { resolve(null); d.close(); };
    } catch {
      resolve(null);
      d.close();
    }
  });
}

/** The handle kept under `key`, or null. */
export async function recall(key: string): Promise<ReadHandle | null> {
  const h = await run<ReadHandle>("readonly", (s) => s.get(key));
  return h && typeof h.getFile === "function" ? h : null;
}
/** Keep `h` under `key` (replacing any). */
export async function keep(key: string, h: ReadHandle): Promise<void> {
  await run("readwrite", (s) => s.put(h, key));
}
/** Forget the handle under `key`. */
export async function forget(key: string): Promise<void> {
  await run("readwrite", (s) => s.delete(key));
}
