"use client";

import Link from "next/link";
import { BarChart3, Bookmark, House, Network, Search, Upload } from "lucide-react";
import { usePathname } from "next/navigation";

const items = [
  { icon: House, label: "Home", href: "/" },
  { icon: Search, label: "Explore", href: "/search" },
  { icon: Network, label: "Graph", href: "/graph" },
  { icon: BarChart3, label: "Insights", href: "/stats" },
  { icon: Bookmark, label: "Bookmarks", href: "/saved" },
  { icon: Upload, label: "Ingest", href: "/ingest" },
];

export function NavRail() {
  const pathname = usePathname();
  return (
    <nav
      style={{
        width: 260,
        flexShrink: 0,
        display: "flex",
        flexDirection: "column",
        padding: "8px 12px 20px",
        height: "100%",
        overflowY: "auto",
        scrollbarWidth: "none",
      }}
      className="hidden md:flex"
    >
      {/* Logo */}
      <Link
        href="/"
        style={{
          display: "flex",
          alignItems: "center",
          justifyContent: "center",
          width: 48,
          height: 48,
          borderRadius: 99,
          marginBottom: 4,
          textDecoration: "none",
          transition: "background 0.12s",
        }}
        onMouseEnter={(e) =>
          (e.currentTarget.style.background = "var(--surface-2)")
        }
        onMouseLeave={(e) => (e.currentTarget.style.background = "transparent")}
      >
        <span
          style={{
            fontSize: 22,
            fontWeight: 900,
            letterSpacing: "-0.05em",
            color: "var(--text)",
          }}
        >
          lg
        </span>
      </Link>

      {/* Nav items */}
      <div style={{ display: "flex", flexDirection: "column", gap: 2 }}>
        {items.map(({ icon: Icon, label, href }) => {
          const active =
            href === "/" ? pathname === "/" : pathname.startsWith(href);
          return (
            <Link
              key={label}
              href={href}
              className={`nav-item-rail${active ? " active" : ""}`}
            >
              <Icon size={24} strokeWidth={active ? 2.5 : 2} />
              <span>{label}</span>
            </Link>
          );
        })}
      </div>

      {/* Primary CTA */}
      <Link
        href="/ingest"
        style={{
          marginTop: 18,
          width: "100%",
          padding: "13px 0",
          borderRadius: 99,
          background: "var(--text)",
          color: "var(--bg)",
          fontSize: 16,
          fontWeight: 700,
          textAlign: "center",
          textDecoration: "none",
          transition: "opacity 0.15s",
          display: "block",
        }}
        onMouseEnter={(e) => (e.currentTarget.style.opacity = "0.88")}
        onMouseLeave={(e) => (e.currentTarget.style.opacity = "1")}
      >
        Ingest Doc
      </Link>
    </nav>
  );
}
