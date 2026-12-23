export const API_URL =
  (import.meta.env.VITE_API_URL as string | undefined)?.replace(/\/$/, '') ||
  'http://127.0.0.1:8000';

export interface BankCandidate {
  bank_name: string;
  bank_slug: string;
  url: string;
  domain: string;
  all_domains: string[];
  description: string;
  source: 'local_verified' | 'wikidata_p856' | 'web_search' | string;
  verified_locally: boolean;
  entity_id: string | null;
  trust_note: string;
}

export interface LookupResponse {
  query: string;
  count: number;
  candidates: BankCandidate[];
  online_used: boolean;
  online_error: string | null;
  warning: string;
}

export interface RiskFlag {
  code: string;
  message: string;
}

export interface DomainCheck {
  url_provided: boolean;
  hostname: string;
  scheme?: string;
  official_hostname?: string;
  official_scheme?: string;
  is_official: boolean;
  matched_domain: string | null;
  https_downgrade?: boolean;
  risk_flags?: RiskFlag[];
}

export interface SignalScores {
  details: number;
  colour: number;
  layout: number;
  logo: number | null;
}

export interface ScanResult {
  id: number;
  created_at: string;
  source_type: string;
  input_url: string;
  verdict: 'Safe' | 'Suspicious' | 'Check the address' | 'Unknown' | string;
  matched_brand: string | null;
  similarity: number;
  signals: SignalScores;
  domain_check: DomainCheck;
  reasons: string[];
  elapsed_ms: number;
  evidence_url: string | null;
  official_url?: string;
  suspect_url?: string;
  reference_saved?: string | null;
}

export interface HealthResponse {
  status: string;
  offline: boolean;
  references_count: number;
  demo_localhost_enabled: boolean;
}

async function readError(resp: Response): Promise<string> {
  try {
    const data = (await resp.json()) as { detail?: string };
    return data.detail || `HTTP ${resp.status}`;
  } catch {
    return `HTTP ${resp.status}`;
  }
}

export async function getHealth(): Promise<HealthResponse> {
  const resp = await fetch(`${API_URL}/health`);
  if (!resp.ok) throw new Error(await readError(resp));
  return resp.json();
}

export async function lookupBank(name: string, online = true): Promise<LookupResponse> {
  const params = new URLSearchParams({
    name: name.trim(),
    online: online ? 'true' : 'false',
  });
  const resp = await fetch(`${API_URL}/lookup/bank?${params.toString()}`);
  if (!resp.ok) throw new Error(await readError(resp));
  return resp.json();
}

export async function compareScan(opts: {
  officialUrl: string;
  bankName: string;
  suspectUrl: string;
  suspectFile: File | null;
}): Promise<ScanResult> {
  const form = new FormData();
  form.append('official_url', opts.officialUrl);
  form.append('bank_name', opts.bankName);
  form.append('suspect_url', opts.suspectUrl);
  form.append('save_reference', 'true');
  if (opts.suspectFile) {
    form.append('suspect_file', opts.suspectFile);
  }
  const resp = await fetch(`${API_URL}/scan/compare`, {
    method: 'POST',
    body: form,
  });
  if (!resp.ok) throw new Error(await readError(resp));
  return resp.json();
}

export async function listScans(limit = 50): Promise<ScanResult[]> {
  const resp = await fetch(`${API_URL}/scans?limit=${limit}`);
  if (!resp.ok) throw new Error(await readError(resp));
  const data = (await resp.json()) as { scans: ScanResult[] };
  return data.scans;
}

export async function getScan(id: number): Promise<ScanResult> {
  const resp = await fetch(`${API_URL}/scans/${id}`);
  if (!resp.ok) throw new Error(await readError(resp));
  return resp.json();
}

export function evidenceImageUrl(path: string | null): string | null {
  if (!path) return null;
  if (path.startsWith('http://') || path.startsWith('https://')) return path;
  return `${API_URL}${path}`;
}
