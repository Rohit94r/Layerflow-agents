import type { SiteChange } from "@/lib/aentazo-types";

/** GET /dashboard: every feature's counters from real rows (mirror aentazo/api/dashboard.py). */
export interface DashboardOut {
  site: string | null;
  brand: string;
  site_type: string | null;
  rooms: { key: string; name: string; color: string; active: boolean }[];
  totals: {
    rooms_active: number;
    rooms: number;
    agents: number;
    workflows: number;
    scheduled: number;
    runs_week: number;
    succeeded_week: number;
    failed_week: number;
    success_rate: number | null;
    running: number;
    waiting: number;
    blogs: number;
    posted: number;
    posted_week: number;
    blogs_with_image: number;
    blog_images: number;
    site_pictures: number;
    datasets: number;
    rows: number;
    rows_week: number;
    keywords: number;
    planned_pages: number;
    city_pages: number;
    audited_pages: number;
    audit_issues: number;
    leads: number;
    images_found: number;
  };
  seo: { last_post_at: string | null; next_post_at: string | null; every_minutes: number | null; workflow: string | null };
  recent_posts: SiteChange[];
}

/** GET /collected: pictures and scraped rows the agents gathered. */
export interface CollectedPicture {
  url: string;
  source: "blog" | "website" | "uploaded" | "scraped";
  label: string;
  page: string | null;
  detail: string;
  content_id: string | null;
  at: string | null;
}

export interface CollectedRow {
  id: string;
  dataset_id: string;
  dataset: string;
  room: { key: string; name: string; color: string } | null;
  title: string;
  key: string;
  image: string | null;
  source_url: string | null;
  host: string;
  fields: Record<string, unknown>;
  updated_at: string | null;
}

export interface CollectedOut {
  pictures: CollectedPicture[];
  rows: CollectedRow[];
  counts: { pictures: number; rows: number; sites: number };
}
