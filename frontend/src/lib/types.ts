export type Platform = "LINKEDIN" | "QUORA" | "REDDIT";
export type LeadScore = "HOT" | "WARM" | "COLD";
export type CloudProvider = "AWS" | "GCP" | "AZURE";
export type LeadStatus = "NEW" | "CONTACTED" | "QUALIFIED" | "DISCARDED";
export type CrawlerRunStatus =
  | "PENDING"
  | "RUNNING"
  | "SUCCESS"
  | "COMPLETED"
  | "FAILED"
  | "PARTIAL"
  | "SKIPPED";

export interface UserRead {
  id: number;
  email: string;
  role: "admin";
  is_active: boolean;
  created_at: string;
}

export interface TokenResponse {
  access_token: string;
  token_type: string;
  expires_in: number;
}

export interface LeadRead {
  id: number;
  platform: Platform;
  source_url: string;
  content_hash: string;
  author_name: string | null;
  author_handle: string | null;
  company: string | null;
  post_text: string;
  post_summary: string | null;
  requirement: string | null;
  cloud_provider: string;
  cloud_providers: CloudProvider[];
  score: LeadScore;
  score_reason: string | null;
  confidence: number;
  keyword_matched: string | null;
  status: LeadStatus;
  notes: string | null;
  raw_llm_output: Record<string, unknown> | null;
  date_posted: string | null;
  date_found: string;
  created_at: string;
  updated_at: string;
}

export interface LeadListResponse {
  items: LeadRead[];
  total: number;
  limit: number;
  offset: number;
}

export interface LeadUpdatePayload {
  status?: LeadStatus;
  notes?: string | null;
  score?: LeadScore;
}

export interface LeadFilters {
  q?: string;
  platform?: Platform | "";
  keyword?: string;
  date_from?: string;
  date_to?: string;
  cloud_provider?: CloudProvider | "";
  score?: LeadScore | "";
  status?: LeadStatus | "";
  posted_within_hours?: number | "";
  sort_by?: string;
  sort_order?: "asc" | "desc";
  page?: number;
  limit?: number;
}

export interface KeywordRead {
  id: number;
  term: string;
  platform_scope: string[];
  cloud_tag: string;
  is_active: boolean;
  created_at: string;
}

export interface KeywordCreatePayload {
  term: string;
  platform_scope: string[];
  cloud_tag: string;
  is_active?: boolean;
}

export interface KeywordUpdatePayload {
  term?: string;
  platform_scope?: string[];
  cloud_tag?: string;
  is_active?: boolean;
}

export type FetchMode = "auto" | "live" | "demo";
export type EffectiveFetchMode = "live" | "demo";
export type LlmMode = "api_key" | "heuristic_fallback" | "demo";

export interface PlatformCapability {
  configured: boolean;
  mode: "demo" | "live" | "limited";
  hint: string;
  source_engine?: string;
}

export interface CrawlerSettingsUpdatePayload {
  frequency?: string;
  enabled_platforms?: Record<string, boolean>;
  fetch_mode?: FetchMode;
  max_posts_per_run?: number;
}

export interface CrawlerRunRead {
  id: number;
  platform: string;
  started_at: string;
  finished_at: string | null;
  status: CrawlerRunStatus;
  posts_fetched: number;
  leads_created: number;
  duplicates_skipped: number;
  filtered_out?: number;
  dropped_old?: number;
  error_message: string | null;
}

export interface CrawlerRunListResponse {
  items: CrawlerRunRead[];
  total: number;
  limit: number;
  offset: number;
}

export interface CrawlerStatusResponse {
  status: "running" | "idle";
  active_platforms: string[];
  scheduler_running: boolean;
  last_run_at: string | null;
  next_run_at: string | null;
  last_run: CrawlerRunRead | null;
}

export interface CrawlerSettingsWithKeywordsRead {
  id: number;
  frequency: string;
  enabled_platforms: Record<string, boolean>;
  fetch_mode?: FetchMode;
  max_posts_per_run: number;
  last_run_at: string | null;
  next_run_at: string | null;
  updated_at: string;
  demo_mode: boolean;
  effective_fetch_mode?: EffectiveFetchMode;
  public_live_fallback?: boolean;
  llm_mode?: LlmMode;
  platform_status: Record<string, PlatformCapability>;
  keywords: KeywordRead[];
}

export interface AsyncCrawlerRunResponse {
  started: boolean;
  status: "running";
  active_platforms: string[];
  mode: EffectiveFetchMode;
}

export interface CrawlerStreamEvent {
  event: string;
  timestamp?: string;
  mode?: string;
  public_fallback?: boolean;
  platforms?: string[];
  triggered_by?: string;
  platform?: string;
  run_id?: number;
  keyword_count?: number;
  keyword?: string;
  raw_count?: number;
  total_collected?: number;
  status?: string;
  posts_fetched?: number;
  leads_created?: number;
  duplicates_skipped?: number;
  filtered_out?: number;
  total_fetched?: number;
  total_created?: number;
  total_duplicates?: number;
  active_platforms?: string[];
  recent_events?: CrawlerStreamEvent[];
  error?: string | null;
  error_message?: string | null;
}

export interface PipelineImportResult {
  platform: Platform;
  fetched: number;
  filtered_out: number;
  duplicates: number;
  created: number;
  errors: number;
}

export interface LeadImportItemPayload {
  url: string;
  text: string;
  platform?: Platform;
  author_name?: string | null;
  author_handle?: string | null;
  posted_at?: string | null;
}

export interface LeadImportJsonPayload {
  platform?: Platform;
  items: LeadImportItemPayload[];
}

export interface ConnectorHealthItem {
  name: string;
  category: "core" | "llm" | "crawler";
  status: "working" | "fallback_active" | "key_missing" | "degraded";
  key_configured: boolean;
  engine: string;
  detail: string;
  latency_ms: number | null;
}

export interface ConnectorsHealthResponse {
  overall_status: "ready" | "degraded";
  effective_fetch_mode: EffectiveFetchMode;
  checked_at: string;
  connectors: ConnectorHealthItem[];
}

export interface DailyTrendPoint {
  date: string;
  count: number;
  hot: number;
  warm: number;
  cold: number;
}

export interface KeywordCount {
  keyword: string;
  count: number;
}

export interface StatsSummary {
  total_leads: number;
  hot_leads: number;
  warm_leads: number;
  cold_leads: number;
  by_platform: Record<string, number>;
  by_cloud_provider: Record<string, number>;
  by_status: Record<string, number>;
  trend_by_day: DailyTrendPoint[];
  top_keywords: KeywordCount[];
  today_new_leads: number;
  last_run: CrawlerRunRead | null;
}
