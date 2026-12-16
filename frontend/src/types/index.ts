export type BrandStatus = "draft" | "active" | "paused" | "incomplete";

export interface Admin {
  mfa_enabled?: boolean;
  id: string;
  email: string;
  display_name: string;
  is_active: boolean;
}

export interface Brand {
  id: string;
  name: string;
  slug: string;
  status: BrandStatus;
  description: string | null;
  logo_url: string | null;
  website_url: string | null;
  timezone: string;
  settings: Record<string, unknown>;
  setup_complete: boolean;
  is_demo: boolean;
  created_at: string;
  updated_at: string;
  social_account_count: number;
  automation_enabled: boolean | null;
}

export interface Conversation {
  id: string;
  brand_id: string;
  platform: string;
  channel: string;
  external_thread_id: string;
  customer_key: string;
  customer_name: string | null;
  customer_username: string | null;
  is_unread: boolean;
  is_unanswered: boolean;
  human_takeover: boolean;
  automation_paused: boolean;
  last_message_at: string | null;
  meta: Record<string, unknown>;
}

export interface Message {
  id: string;
  brand_id: string;
  conversation_id: string;
  body: string;
  direction: string;
  sender: string;
  channel: string;
  created_at: string;
  confidence: number | null;
  classification: string | null;
  meta?: Record<string, unknown>;
  is_hidden_comment?: boolean;
}

export interface Escalation {
  id: string;
  brand_id: string;
  conversation_id: string | null;
  status: string;
  reason: string;
  priority: string;
  email_notified: boolean;
  created_at: string;
  resolution_notes: string | null;
}

export interface KnowledgeItem {
  id: string;
  brand_id: string;
  source_id?: string | null;
  title: string;
  content: string;
  knowledge_type: string;
  approval_status: string;
  source_url: string | null;
  conflict_flag: boolean;
  conflict_notes: string | null;
  refresh_daily: boolean;
  last_refreshed_at?: string | null;
  created_at: string;
}

export interface KnowledgeSource {
  id: string;
  brand_id: string;
  kind: string;
  label: string;
  url: string;
  status: string;
  refresh_daily: boolean;
  last_refreshed_at: string | null;
  last_error: string | null;
  meta: Record<string, unknown>;
  created_at: string;
  updated_at: string;
}

export interface Personality {
  id: string;
  brand_id: string;
  display_name: string;
  tone: string;
  voice_guidelines: string;
  do_list: string;
  dont_list: string;
  language: string;
  system_prompt_extra: string;
  emoji_policy: string;
}

export interface BrandAutomation {
  id: string;
  brand_id: string;
  automation_enabled: boolean;
  reply_to_dms: boolean;
  reply_to_comments: boolean;
  moderate_comments: boolean;
  keyword_comment_to_dm: boolean;
  comment_keywords: string[];
  spam_keywords: string[];
  holding_message: string;
  grouping_window_seconds: number;
}

export interface SocialAccount {
  id: string;
  brand_id: string;
  platform: string;
  external_id: string;
  name: string;
  username: string | null;
  status: string;
  token_present: boolean;
  last_error: string | null;
}

export interface ActivityEntry {
  id: string;
  brand_id: string | null;
  category: string;
  action: string;
  message: string;
  created_at: string;
}

export interface Paginated<T> {
  items: T[];
  total: number;
  limit: number;
  offset: number;
}
