import { useEffect, useState } from 'react';
import {
  type BankCandidate,
  type ScanResult,
  compareScan,
  evidenceImageUrl,
  getScan,
  listScans,
  lookupBank,
} from '../api.ts';
import type { PanelKind } from './Navbar.tsx';

export type CheckMode = 'screenshot' | 'url' | 'both';

interface CheckerDrawerProps {
  panel: PanelKind;
  initialMode: CheckMode;
  onClose: () => void;
}

function verdictStyle(verdict: string): string {
  if (verdict === 'Safe') return 'bg-emerald-50 border-emerald-300 text-emerald-900';
  if (verdict === 'Suspicious') return 'bg-red-50 border-red-300 text-red-900';
  return 'bg-amber-50 border-amber-300 text-amber-950';
}

function sourceLabel(source: string, verified: boolean): string {
  if (verified) return 'Saved';
  if (source === 'web_search') return 'Web search';
  return 'Wikidata';
}

function ResultView({ result }: { result: ScanResult }) {
  const evUrl = evidenceImageUrl(result.evidence_url);
  const signals = [
    { label: 'Keypoint details (ORB + RANSAC)', value: result.signals.details },
    { label: 'Page layout (pHash)', value: result.signals.layout },
    { label: 'Colour histogram (HSV)', value: result.signals.colour },
    { label: 'Logo match', value: result.signals.logo },
  ];

  return (
    <div className="mt-6 space-y-5 border-t border-black/15 pt-6">
      <div className={`rounded-2xl border px-4 py-3 ${verdictStyle(result.verdict)}`}>
        <div className="text-[13px] uppercase tracking-wide opacity-75">Verdict</div>
        <div className="text-[22px] font-medium">
          {result.verdict === 'Unknown' ? 'Unknown — NOT verified as safe' : result.verdict}
        </div>
        {result.reasons[0] && (
          <p className="text-[14px] mt-1 leading-snug">{result.reasons[0]}</p>
        )}
      </div>

      {result.reference_saved && (
        <div className="text-[13px] bg-black/5 rounded-xl px-4 py-2 text-black/80">
          Saved original reference locally as <code className="font-mono">{result.reference_saved}</code> for faster checks next time.
        </div>
      )}

      <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
        <div className="rounded-xl border border-black/10 bg-white px-3 py-2.5">
          <div className="text-[12px] text-black/55">Matched bank</div>
          <div className="text-[16px] font-medium truncate">{result.matched_brand || 'None'}</div>
        </div>
        <div className="rounded-xl border border-black/10 bg-white px-3 py-2.5">
          <div className="text-[12px] text-black/55">Similarity</div>
          <div className="text-[16px] font-medium">{result.similarity}%</div>
        </div>
        <div className="rounded-xl border border-black/10 bg-white px-3 py-2.5">
          <div className="text-[12px] text-black/55">Time taken</div>
          <div className="text-[16px] font-medium">{result.elapsed_ms} ms</div>
        </div>
        <div className="rounded-xl border border-black/10 bg-white px-3 py-2.5">
          <div className="text-[12px] text-black/55">Source</div>
          <div className="text-[16px] font-medium capitalize">{result.source_type}</div>
        </div>
      </div>

      <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
        <div className="rounded-2xl border border-black/10 bg-white p-4 space-y-3">
          <div className="text-[15px] font-medium">Signal Breakdown</div>
          {signals.map((sig) => (
            <div key={sig.label} className="space-y-1">
              <div className="flex justify-between text-[13px]">
                <span>{sig.label}</span>
                <span className="font-medium">
                  {sig.value === null ? 'Not saved' : `${sig.value}%`}
                </span>
              </div>
              {sig.value !== null && (
                <div className="h-1.5 w-full rounded-full bg-black/10 overflow-hidden">
                  <div
                    className="h-full rounded-full bg-black transition-all duration-300"
                    style={{ width: `${Math.max(0, Math.min(100, sig.value))}%` }}
                  />
                </div>
              )}
            </div>
          ))}
        </div>

        <div className="rounded-2xl border border-black/10 bg-white p-4 space-y-2 text-[13px]">
          <div className="text-[15px] font-medium mb-1">URL Comparison</div>
          {result.domain_check.official_hostname && (
            <div>
              <span className="text-black/55">Official host: </span>
              <code className="font-mono">{result.domain_check.official_hostname}</code>
            </div>
          )}
          <div>
            <span className="text-black/55">Checked host: </span>
            <code className="font-mono">
              {result.domain_check.url_provided
                ? result.domain_check.hostname || '(invalid URL)'
                : '(no URL provided)'}
            </code>
          </div>
          {result.domain_check.risk_flags && result.domain_check.risk_flags.length > 0 && (
            <ul className="list-disc pl-5 space-y-1 pt-1 text-red-900">
              {result.domain_check.risk_flags.map((f) => (
                <li key={f.code + f.message}>
                  <code className="font-mono text-[12px]">{f.code}</code>: {f.message}
                </li>
              ))}
            </ul>
          )}
        </div>
      </div>

      {result.reasons.length > 1 && (
        <div className="rounded-2xl border border-black/10 bg-white p-4">
          <div className="text-[15px] font-medium mb-2">Plain-English Reasons</div>
          <ul className="list-disc pl-5 space-y-1 text-[13px] text-black/80">
            {result.reasons.map((r, i) => (
              <li key={i}>{r}</li>
            ))}
          </ul>
        </div>
      )}

      {evUrl && (
        <div className="space-y-2">
          <div className="text-[15px] font-medium">Evidence Image (Aligned Keypoints)</div>
          <img
            src={evUrl}
            alt="Side-by-side comparison with aligned keypoints"
            className="w-full rounded-2xl border border-black/15 bg-white"
          />
        </div>
      )}
    </div>
  );
}

export function CheckerDrawer({ panel, initialMode, onClose }: CheckerDrawerProps) {
  const [bankQuery, setBankQuery] = useState('');
  const [onlineLookup, setOnlineLookup] = useState(true);
  const [candidates, setCandidates] = useState<BankCandidate[]>([]);
  const [selectedIdx, setSelectedIdx] = useState(0);
  const [lookupError, setLookupError] = useState<string | null>(null);
  const [lookupLoading, setLookupLoading] = useState(false);

  const [mode, setMode] = useState<CheckMode>(initialMode);
  const [suspectUrl, setSuspectUrl] = useState('');
  const [suspectFile, setSuspectFile] = useState<File | null>(null);
  const [scanLoading, setScanLoading] = useState(false);
  const [scanError, setScanError] = useState<string | null>(null);
  const [result, setResult] = useState<ScanResult | null>(null);

  const [historyItems, setHistoryItems] = useState<ScanResult[]>([]);
  const [historyLoading, setHistoryLoading] = useState(false);
  const [historyError, setHistoryError] = useState<string | null>(null);
  const [selectedHistory, setSelectedHistory] = useState<ScanResult | null>(null);

  useEffect(() => {
    setMode(initialMode);
  }, [initialMode]);

  useEffect(() => {
    if (panel !== 'history') return;
    setHistoryLoading(true);
    setHistoryError(null);
    listScans(50)
      .then((rows) => {
        setHistoryItems(rows);
        if (rows.length > 0 && !selectedHistory) {
          setSelectedHistory(rows[0]);
        }
      })
      .catch((err: Error) => setHistoryError(err.message))
      .finally(() => setHistoryLoading(false));
  }, [panel]);

  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onClose();
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [onClose]);

  if (!panel) return null;

  const handleFindBank = async () => {
    if (bankQuery.trim().length < 2) {
      setLookupError('Enter at least 2 characters of the bank name.');
      return;
    }
    setLookupLoading(true);
    setLookupError(null);
    setCandidates([]);
    setSelectedIdx(0);
    try {
      const data = await lookupBank(bankQuery, onlineLookup);
      setCandidates(data.candidates);
      if (data.online_error) {
        setLookupError(data.online_error);
      } else if (data.candidates.length === 0) {
        setLookupError('No matching official banks found. Try another spelling.');
      }
    } catch (err) {
      setLookupError(err instanceof Error ? err.message : 'Lookup failed.');
    } finally {
      setLookupLoading(false);
    }
  };

  const handleCompare = async () => {
    const chosen = candidates[selectedIdx];
    if (!chosen) {
      setScanError('Search and select an official bank first.');
      return;
    }
    if (mode === 'screenshot' && !suspectFile) {
      setScanError('Upload a screenshot (PNG or JPEG, under 5 MB).');
      return;
    }
    if (mode === 'url' && !suspectUrl.trim()) {
      setScanError('Enter the URL to check.');
      return;
    }
    if (mode === 'both' && (!suspectUrl.trim() || !suspectFile)) {
      setScanError('Provide both the screenshot and the URL.');
      return;
    }

    setScanLoading(true);
    setScanError(null);
    setResult(null);
    try {
      const res = await compareScan({
        officialUrl: chosen.url,
        bankName: chosen.bank_name,
        suspectUrl: mode === 'screenshot' ? '' : suspectUrl.trim(),
        suspectFile: mode === 'url' ? null : suspectFile,
      });
      setResult(res);
    } catch (err) {
      setScanError(err instanceof Error ? err.message : 'Comparison failed.');
    } finally {
      setScanLoading(false);
    }
  };

  const handleSelectHistory = async (id: number) => {
    try {
      const detail = await getScan(id);
      setSelectedHistory(detail);
    } catch (err) {
      setHistoryError(err instanceof Error ? err.message : 'Could not load scan.');
    }
  };

  const chosenBank = candidates[selectedIdx];

  return (
    <div
      className="fixed inset-0 bg-black/25 backdrop-blur-[4px] flex items-center justify-center p-4 sm:p-6"
      style={{ zIndex: 20 }}
      onClick={onClose}
    >
      <div
        className="w-full max-w-4xl max-h-[88vh] overflow-y-auto rounded-[28px] bg-white/95 backdrop-blur-md border border-black/10 p-6 sm:p-8 text-black shadow-2xl"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-start justify-between gap-4 mb-6">
          <div>
            <h2
              className="text-[24px] sm:text-[30px] tracking-tight leading-tight m-0"
              style={{ fontFamily: 'var(--font-heading)' }}
            >
              {panel === 'compare' && 'Compare vs Original'}
              {panel === 'history' && 'Scan History'}
              {panel === 'how' && 'How it works'}
              {panel === 'security' && 'Security & Privacy'}
            </h2>
            <p className="text-[14px] text-black/60 mt-1">
              {panel === 'compare' &&
                'Find the real bank, compare any screenshot or URL, and inspect the evidence.'}
              {panel === 'history' && 'Saved locally in SQLite on your machine.'}
              {panel === 'how' && 'Four offline visual signals paired with URL spoofing forensics.'}
              {panel === 'security' && 'Defensive by design — zero credential collection.'}
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="rounded-full border border-black/15 bg-white px-4 py-1.5 text-[14px] hover:bg-black hover:text-white transition-colors cursor-pointer whitespace-nowrap"
          >
            Close
          </button>
        </div>

        {panel === 'compare' && (
          <div className="space-y-6">
            <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
              <div className="space-y-3">
                <div className="text-[15px] font-medium">1. Original Bank</div>
                <div className="flex gap-2">
                  <input
                    type="text"
                    value={bankQuery}
                    onChange={(e) => setBankQuery(e.target.value)}
                    onKeyDown={(e) => {
                      if (e.key === 'Enter') handleFindBank();
                    }}
                    placeholder="Type bank name (e.g. HDFC Bank)"
                    className="flex-1 rounded-full border border-black/20 bg-white px-4 py-2 text-[14px] outline-none focus:border-black"
                  />
                  <button
                    type="button"
                    onClick={handleFindBank}
                    disabled={lookupLoading}
                    className="rounded-full bg-black text-white px-5 py-2 text-[14px] hover:opacity-80 transition-opacity cursor-pointer disabled:opacity-50 whitespace-nowrap"
                  >
                    {lookupLoading ? 'Finding...' : 'Find Site'}
                  </button>
                </div>

                <label className="flex items-center gap-2 text-[13px] text-black/70 cursor-pointer select-none">
                  <input
                    type="checkbox"
                    checked={onlineLookup}
                    onChange={(e) => setOnlineLookup(e.target.checked)}
                    className="accent-black"
                  />
                  Search online via Wikidata if not saved locally
                </label>

                {lookupError && (
                  <div className="rounded-xl bg-amber-50 border border-amber-200 px-3 py-2 text-[13px] text-amber-950">
                    {lookupError}
                  </div>
                )}

                {candidates.length > 0 && (
                  <div className="space-y-2 max-h-56 overflow-y-auto pr-1">
                    {candidates.map((c, idx) => (
                      <button
                        key={c.domain + idx}
                        type="button"
                        onClick={() => setSelectedIdx(idx)}
                        className={`w-full text-left rounded-2xl border px-3.5 py-2.5 transition-colors cursor-pointer ${
                          idx === selectedIdx
                            ? 'border-black bg-black text-white'
                            : 'border-black/15 bg-white text-black hover:border-black/40'
                        }`}
                      >
                        <div className="flex items-center justify-between gap-2">
                          <span className="text-[14px] font-medium truncate">{c.bank_name}</span>
                          <span
                            className={`text-[11px] rounded-full px-2 py-0.5 whitespace-nowrap ${
                              idx === selectedIdx
                                ? 'bg-white/20 text-white'
                                : 'bg-black/5 text-black/70'
                            }`}
                          >
                            {sourceLabel(c.source, c.verified_locally)}
                          </span>
                        </div>
                        <div
                          className={`text-[12px] font-mono truncate ${
                            idx === selectedIdx ? 'text-white/80' : 'text-black/60'
                          }`}
                        >
                          {c.domain}
                        </div>
                      </button>
                    ))}
                  </div>
                )}

                {chosenBank && (
                  <div className="text-[12px] text-black/60 leading-snug">
                    Comparing against <code className="font-mono">{chosenBank.url}</code>.{' '}
                    {chosenBank.description}. Original page is saved locally automatically.
                  </div>
                )}
              </div>

              <div className="space-y-3">
                <div className="text-[15px] font-medium">2. Page You Want to Check</div>
                <div className="flex flex-wrap gap-1.5">
                  {(
                    [
                      ['screenshot', 'Screenshot only'],
                      ['url', 'URL only'],
                      ['both', 'Both'],
                    ] as const
                  ).map(([val, label]) => (
                    <button
                      key={val}
                      type="button"
                      onClick={() => setMode(val)}
                      className={`rounded-full px-4 py-1.5 text-[13px] border transition-colors cursor-pointer whitespace-nowrap ${
                        mode === val
                          ? 'bg-black text-white border-black'
                          : 'bg-white text-black border-black/15 hover:border-black'
                      }`}
                    >
                      {label}
                    </button>
                  ))}
                </div>

                {(mode === 'url' || mode === 'both') && (
                  <input
                    type="text"
                    value={suspectUrl}
                    onChange={(e) => setSuspectUrl(e.target.value)}
                    placeholder="https://suspicious-or-login-url..."
                    className="w-full rounded-full border border-black/20 bg-white px-4 py-2 text-[14px] outline-none focus:border-black"
                  />
                )}

                {(mode === 'screenshot' || mode === 'both') && (
                  <label className="block rounded-2xl border border-dashed border-black/25 bg-white px-4 py-5 text-center cursor-pointer hover:border-black transition-colors">
                    <div className="text-[14px] font-medium">
                      {suspectFile ? suspectFile.name : 'Choose PNG or JPEG screenshot'}
                    </div>
                    <div className="text-[12px] text-black/50 mt-0.5">Max 5 MB · Verified locally</div>
                    <input
                      type="file"
                      accept="image/png,image/jpeg"
                      className="hidden"
                      onChange={(e) => setSuspectFile(e.target.files?.[0] ?? null)}
                    />
                  </label>
                )}

                <p className="text-[12px] text-black/55">
                  {mode === 'screenshot' && 'Visual check only — if it matches, check the browser address bar.'}
                  {mode === 'url' && 'Safely captures the page via Playwright and checks URL spoofing tricks.'}
                  {mode === 'both' && 'Best accuracy: checks your screenshot AND verifies the URL.'}
                </p>
              </div>
            </div>

            {scanError && (
              <div className="rounded-xl bg-red-50 border border-red-200 px-4 py-3 text-[14px] text-red-900">
                {scanError}
              </div>
            )}

            <button
              type="button"
              onClick={handleCompare}
              disabled={scanLoading}
              className="w-full rounded-full bg-black text-white py-3 text-[15px] hover:opacity-85 transition-opacity cursor-pointer disabled:opacity-50"
            >
              {scanLoading ? 'Capturing & comparing...' : 'Compare Original vs Page'}
            </button>

            {result && <ResultView result={result} />}
          </div>
        )}

        {panel === 'history' && (
          <div className="space-y-4">
            {historyLoading && <p className="text-[14px] text-black/60">Loading scan history...</p>}
            {historyError && (
              <div className="rounded-xl bg-red-50 border border-red-200 px-4 py-2.5 text-[14px] text-red-900">
                {historyError}
              </div>
            )}
            {!historyLoading && historyItems.length === 0 && (
              <p className="text-[14px] text-black/60">No scans recorded yet.</p>
            )}
            {historyItems.length > 0 && (
              <>
                <div className="max-h-56 overflow-y-auto rounded-2xl border border-black/10 divide-y divide-black/10 bg-white">
                  {historyItems.map((s) => (
                    <button
                      key={s.id}
                      type="button"
                      onClick={() => handleSelectHistory(s.id)}
                      className={`w-full text-left px-4 py-2.5 flex items-center justify-between gap-3 hover:bg-black/5 transition-colors cursor-pointer ${
                        selectedHistory?.id === s.id ? 'bg-black/5' : ''
                      }`}
                    >
                      <div className="min-w-0">
                        <div className="text-[14px] font-medium truncate">
                          #{s.id} · {s.verdict} · {s.matched_brand || 'No match'} ({s.similarity}%)
                        </div>
                        <div className="text-[12px] text-black/55 truncate">
                          {s.input_url || '(screenshot only)'} · {s.elapsed_ms} ms
                        </div>
                      </div>
                      <span className="text-[11px] uppercase tracking-wide rounded-full border border-black/15 px-2.5 py-0.5 whitespace-nowrap">
                        {s.source_type}
                      </span>
                    </button>
                  ))}
                </div>
                {selectedHistory && <ResultView result={selectedHistory} />}
              </>
            )}
          </div>
        )}

        {panel === 'how' && (
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4 text-[14px]">
            {[
              ['1. Find official bank', 'Searches saved local references first, then Wikidata (P856) filtered strictly to banking institutions.'],
              ['2. Visual matching', 'Compares ORB keypoints with RANSAC alignment, pHash layout, HSV colour histogram, and optional logo matching (plus dark-mode fallback).'],
              ['3. URL forensics', 'Checks exact host or true subdomain, subdomain spoofing, typosquatting, punycode homographs, @ tricks, path hiding, IP hosts, and HTTP downgrades.'],
              ['4. Honest evidence', 'Produces a side-by-side PNG with green lines connecting aligned keypoints. Unknown never says safe.'],
            ].map(([title, desc]) => (
              <div key={title} className="rounded-2xl border border-black/10 bg-white p-4">
                <div className="font-medium text-[16px] mb-1">{title}</div>
                <p className="text-black/70 leading-relaxed m-0">{desc}</p>
              </div>
            ))}
          </div>
        )}

        {panel === 'security' && (
          <ul className="space-y-3 text-[14px] text-black/80 list-disc pl-5">
            <li>Never asks for, stores, or submits any password, OTP, or account data.</li>
            <li>Accepts only real PNG or JPEG screenshots under 5 MB (verified via header and full decode).</li>
            <li>URL capture allows <code>http://</code> and <code>https://</code> only, blocks private/internal IPs (including 302 redirects and sub-requests), uses a fresh browser context, disables downloads, and enforces a 20 s timeout.</li>
            <li>API binds strictly to <code>127.0.0.1</code> — all visual matching runs 100% offline.</li>
            <li><code>Unknown</code> always warns that it does <strong>not</strong> mean the page is safe.</li>
          </ul>
        )}
      </div>
    </div>
  );
}
