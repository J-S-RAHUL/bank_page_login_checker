import { useEffect, useState } from 'react';
import { API_URL, getHealth } from './api.ts';
import { type CheckMode, CheckerDrawer } from './components/CheckerDrawer.tsx';
import { Navbar, type PanelKind } from './components/Navbar.tsx';
import { ScrubVideo } from './components/ScrubVideo.tsx';
import { useTypewriter } from './hooks/useTypewriter.ts';

const TYPEWRITER_TEXT =
  'Spot a fake bank login before you type a thing. Which bank are we checking?';

export default function App() {
  const { displayed, done } = useTypewriter(TYPEWRITER_TEXT, 38, 600);
  const [pillsVisible, setPillsVisible] = useState(false);
  const [activePanel, setActivePanel] = useState<PanelKind>(null);
  const [initialMode, setInitialMode] = useState<CheckMode>('both');
  const [copied, setCopied] = useState(false);
  const [backendOnline, setBackendOnline] = useState<boolean | null>(null);

  useEffect(() => {
    const id = window.setTimeout(() => setPillsVisible(true), 400);
    return () => window.clearTimeout(id);
  }, []);

  useEffect(() => {
    getHealth()
      .then(() => setBackendOnline(true))
      .catch(() => setBackendOnline(false));
  }, []);

  const openCompare = (mode: CheckMode) => {
    setInitialMode(mode);
    setActivePanel('compare');
  };

  const handleCopyApi = async () => {
    try {
      await navigator.clipboard.writeText(API_URL);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1800);
    } catch {
      // Clipboard may be unavailable in restricted contexts
    }
  };

  const pillClass =
    'inline-flex items-center justify-center bg-white text-black border border-black/10 rounded-full text-[13px] sm:text-[15px] px-4 sm:px-5 py-[0.3em] mx-[0.2em] mb-[0.4em] whitespace-nowrap hover:bg-black hover:text-white transition-colors duration-200 cursor-pointer';

  return (
    <div className="relative min-h-screen overflow-hidden">
      <ScrubVideo />

      <Navbar
        onOpenPanel={(panel) => {
          if (panel === 'compare') setInitialMode('both');
          setActivePanel(panel);
        }}
      />

      <main
        className="relative h-screen flex flex-col justify-end pb-12 md:justify-center md:pb-0 px-5 sm:px-8 md:px-10 overflow-hidden"
        style={{ zIndex: 1 }}
      >
        <div className="max-w-xl relative z-10">
          {/* 1. Blurred intro label */}
          <div
            className="pointer-events-none select-none mb-5 sm:mb-6"
            style={{
              fontSize: 'clamp(18px, 4vw, 26px)',
              lineHeight: 1.3,
              fontWeight: 400,
              color: '#000',
              filter: 'blur(4px)',
            }}
          >
            Hey there, meet S.A.F.E.,
            <br />
            BankGuard&apos;s Visual Login Verification Agent
          </div>

          {/* 2. Typewriter text */}
          <p
            className="text-black mb-5 sm:mb-6"
            style={{
              fontSize: 'clamp(18px, 4vw, 26px)',
              lineHeight: 1.35,
              fontWeight: 400,
              minHeight: '54px',
            }}
          >
            {displayed}
            {!done && (
              <span
                className="inline-block w-[2px] h-[1.1em] bg-black align-middle ml-[2px] cursor-blink"
                aria-hidden="true"
              />
            )}
          </p>

          {/* 3. Action pill buttons */}
          <div
            className={`flex flex-wrap gap-y-1 pill-reveal ${
              pillsVisible ? 'pill-reveal-visible' : ''
            }`}
          >
            <button
              type="button"
              onClick={() => openCompare('both')}
              className={pillClass}
            >
              Compare vs original
            </button>
            <button
              type="button"
              onClick={() => openCompare('screenshot')}
              className={pillClass}
            >
              Check a screenshot
            </button>
            <button
              type="button"
              onClick={() => openCompare('url')}
              className={pillClass}
            >
              Check a link
            </button>
            <button
              type="button"
              onClick={() => setActivePanel('history')}
              className={pillClass}
            >
              View scan history
            </button>

            <button
              type="button"
              onClick={handleCopyApi}
              className="inline-flex items-center justify-center gap-2 sm:gap-3 text-white bg-transparent border border-white rounded-full text-[13px] sm:text-[15px] px-4 sm:px-5 py-[0.3em] mx-[0.2em] mb-[0.4em] whitespace-nowrap hover:bg-white hover:text-black transition-colors duration-200 cursor-pointer"
              title={
                backendOnline === true
                  ? 'Backend connected (click to copy URL)'
                  : backendOnline === false
                    ? 'Backend unreachable (click to copy URL)'
                    : 'Click to copy backend API URL'
              }
            >
              <span>
                {copied ? 'Copied API URL' : 'API:'}{' '}
                {!copied && (
                  <span className="underline underline-offset-1">
                    127.0.0.1:8000
                  </span>
                )}
              </span>
              <svg
                width="12"
                height="12"
                viewBox="0 0 12 12"
                fill="none"
                aria-hidden="true"
              >
                <rect
                  x="4"
                  y="4"
                  width="6.5"
                  height="6.5"
                  rx="1"
                  stroke="currentColor"
                  strokeWidth="1.2"
                />
                <path
                  d="M8 4V2.5C8 1.95 7.55 1.5 7 1.5H2.5C1.95 1.5 1.5 1.95 1.5 2.5V7C1.5 7.55 1.95 8 2.5 8H4"
                  stroke="currentColor"
                  strokeWidth="1.2"
                />
              </svg>
            </button>
          </div>
        </div>
      </main>

      <CheckerDrawer
        panel={activePanel}
        initialMode={initialMode}
        onClose={() => setActivePanel(null)}
      />
    </div>
  );
}
