"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { ShieldCheck } from "lucide-react";

const NAV_ITEMS = [
  { href: "/", label: "Compliance Desk" },
  { href: "/intake", label: "New Intake" },
  { href: "/watchlist", label: "Watchlist & Audit" },
];

export function NavBar() {
  const pathname = usePathname();

  return (
    <header className="no-print sticky top-0 z-30 border-b border-rule bg-paper/95 backdrop-blur-sm">
      <div className="mx-auto flex max-w-[1440px] flex-wrap items-center justify-between gap-3 px-4 py-3 sm:px-6 lg:px-8">
        <Link href="/" className="nowrap-control flex items-center gap-2.5 text-navy focus-visible:outline-navy-accent">
          <span className="flex h-8 w-8 items-center justify-center rounded border border-rule-strong bg-sheet text-navy">
            <ShieldCheck className="h-4 w-4" aria-hidden="true" />
          </span>
          <span className="font-serif text-lg font-semibold tracking-tight">kybguard</span>
        </Link>

        <nav aria-label="Primary navigation" className="flex items-center gap-1 overflow-x-auto">
          {NAV_ITEMS.map((item) => {
            const active = item.href === "/" ? pathname === "/" : pathname.startsWith(item.href);
            return (
              <Link
                key={item.href}
                href={item.href}
                aria-current={active ? "page" : undefined}
                className={`nowrap-control rounded px-3 py-1.5 text-sm font-medium transition-colors ${
                  active
                    ? "border border-navy bg-navy text-paper"
                    : "border border-transparent text-slate-ink hover:border-rule hover:bg-parchment hover:text-navy"
                }`}
              >
                {item.label}
              </Link>
            );
          })}
        </nav>
      </div>
    </header>
  );
}
