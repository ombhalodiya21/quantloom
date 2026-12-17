/**
 * Dexie v4 database backing public-mode browser state.
 *
 * Public mode (`QUANTLOOM_MODE=public`) is read-only on the server, so the
 * watchlist and UI settings live entirely in IndexedDB. Local mode never needs
 * this database for persistence, but the tables stay available for offline
 * mirroring and tests.
 */

import Dexie, { type EntityTable } from "dexie";

import type { AssetClass, WatchlistItem } from "../types/workspace";

/** One IndexedDB watchlist row (primary key: `canonical_id`). */
export interface LocalWatchlistRecord {
  canonical_id: string;
  symbol: string;
  asset_class: AssetClass | null;
  added_at: string;
  notes: string | null;
}

/** One IndexedDB key/value setting row (primary key: `key`). */
export interface LocalSettingRecord {
  key: string;
  value: string;
  updated_at: string;
}

export const LOCAL_DB_NAME = "quantloom-local";

export class QuantLoomLocalDB extends Dexie {
  watchlists!: EntityTable<LocalWatchlistRecord, "canonical_id">;
  settings!: EntityTable<LocalSettingRecord, "key">;

  constructor(name: string = LOCAL_DB_NAME) {
    super(name);
    this.version(1).stores({
      watchlists: "canonical_id, asset_class, added_at",
      settings: "key",
    });
  }
}

/** Convert an IndexedDB row into the shared `WatchlistItem` contract. */
export function recordToWatchlistItem(record: LocalWatchlistRecord): WatchlistItem {
  return {
    canonical_id: record.canonical_id,
    symbol: record.symbol,
    asset_class: record.asset_class,
    added_at: record.added_at,
    notes: record.notes,
  };
}

/** Convert a `WatchlistItem` into an IndexedDB row. */
export function watchlistItemToRecord(item: WatchlistItem): LocalWatchlistRecord {
  return {
    canonical_id: item.canonical_id,
    symbol: item.symbol ?? "",
    asset_class: item.asset_class ?? null,
    added_at: item.added_at,
    notes: item.notes ?? null,
  };
}

/** Shared browser database instance. */
export const localDb = new QuantLoomLocalDB();
