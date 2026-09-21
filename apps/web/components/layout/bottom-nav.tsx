"use client";

import Link from "next/link";
import { BarChart3, Bookmark, House, Network, Search, Upload } from "lucide-react";
import { usePathname } from "next/navigation";

const items = [
  { icon: House, label: "Home", href: "/" },
  { icon: Search, label: "Search", href: "/search" },
  { icon: Network, label: "Graph", href: "/graph" },
  { icon: BarChart3, label: "Insights", href: "/stats" },
  { icon: Bookmark, label: "Saved", href: "/saved" },
  { icon: Upload, label: "Ingest", href: "/ingest" },
];

export function BottomNav() {
  const pathname = usePathname();
  return (
    <nav
      className="bottom-nav-mobile"
      style={{
        position: "fixed",
        bottom: 0,
        left: 0,
        right: 0,
        zIndex: 50,
        height: 56,
        display: "flex",
        alignItems: "center",
        justifyContent: "space-around",
        borderTop: "1px solid var(--border)",
        background: "var(--bg)",
      }}
    >
      {items.map(({ icon: Icon, label, href }) => {
        const active =
          href === "/" ? pathname === "/" : pathname.startsWith(href);
        return (
          <Link
            key={label}
            href={href}
            aria-label={label}
            style={{
              display: "flex",
              flexDirection: "column",
              alignItems: "center",
              gap: 3,
              padding: "6px 6px",
              color: active ? "var(--text)" : "var(--text-muted)",
              fontSize: 10,
              letterSpacing: "0.03em",
              textDecoration: "none",
            }}
          >
            <Icon size={20} strokeWidth={active ? 2.5 : 2} />
            {label}
          </Link>
        );
      })}
    </nav>
  );
}
