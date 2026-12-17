/**
 * Dual-mode user-state adapter.
 *
 * `local`  -> REST calls against the FastAPI SQLite user store.
 * `public` -> Dexie/IndexedDB only. Zero server mutation calls, because the
 *             public deployment is strictly read-only for user state.
 */

import {
  addWatchlistItem,
  fetchWatchlist,
  removeWatchlistItem,
} from "./apiClient";
import {
  localDb,
  recordToWatchlistItem,
  watchlistItemToRecord,
  type QuantLoomLocalDB,
} from "./localDb";
import type { DeploymentMode, WatchlistItem } from "../types/workspace";

export interface UserStateAdapterOptions {
  /** Override the IndexedDB instance (tests use an isolated database). */
  db?: QuantLoomLocalDB;
}

export interface UserStateAdapter {
  readonly mode: DeploymentMode;
  listWatchlist(): Promise<WatchlistItem[]>;
  addToWatchlist(item: WatchlistItem): Promise<WatchlistItem>;
  removeFromWatchlist(canonicalId: string): Promise<void>;
}

function nowIso(): string {
  return new Date().toISOString();
}

function normalizeItem(item: WatchlistItem): WatchlistItem {
  return {
    canonical_id: item.canonical_id,
    symbol: item.symbol ?? "",
    asset_class: item.asset_class ?? null,
    added_at: item.added_at || nowIso(),
    notes: item.notes ?? null,
  };
}

/** Build the mode-appropriate user-state adapter. */
export function createUserStateAdapter(
  mode: DeploymentMode,
  options: UserStateAdapterOptions = {},
): UserStateAdapter {
  if (mode === "public") {
    const db = options.db ?? localDb;
    return {
      mode,
      async listWatchlist() {
        const rows = await db.watchlists.orderBy("added_at").toArray();
        return rows.map(recordToWatchlistItem);
      },
      async addToWatchlist(item) {
        const normalized = normalizeItem(item);
        await db.watchlists.put(watchlistItemToRecord(normalized));
        return normalized;
      },
      async removeFromWatchlist(canonicalId) {
        await db.watchlists.delete(canonicalId);
      },
    };
  }

  return {
    mode,
    async listWatchlist() {
      const envelope = await fetchWatchlist();
      return envelope.data;
    },
    async addToWatchlist(item) {
      const normalized = normalizeItem(item);
      const envelope = await addWatchlistItem(normalized);
      return envelope.data;
    },
    async removeFromWatchlist(canonicalId) {
      await removeWatchlistItem(canonicalId);
    },
  };
}
