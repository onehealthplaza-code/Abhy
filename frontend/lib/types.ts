export type Price = {
  id: number; name: string; description: string; license_type: string; price_cents: number;
  promo_price_cents: number | null; effective_price_cents: number; currency: string; is_active: boolean;
  billing_interval: string | null; promo_ends_at: string | null;
};
export type FileInfo = { id: number; kind: string; filename: string; mime_type: string; size_bytes: number; sha256: string; product_version: number; created_at: string };
export type Category = { id: number; name: string; slug: string; parent_id: number | null; description: string; product_count?: number };
export type ProductCard = {
  id: number; slug: string; title: string; subtitle: string; workspace: string; cover_url: string | null; cover_color: string;
  formats: string[]; language: string; category: Category | null; brand: { name: string; slug: string } | null;
  from_price: Price | null; is_featured: boolean; published_at: string | null; tags: string[]; is_sample: boolean;
  rating?: { average: number; count: number } | null;
};
export type ProductPublic = ProductCard & {
  description: string; benefits: string[]; contents_list: string[]; faq: { q: string; a: string }[];
  license_summary: string; version: number; price_options: Price[]; previews: FileInfo[]; deliverable_formats: string[];
  reviews: { id: number; rating: number; title: string; body: string; verified_purchase: boolean; author: string; created_at: string }[];
  related: (ProductCard & { relation: string })[];
  bundle_items?: ProductCard[];
};
export type User = { id: number; email: string; full_name: string; role: string; is_active: boolean; country: string | null; created_at: string; is_sample: boolean; last_login_at: string | null; mfa_enabled: boolean; mfa_recovery_codes_left?: number };
export type Session = { user: User; permissions: string[]; is_staff: boolean; mfa_setup_required: boolean };
export type LoginResult = (Session & { access_token: string }) | { mfa_required: true; mfa_token: string };
export type Order = {
  id: number; number: string; status: string; currency: string; subtotal_cents: number; discount_cents: number;
  total_cents: number; refunded_cents: number; fee_cents: number; coupon_code?: string | null; country: string | null; campaign_code: string | null;
  created_at: string; paid_at: string | null; is_sample: boolean; tax_cents: number; kind: string;
  items: { product_id: number; title: string; license_type: string; unit_price_cents: number; quantity: number }[];
  customer?: { id: number; email: string; full_name: string };
};
