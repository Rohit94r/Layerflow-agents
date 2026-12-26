"use client";
// Data hooks for the room-wise Content page. Real data only: rooms, their tables and rows all come from the backend.
import { useQuery } from "@tanstack/react-query";
import { get } from "@/lib/api";
import type { ContentItem, DatasetField, DatasetRecord, Paged } from "@/lib/platform-types";

export interface RoomTableMeta {
  kind: "dataset";
  id: string;
  name: string;
  slug: string;
  description: string;
  fields: DatasetField[];
  key_field: string;
  count: number;
  last_record_at: string | null;
}

export interface ContentRoom {
  key: string;
  name: string;
  color: string;
  icon: string;
  order: number;
  tables: RoomTableMeta[];
  content_count: number;
  record_count: number;
  item_count: number;
}

export function useContentRooms() {
  return useQuery({
    queryKey: ["content", "rooms"],
    queryFn: async () => (await get<{ items: ContentRoom[] }>("/content/rooms")).items,
    refetchInterval: 15_000,
  });
}

const MAX_ROWS = 10_000;

/** All rows of a dataset (pages of 500, up to 10 000), so sort / filter / search run instantly in the grid. */
export function useDatasetRows(id: string | null, count: number) {
  return useQuery({
    queryKey: ["content", "rows", id, count],
    enabled: !!id,
    queryFn: async () => {
      const rows: DatasetRecord[] = [];
      for (let offset = 0; offset < MAX_ROWS; offset += 500) {
        const page = await get<Paged<DatasetRecord>>(`/datasets/${id}/records`, { limit: 500, offset });
        rows.push(...page.items);
        if (offset + 500 >= page.total) break;
      }
      return rows;
    },
  });
}

/** All content items (blog posts, social posts…) of one room. */
export function useRoomContent(room: string | null, count: number) {
  return useQuery({
    queryKey: ["content", "room-items", room, count],
    enabled: !!room,
    queryFn: async () => {
      const rows: ContentItem[] = [];
      for (let offset = 0; offset < MAX_ROWS; offset += 200) {
        const page = await get<Paged<ContentItem>>("/content", { room: room ?? undefined, limit: 200, offset });
        rows.push(...page.items);
        if (offset + 200 >= page.total) break;
      }
      return rows;
    },
  });
}
