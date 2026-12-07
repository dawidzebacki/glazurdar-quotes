export type QuoteLine = {
  code: string;
  name: string;
  kind: "item" | "logistics" | "discount" | "rounding";
  unit: string | null;
  qty: string;
  unit_rate: string | null;
  amount: string;
  conditional: boolean;
  included: boolean;
  note: string | null;
  internal_note: string | null;
  price_override?: boolean;
  qty_override?: boolean;
  catalog_rate?: string | null;
};

export type Assumption = { code: string; text: string; reason: string; confidence: "low" | "medium" | "high" };

export type Quote = {
  id: string;
  version: number;
  profile: "standard" | "premium";
  lines: QuoteLine[];
  total: string;
  assumptions: Assumption[];
  variants: { recommended: string; cheaper: string; saving: string; cheaper_total: string }[];
  optional_lines: { code: string; name: string; amount: string; amount_max: string | null }[];
};

export type DocumentFields = {
  greeting: string | null;
  timeline: string | null;
  show_why_us: boolean;
  intro_text: string | null;
};

export type OrderSummary = {
  id: string;
  created_at: string;
  source: string;
  status: "new" | "awaiting_review" | "approved" | "extraction_failed";
  version: number | null;
  total: string | null;
  title: string;
  job_type: string | null;
  client_first_name: string | null;
  place: string | null;
};

export type Group = { title: string; subtotal: string; lines: QuoteLine[] };
export type VersionInfo = { version: number; total: string; delta: string | null; summary: string[] };

export type Feedback = {
  draft_version: number;
  approved_version: number;
  versions: number;
  total: { draft: string; approved: string; delta: string };
  profile: { draft: string; approved: string } | null;
  lines_added: { code: string; name: string; qty: string; unit_rate: string | null; amount: string }[];
  lines_removed: { code: string; name: string; qty: string; amount: string }[];
  lines_changed: {
    code: string;
    name: string;
    qty?: { from: string; to: string };
    unit_rate?: { from: string | null; to: string | null };
    price_override?: boolean;
  }[];
  conditional_changed: { code: string; included: boolean }[];
  assumptions_off: string[];
  assumptions_added: string[];
  negotiated_discount: string | null;
  message: { edited: boolean; lines_changed: number; chars_before: number; chars_after: number };
  document: { greeting_set: boolean; timeline_set: boolean; intro_edited: boolean; why_us_shown: boolean };
};

export type OrderView = OrderSummary & {
  quote: Quote | null;
  groups: Group[];
  extra_lines: QuoteLine[];
  previous_total: string | null;
  versions: VersionInfo[];
  dropped_assumptions: string[];
  feedback: Feedback | null;
  message_blocked: boolean;
  message_amount_errors: string[];
  materials: Record<string, string>;
  profile_proposal: { profile: "standard" | "premium"; reason: string; signals?: string[] } | null;
  unmapped_items: string[];
  open_questions: string[];
  extraction_issues: string[];
  document: DocumentFields;
};

export type MessageOut = {
  text: string;
  generated: string;
  edited: boolean;
  body_chars: number;
  warnings: string[];
  amount_errors: string[];
  blocked: boolean;
};

export type CatalogItem = { code: string; name: string; unit: string };
export type Catalog = { items: CatalogItem[]; bases: string[] };
