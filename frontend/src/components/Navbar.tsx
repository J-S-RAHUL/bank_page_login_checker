import { useState } from 'react';

export type PanelKind = 'compare' | 'history' | 'how' | 'security' | null;

interface NavbarProps {
  onOpenPanel: (panel: PanelKind) => void;
}

const NAV_ITEMS: { label: string; panel: PanelKind }[] = [
  { label: 'Check', panel: 'compare' },
  { label: 'History', panel: 'history' },
  { label: 'How it works', panel: 'how' },
  { label: 'Security', panel: 'security' },
];

export function Navbar({ onOpenPanel }: NavbarProps) {
  const [menuOpen, setMenuOpen] = useState(false);

  const handleSelect = (panel: PanelKind) => {
    setMenuOpen(false);
    onOpenPanel(panel);
  };

  return (
    <>
      <nav
        className="fixed top-0 left-0 right-0 flex justify-between items-center px-5 sm:px-8 py-4 sm:py-5"
        style={{ zIndex: 10 }}
      >
        <button
          type="button"
          onClick={() => handleSelect(null)}
          className="flex items-center gap-3 cursor-pointer bg-transparent border-0 p-0 text-left"
        >
          <span
            className="text-[21px] sm:text-[26px] tracking-tight text-black"
            style={{ fontFamily: 'var(--font-heading)' }}
          >
            BankGuard®
          </span>
          <span
            className="text-[25px] sm:text-[30px] text-black select-none leading-none"
            style={{ letterSpacing: '-0.02em' }}
            aria-hidden="true"
          >
            ✳︎
          </span>
        </button>

        <div className="hidden md:flex items-center text-[23px] text-black">
          {NAV_ITEMS.map((item, idx) => (
            <span key={item.label} className="inline-flex items-center">
              <button
                type="button"
                onClick={() => handleSelect(item.panel)}
                className="bg-transparent border-0 p-0 text-black hover:opacity-60 transition-opacity cursor-pointer text-[23px]"
              >
                {item.label}
              </button>
              {idx < NAV_ITEMS.length - 1 && (
                <span className="whitespace-pre">, </span>
              )}
            </span>
          ))}
        </div>

        <button
          type="button"
          onClick={() => handleSelect('compare')}
          className="hidden md:inline-block bg-transparent border-0 p-0 text-[23px] text-black underline underline-offset-2 hover:opacity-60 transition-opacity cursor-pointer"
        >
          Run a check
        </button>

        <button
          type="button"
          aria-label="Toggle navigation menu"
          aria-expanded={menuOpen}
          onClick={() => setMenuOpen((prev) => !prev)}
          className="md:hidden flex flex-col justify-center items-center gap-[5px] bg-transparent border-0 p-1 cursor-pointer"
        >
          <span
            className={`block w-6 h-[2px] bg-black transition-all duration-300 ${
              menuOpen ? 'rotate-45 translate-y-[7px]' : ''
            }`}
          />
          <span
            className={`block w-6 h-[2px] bg-black transition-all duration-300 ${
              menuOpen ? 'opacity-0' : 'opacity-100'
            }`}
          />
          <span
            className={`block w-6 h-[2px] bg-black transition-all duration-300 ${
              menuOpen ? '-rotate-45 -translate-y-[7px]' : ''
            }`}
          />
        </button>
      </nav>

      <div
        className="md:hidden fixed inset-0 bg-white/95 backdrop-blur-sm flex flex-col justify-center items-start px-8 gap-8 transition-opacity duration-300"
        style={{
          zIndex: 9,
          opacity: menuOpen ? 1 : 0,
          pointerEvents: menuOpen ? 'auto' : 'none',
        }}
      >
        {NAV_ITEMS.map((item) => (
          <button
            key={item.label}
            type="button"
            onClick={() => handleSelect(item.panel)}
            className="bg-transparent border-0 p-0 text-[32px] font-medium text-black hover:opacity-60 transition-opacity cursor-pointer"
          >
            {item.label}
          </button>
        ))}
        <button
          type="button"
          onClick={() => handleSelect('compare')}
          className="bg-transparent border-0 p-0 text-[32px] font-medium text-black underline underline-offset-4 hover:opacity-60 transition-opacity cursor-pointer"
        >
          Run a check
        </button>
      </div>
    </>
  );
}
