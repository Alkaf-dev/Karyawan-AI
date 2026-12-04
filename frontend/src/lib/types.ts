export type Role = {
  id: string;
  name: string;
  description: string;
  is_system: boolean;
};

export type User = {
  id: string;
  email: string;
  full_name: string;
  is_active: boolean;
  is_superuser: boolean;
  last_login_at: string | null;
  created_at: string;
  roles: Role[];
};

export type Business = {
  id: string;
  name: string;
  slug: string;
  description: string;
  niche: string;
  status: string;
  currency: string;
  timezone: string;
  owner_id: string;
  policy: Record<string, unknown>;
  created_at: string;
  updated_at: string;
};

export type Dashboard = {
  businesses_total: number;
  businesses_active: number;
  agents_total: number;
  agents_busy: number;
  tasks_completed: number;
  tasks_failed: number;
  tasks_running: number;
  connected_accounts: number;
  published_content: number;
  followers_total: number;
  actual_revenue: string;
  estimated_revenue: string;
  pending_revenue: string;
  expenses: string;
  net_profit: string;
  budget_consumption_percent: string | null;
  approvals_pending: number;
  recent_activity: {
    agent: string;
    step: string;
    status: string;
    summary: string;
    at: string;
  }[];
  currency_note: string;
};

export type Agent = {
  id: string;
  business_id: string | null;
  department_id: string | null;
  name: string;
  role_key: string;
  role_title: string;
  description: string;
  seniority: string;
  status: string;
  permission_level: number;
  reports_to_role_key: string | null;
  provider: string;
  model: string;
  temperature: string;
  capabilities: string[];
  config: Record<string, unknown>;
  max_tasks_per_run: number;
  created_at: string;
};

export type Department = {
  id: string;
  key: string;
  name: string;
  description: string;
  order_index: number;
};

export type Task = {
  id: string;
  business_id: string;
  workflow_run_id: string | null;
  parent_task_id: string | null;
  title: string;
  description: string;
  task_type: string;
  priority: string;
  status: string;
  assigned_agent_id: string | null;
  input: Record<string, unknown>;
  output: {
    summary?: string;
    deliverable?: string;
    recommendations?: string[];
    runtime?: Record<string, unknown>;
    [key: string]: unknown;
  };
  quality_score: string | null;
  due_at: string | null;
  started_at: string | null;
  completed_at: string | null;
  error: string;
  retry_count: number;
  max_retries: number;
  created_at: string;
  updated_at: string;
  logs?: { id: string; level: string; message: string; created_at: string }[];
};

export type Approval = {
  id: string;
  business_id: string;
  task_id: string | null;
  requested_by_agent_id: string | null;
  action_type: string;
  risk_level: string;
  title: string;
  description: string;
  payload: Record<string, unknown>;
  status: string;
  decision_note: string;
  created_at: string;
  decided_at: string | null;
};

export type Workflow = {
  id: string;
  business_id: string | null;
  name: string;
  description: string;
  workflow_type: string;
  definition: {
    steps?: {
      name: string;
      task_type: string;
      title_template?: string;
      input?: Record<string, unknown>;
    }[];
  };
  status: string;
  schedule_cron: string | null;
  created_at: string;
};

export type WorkflowRun = {
  id: string;
  workflow_id: string | null;
  business_id: string | null;
  status: string;
  trigger: string;
  input: Record<string, unknown>;
  state: Record<string, unknown>;
  started_at: string | null;
  finished_at: string | null;
  error: string;
  created_at: string;
};

export type AutopilotStep = {
  key: string;
  label: string;
  status: string;
  detail: string;
  at: string;
};

export type AutopilotState = {
  progress?: string;
  message?: string;
  warnings?: string[];
  steps?: AutopilotStep[];
  project_id?: string | null;
  idea_id?: string | null;
  script_id?: string | null;
  seo_asset_id?: string | null;
  asset_ids?: Record<string, string | null>;
  social_post_ids?: string[];
  platforms?: string[];
  qa_status?: string;
  qa_findings?: string[];
  approval_id?: string | null;
  blocked_platforms?: string[];
  scheduled_at?: string | null;
  current_step?: string;
  step_status?: string;
  publish_results?: {
    post_id?: string;
    status?: string;
    error?: string;
    results?: { platform?: string; status?: string; error?: string }[];
  }[];
};

export type WorkflowTemplate = {
  workflow_type: string;
  name: string;
  description: string;
  steps: { name: string; task_type: string; title_template: string }[];
};

export type ScheduledJob = {
  id: string;
  business_id: string | null;
  name: string;
  job_type: string;
  cron: string;
  payload: Record<string, unknown>;
  enabled: boolean;
  last_run_at: string | null;
  next_run_at: string | null;
  created_at: string;
};

export type ResearchProject = {
  id: string;
  business_id: string;
  title: string;
  objective: string;
  research_type: string;
  status: string;
  created_at: string;
  updated_at: string;
};

export type ResearchReport = {
  id: string;
  project_id: string;
  business_id: string;
  title: string;
  executive_summary: string;
  methodology: string;
  findings: { title?: string; detail?: string; evidence?: string; [key: string]: unknown }[];
  sources: { title?: string; url?: string; [key: string]: unknown }[];
  assumptions: string[];
  confidence: string;
  verified_facts_count: number;
  status: string;
  created_at: string;
};

export type ContentProject = {
  id: string;
  business_id: string;
  title: string;
  description: string;
  content_type: string;
  platforms: string[];
  objective: string;
  target_audience: string;
  status: string;
  scheduled_for: string | null;
  created_at: string;
  updated_at: string;
};

export type ContentIdea = {
  id: string;
  business_id: string;
  project_id: string | null;
  title: string;
  hook: string;
  angle: string;
  target_audience: string;
  search_intent: string;
  outline: string[];
  effort_estimate: string;
  strategic_objective: string;
  monetization_relevance: string;
  status: string;
  created_at: string;
};

export type ContentReview = {
  id: string;
  project_id: string;
  business_id: string;
  review_type: string;
  status: string;
  score: string | null;
  findings: { issue?: string; detail?: string; severity?: string; [key: string]: unknown }[];
  notes: string;
  created_at: string;
};

export type ContentCalendar = {
  id: string;
  business_id: string;
  name: string;
  month: string;
  status: string;
  created_at: string;
};

export type CalendarItem = {
  id: string;
  calendar_id: string;
  business_id: string;
  platform: string;
  scheduled_date: string;
  title: string;
  content_idea_id: string | null;
  content_project_id: string | null;
  status: string;
  notes: string;
};

export type MediaAsset = {
  id: string;
  project_id: string;
  business_id: string;
  asset_type: string;
  name: string;
  storage_url: string;
  mime_type: string;
  meta: Record<string, unknown>;
  status: string;
  created_at: string;
};

export type Platform = {
  id: string;
  key: string;
  name: string;
  capabilities: Record<string, unknown>;
  docs_url: string;
  status: string;
};

export type SocialAccount = {
  id: string;
  business_id: string;
  platform_key: string;
  platform_id?: string;
  account_name: string;
  external_id: string;
  status: string;
  scopes: string[];
  followers: number;
  token_expires_at: string | null;
  last_synced_at: string | null;
  meta: Record<string, unknown>;
  error_note: string;
  created_at: string;
};

export type SocialPost = {
  id: string;
  business_id: string;
  content_project_id: string | null;
  title: string;
  caption: string;
  hashtags: string[];
  media_urls: string[];
  status: string;
  scheduled_at: string | null;
  created_at: string;
  targets?: {
    id: string;
    platform_key: string;
    status: string;
    error: string;
    external_post_id: string;
  }[];
};

export type FinancialSummary = {
  month: string;
  currency: string;
  actual_revenue: string;
  pending_revenue: string;
  projected_revenue: string;
  estimated_revenue: string;
  expenses_paid: string;
  expenses_pending: string;
  gross_profit: string;
  net_profit: string;
  roi_percent: string | null;
  by_source: Record<string, string>;
  by_business: Record<string, string>;
  by_status: Record<string, string>;
  note: string;
};

export type RevenueRecord = {
  id: string;
  business_id: string;
  source_type: string;
  description: string;
  amount: string;
  currency: string;
  status: string;
  period: string;
  created_at: string;
};

export type ExpenseRecord = {
  id: string;
  business_id: string;
  category: string;
  description: string;
  amount: string;
  currency: string;
  status: string;
  period: string;
  created_at: string;
};

export type Partner = {
  id: string;
  business_id: string;
  name: string;
  website: string;
  program_url: string;
  status: string;
  commission_note: string;
  cookie_days: number | null;
  created_at: string;
};

export type AffiliateLink = {
  id: string;
  business_id: string;
  partner_id: string;
  label: string;
  destination_url: string;
  tracking_url: string;
  platform: string;
  created_at: string;
};

export type Sponsorship = {
  id: string;
  business_id: string;
  sponsor_name: string;
  contact_name: string;
  contact_email: string;
  proposal_status: string;
  value_estimate: string | null;
  currency: string;
  status: string;
  notes: string;
  requires_approval: boolean;
  created_at: string;
};

export type Notification = {
  id: string;
  business_id: string | null;
  severity: string;
  title: string;
  message: string;
  meta: Record<string, unknown>;
  read_at: string | null;
  created_at: string;
};

export type AIProviderStatus = {
  key: string;
  name: string;
  configured: boolean;
  env_key_present: boolean;
  db_key_present: boolean;
  enabled: boolean;
  is_default: boolean;
};

export type Integration = {
  id: string;
  key: string;
  name: string;
  category: string;
  status: string;
  config: Record<string, unknown>;
  last_checked_at: string | null;
  notes: string;
};

export type UsageSummary = {
  month: string;
  requests: number;
  tokens_in: number;
  tokens_out: number;
  cost_usd: string;
  by_provider: Record<string, string>;
  by_model: Record<string, string>;
};

export type SpeechCapabilities = {
  ffmpeg_available: boolean;
  ffprobe_available: boolean;
  storage_dir: string;
  public_media_base: string;
  notes: string[];
  [key: string]: unknown;
};

export type AIPerformance = {
  agent_id: string;
  name: string;
  role: string;
  executions: number;
  cost_usd: string;
  avg_duration_ms: number;
  success_rate: number;
};

export type ContentPerformance = {
  projects: number;
  by_status: Record<string, number>;
  published_posts: number;
};

export type Plan = {
  key: string;
  name: string;
  description: string;
  price: string;
  currency: string;
  interval_days: number;
  limits: { max_businesses?: number | null; max_ai_budget_usd?: string | null; autopilot?: boolean };
  is_active: boolean;
  sort_order: number;
};

export type Entitlements = {
  plan_key: string;
  plan_name: string;
  status: string;
  current_period_end: string | null;
  limits: Plan["limits"];
  unlimited: boolean;
  businesses_used: number;
  payment_provider: "manual" | "midtrans";
};

export type Order = {
  id: string;
  order_number: string;
  kind: "product" | "subscription";
  business_id: string | null;
  product_id: string | null;
  user_id: string | null;
  plan_key: string;
  buyer_name: string;
  buyer_email: string;
  amount: string;
  currency: string;
  status: string;
  provider: string;
  payment_url: string;
  paid_at: string | null;
  expires_at: string | null;
  meta: Record<string, unknown>;
  created_at: string;
};

export type CheckoutResult = {
  order_number: string;
  access_token: string;
  kind: string;
  status: string;
  amount: string;
  currency: string;
  provider: string;
  payment_url: string;
  instructions: string;
  item_name: string;
  expires_at: string | null;
  paid_at: string | null;
  order_url: string;
  delivery_url: string | null;
};

export type StoreSettings = {
  enabled: boolean;
  headline: string;
  payment_instructions: string;
  store_url: string;
  payment_provider: string;
};

export type BillingSummary = {
  currency: string;
  active_subscriptions: number;
  trialing_subscriptions: number;
  paid_this_month: string;
  paid_all_time: string;
  pending_orders: number;
  by_plan: Record<string, number>;
};

export type PublicStore = {
  name: string;
  slug: string;
  description: string;
  headline: string;
  products: {
    id: string;
    name: string;
    product_type: string;
    description: string;
    price: string;
    currency: string;
  }[];
};
